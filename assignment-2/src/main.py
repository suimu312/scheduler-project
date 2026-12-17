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

from shared.llm import get_client, load_dotenv  # noqa: E402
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
)
from agents.registry import dispatch  # noqa: E402
from integrator import integrate  # noqa: E402
from tester import test_project  # noqa: E402
from delivery import deliver  # noqa: E402
from evidence import export_evidence  # noqa: E402
from evaluation import evaluate_run, write_evaluation_report  # noqa: E402
from remediation import triage, write_remediation_report  # noqa: E402

# 默认交付网页产物（todo-web.json）；CLI 规格仅在显式 --spec 时使用。
DEFAULT_SPEC = HERE.parent / "samples" / "design-specs" / "todo-web.json"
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


def _execute_and_deliver(
    plan: Any,
    args: argparse.Namespace,
    output_dir: Path,
    event_log: Any,
    exec_mode: str,
    resume_state: Any = None,
) -> int:
    """运行期 + 集成 + 测试 + 成果输出（CLI 与 --plan 模式共用）。"""
    workspace = output_dir / "workspace"
    gate = _console_gate_factory(workspace) if args.interactive else _auto_gate
    print(f"[5/6] 开始执行（人工门：{'交互确认' if args.interactive else '自动通过'}）")
    executor = dispatch
    debug_plan = _parse_debug_tasks(args.debug_task)
    if debug_plan:
        print(f"      [调试] 注入任务行为：{args.debug_task}")
        executor = _debug_dispatch(dispatch, debug_plan)
    results = run_plan(
        plan,
        executor,
        workspace,
        output_dir,
        event_log,
        mode=exec_mode,
        gate=gate,
        final_gate=_console_final_gate if (args.interactive and plan.policies.get("final_gate")) else None,
        max_parallel=plan.policies.get("max_parallel"),
        resume_state=resume_state,
    )
    _print_run_summary(results)

    state_path = output_dir / "run-state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    status = state.get("status", "unknown")
    print(f"      运行状态：{status}　（{state_path}）")
    if status in ("failed", "blocked"):
        print("[5/6] 有任务失败/被驳回，停止在集成之前；先修任务或调大重试再跑。")
        return 4
    if status == "paused":
        print("[5/6] 已暂停：当前任务完成后停止，未启动后续任务。")
        print(f"      修改 {workspace} 里的产物后，用工作台「保存并继续」或 --resume 续跑。")
        return 5

    integration = integrate(results, workspace, output_dir)
    event_log.emit("integrate", "integrator", "集成产出", integration["summary"], mode=exec_mode)
    test_report = test_project(output_dir / "final-project", output_dir)
    event_log.emit("test", "tester", "自动化测试与复验", test_report["summary"], mode=exec_mode)

    # P2-3/P0-6：CLI 路径同样封存交付并导出证据包（此前只有阶段化页面路径有）
    delivery_report = deliver(output_dir / "final-project", output_dir)
    event_log.emit("delivery", "delivery", "成果封存与复验", delivery_report["summary"], mode=exec_mode)

    # 三层评测：技术/业务/体验 + 严重错误一票否决 + 阶段切换诊断（只读产物，不改产物）
    evaluation = evaluate_run(output_dir)
    write_evaluation_report(evaluation, output_dir)
    event_log.emit(
        "evaluation", "operator", "三层评测",
        f"北极星 {evaluation['north_star']['value']}（{evaluation['north_star']['grade']}），"
        f"严重错误 {evaluation['severe_errors']['count']}",
        mode=exec_mode,
    )
    # 评测后处置：一键入口产出处置计划（分诊 + 升级链），完整重跑闭环在 pipeline.py S10。
    disposition = triage(evaluation)
    from remediation import run_remediation as _run_remediation  # 局部导入避免循环
    remediation_report = _run_remediation(evaluation)
    remediation_paths = write_remediation_report(remediation_report, output_dir)
    event_log.emit(
        "remediation", "operator", "评测后处置分诊",
        f"{disposition['action']}（{disposition['action_label']}）：{disposition['reason']}",
        mode=exec_mode,
    )
    # 线上评测：trace 采集 → 采样 → 评估器族 → 归因 → 回归沉淀（完整 7 步在 pipeline.py S11）。
    # 一键入口同样产出报告，保证两条入口的评测产物一致。
    from traces import collect_traces, sample_traces, to_eval_cases, write_trace_sample  # 局部导入避免循环
    from evaluators import default_pack, EvalPack  # noqa: F401
    from attribution import attribute_all, build_regression, check_regression, write_attribution_report
    _traces = collect_traces(output_dir)
    _sample = sample_traces(_traces)
    write_trace_sample(_sample, output_dir)
    _cases = to_eval_cases(_sample)
    _pack = default_pack(mode="live" if exec_mode == "live" else "offline")
    _results = _pack.run(_cases) if _cases else []
    _attr = attribute_all(_results, _cases)
    write_attribution_report(_attr, output_dir)
    _build = build_regression(_attr, _cases, output_dir=output_dir)
    _gate = check_regression(output_dir / "regression" / "cases.jsonl", _pack, _results)
    _online = {
        "trace_sample": {k: v for k, v in _sample.items() if k not in ("selected", "excluded")},
        "evaluator_summary": EvalPack.summary(_results),
        "attribution": _attr, "regression": _build, "regression_gate": _gate,
        "verdict": "hold" if not _gate.get("passed", True) else "ready",
    }
    (output_dir / "online-eval-report.json").write_text(
        json.dumps(_online, ensure_ascii=False, indent=2), encoding="utf-8")
    event_log.emit(
        "online-eval", "operator", "线上评测闭环",
        f"{_sample['total']} 条 trace → bad {_online['evaluator_summary']['bad']} → "
        f"回归 {_build['total_after']} 条 → {_gate['summary']}",
        mode=exec_mode,
    )
    evidence_report = export_evidence(output_dir)
    event_log.emit(
        "evidence", "operator", "导出运行证据包",
        f"{len(evidence_report['artifacts'])} 项产物 SHA，{evidence_report['model_called_tasks']} 个任务调用模型",
        mode=exec_mode,
    )

    print(f"[6/6] 集成：{integration['summary']}")
    print(f"      测试：{test_report['summary']}")
    print(f"      封存：{delivery_report['summary']}")
    print(f"      评测：北极星 {evaluation['north_star']['value']}（{evaluation['north_star']['grade']}），"
          f"严重错误 {evaluation['severe_errors']['count']}")
    print(f"      处置：{disposition['action']}（{disposition['action_label']}）→ "
          f"{remediation_report['verdict']}（{remediation_paths['md'].name}）")
    print(f"      线上评测：{_sample['total']} 条 trace → bad {_online['evaluator_summary']['bad']} "
          f"→ 上线判定 {_online['verdict']}")
    print(f"      证据：evidence/（{len(evidence_report['artifacts'])} 项产物 SHA）")
    print(f"[完成] 最终成果：{output_dir / 'final-project'}")
    print(f"[完成] 事件流：{output_dir / 'events.jsonl'}")
    # 评测是诊断层：严重错误已在 evaluation-report 里一票否决（gate_passed=false / grade=blocked），
    # 不改变 CLI 的机械通过/失败契约（该契约由 test + delivery 决定）。作业 3 直接读评测报告展示。
    return 0 if test_report.get("passed") and delivery_report.get("passed") else 1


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
            print(f"  A 侧模型不可用，规格评审退回规则评审：{exc}")
            planning_mode = "offline"
    report = review_spec(
        spec, mode=planning_mode, client=planning_client, strict=args.strict_review
    )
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
    except ValueError as exc:
        print(f"[3/6] 任务分解失败：{exc}")
        return 3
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
