"""三层评测体系测试：分层得分 / 严重错误一票否决 / 阶段切换 / 空数据安全。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import evaluation as ev  # noqa: E402


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _good_artifacts(root: Path) -> None:
    """构造一份三层全绿的干净产物。"""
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
    _write(root / "run-state.json", {
        "run_id": "r1", "spec_id": "S1", "status": "done", "mode": "offline",
        "counters": {"done": 2, "failed": 0, "retried": 0},
    })
    results = root / "task-results"
    results.mkdir(exist_ok=True)
    for i, role in enumerate(("analyst", "coder"), 1):
        _write(results / f"T{i}.json", {
            "task_id": f"T{i}", "status": "done", "source": "template",
            "model_called": False, "functional_status": "implemented", "attempts": 1,
        })
    proj = root / "final-project"
    proj.mkdir(exist_ok=True)
    (proj / "todo.py").write_text("def main(): pass\n", encoding="utf-8")
    (proj / "test_todo.py").write_text(
        "import unittest\nimport todo\n\nclass T(unittest.TestCase):\n"
        "    def test_x(self): self.assertTrue(True)\n", encoding="utf-8")


class EvaluationLayerTest(unittest.TestCase):
    def test_good_artifact_scores_perfect(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            _good(Path(td))
            r = evaluate(Path(td))
            self.assertEqual(r["severe_errors"]["count"], 0)
            self.assertEqual(r["north_star"]["grade"], "excellent")
            self.assertAlmostEqual(r["north_star"]["value"], 1.0, places=3)
            for key in ("technical", "business", "experience"):
                self.assertEqual(r["layers"][key]["score"], 1.0)

    def test_severe_error_veto(self) -> None:
        """测试失败属于严重错误，一票否决：即使其它层满分也不能判 pass。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _good(root)
            report = json.loads((root / "test-report.json").read_text(encoding="utf-8"))
            report["passed"] = False
            report["checks"][0]["exit_code"] = 1
            (root / "test-report.json").write_text(
                json.dumps(report, ensure_ascii=False), encoding="utf-8")
            r = evaluate(root)
            self.assertGreater(r["severe_errors"]["count"], 0)
            self.assertEqual(r["conclusion"]["grade"], "blocked")
            self.assertFalse(r["north_star"]["gate_passed"])
            codes = {x["code"] for x in r["severe_errors"]["items"]}
            self.assertIn("TEST_SUITE_FAILED", codes)

    def test_missing_core_artifact_is_severe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _good(root)
            (root / "final-project" / "todo.py").unlink()
            r = evaluate(root)
            codes = {x["code"] for x in r["severe_errors"]["items"]}
            self.assertIn("CORE_FILE_MISSING", codes)

    def test_module_test_mismatch_no_false_positive(self) -> None:
        """标准库 import（如 __future__/pathlib）不能被误判为本地模块缺失。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _good(root)
            (root / "final-project" / "test_todo.py").write_text(
                "import importlib.util\nimport os\nfrom pathlib import Path\n"
                "from __future__ import annotations\n", encoding="utf-8")
            r = evaluate(root)
            codes = {x["code"] for x in r["severe_errors"]["items"]}
            self.assertNotIn("MODULE_TEST_MISMATCH", codes)

    def test_empty_dir_does_not_false_pass(self) -> None:
        """空目录：无数据不应判成功，也不应崩溃。"""
        with tempfile.TemporaryDirectory() as td:
            r = evaluate(Path(td))
            self.assertIn(r["north_star"]["grade"], ("unknown", "blocked", "fail"))

    def test_custom_weights_change_score(self) -> None:
        """权重可配置：改口径不必改逻辑。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _good(root)
            # 让技术层拉低（干净环境复验失败但不构成严重错误场景之外的层差异）
            report = json.loads((root / "test-report.json").read_text(encoding="utf-8"))
            report["checks"][1]["exit_code"] = 1  # clean-env-verify fail
            (root / "test-report.json").write_text(
                json.dumps(report, ensure_ascii=False), encoding="utf-8")
            heavy_tech = evaluate(root, layer_weights={"technical": 0.9, "business": 0.05, "experience": 0.05})
            heavy_biz = evaluate(root, layer_weights={"technical": 0.05, "business": 0.9, "experience": 0.05})
            # clean-env-verify 失败是严重错误，会被闸门拦；比较 raw_value 看层权重确实生效
            self.assertNotEqual(heavy_tech["north_star"]["raw_value"],
                                heavy_biz["north_star"]["raw_value"])
            self.assertEqual(heavy_tech["phase"]["weights"]["technical"], 0.9)

    def test_phase_transition_requires_consecutive(self) -> None:
        """阶段切换 = 数据达标 + 连续次数，非时间驱动。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _good(root)
            r = evaluate(root, phase="offline-template")
            self.assertTrue(r["transition"]["conditions_met_now"])
            self.assertFalse(r["transition"]["can_switch"])  # 只有 1 次
            self.assertEqual(r["transition"]["consecutive_required"], 2)
            self.assertEqual(r["transition"]["trigger_type"],
                             "数据达标 + 连续次数（非时间驱动）")
            # 补一次历史达标 → 可切换
            r2 = evaluate(root, phase="offline-template", history=[r])
            self.assertTrue(r2["transition"]["can_switch"])
            self.assertEqual(r2["transition"]["next"], "model-connected")

    def test_metric_tree_has_three_layers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _good(root)
            r = evaluate(root)
            tree = r["metric_tree"]
            self.assertEqual(tree["name"], "交付可信度（北极星）")
            self.assertEqual(len(tree["children"]), 3)
            self.assertTrue(all(len(layer["children"]) >= 2 for layer in tree["children"]))

    def test_report_files_written(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _good(root)
            paths = ev.write_evaluation_report(evaluate(root), root)
            self.assertTrue(paths["json"].exists())
            self.assertTrue(paths["md"].exists())
            self.assertIn("三层评测报告", paths["md"].read_text(encoding="utf-8"))


class QualityDepthTest(unittest.TestCase):
    """质量深度指标：同样跑通的运行，因真实质量差异得不同分。"""

    def test_same_pipeline_different_substance_scores_differ(self) -> None:
        """唯一差别是交付文档篇幅（模板占位 vs 真实生成），分数必须不同。"""
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            thin, thick = Path(td1), Path(td2)
            _good(thin)
            _good(thick)
            (thin / "final-project" / "analysis.md").write_text("占位\n", encoding="utf-8")
            (thick / "final-project" / "analysis.md").write_text("正文" * 1500, encoding="utf-8")
            r_thin = evaluate(thin)
            r_thick = evaluate(thick)
            self.assertLess(r_thin["north_star"]["value"], r_thick["north_star"]["value"])
            sub_thin = next(m for m in r_thin["layers"]["experience"]["metrics"]
                            if m["id"] == "artifact_substance")
            sub_thick = next(m for m in r_thick["layers"]["experience"]["metrics"]
                             if m["id"] == "artifact_substance")
            self.assertLess(sub_thin["value"], sub_thick["value"])
            self.assertEqual(sub_thick["value"], 1.0)  # 篇幅达 2000 字封顶

    def test_acceptance_coverage_and_review_quality_feed_score(self) -> None:
        """验收矩阵覆盖度与评审分直接进入评分。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _good(root)
            _write(root / "acceptance-matrix.json", {
                "verdict": "hold",
                "coverage": {"acceptance_ratio": 0.5, "passed": 1, "acceptance_total": 2},
            })
            _write(root / "review-report.json", {"conclusion": "go", "scores": {"overall": 0.5}})
            r = evaluate(root)
            acc = next(m for m in r["layers"]["technical"]["metrics"]
                       if m["id"] == "acceptance_coverage")
            rev = next(m for m in r["layers"]["business"]["metrics"]
                       if m["id"] == "spec_review_quality")
            self.assertEqual(acc["value"], 0.5)
            self.assertEqual(rev["value"], 0.5)
            self.assertLess(r["north_star"]["value"], 1.0)

    def test_depth_metrics_never_break_severe_gate(self) -> None:
        """深度指标满分也不能抵消严重错误的一票否决。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _good(root)
            for doc in ("analysis.md", "architecture.md", "README.md"):
                (root / "final-project" / doc).write_text("正文" * 1500, encoding="utf-8")
            _write(root / "acceptance-matrix.json", {
                "verdict": "pass",
                "coverage": {"acceptance_ratio": 1.0, "passed": 3, "acceptance_total": 3},
            })
            _write(root / "review-report.json", {"conclusion": "go", "scores": {"overall": 1.0}})
            t = _read_json(root / "test-report.json")
            t["passed"] = False
            _write(root / "test-report.json", t)
            r = evaluate(root)
            self.assertFalse(r["north_star"]["gate_passed"])
            self.assertEqual(r["conclusion"]["grade"], "blocked")


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _good(root: Path) -> None:
    _good_artifacts(root)


def evaluate(root: Path, **kw):
    return ev.evaluate_run(root, **kw)


if __name__ == "__main__":
    unittest.main()
