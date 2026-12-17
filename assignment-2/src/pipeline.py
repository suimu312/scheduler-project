"""作业 2 完整阶段化流程入口（推荐演示入口）。

流程（每一步都是独立阶段，单独观测、单独交互）：

    S1 规格读入 → S2 规格评审 → S3 任务分解 → S4 编排计划
    → S5 多智能体执行（按波次派发给不同角色）
    → S6 测试（独立） → S7 集成（独立） → S8 输出封存（独立）
    → S9 三层评测（技术/业务/体验 + 严重错误闸门 + 阶段切换）

与 src/main.py 的关系：main.py 是精简一键入口，保持原样不动；
本入口复用它的评审、分解、编排、执行、集成、测试模块，把流程拆成
可逐阶段确认的长流程，并补上原来缺失的"独立输出阶段"。

运行：
    python assignment-2/src/pipeline.py --mode offline
    python assignment-2/src/pipeline.py --mode live
    python assignment-2/src/pipeline.py --interactive          # 终端逐阶段确认
    python assignment-2/src/pipeline.py --decisions decision.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for candidate in (str(HERE), str(REPO_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from shared.llm import get_client, load_dotenv  # noqa: E402
from events import get_event_log  # noqa: E402
from review import load_spec, review_spec, write_review_report  # noqa: E402
from orchestrator import build_plan, run_plan, validate_plan, write_plan  # noqa: E402
from integrator import integrate  # noqa: E402
from tester import test_project  # noqa: E402
from delivery import deliver  # noqa: E402
from evidence import export_evidence  # noqa: E402
from evaluation import evaluate_run, write_evaluation_report  # noqa: E402
from stages import StageRejected, StageRunner  # noqa: E402
from main import _resolve_modes  # noqa: E402
from agents import specialists  # noqa: F401,E402  导入即注册扩展角色
from agents.registry import dispatch, registered_roles  # noqa: E402
from decompose_extended import decompose_extended  # noqa: E402

DEFAULT_SPEC = HERE.parent / "samples" / "design-specs" / "todo-cli-full.json"
DEFAULT_OUTPUT = HERE.parent / "outputs" / "flow"


def _load_decisions(path: str | None) -> dict[str, str] | None:
    if not path:
        return None
    source = Path(path).resolve()
    if not source.exists():
        source = (REPO_ROOT / path).resolve()
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("决策文件顶层必须是 JSON 对象：{阶段key: approve/reject/retry/skip}")
    allowed = {"approve", "reject", "retry", "skip"}
    for key, value in data.items():
        if value not in allowed:
            raise ValueError(f"阶段 {key} 的决策非法：{value}（可用 {sorted(allowed)}）")
    return data


def _s1(ctx: dict[str, Any]) -> dict[str, Any]:
    spec = load_spec(ctx["spec_path"])
    ctx["spec"] = spec
    # 统一入口：把本轮规格落到产物目录，执行器/业务验收/页面/交付都读同一份。
    # 没有这一步时，流水线模式跑出来的产物会被执行器当成"无规格"而退化成骨架。
    (ctx["output_dir"] / "input-spec.json").write_text(
        json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "summary": f"读入规格 {spec.get('spec_id')}，需求 {len(spec.get('requirements', []))} 条",
        "artifacts": [str(ctx["spec_path"]), "input-spec.json"],
    }


def _s2(ctx: dict[str, Any]) -> dict[str, Any]:
    report = review_spec(ctx["spec"])
    write_review_report(report, ctx["output_dir"])
    ctx["review_report"] = report
    return {
        "status": "done" if report["conclusion"] == "go" else "failed",
        "summary": f"{report['conclusion']}：{report['summary']}",
        "artifacts": ["review-report.json"],
    }


def _s3(ctx: dict[str, Any]) -> dict[str, Any]:
    spec = ctx["spec"]
    client = get_client(ctx["planning_mode"]) if ctx["planning_mode"] == "live" else None
    tasks = decompose_extended(spec, mode=ctx["planning_mode"], client=client)
    ctx["tasks"] = tasks
    roles = [f"{t.task_id}:{t.role}" for t in tasks]
    return {
        "summary": f"拆出 {len(tasks)} 个任务 → " + ", ".join(roles),
        "artifacts": ["orchestration-plan.json（S4 生成）"],
        "roles": roles,
    }


def _s4(ctx: dict[str, Any]) -> dict[str, Any]:
    spec = ctx["spec"]
    plan = build_plan(str(spec.get("spec_id", "")), ctx["tasks"])
    errors = validate_plan(plan)
    if errors:
        raise ValueError("计划校验失败：" + "; ".join(errors))
    write_plan(plan, ctx["output_dir"])
    ctx["plan"] = plan
    return {
        "summary": (
            f"{len(ctx['tasks'])} 任务 / {len(plan.waves)} 波次 / "
            f"关键路径 {'→'.join(plan.critical_path)}"
        ),
        "artifacts": ["orchestration-plan.json"],
    }


def _s5(ctx: dict[str, Any]) -> dict[str, Any]:
    results = run_plan(
        ctx["plan"], dispatch, ctx["workspace"], ctx["output_dir"],
        ctx["event_log"], mode=ctx["exec_mode"],
    )
    ctx["results"] = results
    agents = [f"{r.task_id}:{r.summary[:20]}" for r in results]
    return {
        "summary": f"{len(results)} 个智能体任务执行完成：" + " | ".join(agents[:4]),
        "artifacts": ["task-results/", "workspace/"],
        "model_calls": sum(1 for r in results if r.model_called),
    }


def _s6(ctx: dict[str, Any]) -> dict[str, Any]:
    report = test_project(ctx["workspace"], ctx["output_dir"])
    ctx["test_report"] = report
    return {
        "status": "done" if report.get("passed") else "failed",
        "summary": report["summary"],
        "artifacts": ["test-report.json"],
    }


def _s7(ctx: dict[str, Any]) -> dict[str, Any]:
    integration = integrate(ctx["results"], ctx["workspace"], ctx["output_dir"])
    ctx["integration"] = integration
    return {
        "status": "done" if integration.get("passed") else "failed",
        "summary": integration["summary"],
        "artifacts": ["integration-report.json", "final-project/"],
    }


def _s8(ctx: dict[str, Any]) -> dict[str, Any]:
    delivery = deliver(ctx["output_dir"] / "final-project", ctx["output_dir"])
    ctx["delivery"] = delivery
    evidence = export_evidence(ctx["output_dir"])
    ctx["evidence"] = evidence
    return {
        "status": "done" if delivery.get("passed") else "failed",
        "summary": delivery["summary"] + f"；证据包：evidence/（{len(evidence['artifacts'])} 项产物 SHA）",
        "artifacts": delivery["artifacts"] + ["evidence/"],
    }


def _s9(ctx: dict[str, Any]) -> dict[str, Any]:
    """三层评测：技术/业务/体验 + 严重错误一票否决 + 阶段切换诊断。

    这是 B 侧评测环节的收口阶段。所有数字来自前面阶段的真实产物，
    评测本身只读、不改产物；评审结论由确定性权重与闸门给出，模型不参与打分。
    """
    history = ctx.get("eval_history") or []
    report = evaluate_run(
        ctx["output_dir"],
        phase=ctx.get("eval_phase"),
        history=history,
    )
    write_evaluation_report(report, ctx["output_dir"])
    ctx["evaluation"] = report
    # 评测报告落盘后刷新证据包，让它带上三层评测结论（SHA + 档位 + 严重错误数）
    ctx["evidence"] = export_evidence(ctx["output_dir"])
    # 把本次报告追加到历史，供后续运行做「连续达标」判定（数据驱动切换）
    history_path = ctx["output_dir"] / "evaluation-history.jsonl"
    with history_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(report, ensure_ascii=False) + "\n")
    ns = report["north_star"]
    return {
        "status": "done" if ns["gate_passed"] else "failed",
        "summary": (
            f"三层评测：北极星 {ns['value']}（{ns['grade']}），"
            f"技术 {report['layers']['technical']['score']} / "
            f"业务 {report['layers']['business']['score']} / "
            f"体验 {report['layers']['experience']['score']}，"
            f"严重错误 {report['severe_errors']['count']}；"
            f"阶段 {report['phase']['label']}"
        ),
        "artifacts": ["evaluation-report.json", "evaluation-report.md", "evaluation-history.jsonl"],
    }


STAGES: tuple[tuple[str, str, str, Any], ...] = (
    ("intake", "规格读入与校验", "A", _s1),
    ("review", "规格评审", "A", _s2),
    ("decompose", "任务分解", "A", _s3),
    ("orchestrate", "编排计划（DAG/波次/关键路径）", "A", _s4),
    ("execute", "多智能体分工执行", "B", _s5),
    ("test", "自动化测试（独立阶段）", "B", _s6),
    ("integrate", "集成各智能体产出（独立阶段）", "B", _s7),
    ("output", "成果封存与复验（独立阶段）", "B", _s8),
    ("evaluate", "三层评测（技术/业务/体验 + 严重错误闸门）", "B", _s9),
)


def run_pipeline(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="作业 2：完整阶段化流水线")
    parser.add_argument("--spec", default=str(DEFAULT_SPEC), help="设计规格 JSON 路径")
    parser.add_argument("--mode", choices=("auto", "live", "offline"), default="auto")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--interactive", action="store_true", help="终端逐阶段人工确认")
    parser.add_argument("--decisions", help="预置决策 JSON，用于无 tty 演示交互")
    parser.add_argument("--max-retry", type=int, default=1, help="单阶段最多重试次数")
    parser.add_argument("--eval-phase", choices=("offline-template", "model-connected", "full-verification"),
                        help="覆盖三层评测的阶段判定（默认按 mode/产物自动推断）")
    args = parser.parse_args(argv)

    decisions = _load_decisions(args.decisions)
    load_dotenv()
    planning_mode, exec_mode = _resolve_modes(args.mode)

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    spec_path = Path(args.spec).resolve()
    if not spec_path.exists():
        spec_path = (REPO_ROOT / args.spec).resolve()

    # 读取历史评测报告，供 S9 做「连续达标」阶段切换判定（数据驱动，非时间驱动）
    eval_history: list[dict[str, Any]] = []
    history_path = output_dir / "evaluation-history.jsonl"
    if history_path.exists():
        for line in history_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    eval_history.append(json.loads(line))
                except ValueError:
                    pass

    ctx: dict[str, Any] = {
        "output_dir": output_dir,
        "spec_path": spec_path,
        "event_log": get_event_log(output_dir),
        "workspace": output_dir / "workspace",
        "planning_mode": planning_mode,
        "exec_mode": exec_mode,
        "eval_history": eval_history,
        "eval_phase": args.eval_phase,
    }
    runner = StageRunner(
        output_dir, ctx["event_log"],
        interactive=args.interactive, decisions=decisions, max_retry=args.max_retry,
    )

    print(
        f"[流水线] 规格={spec_path}  产物={output_dir}  "
        f"规划={planning_mode}  执行={exec_mode}  角色数={len(registered_roles())}"
    )
    print(f"[流水线] 已注册智能体：{', '.join(registered_roles())}")

    try:
        for key, name, side, fn in STAGES:
            state = runner.run(key, name, side, lambda f=fn: f(ctx), mode=(
                planning_mode if side == "A" else exec_mode
            ))
            print(
                f"  S{state.index:02d} {name:<26} {state.status:<7} "
                f"决策={state.decision:<8} {state.duration_s:.3f}s"
            )
            if key == "review" and ctx.get("review_report", {}).get("conclusion") == "no-go":
                print("[流水线] 规格评审未通过，流程停止")
                return 2
            if state.status == "failed":
                print(f"[流水线] 阶段 {key} 失败，停止后续阶段：{state.summary[:160]}")
                (output_dir / "pipeline-report.json").write_text(
                    json.dumps(runner.report(), ensure_ascii=False, indent=2), encoding="utf-8"
                )
                return 1
    except StageRejected as exc:
        print(f"[流水线] 阶段被人工驳回：{exc}")
        (output_dir / "pipeline-report.json").write_text(
            json.dumps(runner.report(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return 3

    report_final = runner.report()
    (output_dir / "pipeline-report.json").write_text(
        json.dumps(report_final, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n=== 阶段总览 ===")
    for state in report_final["stages"]:
        print(
            f"  S{state['index']:02d} {state['name']:<28} {state['status']:<8} "
            f"决策={state['decision']:<8} {state['duration_s']:.3f}s  {state['summary'][:58]}"
        )
    print(f"[完成] 阶段报告：{output_dir / 'pipeline-report.json'}")
    print(f"[完成] 阶段状态：{output_dir / 'stages'}")
    print(f"[完成] 封存成果：{output_dir / 'deliverables'}")
    print(f"[完成] 事件流：{output_dir / 'events.jsonl'}（{ctx['event_log'].count()} 条）")
    delivery = ctx.get("delivery", {})
    passed = bool(delivery.get("passed")) and report_final["passed"]
    print(f"[结果] {'全部通过' if passed else '存在失败阶段'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(run_pipeline())
