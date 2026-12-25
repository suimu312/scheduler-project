"""评分敏感性实验：证明三层评测分数随输入信号变化，而不是固定写死的 1.0。

背景
----
队友反馈「跑完评分都是 10 分，感觉有点假」。根因不是判分写死，而是：
流水线 S06 测试不过就停下，能走到 S09 评测并留下 evaluation-report 的，
必然是「全绿」运行 —— 幸存者偏差导致报告里恒为 1.0。

本脚本用同一份「全绿」产物做基底，逐项注入缺陷，实际调用 evaluate_run
跑出不同档位，并把每个场景的产物快照落盘。这样任何人都能：
    1) 直接看对照表，确认分数会变；
    2) 对任一场景手动复现：python src/evaluation.py --output-dir <case_dir>。

用法
----
    python tools/demo_score_sensitivity.py
    python tools/demo_score_sensitivity.py --output-dir outputs/score-sensitivity-demo

只依赖标准库 + src/evaluation.py，不调用模型、不联网、不改任何流水线产物。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
A2_ROOT = HERE.parent
SRC = A2_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import evaluation as ev  # noqa: E402


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def good_artifacts(root: Path) -> None:
    """构造一份三层全绿的干净产物（与 tests/test_evaluation.py 同口径）。"""
    _write(root / "test-report.json", {
        "passed": True,
        "protocol": {"product_kind": "todo"},
        "functional_status": "功能已完成",
        "checks": [
            {"name": "unit-test", "exit_code": 0,
             "stderr": "Ran 3 tests in 0.01s\n\nOK\n", "stdout": ""},
            {"name": "clean-env-verify", "exit_code": 0, "stdout": "OK"},
            {"name": "business-acceptance", "passed": True,
             "case_results": [
                 {"case": "t1", "result": "ok"},
                 {"case": "t2", "result": "ok"},
             ]},
        ],
    })
    _write(root / "integration-report.json", {
        "passed": True, "missing": [], "conflicts": [], "interface_checks": [],
    })
    _write(root / "delivery-report.json", {
        "passed": True, "file_count": 4,
        "checks": [{"name": "clean-env-unit-test", "exit_code": 0}],
        "reverification": {"model_calls": 0},
    })
    _write(root / "review-report.json", {"conclusion": "go", "scores": {}})
    _write(root / "input-spec.json", {"spec_id": "S-DEMO", "title": "评分敏感性实验"})
    _write(root / "run-state.json", {
        "run_id": "sensitivity", "spec_id": "S-DEMO", "status": "done", "mode": "offline",
        "counters": {"done": 2, "failed": 0, "retried": 0},
    })
    results = root / "task-results"
    results.mkdir(parents=True, exist_ok=True)
    for i, role in enumerate(("analyst", "coder"), 1):
        _write(results / f"T{i}.json", {
            "task_id": f"T{i}", "status": "done", "source": "template",
            "role": role, "model_called": False, "functional_status": "implemented",
            "attempts": 1,
        })
    proj = root / "final-project"
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "todo.py").write_text("def main(): pass\n", encoding="utf-8")
    (proj / "test_todo.py").write_text(
        "import unittest\nimport todo\n\nclass T(unittest.TestCase):\n"
        "    def test_x(self): self.assertTrue(True)\n", encoding="utf-8")


# ---------------------------------------------------------------- 缺陷注入

def _set_rework(retried: int, human: int) -> Callable[[Path], str]:
    def mutate(root: Path) -> str:
        state = _read(root / "run-state.json")
        state["counters"]["retried"] = retried
        _write(root / "run-state.json", state)
        applied = 0
        for p in sorted((root / "task-results").glob("T*.json")):
            if applied >= human:
                break
            t = _read(p)
            t["source"] = "human"
            _write(p, t)
            applied += 1
        return f"注入 {retried} 次重试、{applied} 个人工任务（不触发严重错误，纯看加权下降）"
    return mutate


def _unit_test_fail(root: Path) -> str:
    p = root / "test-report.json"
    d = _read(p)
    d["passed"] = False
    d["checks"][0]["exit_code"] = 1
    d["checks"][0]["stderr"] = "FAILED (failures=1)"
    _write(p, d)
    return "单元测试执行失败（exit_code=1）→ 严重错误 TEST_SUITE_FAILED / UNIT_TEST_FAILED"


def _business_incomplete(root: Path) -> str:
    p = root / "test-report.json"
    d = _read(p)
    d["functional_status"] = "功能未完成"
    _write(p, d)
    return "业务验收判定「功能未完成」→ 严重错误 BUSINESS_INCOMPLETE"


def _core_file_missing(root: Path) -> str:
    (root / "final-project" / "todo.py").unlink()
    return "删除核心产物 todo.py → 严重错误 CORE_FILE_MISSING"


def _integration_missing(root: Path) -> str:
    p = root / "integration-report.json"
    d = _read(p)
    d["missing"] = ["todo.py"]
    _write(p, d)
    return "集成报告声明产物缺失 → 严重错误 ARTIFACT_MISSING"


def _skeleton_only(root: Path) -> str:
    p = root / "task-results" / "T2.json"
    d = _read(p)
    d["functional_status"] = "skeleton"
    _write(p, d)
    return "任务声明完成但功能仅骨架（且本轮有规格）→ 严重错误 FUNCTIONAL_INCOMPLETE"


def _interface_mismatch(root: Path) -> str:
    p = root / "integration-report.json"
    d = _read(p)
    d["interface_checks"] = [
        {"name": "dom#app", "passed": True},
        {"name": "dom#add-btn", "passed": False},
    ]
    _write(p, d)
    return "网页接口一致性 1/2 → 严重错误 INTERFACE_MISMATCH"


def _clean_env_fail(root: Path) -> str:
    p = root / "test-report.json"
    d = _read(p)
    d["checks"][1]["exit_code"] = 1
    _write(p, d)
    return "干净环境复验失败 → 严重错误 CLEAN_ENV_FAILED"


SCENARIOS: list[tuple[str, str, Callable[[Path], str]]] = [
    ("01-baseline", "全绿基线", lambda r: "无缺陷：所有信号全绿"),
    ("02-rework-light", "轻微返工（重试1）", _set_rework(1, 0)),
    ("03-rework-medium", "中等返工（重试3+人工2）", _set_rework(3, 2)),
    ("04-rework-heavy", "严重返工（重试6+人工4）", _set_rework(6, 4)),
    ("05-unit-test-failed", "单元测试失败", _unit_test_fail),
    ("06-business-incomplete", "业务验收未完成", _business_incomplete),
    ("07-core-file-missing", "核心产物缺失", _core_file_missing),
    ("08-integration-missing", "集成发现产物缺失", _integration_missing),
    ("09-skeleton-only", "任务仅产出骨架", _skeleton_only),
    ("10-interface-mismatch", "接口一致性未全过", _interface_mismatch),
    ("11-clean-env-failed", "干净环境复验失败", _clean_env_fail),
]


def run_case(case_dir: Path, mutate: Callable[[Path], str]) -> dict[str, Any]:
    case_dir.mkdir(parents=True, exist_ok=True)
    good_artifacts(case_dir)
    change = mutate(case_dir)
    report = ev.evaluate_run(case_dir)
    ev.write_evaluation_report(report, case_dir)  # 快照也留一份报告，便于核对
    ns = report["north_star"]
    sev = report["severe_errors"]
    return {
        "north_star": ns["value"],
        "grade": ns["grade"],
        "gate_passed": ns["gate_passed"],
        "severe_count": sev["count"],
        "severe_codes": [x["code"] for x in sev["items"]],
        "layers": {k: v["score"] for k, v in report["layers"].items()},
        "change": change,
    }


def render_markdown(results: list[dict[str, Any]]) -> str:
    norths = [r["result"]["north_star"] for r in results]
    hi, lo = max(norths), min(norths)
    lines = [
        "# 评分敏感性实验报告",
        "",
        f"> 结论：同一套判分代码，注入不同缺陷后北极星分数从 {hi} 一路降到 {lo}，",
        "> 档位从 `excellent` 变到 `blocked`。**分数是算出来的，不是写死的。**",
        "",
        "## 判分链路（回顾）",
        "",
        "信号抽取 → 三层指标加权 → 按阶段权重汇总北极星 → 严重错误单独扣分 + 一票否决。",
        "评测只读产物，不调用模型。详见 `src/evaluation.py` 与 `outputs/*/evaluation-report.md`。",
        "",
        "## 为什么平时看到的都是 1.0",
        "",
        "流水线 S06 测试不过就停下，只有全绿的运行才会走到 S09 评测并留下报告，",
        "于是 evaluation-report 里恒为 1.0 —— 这是幸存者偏差，不是判分写死。",
        "本脚本人工构造「带缺陷但仍能评测」的产物，把这个偏差打破。",
        "",
        "## 对照表",
        "",
        "| 场景 | 北极星 | 档位 | 闸门 | 严重错误 | 技术 | 业务 | 体验 |",
        "|---|---:|---|---|---:|---:|---:|---:|",
    ]
    for r in results:
        lay = r["result"]["layers"]
        codes = ",".join(r["result"]["severe_codes"]) or "—"
        lines.append(
            f"| {r['label']} | {r['result']['north_star']} | {r['result']['grade']} "
            f"| {'通过' if r['result']['gate_passed'] else '否决'} "
            f"| {codes} | {lay['technical']} | {lay['business']} | {lay['experience']} |"
        )
    lines += [
        "",
        "## 复现方式",
        "",
        "```bash",
        "python tools/demo_score_sensitivity.py",
        "# 单独核对某个场景（以全绿基线为例）：",
        "python src/evaluation.py --output-dir outputs/score-sensitivity-demo/cases/01-baseline",
        "```",
        "",
        "每个场景的完整产物快照在 `cases/<场景>/`，可直接改字段再次实验。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="评分敏感性实验：证明分数随输入变化")
    ap.add_argument("--output-dir", default="outputs/score-sensitivity-demo",
                    help="证据包输出目录（相对 assignment-2 或绝对路径）")
    args = ap.parse_args()
    out = Path(args.output_dir)
    if not out.is_absolute():
        out = A2_ROOT / out
    cases_dir = out / "cases"

    results: list[dict[str, Any]] = []
    for slug, label, mutate in SCENARIOS:
        result = run_case(cases_dir / slug, mutate)
        results.append({"slug": slug, "label": label, "result": result})
        print(f"[{slug:20s}] 北极星 {result['north_star']:<6} "
              f"档位 {result['grade']:<16} 闸门 {'通过' if result['gate_passed'] else '否决'} "
              f"严重错误 {result['severe_count']}")

    summary = {
        "purpose": "证明三层评测分数随输入信号变化，非固定写死",
        "conclusion": "分数区间 "
                      f"{min(r['result']['north_star'] for r in results)} ~ "
                      f"{max(r['result']['north_star'] for r in results)}，"
                      "档位覆盖 excellent/pass/blocked",
        "scenarios": results,
    }
    _write(out / "sensitivity-report.json", summary)
    (out / "sensitivity-report.md").write_text(render_markdown(results), encoding="utf-8")
    print(f"\n证据包：{out}")
    print(f"  - sensitivity-report.json / sensitivity-report.md")
    print(f"  - cases/（{len(results)} 个场景产物快照，可单独复现）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
