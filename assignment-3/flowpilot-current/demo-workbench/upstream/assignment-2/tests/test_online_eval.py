"""线上评测体系的单元测试：评估器族 / trace 采样 / 归因 / 回归门禁。"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
for candidate in (str(SRC), str(HERE.parent)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import evaluators as E  # noqa: E402
import traces as T  # noqa: E402
import attribution as A  # noqa: E402


class TestEvaluators(unittest.TestCase):
    def setUp(self) -> None:
        self.pack = E.default_pack("offline")

    def test_three_kinds_present(self) -> None:
        kinds = {ev.kind for ev in self.pack.evaluators}
        self.assertEqual(kinds, {"rule", "llm_judge", "small_model"})

    def test_rule_catches_fabrication(self) -> None:
        case = {"case_id": "c1", "answer": "房租周六交", "facts": ["房租周五前交"],
                "fabricated": ["周六交"]}
        results = self.pack.run([case])
        judge = next(r for r in results if r["evaluator"] == "judge-faithfulness")
        self.assertTrue(judge["bad"])
        self.assertEqual(judge["score"], 0.0)

    def test_rule_catches_forbidden_tool(self) -> None:
        case = {"case_id": "c2", "answer": "ok", "tools_used": ["delete_all"],
                "tools_expected": ["list"], "tools_forbidden": ["delete_all"]}
        results = self.pack.run([case])
        self.assertTrue(any(r["bad"] and r["type"] == "tool_selection" for r in results))

    def test_missing_signal_is_na_not_success(self) -> None:
        # 有 answer 但缺所有基准信号：所有评估器都应判「不适用」，不误当通过
        results = self.pack.run([{"case_id": "empty", "answer": "一段回答"}])
        self.assertEqual(len(results), 7)
        self.assertTrue(all(r["passed"] is None for r in results))
        self.assertFalse(any(r["bad"] for r in results))

    def test_offline_never_claims_model_called(self) -> None:
        results = self.pack.run([{"case_id": "c1", "answer": "x", "keywords": ["x"]}])
        for r in results:
            self.assertIn(r["kind"], ("rule", "llm_judge", "small_model"))
            self.assertTrue(r["mode"].startswith(("rule", "offline", "small-model")))

    def test_llm_judge_parse_robust(self) -> None:
        self.assertEqual(E._parse_judge_text('```json\n{"score":0.8,"passed":true}\n```')["passed"], True)
        self.assertEqual(E._parse_judge_text('x {"passed": false} y')["passed"], False)
        self.assertNotIn("score", E._parse_judge_text("no json"))

    def test_small_model_light_no_false_pass(self) -> None:
        ev = E.SmallModelEvaluator("s", "test_pass")
        r = ev.evaluate({"case_id": "x"})
        self.assertIsNone(r["passed"])  # 缺信号不当通过

    def test_pack_summary(self) -> None:
        results = self.pack.run([
            {"case_id": "a", "answer": "x", "facts": ["x"]},
            {"case_id": "b", "answer": "", "facts": ["x"]},
        ])
        s = E.EvalPack.summary(results)
        self.assertEqual(s["by_kind"], {"rule": 8, "llm_judge": 4, "small_model": 2})
        self.assertGreaterEqual(s["bad"], 1)
        self.assertEqual(E.EvalPack.bad_cases(results)[0]["case_id"], "b")


class _FakeJudge:
    """模拟 live 客户端，验证 LLM-as-Judge 的结构化解析路径。"""
    mode = "live"

    def call(self, prompt, system="", json_mode=False, temperature=0.2):
        resp = type("R", (), {})()
        resp.text = '```json\n{"score": 0.95, "passed": true, "reason": "忠实原文"}\n```'
        resp.model = "fake-judge"
        resp.usage = {"total_tokens": 7}
        return resp


class TestTraces(unittest.TestCase):
    def _trace(self, tid, **signals):
        return {"trace_id": tid, "history": [], "steps": [], "signals": signals,
                "task_id": tid.split(":")[-1]}

    def test_small_dataset_full_included(self):
        traces = [self._trace(f"t{i}") for i in range(8)]
        s = __import__("traces").sample_traces(traces, rate=0.1)
        self.assertEqual(s["sampled"], 8)
        self.assertIn("全量", s["summary"])

    def test_high_value_forced_and_deterministic(self):
        traces = [self._trace(f"t{i:02d}") for i in range(60)]
        bad = self._trace("severe-one", severe_codes=["TEST_SUITE_FAILED"],
                          grade="blocked", north_star=0.3, gate_passed=False)
        traces.append(bad)
        s1 = T.sample_traces(traces, rate=0.1, seed=7)
        s2 = T.sample_traces(traces, rate=0.1, seed=7)
        ids1 = [x["trace_id"] for x in s1["selected"]]
        ids2 = [x["trace_id"] for x in s2["selected"]]
        self.assertEqual(ids1, ids2)
        self.assertIn("severe-one", ids1)
        self.assertIn("severe-error", [t for x in s1["selected"] for t in x["tags"]])

    def test_to_eval_cases_shape(self):
        sample = {"selected": [{"trace_id": "t1", "tags": [], "trace": self._trace(
            "t1", severe_codes=["X"], model_called=True)}]}
        cases = T.to_eval_cases(sample)
        self.assertEqual(cases[0]["case_id"], "t1")
        self.assertIn("history", cases[0])

    def test_collect_traces_real_artifacts(self):
        out = Path(__file__).resolve().parents[1] / "outputs" / "remediate-demo"
        if not (out / "events.jsonl").exists():
            self.skipTest("无实跑产物，跳过")
        traces = T.collect_traces(out)
        self.assertGreater(len(traces), 0)
        self.assertTrue(all("history" in t and "signals" in t for t in traces))


class TestAttributionAndRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.pack = E.default_pack("offline")
        self.cases = [
            {"case_id": "hallu", "answer": "周六交", "facts": ["周五交"],
             "fabricated": ["周六交"], "history": [], "severe_codes": ["UNIT_TEST_CASE_FAILED"]},
            {"case_id": "toolbad", "answer": "ok", "tools_used": ["drop"],
             "tools_expected": ["list"], "tools_forbidden": ["drop"], "history": []},
        ]
        self.results = self.pack.run(self.cases)

    def test_offline_pack_never_falls_back_to_auto_client(self):
        """离线评测包不建 client 时不能悄悄 get_client(mode='auto') 联网。"""
        case = {"case_id": "x", "answer": "ok", "facts": ["f"], "history": []}
        with unittest.mock.patch.object(E, "get_client", side_effect=AssertionError("offline must not call get_client")):
            results = E.default_pack("offline").run([case])
        self.assertTrue(results)
        self.assertTrue(all("live" not in str(item.get("mode", "")) for item in results))

    def test_attribution_primary_capability(self):
        attr = A.attribute_all(self.results, self.cases)
        by_case = {a["case_id"]: a["primary"] for a in attr["attributed"]}
        self.assertIn("hallu", by_case)
        self.assertIn("toolbad", by_case)
        self.assertIn("tool", by_case.values())

    def test_regression_dedup(self):
        attr = A.attribute_all(self.results, self.cases)
        with tempfile.TemporaryDirectory() as td:
            b1 = A.build_regression(attr, self.cases, output_dir=td)
            b2 = A.build_regression(attr, self.cases, output_dir=td)
            self.assertGreater(b1["added"], 0)
            self.assertEqual(b2["added"], 0)
            self.assertEqual(b2["total_after"], b1["total_after"])

    def test_regression_gate_blocks_unfixed(self):
        attr = A.attribute_all(self.results, self.cases)
        with tempfile.TemporaryDirectory() as td:
            A.build_regression(attr, self.cases, output_dir=td)
            gate = A.check_regression(Path(td) / "regression" / "cases.jsonl", self.pack, self.results)
            self.assertFalse(gate["passed"])
            self.assertGreater(len(gate["still_bad"]), 0)

    def test_regression_gate_no_false_positive(self):
        """同一 case 别的评估器通过，不能替代当初判坏的评估器。"""
        attr = A.attribute_all(self.results, self.cases)
        with tempfile.TemporaryDirectory() as td:
            A.build_regression(attr, self.cases, output_dir=td)
            fake = [{**r, "bad": False, "passed": True}
                    if r["evaluator"] == "rule-test" else r for r in self.results]
            gate = A.check_regression(Path(td) / "regression" / "cases.jsonl", self.pack, fake)
            self.assertFalse(gate["passed"])

    def test_regression_gate_allows_fixed(self):
        attr = A.attribute_all(self.results, self.cases)
        with tempfile.TemporaryDirectory() as td:
            A.build_regression(attr, self.cases, output_dir=td)
            fixed = [{**r, "bad": False, "passed": True} for r in self.results]
            gate = A.check_regression(Path(td) / "regression" / "cases.jsonl", self.pack, fixed)
            self.assertTrue(gate["passed"])

    def test_empty_regression_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            gate = A.check_regression(Path(td) / "regression" / "cases.jsonl", self.pack, [])
            self.assertTrue(gate["passed"])
            self.assertTrue(gate["skipped"])


class TestJudgeLivePath(unittest.TestCase):
    def test_llm_judge_live_parses_and_labels_model(self):
        ev = E.LLMJudgeEvaluator("j", "faithfulness", client=_FakeJudge())
        r = ev.evaluate({"case_id": "x", "answer": "a", "facts": ["a"]})
        self.assertTrue(r["passed"])
        self.assertTrue(r["mode"].startswith("live:"))
        self.assertEqual(r["evidence"]["judge_model"], "fake-judge")


if __name__ == "__main__":
    unittest.main()
