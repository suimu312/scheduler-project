"""作业 2 统一入口。

一条命令从设计规格跑到最终成果：

    python assignment-2/src/main.py --spec assignment-2/samples/design-specs/todo-cli.json
    python assignment-2/src/main.py --spec assignment-1/outputs/design-spec.json

两种来源走同一条代码路径，只是 --spec 不同。
--mode auto（默认）：有 key 走 live，否则 offline，保证没有 key 也能独立跑通。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for candidate in (str(HERE), str(REPO_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from shared.llm import get_client  # noqa: E402
from events import get_event_log  # noqa: E402
from review import load_spec, review_spec, write_review_report  # noqa: E402
from decomposer import decompose  # noqa: E402
from orchestrator import build_plan, run_plan, validate_plan, write_plan  # noqa: E402
from agents.registry import dispatch  # noqa: E402
from integrator import integrate  # noqa: E402
from tester import test_project  # noqa: E402

DEFAULT_SPEC = HERE.parent / "samples" / "design-specs" / "todo-cli.json"
DEFAULT_OUTPUT = HERE.parent / "outputs"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="作业 2：设计规格 → 编排执行 → 项目成果")
    parser.add_argument("--spec", default=str(DEFAULT_SPEC), help="设计规格 JSON 路径")
    parser.add_argument("--mode", choices=("auto", "live", "offline"), default="auto", help="模型模式")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT), help="产物输出目录")
    args = parser.parse_args(argv)

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    event_log = get_event_log(output_dir)

    client = get_client(args.mode)
    mode = client.mode
    spec_path = Path(args.spec).resolve()
    if not spec_path.exists():
        # 相对路径再按仓库根试一次
        spec_path = (REPO_ROOT / args.spec).resolve()
    print(f"[作业2] 模式={mode}  规格={spec_path}  产物={output_dir}")

    # A1：读入并校验规格
    spec = load_spec(spec_path)
    print("[1/6] 规格读入完成")

    # A2：规格评审
    report = review_spec(spec)
    write_review_report(report, output_dir)
    event_log.emit(
        "review", str(spec.get("spec_id", "")), "规格评审", report["summary"], mode=mode
    )
    print(f"[2/6] 规格评审：{report['conclusion']} —— {report['summary']}")
    if report["conclusion"] == "no-go":
        for gap in report["gaps"]:
            print(f"  - {gap}")
        return 2

    # A3：任务分解（模型只提候选，程序校验）
    tasks = decompose(spec, mode=mode, client=client)
    event_log.emit(
        "decompose", str(spec.get("spec_id", "")), "任务分解", f"生成 {len(tasks)} 个任务", mode=mode
    )
    print("[3/6] 任务分解：" + ", ".join(f"{t.task_id}({t.role})" for t in tasks))

    # A4/A5：编排计划 + 校验
    plan = build_plan(str(spec.get("spec_id", "")), tasks)
    errors = validate_plan(plan)
    if errors:
        for error in errors:
            print(f"  - 计划校验失败：{error}")
        return 3
    write_plan(plan, output_dir)
    event_log.emit(
        "orchestrate",
        "planner",
        "生成编排计划",
        f"波次={len(plan.waves)} 关键路径={'→'.join(plan.critical_path)}",
        mode=mode,
    )
    print(f"[4/6] 编排计划：波次 {plan.waves}，关键路径 {'→'.join(plan.critical_path)}")

    # B1：按计划执行（A 派发，B 回写 task-results）
    workspace = output_dir / "workspace"
    results = run_plan(plan, dispatch, workspace, output_dir, event_log, mode=mode)
    print(f"[5/6] 执行完成：{len(results)} 个任务")

    # B2/B3：集成与测试
    integration = integrate(results, workspace, output_dir)
    event_log.emit("integrate", "integrator", "集成产出", integration["summary"], mode=mode)
    test_report = test_project(output_dir / "final-project", output_dir)
    event_log.emit("test", "tester", "自动化测试与复验", test_report["summary"], mode=mode)

    print(f"[6/6] 测试：{test_report['summary']}")
    print(f"[完成] 最终成果：{output_dir / 'final-project'}")
    print(f"[完成] 事件流：{output_dir / 'events.jsonl'}")
    return 0 if test_report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
