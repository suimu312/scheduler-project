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


if __name__ == "__main__":
    unittest.main()
