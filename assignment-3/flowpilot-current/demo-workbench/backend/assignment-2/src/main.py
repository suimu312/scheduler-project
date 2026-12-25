"""作业 2 统一入口（成员 A 维护）。

一条命令从设计规格跑到最终成果：

    python assignment-2/src/main.py                     # 自带样例，离线跑
    python assignment-2/src/main.py --dry-run           # 只看评审 + 分解 + 编排计划
    python assignment-2/src/main.py --spec assignment-1/outputs/design-spec.json
    python assignment-2/src/main.py --mode live          # 有 key 时真实调模型
    python assignment-2/src/main.py --interactive        # 人工门逐个确认（演示用）

两种规格来源走同一条代码路径，只是 --spec 不同，没有两套分支。
--mode auto（默认）：各自有 key 就走 live，否则 offline；A/B 两侧独立判定。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for candidate in (str(HERE), str(REPO_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from shared.llm import LLMAPIError, get_client, is_fatal_llm_error, load_dotenv  # noqa: E402
from contracts import DEFAULT_POLICIES, TaskEnvelope, TaskResult  # noqa: E402
from events import get_event_log  # noqa: E402
from review import load_spec, review_spec, write_review_report  # noqa: E402
from decomposer import decompose_detail, write_task_list  # noqa: E402
from orchestrator import (  # noqa: E402
    build_plan,
    load_plan,
    run_plan,
    validate_plan,
    write_plan,
    write_plan_markdown,
    _save_state,
)
from agents.registry import dispatch  # noqa: E402
from integrator import archive_delivery, integrate  # noqa: E402
from tester import test_project  # noqa: E402
from rework import build_rework_request, build_validation_rework_request  # noqa: E402

DEFAULT_SPEC = HERE.parent / "samples" / "design-specs" / "todo-cli.json"
DEFAULT_OUTPUT = HERE.parent / "outputs"

# --fresh 只清本次运行的产物，不动同级的其它 run 目录（演示证据要留着）
RUN_ARTIFACTS = (
    "review-report.json",
    "task-list.json",
    "orchestration-plan.json",
    "orchestration-plan.md",
    "run-state.json",
    "events.jsonl",
    "integration-report.json",
    "test-report.json",
    "model-service-error.json",
    "automatic-repair.json",
    "automatic-repair-history",
    "task-results",
    "workspace",
    "final-project",
)


def _clean_run_artifacts(output_dir: Path) -> None:
    removed: list[str] = []
    for name in RUN_ARTIFACTS:
        target = output_dir / name
        if target.is_dir():
            shutil.rmtree(target)
            removed.append(name + "/")
        elif target.exists():
            target.unlink()
            removed.append(name)
    if removed:
        print(f"[fresh] 已清理上次运行产物：{', '.join(removed)}")


def _model_service_failure(
    error: Exception, output_dir: Path, event_log: Any, *, run_id: str,
    spec_id: str, stage: str, mode: str,
) -> int:
    """Persist planning failures even when no executable task exists yet."""
    if not isinstance(error, LLMAPIError):
        text = str(error)
        error = LLMAPIError(text, provider_code=(
            "AccountOverdueError" if "AccountOverdueError" in text else ""
        ), detail=text, fatal=True, retryable=False)
    report = {**error.to_dict(), "error": str(error), "feedback": str(error),
              "stage": stage, "status": "failed", "run_id": run_id, "spec_id": spec_id}
    (output_dir / "model-service-error.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    state = {"run_id": run_id, "spec_id": spec_id, "status": "failed", "mode": mode,
             "tasks": {}, "counters": {"done": 0, "failed": 0, "skipped": 0, "retried": 0, "gated": 0},
             "error": str(error), "feedback": str(error), "model_service_error": report,
             "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    (output_dir / "run-state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    event_log.emit(stage, "model-service", "模型服务错误，停止本轮", str(error),
                   mode=mode, status="failed", fatal=True,
                   status_code=error.status_code, provider_code=error.provider_code)
    print(f"[模型服务错误] {error}")
    print("[停止] 模型服务恢复后再重试，本轮未进入代码生成。")
    return 6


def _resolve_modes(arg: str) -> tuple[str, str]:
    """A/B 两侧独立判定模式：各自有 key 才走 live，互不挡路。

    返回 (planning_mode, exec_mode)：
    - planning_mode 给规格评审 / 任务分解（A 侧，读 LLM_*）；
    - exec_mode 给智能体执行（B 侧，读 LLM_EXEC_*）。
    """
    load_dotenv()
    if arg == "offline":
        return "offline", "offline"
    has_planning_key = bool(os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY"))
    has_exec_key = bool(os.getenv("LLM_EXEC_API_KEY"))
    if arg == "live":
        if not has_planning_key and not has_exec_key:
            raise ValueError("live 模式需要至少一侧配置 key：LLM_API_KEY（A）或 LLM_EXEC_API_KEY（B）")
        return ("live" if has_planning_key else "offline", "live" if has_exec_key else "offline")
    # auto：各自独立
    return ("live" if has_planning_key else "offline", "live" if has_exec_key else "offline")


def _load_policies(path: str | None, args: argparse.Namespace) -> dict[str, Any]:
    """策略优先级：默认值 < 策略文件 < 命令行参数。"""
    policies: dict[str, Any] = dict(DEFAULT_POLICIES)
    if path:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"策略文件顶层必须是 JSON 对象：{path}")
        policies.update(data)
    if args.max_retry is not None:
        policies["max_retry"] = args.max_retry
    if args.max_parallel is not None:
        policies["max_parallel"] = args.max_parallel
    if args.timeout is not None:
        policies["timeout_s"] = args.timeout
    if args.retry_backoff is not None:
        policies["retry_backoff_s"] = args.retry_backoff
    if args.gates:
        policies["human_gates"] = [item.strip() for item in args.gates.split(",") if item.strip()]
    if args.final_gate:
        policies["final_gate"] = True
    return policies


def _auto_gate(env: TaskEnvelope, result: TaskResult) -> dict[str, Any]:
    return {"action": "approve", "feedback": "自动通过（--auto）"}


def _console_gate_factory(workspace: Path):
    """演示用人工门：确认 / 驳回返工 / 直接重跑，还能就地查看产出。"""

    def console_gate(env: TaskEnvelope, result: TaskResult) -> dict[str, Any]:
        print()
        print("=" * 72)
        print(f"[人工门] {env.task_id}（{env.role}）已完成：{result.summary}")
        print(f"          产出：{', '.join(result.outputs) or '（无）'}")
        print("=" * 72)
        while True:
            print("[y] 通过　[n] 驳回并返工　[r] 直接重跑　[v] 看产出")
            choice = input("> ").strip().lower()
            if choice in ("", "y", "yes"):
                return {"action": "approve", "feedback": "人工确认通过"}
            if choice in ("n", "no"):
                reason = input("驳回原因（会写进返工提示词）：").strip()
                return {"action": "reject", "feedback": reason or "人工评审未通过"}
            if choice in ("r", "retry"):
                hint = input("重跑提示（可留空）：").strip()
                return {"action": "retry", "feedback": hint}
            if choice == "v":
                for relative in result.outputs:
                    target = workspace / relative
                    if not target.exists():
                        print(f"  [缺失] {relative}")
                        continue
                    text = target.read_text(encoding="utf-8", errors="replace")
                    print(f"  ---- {relative}（前 30 行）----")
                    for line in text.splitlines()[:30]:
                        print("  " + line)
            else:
                print("  输入 y / n / r / v")

    return console_gate


def _console_final_gate(state: dict[str, Any]) -> bool:
    counters = state.get("counters", {})
    print()
    print("=" * 72)
    print(
        f"[最终验收门] 完成 {counters.get('done', 0)}｜失败 {counters.get('failed', 0)}｜"
        f"跳过 {counters.get('skipped', 0)}｜重试 {counters.get('retried', 0)}"
    )
    print("=" * 72)
    print("[y] 进入集成与测试　[n] 驳回")
    answer = input("> ").strip().lower()
    return answer in ("y", "yes")

def _print_plan(plan: Any) -> None:
    tasks = {task["task_id"]: task for task in plan.tasks}
    print(f"  任务 {len(plan.tasks)} 个 / 波次 {len(plan.waves)} 个 / "
          f"最大并行度 {plan.metrics.get('max_parallel', 0)} / "
          f"并行收益 {plan.metrics.get('parallel_gain', 1.0)}")
    if plan.phases:
        phase_text = " → ".join(f"{phase['name']}({len(phase['tasks'])})" for phase in plan.phases)
        print(f"  WBS 阶段：{phase_text}")
        schedule = plan.schedule or {}
        if schedule:
            print(f"  CPM 总时长：{schedule.get('total_duration', 0)} 点　"
                  f"关键任务：{'、'.join(schedule.get('critical_tasks', [])) or '—'}")
    for index, wave in enumerate(plan.waves, start=1):
        parts = []
        for task_id in wave:
            task = tasks[task_id]
            parts.append(f"{task_id}[{task['role']}/{task.get('phase', '')}]")
        print(f"    W{index}: " + " ∥ ".join(parts))
    print(f"  关键路径：{' → '.join(plan.critical_path)}")
    print(f"  关键路径：{' → '.join(plan.critical_path)}")


def _print_run_summary(results: list[TaskResult]) -> None:
    print("  任务执行结果：")
    for result in results:
        print(
            f"    {result.task_id:<4} {result.status:<10} 尝试 {result.attempts} 次 "
            f"{result.duration_s:5.2f}s  {result.summary[:60]}"
        )


def _parse_debug_tasks(raw: str | None) -> dict[str, tuple[str, float]]:
    """解析 --debug-task，格式：T1=fail:1,T2=slow:2,T3=fail:always。

    - fail:N      前 N 次执行失败，第 N+1 次成功（演示重试）
    - fail:always 每次都失败（演示跳过下游 / 整轮中止）
    - slow:S      先睡 S 秒再成功（演示超时）
    """
    plan: dict[str, tuple[str, float]] = {}
    if not raw:
        return plan
    for item in raw.split(","):
        item = item.strip()
        if not item or "=" not in item:
            continue
        task_id, rule = item.split("=", 1)
        kind, _, value = rule.partition(":")
        if kind == "fail":
            count = float("inf") if value.strip() in ("always", "", "inf") else float(value or 1)
            plan[task_id.strip()] = ("fail", count)
        elif kind == "slow":
            plan[task_id.strip()] = ("slow", float(value or 1))
    return plan


def _debug_dispatch(real, plan: dict[str, tuple[str, float]]):
    """只在演示/自测时包一层，用来稳定复现失败、重试、超时三条路径。"""
    seen: dict[str, int] = {}

    def dispatch(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
        rule = plan.get(env.task_id)
        if rule is None:
            return real(env, workspace, mode)
        kind, value = rule
        seen[env.task_id] = seen.get(env.task_id, 0) + 1
        if kind == "slow":
            time.sleep(value)
            return real(env, workspace, mode)
        if seen[env.task_id] <= value:
            return TaskResult(
                task_id=env.task_id,
                status="failed",
                mode=mode,
                summary=f"[调试] 第 {seen[env.task_id]} 次执行注入失败",
            )
        return real(env, workspace, mode)

    return dispatch


def _next_plan_version(output_dir: Path) -> int:
    versions: list[int] = []
    for path in output_dir.glob("plan-v*.json"):
        suffix = path.stem.rsplit("-v", 1)[-1]
        if suffix.isdigit():
            versions.append(int(suffix))
    return max(versions, default=0) + 1


def _snapshot_plan(plan: Any, output_dir: Path) -> Path:
    """每次校验通过的计划都留一份不可变快照，执行时能说清跑的是哪一版。"""
    if plan.plan_version <= 0:
        plan.plan_version = _next_plan_version(output_dir)
    target = output_dir / f"plan-v{plan.plan_version}.json"
    payload = plan.to_dict()
    payload["saved_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def _read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _failed_task_rework(plan: Any, state: dict, task_results: dict) -> dict | None:
    """Route real execution failures, including an owned upstream traceback."""
    if any(info.get("status") == "blocked" for info in state.get("tasks", {}).values()):
        # A rejected human gate must not be reopened incidentally by repairing
        # an unrelated failed branch in the same run.
        return None
    failed = [task_id for task_id, info in state.get("tasks", {}).items()
              if info.get("status") == "failed"]
    if not failed:
        return None
    for task_id in failed:
        info = state["tasks"][task_id]
        result = task_results.get(task_id, {})
        if info.get("fatal") or result.get("fatal") or is_fatal_llm_error(
            info.get("feedback") or result.get("feedback") or ""
        ):
            return None
    requests = [build_rework_request(plan.tasks, state, task_results, task_id) for task_id in failed]
    roots = {task_id for request in requests for task_id in request["repair_task_ids"]}
    affected = {task_id for request in requests for task_id in request["rerun"]}
    feedback: dict[str, str] = {}
    for request in requests:
        for task_id, evidence in request["feedback"].items():
            if evidence:
                feedback[task_id] = feedback.get(task_id, "") + "\n" + evidence
    return {"source": "execution", "selected_task_id": failed[0],
            "repair_task_ids": [t["task_id"] for t in plan.tasks if t["task_id"] in roots],
            "rerun": [t["task_id"] for t in plan.tasks if t["task_id"] in affected],
            "feedback": feedback} if feedback else None


def _validation_failed_state(output_dir: Path, state: dict, request: dict, report: dict) -> None:
    """Expose exhausted validation failures as repairable tasks, with evidence."""
    state["status"] = "failed"
    for task_id in request["repair_task_ids"]:
        info = state.get("tasks", {}).get(task_id)
        if info is None:
            continue
        evidence = request["feedback"].get(task_id, report.get("summary", "验收失败"))
        info.update(status="failed", feedback=evidence, summary="最终验收失败：" + report.get("summary", "检查未通过"),
                    verify={"passed": False, "checks": report.get("checks", []),
                            "detail": report.get("summary", "最终验收失败")})
        path = output_dir / "task-results" / f"{task_id}.json"
        result = _read_object(path)
        result.update(status="failed", feedback=evidence, summary=info["summary"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    statuses = [info.get("status") for info in state.get("tasks", {}).values()]
    state.setdefault("counters", {}).update(
        done=statuses.count("done"), failed=statuses.count("failed"), skipped=statuses.count("skipped"),
    )
    _save_state(output_dir / "run-state.json", state)


def _execute_and_deliver(
    plan: Any,
    args: argparse.Namespace,
    output_dir: Path,
    event_log: Any,
    exec_mode: str,
    resume_state: Any = None,
) -> int:
    """运行期 + 集成 + 测试 + 成果输出（CLI 与 --plan 模式共用）。"""
    if getattr(args, "resume", False):
        archived = archive_delivery(output_dir)
        if archived:
            print(f"[resume] 旧交付与验收已归档：{archived}；本轮重新生成和验收")
    workspace = output_dir / "workspace"
    gate = _console_gate_factory(workspace) if args.interactive else _auto_gate
    print(f"[5/6] 开始执行（人工门：{'交互确认' if args.interactive else '自动通过'}）")
    executor = dispatch
    debug_plan = _parse_debug_tasks(args.debug_task)
    if debug_plan:
        print(f"      [调试] 注入任务行为：{args.debug_task}")
        executor = _debug_dispatch(dispatch, debug_plan)
    # Task-local retries alone cannot fix an upstream defect or a failure only
    # discovered after assembly. Reuse the same plan, route evidence to owners,
    # and verify the whole delivered project after every bounded repair round.
    max_rework = max(0, int(plan.policies.get("auto_rework_rounds", 2))) if (
        exec_mode == "live" and plan.policies.get("on_failure", "continue") != "abort"
    ) else 0
    round_number = 0
    progress_path = output_dir / "automatic-repair.json"

    def pause_before_next_step(state):
        if state.get("status") != "paused" and not _read_object(output_dir / "control.json").get("pause"):
            return False
        state["status"] = "paused"
        _save_state(output_dir / "run-state.json", state)
        print("[5/6] 已暂停，修改产物后可继续运行。")
        return True

    while True:
        results = run_plan(
            plan, executor, workspace, output_dir, event_log, mode=exec_mode, gate=gate,
            final_gate=_console_final_gate if (args.interactive and plan.policies.get("final_gate")) else None,
            max_parallel=plan.policies.get("max_parallel"), resume_state=resume_state,
        )
        _print_run_summary(results)
        state = _read_object(output_dir / "run-state.json")
        status = state.get("status", "unknown")
        task_results = {path.stem: _read_object(path) for path in (output_dir / "task-results").glob("*.json")}
        control = _read_object(output_dir / "control.json")
        if pause_before_next_step(state):
            return 5
        if status in {"failed", "blocked"}:
            request = _failed_task_rework(plan, state, task_results) if status == "failed" else None
            failure_code = 4
        else:
            integration = integrate(results, workspace, output_dir)
            event_log.emit("integrate", "integrator", "集成产出", integration["summary"], mode=exec_mode)
            if pause_before_next_step(state):
                return 5
            test_report = test_project(output_dir / "final-project", output_dir)
            if not integration.get("passed", True):
                test_report.setdefault("checks", []).append({"name": "integration", "passed": False,
                                                              "exit_code": 1, "evidence": integration})
                test_report.update(passed=False, summary="集成冲突或缺失，交付未通过")
                (output_dir / "test-report.json").write_text(
                    json.dumps(test_report, ensure_ascii=False, indent=2), encoding="utf-8")
            event_log.emit("test", "tester", "自动化测试与复验", test_report["summary"], mode=exec_mode)
            if pause_before_next_step(state):
                return 5
            if test_report.get("passed"):
                if progress_path.exists():
                    progress = _read_object(progress_path)
                    progress.update(status="done", completed_rounds=round_number)
                    progress_path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"[完成] 最终成果：{output_dir / 'final-project'}；{test_report['summary']}")
                return 0
            request = build_validation_rework_request(plan.tasks, state, task_results, test_report)
            if request:
                _validation_failed_state(output_dir, state, request, test_report)
            failure_code = 1
        protected = set(control.get("human_edited") or [])
        touches_human = request and any(
            protected.intersection(task.get("outputs", []))
            for task in plan.tasks if task["task_id"] in request["rerun"]
        )
        if not request or round_number >= max_rework or touches_human:
            if round_number:
                progress = _read_object(progress_path)
                progress.update(status="failed", completed_rounds=round_number)
                progress_path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
            event_log.emit("repair", "orchestrator", "自动修复停止",
                           "人工修改文件需要保留" if touches_human else
                           "自动修复轮次已用尽" if request and round_number >= max_rework else
                           "服务错误、人工驳回或缺少可定位的失败证据",
                           mode=exec_mode, status="failed")
            print("[未完成] 已保留实际失败证据与当前代码，未通过的检查不会标记为成功。")
            return failure_code
        round_number += 1
        history = output_dir / "automatic-repair-history" / f"round-{round_number:02d}-{time.time_ns()}"
        history.mkdir(parents=True, exist_ok=False)
        for name in ("run-state.json", "test-report.json", "integration-report.json"):
            if (output_dir / name).is_file():
                shutil.copy2(output_dir / name, history / name)
        shutil.copytree(workspace, history / "workspace", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (history / "request.json").write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
        archive_delivery(output_dir)
        # Re-read control immediately before changing it so an external pause
        # is never silently cleared by an automatic repair.
        control = _read_object(output_dir / "control.json")
        if control.get("pause"):
            state["status"] = "paused"
            _save_state(output_dir / "run-state.json", state)
            return 5
        control.update(rerun=request["rerun"], feedback=request["feedback"])
        (output_dir / "control.json").write_text(json.dumps(control, ensure_ascii=False, indent=2), encoding="utf-8")
        progress = {"status": "running", "round": round_number, "max_rounds": max_rework,
                    "repair_task_ids": request["repair_task_ids"], "rerun": request["rerun"],
                    "history": str(history.relative_to(output_dir))}
        progress_path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
        state.update(status="running", finished_at=None, automatic_repair=progress)
        for task_id in request["rerun"]:
            if task_id in state.get("tasks", {}):
                state["tasks"][task_id]["status"] = "retrying"
            event_log.emit("repair", task_id, "等待自动返工", "保留失败证据，按依赖顺序修复",
                           mode=exec_mode, status="retrying", task_id=task_id, repair_round=round_number)
        _save_state(output_dir / "run-state.json", state)
        event_log.emit("repair", "orchestrator", "自动定位失败并返工",
                       f"第 {round_number}/{max_rework} 轮；修复 {', '.join(request['repair_task_ids'])}；"
                       f"随后重跑 {', '.join(request['rerun'])} 并重新验收", mode=exec_mode,
                       status="running", repair_round=round_number, repair_task_ids=request["repair_task_ids"])
        print(f"[自动修复] 第 {round_number}/{max_rework} 轮：{', '.join(request['repair_task_ids'])}", flush=True)
        resume_state = state


def _run_from_plan(
    args: argparse.Namespace,
    output_dir: Path,
    event_log: Any,
    exec_mode: str,
    run_id: str,
    resume_state: Any = None,
) -> int:
    """--plan：跳过评审和分解，直接用人工调整过的编排计划执行。"""
    plan_path = Path(args.plan).resolve()
    if not plan_path.exists():
        print(f"[plan] 计划文件不存在：{plan_path}")
        return 3
    try:
        plan = load_plan(plan_path)
    except (json.JSONDecodeError, ValueError, KeyError) as exc:
        print(f"[plan] 计划文件不是合法的编排计划：{exc}")
        return 3
    plan.run_id = run_id
    if args.gates:
        plan.policies["human_gates"] = [item.strip() for item in args.gates.split(",") if item.strip()]
    errors = validate_plan(plan)
    if errors:
        for error in errors:
            print(f"  - 计划校验失败：{error}")
        return 3
    _snapshot_plan(plan, output_dir)
    write_plan(plan, output_dir)
    write_plan_markdown(plan, output_dir)
    event_log.emit(
        "orchestrate",
        "operator",
        "载入人工调整后的编排计划",
        f"{len(plan.tasks)} 个任务 / {len(plan.waves)} 个波次",
        mode=exec_mode,
        metrics=plan.metrics,
    )
    print(f"[plan] 使用人工调整后的编排计划：{plan_path}（v{plan.plan_version}）")
    _print_plan(plan)
    if args.dry_run:
        print("[dry-run] 只校验计划，不执行任务。")
        return 0
    return _execute_and_deliver(plan, args, output_dir, event_log, exec_mode, resume_state)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="作业 2：设计规格 → 编排执行 → 项目成果")
    parser.add_argument("--spec", default=str(DEFAULT_SPEC), help="设计规格 JSON 路径")
    parser.add_argument(
        "--plan",
        default=None,
        help="直接用一份编排计划执行（跳过评审/分解），用于人工调整计划后重跑",
    )
    parser.add_argument("--mode", choices=("auto", "live", "offline"), default="auto", help="模型模式")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT), help="产物输出目录")
    parser.add_argument("--policy", default=None, help="调度策略 JSON 文件")
    parser.add_argument("--max-retry", type=int, default=None, help="单任务最大重试次数")
    parser.add_argument("--max-parallel", type=int, default=None, help="同一波次最大并行任务数")
    parser.add_argument("--timeout", type=float, default=None, help="单任务超时秒数")
    parser.add_argument("--retry-backoff", type=float, default=None, help="重试退避基数秒（指数增长，上限 retry_backoff_max_s）")
    parser.add_argument("--gates", default=None, help="人工门，逗号分隔：T1,role:qa,all")
    parser.add_argument("--final-gate", action="store_true", help="全部任务完成后加一道最终验收门")
    parser.add_argument("--interactive", action="store_true", help="人工门改为终端逐个确认（演示用）")
    parser.add_argument(
        "--strict-review",
        action="store_true",
        help="严格评审：模型判 no-go 时也拦下流程（默认模型意见只记风险）",
    )
    parser.add_argument("--dry-run", action="store_true", help="只跑到编排计划，不执行任务")
    parser.add_argument("--resume", action="store_true", help="断点续跑：读 outputs/run-state.json，已完成任务跳过")
    parser.add_argument("--fresh", action="store_true", help="运行前清空输出目录")
    parser.add_argument(
        "--debug-task",
        default=None,
        help="演示用：注入失败/延迟，格式 T1=fail:1,T2=fail:always,T3=slow:2",
    )
    args = parser.parse_args(argv)

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if args.fresh:
        _clean_run_artifacts(output_dir)

    planning_mode, exec_mode = _resolve_modes(args.mode)
    spec_path = Path(args.spec).resolve()
    if not spec_path.exists():
        spec_path = (REPO_ROOT / args.spec).resolve()
    run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + (spec_path.stem or "spec")[:20]
    event_log = get_event_log(output_dir, run_id=run_id)

    print(f"[作业2] run_id={run_id}")
    print(f"        A侧规划={planning_mode}  B侧执行={exec_mode}")
    print(f"        规格={spec_path}")
    print(f"        产物={output_dir}")

    resume_state = None
    if args.resume:
        if args.fresh:
            print("[resume] --resume 不能和 --fresh 一起用（--fresh 会清掉上次状态）")
            return 3
        state_path = output_dir / "run-state.json"
        if not state_path.exists():
            print(f"[resume] 找不到上次运行状态：{state_path}")
            return 3
        try:
            resume_state = json.loads(state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"[resume] 运行状态不是合法 JSON：{exc}")
            return 3
        done_ids = [
            task_id for task_id, info in (resume_state.get("tasks") or {}).items()
            if isinstance(info, dict) and info.get("status") == "done"
        ]
        print(f"[resume] 上次已完成 {len(done_ids)} 个：{', '.join(done_ids) or '无'}")
        print("        control.json 里 rerun 列出的任务会重新执行，human_edited 列出的文件会被保留")
        if not args.plan:
            saved_plan = output_dir / "orchestration-plan.json"
            if not saved_plan.is_file():
                print(f"[resume] 找不到上次编排计划：{saved_plan}，不能把旧状态套用到重新分解的任务")
                return 3
            args.plan = str(saved_plan)
            print(f"[resume] 复用上次编排计划：{saved_plan}，保留任务编号、产物归属与依赖")

    if args.plan:
        return _run_from_plan(args, output_dir, event_log, exec_mode, run_id, resume_state)

    # A1：读入并校验规格
    spec = load_spec(spec_path)
    # 统一入口：把本轮规格落到产物目录，执行器/业务验收/页面都读同一份，避免各入口理解不一致
    (output_dir / "input-spec.json").write_text(
        json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    event_log.emit("review", str(spec.get("spec_id", "")), "规格读入", str(spec.get("title", "")), mode=planning_mode)
    print("[1/6] 规格读入完成")

    # A2：规格评审
    planning_client = None
    if planning_mode == "live":
        try:
            planning_client = get_client(planning_mode)
        except Exception as exc:
            if is_fatal_llm_error(exc):
                return _model_service_failure(exc, output_dir, event_log, run_id=run_id,
                                              spec_id=str(spec.get("spec_id", "")),
                                              stage="review", mode=planning_mode)
            print(f"  A 侧模型不可用，规格评审退回规则评审：{exc}")
            planning_mode = "offline"
    try:
        report = review_spec(
            spec, mode=planning_mode, client=planning_client, strict=args.strict_review
        )
    except Exception as exc:
        if not is_fatal_llm_error(exc):
            raise
        return _model_service_failure(exc, output_dir, event_log, run_id=run_id,
                                      spec_id=str(spec.get("spec_id", "")),
                                      stage="review", mode=planning_mode)
    write_review_report(report, output_dir)
    event_log.emit(
        "review",
        str(spec.get("spec_id", "")),
        "规格评审",
        report["summary"],
        model_called=report.get("model_called", False),
        model=report.get("model"),
        mode=report.get("mode", planning_mode),
        scores=report.get("scores"),
        conclusion=report["conclusion"],
        model_conclusion=report.get("model_conclusion"),
        risks=len(report.get("risks", [])),
    )
    print(f"[2/6] 规格评审：{report['conclusion']} —— {report['summary']}")
    print(f"      评分 {report['scores']}　评审依据 {report['reviewer']}")
    if report["conclusion"] == "no-go":
        for gap in report["gaps"]:
            print(f"  - {gap}")
        return 2
    if report["conclusion"] == "go-with-risks":
        for risk in report["risks"][:2]:
            print(f"  ~ 风险：{risk[:100]}")

    # A3：任务分解
    try:
        tasks, source = decompose_detail(spec, mode=planning_mode, client=planning_client)
    except Exception as exc:
        if is_fatal_llm_error(exc):
            return _model_service_failure(exc, output_dir, event_log, run_id=run_id,
                                          spec_id=str(spec.get("spec_id", "")),
                                          stage="decompose", mode=planning_mode)
        if isinstance(exc, ValueError):
            print(f"[3/6] 任务分解失败：{exc}")
            return 3
        raise
    write_task_list(tasks, spec, output_dir, source=source)
    used_decompose_model = None
    if planning_mode == "live" and source.startswith("llm"):
        used_decompose_model = os.getenv("LLM_MODEL") or os.getenv("OPENAI_MODEL") or "live-model"
    event_log.emit(
        "decompose",
        str(spec.get("spec_id", "")),
        "任务分解",
        f"生成 {len(tasks)} 个任务（候选来源：{source}）",
        model_called=bool(used_decompose_model),
        model=used_decompose_model,
        mode=planning_mode,
    )
    print(f"[3/6] 任务分解：{', '.join(f'{t.task_id}({t.role})' for t in tasks)}　来源={source}")

    # A4：编排计划 + 校验
    try:
        policies = _load_policies(args.policy, args)
        plan = build_plan(str(spec.get("spec_id", "")), tasks, policies=policies, run_id=run_id)
    except ValueError as exc:
        print(f"[4/6] 编排失败：{exc}")
        return 3
    errors = validate_plan(plan)
    if errors:
        for error in errors:
            print(f"  - 计划校验失败：{error}")
        return 3
    _snapshot_plan(plan, output_dir)
    write_plan(plan, output_dir)
    write_plan_markdown(plan, output_dir)
    event_log.emit(
        "orchestrate",
        "planner",
        "生成编排计划",
        f"波次={len(plan.waves)} 关键路径={'→'.join(plan.critical_path)}",
        mode=planning_mode,
        metrics=plan.metrics,
    )
    print(f"[4/6] 编排计划（v{plan.plan_version}）：")
    _print_plan(plan)
    print(f"      计划文件：{output_dir / 'orchestration-plan.json'}　快照：plan-v{plan.plan_version}.json")
    if args.dry_run:
        print("[dry-run] 只产出评审报告、任务清单与编排计划，不执行任务。")
        return 0

    return _execute_and_deliver(plan, args, output_dir, event_log, exec_mode, resume_state)


if __name__ == "__main__":
    raise SystemExit(main())
