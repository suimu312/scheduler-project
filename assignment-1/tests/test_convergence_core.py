# -*- coding: utf-8 -*-
"""收敛核心：core 强制保留；轮数用尽不假装收敛。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401

import convergence_core


def solution(sid: str, titles):
    return {
        "solution_id": sid,
        "persona": sid,
        "goal": "目标",
        "features": [{"id": f"F{i}", "title": t, "detail": ""}
                     for i, t in enumerate(titles, start=1)],
        "constraints": [], "non_goals": [], "acceptance": [], "open_questions": [],
    }


class ConvergenceCoreTest(unittest.TestCase):
    def test_core_feature_in_every_solution(self):
        solutions = [
            solution("S1", ["借用登记", "空闲查询"]),
            solution("S2", ["借用登记"]),
            solution("S3", ["审批流"]),
        ]
        core = ["借用登记", "超期提醒"]
        result = convergence_core.converge(solutions, core, 1, {"max_rounds": 4})
        self.assertEqual(len(result), 3)
        for item in result:
            titles = [f["title"] for f in item["features"]]
            self.assertIn("借用登记", titles)
            self.assertIn("超期提醒", titles)
            self.assertIn("solution_id", item)
            self.assertIn("open_questions", item)

    def test_exhausted_rounds_return_unconverged(self):
        solutions = [
            solution("S1", ["借用登记", "月报导出"]),
            solution("S2", ["借用登记"]),
            solution("S3", ["借用登记"]),
        ]
        result = convergence_core.converge(solutions, ["借用登记"], 3, {"max_rounds": 3})
        self.assertTrue(result)
        for item in result:
            self.assertEqual(item["mode"], "unconverged")
            self.assertIs(item["converged"], False)
        minority = [d["topic"] for d in result[0]["open_disputes"]]
        self.assertEqual(minority, ["月报导出"])

    def test_dispute_id_continues_ledger_numbering(self):
        """新分歧的编号接着账本已有的 D 号，账本里不该混着 D1 和 M1 两套号。"""
        solutions = [
            solution("S1", ["借用登记", "月报导出"]),
            solution("S2", ["借用登记"]),
        ]
        result = convergence_core.converge(
            solutions, ["借用登记"], 3, {"max_rounds": 3, "dispute_id_start": 7})
        self.assertEqual([d["id"] for d in result[0]["open_disputes"]], ["D7"])

    def test_identical_solutions_have_no_minority(self):
        """三个方案完全一致时不该报出任何单点分歧。

        旧版把历轮方案摊平再算，会把上一轮已被一致放弃的提议重新标成未决，
        实测抬阈值时报出 5 条假分歧，而那一轮三个方案其实完全相同。
        """
        same = ["借用登记", "空闲查询", "超期提醒"]
        solutions = [solution(sid, same) for sid in ("S1", "S2", "S3")]
        result = convergence_core.converge(solutions, same, 3, {"max_rounds": 3})
        self.assertEqual(result[0]["open_disputes"], [])
        # core 全取自方案共有项，所以对功能点是无操作的：不重复、不新增
        self.assertEqual([f["title"] for f in result[0]["features"]], same)


if __name__ == "__main__":
    unittest.main()
