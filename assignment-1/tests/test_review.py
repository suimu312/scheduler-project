# -*- coding: utf-8 -*-
"""评审与修正：通过 / 驳回后改好 / 改不好交人。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401
from _support import ScriptedJudge

import config as config_mod
import review
from test_design import make_design, make_requirement, task


def cfg_with(**overrides):
    base = {"run_mode": "offline", "min_tasks": 2, "max_tasks": 8}
    return config_mod.load_config(None, dict(base, **overrides))


CLEAN = [
    task("T1", refs=("R1",)),
    task("T2", deps=("T1",), refs=("R2", "R3")),
    task("T3", deps=("T2",), refs=(), kind="test"),
]


class ReviewTest(unittest.TestCase):
    def test_pass_in_one_round(self):
        cfg = cfg_with(review_pass_score=7)
        planner = ScriptedJudge(make_design(CLEAN), scores=[8.5])
        result = review.review_design(planner, make_design(CLEAN), make_requirement(3), cfg, _NullEvents())
        self.assertEqual(result["verdict"], "passed")
        self.assertEqual(len(result["rounds"]), 1)
        self.assertEqual(planner.design_calls, 0)

    def test_rejected_then_fixed(self):
        cfg = cfg_with(review_pass_score=7, max_review_rounds=2)
        bad = make_design([
            task("T1", refs=("R1",)),
            task("T2", deps=("T1",), refs=("R2",)),
            task("T3", deps=("T2",), refs=(), kind="test"),
        ])  # R3 未覆盖
        planner = ScriptedJudge(make_design(CLEAN), scores=[5.0, 8.0])
        result = review.review_design(planner, bad, make_requirement(3), cfg, _NullEvents())
        self.assertEqual(len(result["rounds"]), 2)
        self.assertFalse(result["rounds"][0]["passed"])
        self.assertTrue(result["rounds"][1]["passed"])
        self.assertEqual(result["verdict"], "passed")
        self.assertEqual(planner.design_calls, 1)  # 驳回后确实重写了一次

    def test_still_bad_needs_human(self):
        cfg = cfg_with(review_pass_score=7, max_review_rounds=2)
        planner = ScriptedJudge(make_design(CLEAN), scores=[4.0, 4.0])
        result = review.review_design(planner, make_design(CLEAN), make_requirement(3), cfg, _NullEvents())
        self.assertEqual(result["verdict"], "needs_human")
        self.assertEqual(len(result["rounds"]), 2)

    def test_unverifiable_blocker_does_not_force_revision(self):
        """「T2 没考虑失败回滚」这类无法用事实核对的意见，降级为建议，不耗一轮重写。"""
        cfg = cfg_with(review_pass_score=7, max_review_rounds=2)
        soft = {"severity": "blocker", "blocking_reason": "missing_task", "target": "T2",
                "message": "T2 没有考虑审批失败回滚", "fix": "补补偿逻辑"}
        planner = ScriptedJudge(make_design(CLEAN), scores=[9.0, 9.0],
                                findings=[[soft], []])
        result = review.review_design(planner, make_design(CLEAN), make_requirement(3), cfg, _NullEvents())
        self.assertEqual(len(result["rounds"]), 1)
        self.assertEqual(planner.design_calls, 0)
        self.assertEqual(result["verdict"], "passed_with_warnings")

    def test_non_structural_blocker_is_demoted(self):
        """评审把「细节可以更明确」标成 blocker 时，不能一票否决结构正确的设计。"""
        cfg = cfg_with(review_pass_score=7, max_review_rounds=2)
        nitpick = {"severity": "blocker", "blocking_reason": "other", "target": "R3",
                   "message": "超期提醒没有说明如何确定责任人", "fix": "补充责任人定义"}
        planner = ScriptedJudge(make_design(CLEAN), scores=[8.0, 8.0],
                                findings=[[nitpick], [nitpick]])
        req = make_requirement(3)
        result = review.review_design(planner, make_design(CLEAN), req, cfg, _NullEvents())
        self.assertEqual(result["verdict"], "passed_with_warnings")
        self.assertEqual(len(result["rounds"]), 1)  # 不因为这类意见耗一轮重写
        report = review.to_report(result, req, make_design(CLEAN))
        self.assertEqual(len(report["open_for_human"]), 1)
        self.assertIn("R3", report["open_for_human"][0]["target"])

    def test_false_structural_claim_is_demoted(self):
        """评审说「R3 没任务承接」，但程序事实是 R3 已被 T2 覆盖——理由不成立就降级。"""
        cfg = cfg_with(review_pass_score=7, max_review_rounds=2)
        false_claim = {"severity": "blocker", "blocking_reason": "uncovered_requirement",
                       "target": "R3", "message": "R3 未在设计规格中落实", "fix": "补任务"}
        planner = ScriptedJudge(make_design(CLEAN), scores=[8.0],
                                findings=[[false_claim]])
        req = make_requirement(3)
        result = review.review_design(planner, make_design(CLEAN), req, cfg, _NullEvents())
        self.assertEqual(result["verdict"], "passed_with_warnings")
        report = review.to_report(result, req, make_design(CLEAN))
        self.assertEqual(len(report["open_for_human"]), 1)

    def test_program_blocker_still_blocks(self):
        """真正没覆盖的需求由程序判，评审给高分也救不回来。"""
        cfg = cfg_with(review_pass_score=7, max_review_rounds=2)
        uncovered = make_design([
            task("T1", refs=("R1",)),
            task("T2", deps=("T1",), refs=("R2",)),
            task("T3", deps=("T2",), refs=(), kind="test"),
        ])  # R3 没有任务
        planner = ScriptedJudge(uncovered, scores=[9.5, 9.5])
        result = review.review_design(planner, uncovered, make_requirement(3), cfg, _NullEvents())
        self.assertEqual(result["verdict"], "needs_human")
        self.assertTrue(result["rounds"][0]["blockers"])

    def test_report_has_coverage(self):
        cfg = cfg_with(review_pass_score=7)
        planner = ScriptedJudge(make_design(CLEAN), scores=[9.0])
        spec = make_design(CLEAN)
        req = make_requirement(3)
        result = review.review_design(planner, spec, req, cfg, _NullEvents())
        report = review.to_report(result, req, spec)
        self.assertEqual(len(report["coverage"]), 3)
        self.assertTrue(all(row["covered"] for row in report["coverage"]))


class _NullEvents:
    def log(self, *args, **kwargs):
        return {}


if __name__ == "__main__":
    unittest.main()
