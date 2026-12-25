"""成员 A · 步骤 4/5：编排器（本组重点交付物）。

分规划期和运行期两段，控制流全在代码里，模型不参与调度决策。

规划期（build_plan）
    tasks → 依赖 DAG → 拓扑分波（同波可并行）→ 加权关键路径 → 策略
    产出 outputs/orchestration-plan.json（任务清单 + 依赖图 + 波次 + 关键路径 + 指标）
    和 outputs/orchestration-plan.md（人看的：波次表 + mermaid 图 + 策略说明）

运行期（run_plan）
    按波次并发派发任务 → 收 B 回写的 TaskResult → 推进状态机
    状态：pending → ready → running → done / failed → retrying
          needs_human → rejected（返工一次）
    失败按 max_retry 重试，超过上限按 on_failure 策略处理：
      continue：只跳过依赖它的下游任务；abort：整轮中止，剩下全标 skipped
    每次状态变化都落盘 outputs/run-state.json，并追加一条事件，
    作业 3 可以按 run_id 回放整个执行过程。

并发、超时、重试、人工门全部由本模块决定，B 侧只负责「收到信封 → 交回结果」。
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contracts import (  # noqa: E402
    DEFAULT_POLICIES,
    PHASE_ORDER,
    ROLE_PHASE,
    OrchestrationPlan,
    TaskEnvelope,
    TaskResult,
)
from shared.observability import now_iso  # noqa: E402

# ---------------------------------------------------------------- 规划期

def find_cycle(dag: dict[str, list[str]]) -> list[str]:
    """返回具体环路径（如 T3→T5→T3）；无环返回空列表。"""
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str]:
        state[node] = 1
        stack.append(node)
        for dep in dag.get(node, []):
            if dep not in dag:
                continue
            if state.get(dep) == 1:
                return stack[stack.index(dep):] + [dep]
            if state.get(dep, 0) == 0:
                found = visit(dep)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return []

    for node in dag:
        if state.get(node, 0) == 0:
            found = visit(node)
            if found:
                return found
    return []


def topological_waves(dag: dict[str, list[str]]) -> list[list[str]]:
    """按拓扑层级分批，同一波次的任务可并行。存在环时抛错。"""
    nodes = list(dag)
    indegree = {node: 0 for node in nodes}
    for node, deps in dag.items():
        for dep in deps:
            if dep in indegree:
                indegree[node] += 1

    ready = sorted(node for node, degree in indegree.items() if degree == 0)
    waves: list[list[str]] = []
    while ready:
        waves.append(ready)
        next_ready: list[str] = []
        for node in ready:
            for candidate, deps in dag.items():
                if node in deps:
                    indegree[candidate] -= 1
                    if indegree[candidate] == 0:
                        next_ready.append(candidate)
        ready = sorted(set(next_ready))

    visited = sum(len(wave) for wave in waves)
    if visited != len(nodes):
        raise ValueError("任务依赖成环，无法编排")
    return waves


def critical_path(dag: dict[str, list[str]], weights: Optional[dict[str, int]] = None) -> list[str]:
    """加权最长依赖链，用于演示关键路径。不传权重时每个任务算 1。"""
    weights = weights or {}

    def weight_of(node: str) -> int:
        return max(1, int(weights.get(node, 1)))

    memo: dict[str, tuple[int, list[str]]] = {}

    def longest(node: str) -> tuple[int, list[str]]:
        if node in memo:
            return memo[node]
        deps = [d for d in dag.get(node, []) if d in dag]
        if not deps:
            memo[node] = (weight_of(node), [node])
        else:
            best_weight, best_path = max((longest(d) for d in deps), key=lambda item: (item[0], len(item[1])))
            memo[node] = (best_weight + weight_of(node), best_path + [node])
        return memo[node]

    best = (0, [])
    for node in dag:
        candidate = longest(node)
        if candidate[0] > best[0] or (candidate[0] == best[0] and len(candidate[1]) > len(best[1])):
            best = candidate
    return best[1]


def phase_index(name: str) -> int:
    try:
        return PHASE_ORDER.index(name)
    except ValueError:
        return len(PHASE_ORDER)


def _phase_of(task: TaskEnvelope) -> str:
    phase = (task.phase or "").strip()
    if phase in PHASE_ORDER:
        return phase
    return ROLE_PHASE.get(task.role, "实现")


def _group_phases(tasks: list[TaskEnvelope]) -> list[dict[str, Any]]:
    """WBS 分组：阶段 → 任务，阶段按固定顺序排列。"""
    grouped: dict[str, list[str]] = {phase: [] for phase in PHASE_ORDER}
    for task in tasks:
        grouped[_phase_of(task)].append(task.task_id)
    return [{"name": phase, "tasks": ids} for phase, ids in grouped.items() if ids]


def _cpm_schedule(
    tasks: list[TaskEnvelope], dag: dict[str, list[str]], waves: list[list[str]]
) -> dict[str, Any]:
    """关键路径法：正推 ES/EF、逆推 LS/LF、算松弛，给出每层（波次）与关键任务。"""
    duration = {task.task_id: max(1, int(task.estimate or 1)) for task in tasks}
    phase = {task.task_id: _phase_of(task) for task in tasks}
    order = [task_id for wave in waves for task_id in wave]

    es: dict[str, int] = {}
    ef: dict[str, int] = {}
    for task_id in order:
        es[task_id] = max([ef[dep] for dep in dag.get(task_id, []) if dep in ef] or [0])
        ef[task_id] = es[task_id] + duration[task_id]
    total = max(ef.values(), default=0)

    successors: dict[str, list[str]] = {task_id: [] for task_id in dag}
    for task_id, deps in dag.items():
        for dep in deps:
            successors.setdefault(dep, []).append(task_id)

    ls: dict[str, int] = {}
    lf: dict[str, int] = {}
    for task_id in reversed(order):
        lf[task_id] = min([ls[child] for child in successors.get(task_id, []) if child in ls] or [total])
        ls[task_id] = lf[task_id] - duration[task_id]

    detail = {
        task_id: {
            "phase": phase[task_id],
            "duration": duration[task_id],
            "es": es[task_id],
            "ef": ef[task_id],
            "ls": ls[task_id],
            "lf": lf[task_id],
            "slack": ls[task_id] - es[task_id],
        }
        for task_id in order
    }
    layers = [{"layer": index + 1, "tasks": wave} for index, wave in enumerate(waves)]
    return {
        "method": "CPM",
        "total_duration": total,
        "layers": layers,
        "tasks": detail,
        "critical_tasks": [task_id for task_id in order if detail[task_id]["slack"] == 0],
    }


def _plan_metrics(tasks: list[TaskEnvelope], waves: list[list[str]], critical: list[str]) -> dict[str, Any]:
    total = sum(task.estimate for task in tasks)
    critical_weight = sum(
        next(task.estimate for task in tasks if task.task_id == task_id) for task_id in critical
    )
    roles: dict[str, int] = {}
    for task in tasks:
        roles[task.role] = roles.get(task.role, 0) + 1
    return {
        "task_count": len(tasks),
        "wave_count": len(waves),
        "max_parallel": max((len(wave) for wave in waves), default=0),
        "critical_path_tasks": len(critical),
        "critical_path_estimate": critical_weight,
        "total_estimate": total,
        # 并行收益：总工作量 / 关键路径长度，>1 说明有任务能并行
        "parallel_gain": round(total / critical_weight, 2) if critical_weight else 1.0,
        "role_distribution": roles,
    }


def build_plan(
    spec_id: str,
    tasks: list[TaskEnvelope],
    policies: Optional[dict[str, Any]] = None,
    run_id: str = "",
) -> OrchestrationPlan:
    """生成可直接查看的编排计划。"""
    for task in tasks:
        if not task.phase or task.phase not in PHASE_ORDER:
            task.phase = _phase_of(task)
    dag = {task.task_id: list(task.depends_on) for task in tasks}
    waves = topological_waves(dag)
    merged = dict(DEFAULT_POLICIES)
    if policies:
        merged.update({key: value for key, value in policies.items() if value is not None})
    weights = {task.task_id: task.estimate for task in tasks}
    critical = critical_path(dag, weights)
    edges = [{"from": dep, "to": task.task_id} for task in tasks for dep in task.depends_on]
    phases = _group_phases(tasks)
    schedule = _cpm_schedule(tasks, dag, waves)
    metrics = _plan_metrics(tasks, waves, critical)
    metrics["phase_count"] = len(phases)
    metrics["total_duration"] = schedule["total_duration"]
    return OrchestrationPlan(
        spec_id=spec_id,
        tasks=[task.to_dict() for task in tasks],
        dag=dag,
        waves=waves,
        critical_path=critical,
        policies=merged,
        edges=edges,
        metrics=metrics,
        run_id=run_id or _new_run_id(spec_id),
        phases=phases,
        schedule=schedule,
    )


def _new_run_id(spec_id: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = "".join(ch if ch.isalnum() else "-" for ch in (spec_id or "spec"))[:24]
    return f"{stamp}-{suffix}".strip("-")


def write_plan(plan: OrchestrationPlan, output_dir: str | Path) -> Path:
    target = Path(output_dir) / "orchestration-plan.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def write_plan_markdown(plan: OrchestrationPlan, output_dir: str | Path) -> Path:
    """人看的编排计划：波次表 + mermaid 依赖图 + 策略 + 指标。演示时直接投屏。"""
    tasks = {task["task_id"]: task for task in plan.tasks}
    lines = [
        f"# 编排计划 · {plan.spec_id}",
        "",
        f"- run_id：`{plan.run_id}`",
        f"- 任务数：{len(plan.tasks)}　波次数：{len(plan.waves)}　"
        f"最大并行度：{plan.metrics.get('max_parallel', 0)}　"
        f"并行收益：{plan.metrics.get('parallel_gain', 1.0)}",
        f"- 关键路径：{' → '.join(plan.critical_path)}",
        "",
        "## WBS 阶段",
        "",
        "| 阶段 | 任务 |",
        "|---|---|",
        *(f"| {phase['name']} | {', '.join(phase['tasks'])} |" for phase in plan.phases),
        "",
        "## 波次表",
        "",
        "| 波次 | 可并行任务 | 角色 | 依赖 | 产出 |",
        "|---|---|---|---|---|",
    ]
    for index, wave in enumerate(plan.waves, start=1):
        for task_id in wave:
            task = tasks[task_id]
            lines.append(
                f"| W{index} | {task_id} | {task['role']} | "
                f"{', '.join(task['depends_on']) or '—'} | {', '.join(task['outputs'])} |"
            )
    lines += ["", "## 依赖图", "", "```mermaid", "flowchart LR"]
    for task_id in tasks:
        lines.append(f'    {task_id}["{task_id} {tasks[task_id]["role"]}"]')
    for edge in plan.edges:
        lines.append(f"    {edge['from']} --> {edge['to']}")
    lines += ["```", "", "## 调度策略", "", "```json", json.dumps(plan.policies, ensure_ascii=False, indent=2), "```", ""]
    target = Path(output_dir) / "orchestration-plan.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def load_plan(path: str | Path) -> OrchestrationPlan:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return OrchestrationPlan.from_dict(data)


def validate_plan(plan: OrchestrationPlan) -> list[str]:
    """计划校验：任务号唯一、依赖存在、不成环、波次覆盖且不违反依赖、关键路径可走通。"""
    errors: list[str] = []
    ids = [task["task_id"] for task in plan.tasks]
    if len(ids) != len(set(ids)):
        duplicated = sorted({task_id for task_id in ids if ids.count(task_id) > 1})
        errors.append(f"任务号不唯一：{', '.join(duplicated)}")
    id_set = set(ids)

    for task in plan.tasks:
        if task["task_id"] not in plan.dag:
            errors.append(f"任务 {task['task_id']} 不在 DAG 中")
        for dep in plan.dag.get(task["task_id"], []):
            if dep not in id_set:
                errors.append(f"任务 {task['task_id']} 依赖不存在的任务：{dep}")

    cycle = find_cycle(plan.dag)
    if cycle:
        errors.append("任务依赖成环：" + "→".join(cycle))

    wave_ids = [task_id for wave in plan.waves for task_id in wave]
    if sorted(wave_ids) != sorted(id_set):
        missing = sorted(id_set - set(wave_ids))
        extra = sorted(set(wave_ids) - id_set)
        errors.append(f"波次未覆盖全部任务：缺少 {missing}，多余 {extra}")
    if len(wave_ids) != len(set(wave_ids)):
        errors.append("同一任务出现在多个波次里")

    position = {task_id: index for index, wave in enumerate(plan.waves) for task_id in wave}
    for task_id, deps in plan.dag.items():
        for dep in deps:
            if dep in position and task_id in position and position[dep] >= position[task_id]:
                errors.append(f"波次顺序违反依赖：{dep} 必须排在 {task_id} 之前")

    if plan.critical_path:
        for left, right in zip(plan.critical_path, plan.critical_path[1:]):
            # 路径按「上游 → 下游」排列，right 的依赖里必须有 left
            if left not in plan.dag.get(right, []):
                errors.append(f"关键路径不连续：{left} 并不是 {right} 的依赖")
                break

    # WBS 阶段：每个任务恰好归一个阶段，且阶段顺序不能违反依赖
    if plan.phases:
        phase_names = [phase.get("name", "") for phase in plan.phases]
        if len(phase_names) != len(set(phase_names)):
            errors.append("WBS 阶段名重复")
        phase_task_ids = [task_id for phase in plan.phases for task_id in phase.get("tasks", [])]
        if sorted(phase_task_ids) != sorted(id_set):
            missing = sorted(id_set - set(phase_task_ids))
            extra = sorted(set(phase_task_ids) - id_set)
            errors.append(f"WBS 阶段未覆盖全部任务：缺少 {missing}，多余 {extra}")
        if len(phase_task_ids) != len(set(phase_task_ids)):
            errors.append("同一任务出现在多个 WBS 阶段里")
        phase_of = {
            task_id: phase.get("name", "")
            for phase in plan.phases
            for task_id in phase.get("tasks", [])
        }
        for task_id, deps in plan.dag.items():
            for dep in deps:
                if dep not in phase_of or task_id not in phase_of:
                    continue
                if phase_index(phase_of[dep]) > phase_index(phase_of[task_id]):
                    errors.append(
                        f"阶段顺序违反依赖：{dep}（{phase_of[dep]}）必须早于 {task_id}（{phase_of[task_id]}）"
                    )
    # P2-1：同波次（可能并发）的任务不能声明重叠产物，否则会互相覆盖。
    # 保守策略：同一波即视为可能并发，fileScope 不重叠才允许；冲突在编排阶段就拦截。
    for conflict in output_conflicts(plan):
        errors.append(
            f"并发输出冲突：{conflict['task_a']} 与 {conflict['task_b']} "
            f"同在第 {conflict['wave']} 波且都产出 {conflict['file']}"
        )
    return errors


def output_conflicts(plan: Any) -> list[dict[str, Any]]:
    """P2-1：检出同波次任务之间重叠的 outputs（fileScope 冲突）。

    返回 [{wave, task_a, task_b, file}, ...]。纯函数、不依赖运行状态，
    可在编排校验和运行期复用。目录型产物（以 / 结尾）不参与检测。
    """
    conflicts: list[dict[str, Any]] = []
    outputs_by_task: dict[str, list[str]] = {
        str(task.get("task_id", "")): [
            str(item) for item in (task.get("outputs") or [])
            if item and not str(item).endswith("/")
        ]
        for task in plan.tasks
    }
    for wave_index, wave in enumerate(plan.waves, start=1):
        task_ids = [str(task_id) for task_id in wave]
        for i, task_a in enumerate(task_ids):
            files_a = set(outputs_by_task.get(task_a, []))
            if not files_a:
                continue
            for task_b in task_ids[i + 1:]:
                overlap = files_a & set(outputs_by_task.get(task_b, []))
                for shared in sorted(overlap):
                    conflicts.append({
                        "wave": wave_index, "task_a": task_a,
                        "task_b": task_b, "file": shared,
                    })
    return conflicts


# ---------------------------------------------------------------- 运行期

Executor = Callable[[TaskEnvelope, Path, str], TaskResult]
Gate = Callable[[TaskEnvelope, TaskResult], dict[str, Any]]
FinalGate = Callable[[dict[str, Any]], bool]


@dataclass
class _Runtime:
    """单个任务在运行期的全部状态；落盘到 run-state.json。"""

    task_id: str
    role: str
    status: str = "pending"
    attempts: int = 0
    wave: int = 0
    depends_on: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    summary: str = ""
    model_called: bool = False
    model: Optional[str] = None
    mode: str = "offline"
    feedback: str = ""
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    duration_s: float = 0.0
    gate_action: str = ""
    fatal: bool = False
    resumed: bool = False
    verify: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "role": self.role,
            "status": self.status,
            "wave": self.wave,
            "depends_on": self.depends_on,
            "outputs": self.outputs,
            "attempts": self.attempts,
            "summary": self.summary,
            "model_called": self.model_called,
            "model": self.model,
            "mode": self.mode,
            "feedback": self.feedback,
            "gate_action": self.gate_action,
            "fatal": self.fatal,
            "resumed": self.resumed,
            "verify": self.verify,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_s": round(self.duration_s, 3),
        }


def _now() -> str:
    return now_iso()


def _save_state(path: Path, state: dict[str, Any]) -> None:
    """先写临时文件再替换，避免作业 3 读到半截 JSON。"""
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    # Windows readers can briefly hold the destination open while polling.
    # Retry only those sharing/access errors, retaining atomic replacement and
    # the previous complete state throughout the bounded wait (0.31 s total).
    for attempt in range(6):
        try:
            temp.replace(path)
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) not in {5, 32, 33} or attempt == 5:
                raise
            time.sleep(0.01 * (2 ** attempt))


def _gate_required(envelope: TaskEnvelope, policies: dict[str, Any]) -> bool:
    gates = policies.get("human_gates") or []
    if not gates:
        return False
    for rule in gates:
        rule = str(rule)
        if rule in ("all", "*"):
            return True
        if rule == envelope.task_id:
            return True
        if rule.startswith("role:") and rule.split(":", 1)[1] == envelope.role:
            return True
    return False


def run_plan(
    plan: OrchestrationPlan,
    executor: Executor,
    workspace: Path,
    output_dir: Path,
    event_log: Any,
    mode: str = "offline",
    gate: Optional[Gate] = None,
    final_gate: Optional[FinalGate] = None,
    max_parallel: Optional[int] = None,
    resume_state: Optional[dict[str, Any]] = None,
) -> list[TaskResult]:
    """运行期：按波次并发派发任务，收结果、过人工门、推进状态机。"""
    output_dir = Path(output_dir)
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    results_dir = output_dir / "task-results"
    results_dir.mkdir(parents=True, exist_ok=True)
    state_path = output_dir / "run-state.json"
    control_path = output_dir / "control.json"

    def control_state() -> dict:
        """外部（工作台暂停/续跑）通过 control.json 控制；默认自动跑。"""
        try:
            data = json.loads(control_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def pause_requested() -> bool:
        return bool(control_state().get("pause"))

    # 修改产物后，受影响的下游任务不能沿用旧结果，但人工改过的文件不能被重跑覆盖
    forced_rerun = set(control_state().get("rerun") or [])
    human_edits: dict[str, str] = {}
    for relative in control_state().get("human_edited") or []:
        edited = workspace / str(relative)
        if edited.is_file() and edited.stat().st_size <= 400_000:
            human_edits[str(relative)] = edited.read_text(encoding="utf-8")
    paused = False

    policies = dict(DEFAULT_POLICIES)
    policies.update(plan.policies or {})
    max_retry = max(0, int(policies.get("max_retry", 1)))
    timeout_s = float(policies.get("timeout_s", 900) or 0)
    backoff_s = max(0.0, float(policies.get("retry_backoff_s", 0) or 0))
    backoff_max_s = max(0.0, float(policies.get("retry_backoff_max_s", 60) or 0))
    parallel = int(max_parallel or policies.get("max_parallel", 4) or 1)
    on_failure = str(policies.get("on_failure", "continue"))
    max_rework = max(0, int(policies.get("max_rework", 1)))

    envelopes = {task["task_id"]: TaskEnvelope.from_dict(task) for task in plan.tasks}
    runtimes = {
        task["task_id"]: _Runtime(
            task_id=task["task_id"],
            mode=mode,
            role=task["role"],
            depends_on=list(task["depends_on"]),
            outputs=list(task["outputs"]),
        )
        for task in plan.tasks
    }
    position = {task_id: index + 1 for index, wave in enumerate(plan.waves) for task_id in wave}
    for task_id, runtime in runtimes.items():
        runtime.wave = position.get(task_id, 0)

    # 断点续跑：上一次已经 done 的任务直接沿用结果，不再执行
    resumed_tasks: list[str] = []
    if resume_state:
        previous = (resume_state.get("tasks") or {}) if isinstance(resume_state, dict) else {}
        for task_id, runtime in runtimes.items():
            info = previous.get(task_id) or {}
            if info.get("status") != "done" or task_id in forced_rerun:
                continue
            runtime.status = "done"
            runtime.resumed = True
            runtime.attempts = int(info.get("attempts") or 1)
            runtime.outputs = list(info.get("outputs") or runtime.outputs)
            runtime.summary = info.get("summary") or "（上次运行已完成，续跑跳过）"
            runtime.model_called = bool(info.get("model_called"))
            runtime.model = info.get("model")
            runtime.mode = info.get("mode") or mode
            runtime.duration_s = float(info.get("duration_s") or 0.0)
            runtime.gate_action = str(info.get("gate_action") or "")
            runtime.fatal = bool(info.get("fatal"))
            runtime.verify = dict(info.get("verify") or {})
            runtime.started_at = info.get("started_at")
            runtime.ended_at = info.get("ended_at")
            resumed_tasks.append(task_id)

    state: dict[str, Any] = {
        "run_id": plan.run_id,
        "spec_id": plan.spec_id,
        "plan_version": plan.plan_version,
        "status": "running",
        "started_at": _now(),
        "finished_at": None,
        "mode": mode,
        "waves": plan.waves,
        "critical_path": plan.critical_path,
        "policies": policies,
        "resumed_tasks": resumed_tasks,
        "tasks": {},
        "counters": {"done": 0, "failed": 0, "skipped": 0, "retried": 0, "gated": 0},
    }
    lock = threading.Lock()

    def flush() -> None:
        state["tasks"] = {task_id: runtime.to_dict() for task_id, runtime in runtimes.items()}
        state["counters"] = {
            "done": sum(1 for r in runtimes.values() if r.status == "done"),
            "failed": sum(1 for r in runtimes.values() if r.status == "failed"),
            "skipped": sum(1 for r in runtimes.values() if r.status == "skipped"),
            "retried": sum(max(0, r.attempts - 1) for r in runtimes.values()),
            "gated": sum(1 for r in runtimes.values() if r.gate_action),
        }
        _save_state(state_path, state)

    def emit(**kwargs: Any) -> None:
        with lock:
            event_log.emit(**kwargs)

    if resumed_tasks:
        emit(
            stage="orchestrate",
            actor="resume",
            action="断点续跑",
            result="跳过上次已完成的任务：" + ", ".join(resumed_tasks),
            mode=mode,
            status="running",
            resumed=resumed_tasks,
        )
        flush()

    def run_one(envelope: TaskEnvelope, feedback: str = "") -> TaskResult:
        if feedback:
            envelope = TaskEnvelope.from_dict(
                {**envelope.to_dict(), "inputs": {**envelope.inputs, "feedback": feedback}}
            )
        started = time.monotonic()
        try:
            result = executor(envelope, workspace, mode)
            if not isinstance(result, TaskResult):
                result = TaskResult(task_id=envelope.task_id, status="failed", summary="执行器返回类型不对")
        except Exception as exc:  # 执行器自己崩了也当成任务失败，不让整个 run 挂掉
            result = TaskResult(task_id=envelope.task_id, status="failed", summary=f"执行器异常：{exc}")
        result.duration_s = time.monotonic() - started
        result.mode = result.mode or mode
        return result

    def run_wave_batch(batch: list[str], attempt_round: int) -> dict[str, TaskResult]:
        """一波里的任务按 max_parallel 分组并发跑，每个任务受 timeout_s 约束。

        用 daemon 线程而不是线程池：超时后不会在进程退出时把主线程一起拖住。
        """
        batch_results: dict[str, TaskResult] = {}
        if not batch:
            return batch_results
        chunk_size = max(1, min(parallel, len(batch)))
        for start in range(0, len(batch), chunk_size):
            chunk = batch[start:start + chunk_size]
            threads: dict[str, threading.Thread] = {}

            def worker(task_id: str) -> None:
                batch_results[task_id] = run_one(envelopes[task_id])

            for task_id in chunk:
                runtimes[task_id].status = "running"
                runtimes[task_id].attempts = attempt_round
                runtimes[task_id].started_at = runtimes[task_id].started_at or _now()
                emit(
                    stage="execute",
                    actor=task_id,
                    action=f"{envelopes[task_id].role} 开始执行",
                    result=f"第 {attempt_round} 次尝试",
                    mode=mode,
                    task_id=task_id,
                    wave=runtimes[task_id].wave,
                    attempt=attempt_round,
                    status="running",
                )
                thread = threading.Thread(target=worker, args=(task_id,), name=f"a2-{task_id}", daemon=True)
                threads[task_id] = thread
                thread.start()

            deadline = time.monotonic() + timeout_s if timeout_s > 0 else None
            for task_id, thread in threads.items():
                remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
                thread.join(remaining)
                if thread.is_alive():
                    batch_results[task_id] = TaskResult(
                        task_id=task_id,
                        status="failed",
                        summary=f"执行超时（>{timeout_s}s）",
                        mode=mode,
                    )
                elif task_id not in batch_results:
                    batch_results[task_id] = TaskResult(
                        task_id=task_id, status="failed", summary="执行线程异常退出", mode=mode
                    )
        return batch_results

    def apply_result(task_id: str, result: TaskResult) -> None:
        runtime = runtimes[task_id]
        # 证据判定：done 必须有真实产出；把每个产出检查记到 verify，供流程图画校验节点
        declared = [item for item in envelopes[task_id].outputs if item and not item.endswith("/")]
        checks = [
            {"name": f"产出存在：{item}", "passed": (workspace / item).exists()}
            for item in declared
        ]
        if result.status == "done" and policies.get("verify_outputs", True):
            missing = [check["name"].split("：", 1)[-1] for check in checks if not check["passed"]]
            runtime.verify = {
                "passed": not missing and bool(checks),
                "skipped": not checks,
                "checks": checks,
                "detail": "、".join(missing) if missing else "全部产出存在",
                "checked_at": _now(),
            }
            if missing:
                result.status = "failed"
                result.summary = (
                    f"产物缺失：{', '.join(missing)}（声称完成但没有文件）"
                    + (f"；原摘要：{result.summary}" if result.summary else "")
                )
        elif result.status == "done":
            runtime.verify = {"passed": True, "skipped": True, "checks": checks, "detail": "未开启产物校验"}
        else:
            runtime.verify = {"passed": False, "skipped": True, "checks": checks, "detail": "执行未成功"}
        runtime.ended_at = _now()
        runtime.duration_s += result.duration_s
        runtime.outputs = result.outputs or runtime.outputs
        runtime.summary = result.summary
        runtime.model_called = result.model_called
        runtime.model = result.model
        runtime.mode = result.mode
        runtime.source = getattr(result, "source", "template")
        runtime.source_detail = getattr(result, "source_detail", "")
        runtime.functional_status = getattr(result, "functional_status", "unknown")
        runtime.file_sources = getattr(result, "file_sources", {})
        runtime.fatal = bool(getattr(result, "fatal", False))
        if result.status == "needs_human":
            runtime.status = "needs_human"
        elif result.status == "done":
            runtime.status = "done"
        else:
            runtime.status = "failed"
        # 人工修改过的文件即使任务被重跑也要保留，并把来源如实标成 human
        kept = [rel for rel in human_edits if rel in (runtime.outputs or [])]
        for relative in kept:
            (workspace / relative).write_text(human_edits[relative], encoding="utf-8")
            runtime.file_sources[relative] = "human"
        if kept:
            runtime.source = "human"
            result.source = "human"
            result.source_detail = "保留人工修改：" + ", ".join(kept)
            result.summary += "；保留人工修改：" + ", ".join(kept)
            runtime.summary = result.summary

        target = results_dir / f"{task_id}.json"
        payload = result.to_dict()
        payload["attempts"] = runtime.attempts
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        emit(
            stage="execute",
            actor=task_id,
            action=f"{runtime.role} 执行任务",
            result=f"{result.status}：{result.summary}",
            model_called=result.model_called,
            model=result.model,
            mode=result.mode,
            source=getattr(result, "source", "template"),
            source_detail=getattr(result, "source_detail", ""),
            functional_status=getattr(result, "functional_status", "unknown"),
            task_id=task_id,
            wave=runtime.wave,
            attempt=runtime.attempts,
            duration_s=round(result.duration_s, 3),
            status=runtime.status,
        )
        if runtime.verify:
            emit(
                stage="verify",
                actor=task_id,
                action="任务产出校验",
                result=("通过" if runtime.verify.get("passed") else "未通过")
                + f"：{runtime.verify.get('detail', '')}",
                mode=result.mode,
                task_id=task_id,
                wave=runtime.wave,
                status=runtime.status,
                checks=runtime.verify.get("checks", []),
            )
        flush()

    def reopen(task_id: str, reason: str) -> None:
        runtime = runtimes[task_id]
        runtime.status = "retrying"
        runtime.feedback = reason
        emit(
            stage="orchestrate",
            actor=task_id,
            action="任务失败，安排重试",
            result=reason,
            mode=mode,
            task_id=task_id,
            attempt=runtime.attempts + 1,
            status="retrying",
        )
        flush()

    def skip_downstream(failed_id: str) -> None:
        """上游失败：依赖它的任务直接标 skipped，不再空跑。"""
        changed = True
        while changed:
            changed = False
            for task_id, runtime in runtimes.items():
                if runtime.status != "pending":
                    continue
                deps = runtime.depends_on
                if any(
                    runtimes[dep].status in ("failed", "skipped", "blocked") for dep in deps if dep in runtimes
                ) or failed_id in deps:
                    runtime.status = "skipped"
                    runtime.summary = "上游任务失败，跳过"
                    emit(
                        stage="orchestrate",
                        actor=task_id,
                        action="跳过任务",
                        result="上游任务失败",
                        mode=mode,
                        task_id=task_id,
                        wave=runtime.wave,
                        status="skipped",
                    )
                    changed = True
        flush()

    aborted = False
    for wave_index, wave in enumerate(plan.waves, start=1):
        if pause_requested():
            paused = True
            for task_id in wave:
                runtime = runtimes[task_id]
                if runtime.status == "pending":
                    runtime.status = "paused"
                    runtime.summary = "用户请求暂停，未启动该任务；修改产物后可续跑"
            flush()
            continue
        if aborted:
            for task_id in wave:
                if runtimes[task_id].status == "pending":
                    runtimes[task_id].status = "skipped"
                    runtimes[task_id].summary = "前序任务失败，整轮中止"
            flush()
            continue
        emit(
            stage="orchestrate",
            actor=f"wave-{wave_index}",
            action="开始波次",
            result=" / ".join(wave),
            mode=mode,
            wave=wave_index,
            status="running",
        )

        batch: list[str] = []
        for task_id in wave:
            runtime = runtimes[task_id]
            if runtime.status != "pending":
                continue
            unmet = [dep for dep in runtime.depends_on if runtimes.get(dep) and runtimes[dep].status != "done"]
            if unmet:
                runtime.status = "skipped"
                runtime.summary = f"依赖未完成：{', '.join(unmet)}"
                emit(
                    stage="orchestrate",
                    actor=task_id,
                    action="跳过任务",
                    result=runtime.summary,
                    mode=mode,
                    task_id=task_id,
                    wave=wave_index,
                    status="skipped",
                )
                continue
            runtime.status = "ready"
            batch.append(task_id)
        flush()

        attempt_round = 1
        pending = list(batch)
        while pending and attempt_round <= max_retry + 1 and not aborted:
            batch_results = run_wave_batch(pending, attempt_round)
            retry_next: list[str] = []
            for task_id in pending:
                result = batch_results.get(task_id)
                if result is None:
                    continue
                apply_result(task_id, result)
                if runtimes[task_id].status == "failed":
                    fatal = bool(getattr(result, "fatal", False))
                    can_retry = attempt_round <= max_retry and not fatal
                    if can_retry:
                        # 指数退避（组 2 的 equal jitter 简化为确定性退避，方便复现和测试）
                        delay = min(backoff_s * (2 ** (attempt_round - 1)), backoff_max_s)
                        if delay > 0:
                            emit(
                                stage="orchestrate",
                                actor=task_id,
                                action="失败退避",
                                result=f"{delay:.2f}s 后重试（第 {attempt_round}/{max_retry} 次重试）",
                                mode=mode,
                                task_id=task_id,
                                attempt=attempt_round,
                                status="retrying",
                                delay_s=round(delay, 3),
                            )
                            time.sleep(delay)
                        retry_next.append(task_id)
                        reopen(task_id, result.summary or "执行失败")
                    else:
                        if fatal:
                            emit(
                                stage="orchestrate",
                                actor=task_id,
                                action="致命失败，不重试",
                                result=result.summary or "执行失败",
                                mode=mode,
                                task_id=task_id,
                                attempt=attempt_round,
                                status="failed",
                                fatal=True,
                            )
                        if on_failure == "abort":
                            aborted = True
                        skip_downstream(task_id)
            if pause_requested() and not paused:
                # 当前批次已跑完才生效：不打断正在执行的任务，也不再启动后续任务
                paused = True
                emit(
                    stage="orchestrate", actor="operator", action="用户请求暂停",
                    result="当前任务已完成，后续任务不再启动；修改产物后可续跑",
                    mode=mode, status="paused",
                )
                for task_id in retry_next:
                    runtimes[task_id].status = "paused"
                    runtimes[task_id].summary = "用户暂停，修改产物后可续跑"
                pending = []
                flush()
                break
            pending = retry_next
            attempt_round += 1

        # 人工门：一波跑完后在主线程序里逐个处理，避免多线程抢输入
        for task_id in batch:
            runtime = runtimes[task_id]
            envelope = envelopes[task_id]
            gated = _gate_required(envelope, policies)

            # 执行侧声明 needs_human、但编排策略没配人工门：自动通过，但事件里留痕
            if runtime.status == "needs_human" and not gated:
                runtime.status = "done"
                runtime.gate_action = "auto"
                emit(
                    stage="orchestrate",
                    actor=task_id,
                    action="自动通过（未配置人工门）",
                    result=runtime.summary or "执行侧要求人工确认，编排策略未配门",
                    mode=mode,
                    task_id=task_id,
                    status="done",
                )
                flush()
                continue

            if runtime.status not in ("done", "needs_human") or not gated:
                continue

            # 人工门可以多轮：驳回返工后重新开门，直到通过或返工次数用尽
            rework_round = 0
            while True:
                runtime.status = "needs_human"
                runtime.gate_action = "pending"
                emit(
                    stage="orchestrate",
                    actor=task_id,
                    action="人工确认点",
                    result=f"{task_id} 产出待确认（第 {rework_round + 1} 次）",
                    mode=mode,
                    task_id=task_id,
                    status="needs_human",
                )
                flush()
                decision = gate(envelope, _result_of(runtime, task_id)) if gate else {
                    "action": "approve",
                    "feedback": "未接入人工门，自动通过",
                }
                action = str((decision or {}).get("action", "approve")).lower()
                feedback = str((decision or {}).get("feedback", ""))
                runtime.gate_action = action

                if action == "retry":
                    runtime.status = "running"
                    runtime.attempts += 1
                    result = run_one(envelope, feedback=feedback)
                    apply_result(task_id, result)
                    if runtime.status == "failed":
                        runtime.status = "blocked"
                        aborted = on_failure == "abort"
                        break
                    continue

                if action == "reject":
                    if rework_round >= max_rework:
                        runtime.status = "blocked"
                        runtime.summary = f"人工门连续驳回：{feedback}"
                        emit(
                            stage="orchestrate",
                            actor=task_id,
                            action="人工门驳回次数用尽，任务终止",
                            result=feedback,
                            mode=mode,
                            task_id=task_id,
                            status="blocked",
                        )
                        aborted = on_failure == "abort"
                        break
                    rework_round += 1
                    runtime.feedback = feedback
                    emit(
                        stage="orchestrate",
                        actor=task_id,
                        action="人工驳回，安排返工",
                        result=feedback,
                        mode=mode,
                        task_id=task_id,
                        status="rejected",
                    )
                    runtime.status = "running"
                    runtime.attempts += 1
                    result = run_one(envelope, feedback=feedback or "请按评审意见返工")
                    apply_result(task_id, result)
                    if runtime.status == "failed":
                        runtime.status = "blocked"
                        aborted = on_failure == "abort"
                        break
                    continue

                runtime.status = "done"
                runtime.feedback = feedback
                emit(
                    stage="orchestrate",
                    actor=task_id,
                    action="人工确认通过",
                    result=feedback or "通过",
                    mode=mode,
                    task_id=task_id,
                    status="done",
                )
                break
            flush()

        emit(
            stage="orchestrate",
            actor=f"wave-{wave_index}",
            action="波次结束",
            result=" / ".join(f"{task_id}:{runtimes[task_id].status}" for task_id in wave),
            mode=mode,
            wave=wave_index,
            status="done" if not aborted else "failed",
        )

    # 收口：还有 pending 的（理论上没有）统一标 skipped
    for runtime in runtimes.values():
        if runtime.status in ("pending", "ready"):
            runtime.status = "paused" if paused else "skipped"
            runtime.summary = runtime.summary or ("用户暂停，可修改产物后续跑" if paused else "未执行")

    state["status"] = (
        "paused" if paused
        else "failed" if aborted or any(r.status in ("failed", "blocked") for r in runtimes.values())
        else "done"
    )
    state["finished_at"] = _now()
    flush()

    if policies.get("final_gate") and final_gate is not None:
        approved = bool(final_gate(state))
        emit(
            stage="orchestrate",
            actor="gate-accept",
            action="最终验收门",
            result="通过" if approved else "驳回",
            mode=mode,
            status="done" if approved else "blocked",
        )
        if not approved:
            state["status"] = "blocked"
            flush()

    emit(
        stage="orchestrate",
        actor="orchestrator",
        action="全部波次结束",
        result=(
            f"完成 {state['counters']['done']} / 失败 {state['counters']['failed']} / "
            f"跳过 {state['counters']['skipped']}"
        ),
        mode=mode,
        status=state["status"],
    )
    flush()

    ordered = [runtimes[task["task_id"]] for task in plan.tasks]
    return [
        TaskResult(
            task_id=runtime.task_id,
            status="done" if runtime.status == "done" else ("failed" if runtime.status == "failed" else runtime.status),
            outputs=runtime.outputs,
            model_called=runtime.model_called,
            model=runtime.model,
            mode=runtime.mode,
            feedback=runtime.feedback,
            summary=runtime.summary,
            attempts=runtime.attempts,
            duration_s=runtime.duration_s,
            fatal=runtime.fatal,
        )
        for runtime in ordered
    ]


def _result_of(runtime: _Runtime, task_id: str) -> TaskResult:
    return TaskResult(
        task_id=task_id,
        status="done",
        outputs=runtime.outputs,
        model_called=runtime.model_called,
        model=runtime.model,
        mode=runtime.mode,
        summary=runtime.summary,
    )
