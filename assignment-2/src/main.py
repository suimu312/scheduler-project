"""作业 2 统一入口。

一条命令从设计规格跑到最终成果：

    python assignment-2/src/main.py --spec assignment-2/samples/design-specs/todo-cli.json
    python assignment-2/src/main.py --spec assignment-1/outputs/design-spec.json

两种来源走同一条代码路径，只是 --spec 不同。
--mode auto（默认）：有 key 走 live，否则 offline，保证没有 key 也能独立跑通。
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for candidate in (str(HERE), str(REPO_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from shared.llm import get_client, load_dotenv  # noqa: E402
from events import get_event_log  # noqa: E402
from review import load_spec, review_spec, write_review_report  # noqa: E402
from decomposer import decompose  # noqa: E402
from orchestrator import build_plan, run_plan, validate_plan, write_plan  # noqa: E402
from agents.registry import dispatch  # noqa: E402
from integrator import integrate  # noqa: E402
from tester import test_project  # noqa: E402

DEFAULT_SPEC = HERE.parent / "samples" / "design-specs" / "todo-cli.json"
DEFAULT_OUTPUT = HERE.parent / "outputs"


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="作业 2：设计规格 → 编排执行 → 项目成果")
    parser.add_argument("--spec", default=str(DEFAULT_SPEC), help="设计规格 JSON 路径")
    parser.add_argument("--mode", choices=("auto", "live", "offline"), default="auto", help="模型模式")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT), help="产物输出目录")
    args = parser.parse_args(argv)

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    event_log = get_event_log(output_dir)

    planning_mode, exec_mode = _resolve_modes(args.mode)
    spec_path = Path(args.spec).resolve()
    if not spec_path.exists():
        # 相对路径再按仓库根试一次
        spec_path = (REPO_ROOT / args.spec).resolve()
    print(
        f"[作业2] A侧规划={planning_mode}  B侧执行={exec_mode}  "
        f"规格={spec_path}  产物={output_dir}"
    )

    # A1：读入并校验规格
    spec = load_spec(spec_path)
    print("[1/6] 规格读入完成")

    # A2：规格评审
    report = review_spec(spec)
    write_review_report(report, output_dir)
    event_log.emit(
        "review", str(spec.get("spec_id", "")), "规格评审", report["summary"], mode=planning_mode
    )
    print(f"[2/6] 规格评审：{report['conclusion']} —— {report['summary']}")
    if report["conclusion"] == "no-go":
        for gap in report["gaps"]:
            print(f"  - {gap}")
        return 2

    # A3：任务分解（模型只提候选，程序校验）
    planning_client = get_client(planning_mode) if planning_mode == "live" else None
    tasks = decompose(spec, mode=planning_mode, client=planning_client)
    event_log.emit(
        "decompose", str(spec.get("spec_id", "")), "任务分解", f"生成 {len(tasks)} 个任务", mode=planning_mode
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
        mode=planning_mode,
    )
    print(f"[4/6] 编排计划：波次 {plan.waves}，关键路径 {'→'.join(plan.critical_path)}")

    # B1：按计划执行（A 派发，B 回写 task-results）
    workspace = output_dir / "workspace"
    results = run_plan(plan, dispatch, workspace, output_dir, event_log, mode=exec_mode)
    print(f"[5/6] 执行完成：{len(results)} 个任务（B 侧模式={exec_mode}）")

    # B2/B3：集成与测试
    integration = integrate(results, workspace, output_dir)
    event_log.emit("integrate", "integrator", "集成产出", integration["summary"], mode=exec_mode)
    test_report = test_project(output_dir / "final-project", output_dir)
    event_log.emit("test", "tester", "自动化测试与复验", test_report["summary"], mode=exec_mode)

    print(f"[6/6] 测试：{test_report['summary']}")
    print(f"[完成] 最终成果：{output_dir / 'final-project'}")
    print(f"[完成] 事件流：{output_dir / 'events.jsonl'}")
    return 0 if test_report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
