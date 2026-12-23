"""评测后处置闭环的单元测试：分诊 / 升级链 / 改善判定 / 闭环终止。"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
for candidate in (str(SRC), str(HERE.parent)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import remediation as R  # noqa: E402


def _good() -> dict:
    """一份达标的评测报告。"""
    return {
        "north_star": {"value": 1.0, "grade": "excellent", "gate_passed": True},
        "conclusion": {"grade": "excellent"},
        "severe_errors": {"count": 0, "items": []},
        "layers": {
            "technical": {"score": 1.0, "metrics": []},
            "business": {"score": 1.0, "metrics": []},
            "experience": {"score": 1.0, "metrics": []},
        },
    }


def _bad(code: str = "UNIT_TEST_CASE_FAILED", score: float = 0.5) -> dict:
    rep = _good()
    rep["north_star"] = {"value": score, "grade": "blocked", "gate_passed": False}
    rep["conclusion"] = {"grade": "blocked"}
    rep["severe_errors"] = {
        "count": 1, "items": [{"code": code, "layer": "technical", "detail": "test"}]
    }
    return rep


class TriageTests(unittest.TestCase):
    def test_good_report_accepts(self) -> None:
        d = R.triage(_good())
        self.assertEqual(d["action"], "accept")

    def test_every_error_code_maps(self) -> None:
        for code in R.SEVERE_ROUTE:
            with self.subTest(code=code):
                self.assertEqual(R.triage(_bad(code))["action"], R.SEVERE_ROUTE[code])

    def test_unknown_error_conservatively_regenerates(self) -> None:
        self.assertEqual(R.triage(_bad("BRAND_NEW_ERROR"))["action"], "regenerate")

    def test_multiple_errors_take_heaviest(self) -> None:
        rep = _bad()
        rep["severe_errors"]["items"] = [
            {"code": "RUN_INCOMPLETE", "layer": "business", "detail": ""},
            {"code": "REVIEW_NO_GO", "layer": "technical", "detail": ""},
        ]
        self.assertEqual(R.triage(rep)["action"], "human_review")

    def test_severe_beats_inconsistent_gate_flag(self) -> None:
        """评测报告 gate=true 却列着严重错误时，不能被误判成放行。"""
        rep = _good()
        rep["severe_errors"]["items"] = [{"code": "ARTIFACT_MISSING", "layer": "business", "detail": ""}]
        self.assertEqual(R.triage(rep)["action"], "regenerate")

    def test_low_technical_score_reruns(self) -> None:
        rep = _good()
        rep["north_star"]["grade"] = "fail"
        rep["layers"]["technical"]["score"] = 0.4
        rep["layers"]["business"]["score"] = 0.9
        rep["layers"]["experience"]["score"] = 0.9
        self.assertEqual(R.triage(rep)["action"], "rerun")

    def test_low_business_score_goes_human(self) -> None:
        rep = _good()
        rep["north_star"]["grade"] = "pass-with-risks"
        rep["layers"]["technical"]["score"] = 0.95
        rep["layers"]["business"]["score"] = 0.5
        rep["layers"]["experience"]["score"] = 0.9
        self.assertEqual(R.triage(rep)["action"], "human_review")

    def test_unknown_grade_goes_human(self) -> None:
        rep = _good()
        rep["north_star"]["grade"] = "unknown"
        rep["north_star"]["value"] = None
        self.assertEqual(R.triage(rep)["action"], "human_review")


class EscalationAndImprovementTests(unittest.TestCase):
    def test_escalation_ladder(self) -> None:
        self.assertEqual(R.escalate("rerun"), "regenerate")
        self.assertEqual(R.escalate("regenerate"), "human_review")
        self.assertEqual(R.escalate("human_review"), "block")
        self.assertEqual(R.escalate("block"), "block")  # 顶到头停住

    def test_improved_by_severity_drop(self) -> None:
        self.assertTrue(R.improved(_bad(), _good())["improved"])

    def test_improved_by_north_delta(self) -> None:
        before = _good()
        before["north_star"]["value"] = 0.7
        before["north_star"]["grade"] = "pass"
        self.assertTrue(R.improved(before, _good())["improved"])

    def test_no_improvement_on_identical(self) -> None:
        self.assertFalse(R.improved(_good(), _good())["improved"])

    def test_tiny_delta_below_eps_not_improved(self) -> None:
        a = _good()
        a["north_star"]["value"] = 0.90
        a["north_star"]["grade"] = "excellent"
        b = _good()
        b["north_star"]["value"] = 0.905
        self.assertFalse(R.improved(a, b)["improved"])  # +0.005 < eps 0.02


class LoopTests(unittest.TestCase):
    def test_dry_run_only_plans(self) -> None:
        rr = R.run_remediation(_bad("ARTIFACT_MISSING"))
        self.assertEqual(rr["mode"], "dry-run")
        self.assertEqual(rr["verdict"], "planned")
        self.assertTrue(all(t.get("planned") for t in rr["timeline"]))

    def test_success_path_accepts_after_regenerate(self) -> None:
        seen: list[str] = []

        def executor(action: str, state: dict) -> dict:
            seen.append(action)
            return {"report": _good(), "detail": "回喂错误重生成后复评达标"}

        rr = R.run_remediation(_bad("UNIT_TEST_CASE_FAILED"), executor=executor)
        self.assertEqual(rr["verdict"], "accepted")
        self.assertEqual(rr["final_action"], "accept")
        self.assertEqual(seen, ["regenerate"])

    def test_no_improvement_escalates_to_block(self) -> None:
        seen: list[str] = []

        def never(action: str, state: dict) -> dict:
            seen.append(action)
            return {"report": _bad("UNIT_TEST_CASE_FAILED"), "detail": "no change"}

        rr = R.run_remediation(_bad("UNIT_TEST_CASE_FAILED"), executor=never)
        self.assertEqual(rr["verdict"], "blocked")
        self.assertIn("regenerate", seen)
        self.assertIn("human_review", seen)  # 升级链走过了人工审核
        self.assertEqual(rr["final_action"], "block")

    def test_budget_respected(self) -> None:
        """rerun 预算是上限：每轮有小幅改善但不达标时，最多跑 2 次就升级。"""
        seen: list[str] = []

        def improving_but_still_bad(action: str, state: dict) -> dict:
            seen.append(action)
            # 每次北极星 +0.05（过 eps 阈值，重置停滞），但始终不达标
            nxt = _bad("TEST_SUITE_FAILED")
            nxt["north_star"]["value"] = 0.40 + 0.05 * len(seen)
            return {"report": nxt, "detail": "小幅改善但仍未达标"}

        initial = _bad("TEST_SUITE_FAILED")
        initial["north_star"]["value"] = 0.35
        rr = R.run_remediation(
            initial,
            executor=improving_but_still_bad,
            config={"budgets": {"rerun": 2}},
        )
        rerun_count = seen.count("rerun")
        self.assertEqual(rerun_count, 2)  # 恰好用满预算，不多跑
        self.assertIn("regenerate", seen)  # 预算用尽后升级

    def test_human_review_approve_accepts(self) -> None:
        """人工门 approve → 直接放行。"""
        def human_approve(action: str, state: dict) -> dict:
            if action == "human_review":
                good = _good()
                return {"report": good, "detail": "人工审核通过"}
            return {"report": _bad("REVIEW_NO_GO"), "detail": "noop"}

        rr = R.run_remediation(_bad("REVIEW_NO_GO"), executor=human_approve)
        self.assertEqual(rr["verdict"], "accepted")

    def test_executor_exception_counts_as_no_improvement(self) -> None:
        def boom(action: str, state: dict) -> dict:
            raise RuntimeError("executor crashed")

        rr = R.run_remediation(_bad("TEST_SUITE_FAILED"), executor=boom)
        # 不崩溃、有留痕、最终 block
        self.assertEqual(rr["verdict"], "blocked")
        self.assertTrue(any("RuntimeError" in t.get("detail", "") for t in rr["timeline"]))

    def test_event_hook_fires(self) -> None:
        events: list[dict] = []
        R.run_remediation(_bad("ARTIFACT_MISSING"), event=events.append)
        self.assertTrue(any(e["event"] == "remediation-start" for e in events))
        self.assertTrue(any(e["event"] == "remediation-plan" for e in events))


class ReportTests(unittest.TestCase):
    def test_write_and_reload(self) -> None:
        rr = R.run_remediation(_bad())
        with tempfile.TemporaryDirectory() as td:
            paths = R.write_remediation_report(rr, td)
            self.assertTrue(paths["json"].exists())
            self.assertTrue(paths["md"].exists())
            loaded = json.loads(paths["json"].read_text(encoding="utf-8"))
            self.assertEqual(loaded["verdict"], rr["verdict"])
            md = paths["md"].read_text(encoding="utf-8")
            self.assertIn("评测后处置报告", md)
            self.assertIn("处置升级链", md)


if __name__ == "__main__":
    unittest.main()
