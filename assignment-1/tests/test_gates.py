# -*- coding: utf-8 -*-
"""人工门：判定、挂起、渲染。

门的判定理由必须是程序事实（分数、条数、覆盖数），这几条用例就是钉住这件事：
只要 facts 里的数对不上 note 里的话，测试就该红。
"""

from __future__ import annotations

import unittest

import _support  # noqa: F401
import gates


class DecideTests(unittest.TestCase):
    def test_converged_is_approved_with_facts(self):
        row = gates.decide("proposal", {"convergence": {
            "status": "converged", "final_score": 0.91, "threshold": 0.6,
            "rounds_used": 2, "open_disputes": 1}})
        self.assertEqual(row["status"], "approved")
        self.assertEqual(row["decided_by"], "program")
        self.assertEqual(row["facts"]["final_score"], 0.91)
        self.assertIn("2 轮", row["note"])
        self.assertIn("0.91", row["note"])

    def test_unconverged_goes_open_not_rejected(self):
        """分数没到不等于方案不行 —— 该由人决定接受与否，所以是 open。"""
        row = gates.decide("proposal", {"convergence": {
            "status": "unconverged", "final_score": 0.42, "threshold": 0.9}})
        self.assertEqual(row["status"], "open")
        self.assertIn("0.42", row["note"])

    def test_requirement_blocker_rejects(self):
        row = gates.decide("requirement", {"requirement": {
            "count": 3, "acceptance_count": 4, "uncovered": 0,
            "blockers": ["R2 没有验收"]}})
        self.assertEqual(row["status"], "rejected")
        self.assertEqual(row["facts"]["blockers"], ["R2 没有验收"])

    def test_requirement_uncovered_goes_open(self):
        row = gates.decide("requirement", {"requirement": {
            "count": 5, "acceptance_count": 9, "uncovered": 2, "blockers": []}})
        self.assertEqual(row["status"], "open")
        self.assertIn("2 条原始需求", row["note"])

    def test_design_orphan_rejects_coverage_gap_opens(self):
        orphan = gates.decide("design", {"design": {
            "tasks": 6, "waves": 3, "coverage": 5, "coverage_total": 5,
            "orphans": ["T6"]}})
        self.assertEqual(orphan["status"], "rejected")
        gap = gates.decide("design", {"design": {
            "tasks": 6, "waves": 3, "coverage": 4, "coverage_total": 5, "orphans": []}})
        self.assertEqual(gap["status"], "open")

    def test_review_verdicts(self):
        for verdict, expect in (("passed", "approved"),
                                ("passed_with_warnings", "approved"),
                                ("needs_human", "open")):
            row = gates.decide("review", {"review": {
                "verdict": verdict, "score": 7.5, "pass_score": 7.0}})
            self.assertEqual(row["status"], expect, verdict)

    def test_missing_context_does_not_raise(self):
        """ctx 缺键时按「没有这个信息」处理，不该把整条流水线带崩。"""
        for after in ("proposal", "requirement", "design", "review"):
            self.assertIn(gates.decide(after, {})["status"], gates.STATUSES)

    def test_unknown_step_raises(self):
        with self.assertRaises(ValueError):
            gates.decide("execution", {})


class ComposeTests(unittest.TestCase):
    def test_counts_and_stopped_at(self):
        rows = [gates.decide("proposal", {"convergence": {"status": "converged", "final_score": 0.9, "threshold": 0.6, "rounds_used": 2}}),
                gates.decide("requirement", {"requirement": {"count": 3, "acceptance_count": 3, "uncovered": 0}})]
        doc = gates.compose("a1-x", rows, "gate_requirement")
        self.assertEqual(doc["summary"]["total"], 2)
        self.assertEqual(doc["summary"]["approved"], 2)
        self.assertEqual(doc["stopped_at"], "gate_requirement")
        self.assertEqual(doc["run_id"], "a1-x")

    def test_markdown_has_one_row_per_gate(self):
        rows = [gates.decide("proposal", {"convergence": {"status": "converged", "final_score": 0.9, "threshold": 0.6}}),
                gates.decide("review", {"review": {"verdict": "needs_human", "score": 6.0, "pass_score": 7.0}})]
        text = gates.to_markdown(gates.compose("a1-x", rows))
        self.assertIn("| 门 | 位置 | 状态 |", text)
        self.assertIn("方案确认", text)
        self.assertIn("待人确认", text)          # needs_human -> open 的中文标签
        self.assertEqual(text.count("\n| "), 3)   # 表头分隔 + 2 行


class GateDefinitionTests(unittest.TestCase):
    def test_every_gate_points_at_a_real_stage(self):
        from events import STAGES
        for gate in gates.GATES:
            self.assertIn(gate["after"], STAGES, gate["id"])
            self.assertIn(gate["artifact"], ("proposal", "requirement", "design"))

    def test_ids_are_unique_and_stable(self):
        ids = [g["id"] for g in gates.GATES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(gates.GATE_IDS, tuple(ids))
        self.assertIn("gate_design", ids)


if __name__ == "__main__":
    unittest.main()
