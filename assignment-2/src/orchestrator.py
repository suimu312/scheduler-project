"""成员 A · 步骤 4/5：编排器（本组重点交付物）。

规划期：依赖 DAG → 拓扑分层波次 → 关键路径 → 策略，产出 orchestration-plan.json。
运行期：按波次派发任务、接收 B 回写的结果、推进状态机、触发重试与人工门。

模型不参与流程决策；调度、并发、重试、门禁全部由代码决定。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Callable, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contracts import OrchestrationPlan, TaskEnvelope, TaskResult  # noqa: E402

DEFAULT_POLICIES: dict[str, Any] = {
    "max_retry": 1,
    "timeout_s": 900,
    "human_gates": [],
}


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


def critical_path(dag: dict[str, list[str]]) -> list[str]:
    """最长依赖链，用于演示关键路径。"""
    memo: dict[str, list[str]] = {}

    def longest(node: str) -> list[str]:
        if node in memo:
            return memo[node]
        deps = [d for d in dag.get(node, []) if d in dag]
        if not deps:
            memo[node] = [node]
        else:
            best = max((longest(d) for d in deps), key=len)
            memo[node] = best + [node]
        return memo[node]

    paths = [longest(node) for node in dag]
    return max(paths, key=len, default=[])


def build_plan(
    spec_id: str,
    tasks: list[TaskEnvelope],
    policies: Optional[dict[str, Any]] = None,
) -> OrchestrationPlan:
    """生成可直接查看的编排计划。"""
    dag = {task.task_id: list(task.depends_on) for task in tasks}
    waves = topological_waves(dag)
    merged = dict(DEFAULT_POLICIES)
    if policies:
        merged.update(policies)
    return OrchestrationPlan(
        spec_id=spec_id,
        tasks=[task.to_dict() for task in tasks],
        dag=dag,
        waves=waves,
        critical_path=critical_path(dag),
        policies=merged,
    )


def write_plan(plan: OrchestrationPlan, output_dir: str | Path) -> Path:
    target = Path(output_dir) / "orchestration-plan.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def load_plan(path: str | Path) -> OrchestrationPlan:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return OrchestrationPlan.from_dict(data)


def validate_plan(plan: OrchestrationPlan) -> list[str]:
    """计划校验：波次覆盖全部任务、依赖布局一致。"""
    errors: list[str] = []
    task_ids = {task["task_id"] for task in plan.tasks}
    wave_ids = {tid for wave in plan.waves for tid in wave}
    if task_ids != wave_ids:
        errors.append(f"波次未覆盖全部任务：缺少 {sorted(task_ids - wave_ids)}，多余 {sorted(wave_ids - task_ids)}")
    for task in plan.tasks:
        if task["task_id"] not in plan.dag:
            errors.append(f"任务 {task['task_id']} 不在 DAG 中")
    try:
        topological_waves(plan.dag)
    except ValueError as exc:
        errors.append(str(exc))
    return errors


# B -> A 的回调：executor(env, workspace, mode) -> TaskResult
Executor = Callable[[TaskEnvelope, Path, str], TaskResult]


def run_plan(
    plan: OrchestrationPlan,
    executor: Executor,
    workspace: Path,
    output_dir: Path,
    event_log: Any,
    mode: str = "offline",
    gate: Optional[Callable[[TaskEnvelope, TaskResult], str]] = None,
) -> list[TaskResult]:
    """运行期：按波次派发任务，收结果、写文件、推进状态机。"""
    results_dir = Path(output_dir) / "task-results"
    results_dir.mkdir(parents=True, exist_ok=True)
    task_by_id = {task["task_id"]: TaskEnvelope.from_dict(task) for task in plan.tasks}
    order = [tid for wave in plan.waves for tid in wave]
    collected: list[TaskResult] = []
    max_retry = int(plan.policies.get("max_retry", 1))

    for wave_index, wave in enumerate(plan.waves, start=1):
        event_log.emit(
            stage="orchestrate",
            actor=f"wave-{wave_index}",
            action="开始波次",
            result=" / ".join(wave),
            mode=mode,
        )
        for task_id in wave:
            envelope = task_by_id[task_id]
            attempts = 0
            while True:
                attempts += 1
                result = executor(envelope, workspace, mode)
                if result.status != "failed" or attempts > max_retry:
                    break
                event_log.emit(
                    stage="orchestrate",
                    actor=task_id,
                    action=f"任务失败，第 {attempts} 次重试",
                    result=result.summary,
                    model_called=result.model_called,
                    model=result.model,
                    mode=result.mode,
                )

            if result.status == "needs_human":
                feedback = gate(envelope, result) if gate else "自动确认（未接入人工门）"
                result.feedback = feedback
                result.status = "done"
                result.summary = f"{result.summary}；人工门反馈：{feedback}"

            target = results_dir / f"{task_id}.json"
            target.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
            event_log.emit(
                stage="execute",
                actor=task_id,
                action=f"{envelope.role} 执行任务",
                result=f"{result.status}：{result.summary}",
                model_called=result.model_called,
                model=result.model,
                mode=result.mode,
            )
            collected.append(result)

    event_log.emit(
        stage="orchestrate",
        actor="orchestrator",
        action="全部波次结束",
        result=f"关键路径 {'→'.join(plan.critical_path)}；共 {len(collected)} 个任务",
        mode=mode,
    )
    return collected
