# -*- coding: utf-8 -*-
"""一致性打分与收敛判定的单元测试：三条路径 + 阈值可配。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401  （把 src/ 加进 sys.path）
from _support import ScriptedPlanner, make_solution

import config as config_mod
import consistency
import discuss


def cfg_with(**overrides):
    return config_mod.load_config(None, dict({"run_mode": "offline"}, **overrides))


class ConsistencyTest(unittest.TestCase):
    def test_identical_solutions_score_one(self):
        cfg = cfg_with()
        a = make_solution("S1", ["借用登记", "空闲查询", "超期提醒"])
        b = make_solution("S2", ["借用登记", "空闲查询", "超期提醒"])
        result = consistency.score_round([a, b], cfg)
        self.assertEqual(result["mean"], 1.0)
        self.assertTrue(result["consistent"])

    def test_disjoint_features_never_consistent(self):
        """功能范围完全对不上，就算约束/验收是同一套套话也不能判一致。"""
        cfg = cfg_with()
        a = make_solution("S1", ["借用登记", "空闲查询"])
        b = make_solution("S2", ["权限分级", "审计日志"])
        result = consistency.score_round([a, b], cfg)
        self.assertEqual(result["features_score"], 0.0)
        self.assertFalse(result["consistent"])

    def test_missing_feature_lowers_score(self):
        cfg = cfg_with()
        a = make_solution("S1", ["借用登记", "空闲查询", "超期提醒", "月度导出"])
        b = make_solution("S2", ["借用登记", "空闲查询", "超期提醒"])
        result = consistency.score_round([a, b], cfg)
        self.assertLess(result["mean"], 1.0)
        self.assertGreater(result["mean"], 0.6)

    def test_threshold_is_configurable(self):
        cfg_low = cfg_with(consistency_threshold=0.3)
        cfg_high = cfg_with(consistency_threshold=0.99)
        sols = [
            make_solution("S1", ["借用登记", "空闲查询", "超期提醒"]),
            make_solution("S2", ["借用登记", "空闲查询", "审批流"]),
        ]
        low = consistency.score_round(sols, cfg_low)
        high = consistency.score_round(sols, cfg_high)
        self.assertEqual(low["mean"], high["mean"])  # 分数不该随阈值变
        self.assertTrue(low["consistent"])
        self.assertFalse(high["consistent"])

    def test_weights_change_weighted_score(self):
        base = cfg_with()
        heavy_features = cfg_with(facet_weights={
            "goal": 0.0, "features": 1.0, "constraints": 0.0,
            "acceptance": 0.0, "non_goals": 0.0})
        a = make_solution("S1", ["借用登记", "空闲查询"], goal="完全不同的目标甲")
        b = make_solution("S2", ["借用登记", "空闲查询"], goal="完全不同的目标乙")
        self.assertLess(consistency.score_round([a, b], base)["mean"],
                        consistency.score_round([a, b], heavy_features)["mean"])


class ConvergenceTest(unittest.TestCase):
    def test_early_convergence_in_first_round(self):
        cfg = cfg_with()
        same = [make_solution("S1", ["借用登记", "空闲查询", "超期提醒"]),
                make_solution("S2", ["借用登记", "空闲查询", "超期提醒"]),
                make_solution("S3", ["借用登记", "空闲查询", "超期提醒"])]
        planner = ScriptedPlanner([same])
        result = discuss.run_discussion(planner, {"title": "t", "raw_requirements": ["x"]}, cfg, _NullEvents())
        self.assertEqual(result["status"], "converged")
        self.assertEqual(len(result["rounds"]), 1)
        self.assertEqual(result["rounds"][0]["decision"], "converged")
        self.assertEqual(planner.calls, 1)

    def test_multi_round_convergence_closes_disputes(self):
        cfg = cfg_with()
        round1 = [
            make_solution("S1", ["借用登记", "空闲查询", "超期提醒", "月度导出"]),
            make_solution("S2", ["借用登记", "空闲查询", "数据备份", "部署脚本"]),
            make_solution("S3", ["借用登记", "空闲查询", "审计日志", "权限分级"]),
        ]
        round2 = [
            make_solution("S1", ["借用登记", "空闲查询", "超期提醒", "月度导出"]),
            make_solution("S2", ["借用登记", "空闲查询", "超期提醒", "月度导出"]),
            make_solution("S3", ["借用登记", "空闲查询", "超期提醒", "月度导出"]),
        ]
        planner = ScriptedPlanner([round1, round2])
        result = discuss.run_discussion(planner, {"title": "t", "raw_requirements": ["x"]}, cfg, _NullEvents())
        self.assertEqual(result["status"], "converged")
        self.assertEqual(len(result["rounds"]), 2)
        self.assertLess(result["rounds"][0]["consistency"]["mean"],
                        result["rounds"][1]["consistency"]["mean"])
        self.assertGreater(len(result["rounds"][0]["open_disputes"]), 0)
        self.assertEqual(result["rounds"][1]["open_disputes"], [])
        # 上一轮的分歧点在本轮被标成 closed，账本要留痕
        closed = [d for d in result["ledger"] if d["status"] == "closed"]
        self.assertGreater(len(closed), 0)

    def test_unconverged_returns_best_and_open_disputes(self):
        cfg = cfg_with(max_rounds=2)
        bad = [
            make_solution("S1", ["借用登记", "月度导出", "审计日志"]),
            make_solution("S2", ["权限分级", "部署脚本", "数据备份"]),
            make_solution("S3", ["消息推送", "统计大屏", "移动端 App"]),
        ]
        planner = ScriptedPlanner([bad])
        result = discuss.run_discussion(planner, {"title": "t", "raw_requirements": ["x"]}, cfg, _NullEvents())
        self.assertEqual(result["status"], "unconverged")
        self.assertEqual(len(result["rounds"]), 2)
        self.assertIsNotNone(result["final_solution"])
        self.assertGreater(len(result["open_disputes"]), 0)

    def test_max_rounds_is_respected(self):
        cfg = cfg_with(max_rounds=3)
        bad = [
            make_solution("S1", ["借用登记", "月度导出", "审计日志"]),
            make_solution("S2", ["权限分级", "部署脚本", "数据备份"]),
            make_solution("S3", ["消息推送", "统计大屏", "移动端 App"]),
        ]
        planner = ScriptedPlanner([bad])
        result = discuss.run_discussion(planner, {"title": "t", "raw_requirements": ["x"]}, cfg, _NullEvents())
        self.assertEqual(len(result["rounds"]), 3)
        self.assertEqual(planner.calls, 3)


class _NullEvents:
    """测试里不需要落盘，吃掉所有事件。"""

    def log(self, *args, **kwargs):
        return {}


if __name__ == "__main__":
    unittest.main()
