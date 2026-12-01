# -*- coding: utf-8 -*-
"""rounds[] 契约测试（D 提供，B 对齐用）。

为什么要有这一组：收敛判据（convergence.py）已经能算，但 B 的
`discussion_minutes` 目前只有 `statements / votes / round_index`，没有逐轮记录，
闸门只能退回旧规则（`basis=legacy_round_limit`）。这里把"B 该产出什么形状"
写成可执行的靶子：

- `tests/fixtures/discussion_minutes_rounds.json` 是合格样例，B 照抄即可；
- 本文件验证"合格样例 → 判出收敛 → 闸门放行"这条链是通的；
- 反例逐条说明"哪一字段错了会怎样"，报错文案就是 B 会看到的提示。

运行：python -m unittest tests.test_rounds_contract -v
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from conflict_review import convergence as cv  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "discussion_minutes_rounds.json"


def minutes() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class FixtureIsValid(unittest.TestCase):
    """合格样例：契约校验通过，且判出第 3 轮收敛。"""

    def test_contract_passes(self):
        self.assertEqual(cv.validate_rounds(minutes()["rounds"]), [])

    def test_converges_at_third_round(self):
        out = cv.evaluate(minutes()["rounds"])
        self.assertEqual(out["decision"]["decision"], cv.CONVERGE)
        self.assertEqual(out["decision"]["round_index"], 3)
        self.assertEqual([p["converged"] for p in out["curve"]], [False, False, True])

    def test_second_round_blocks_on_flip(self):
        """第 2 轮一致率已经到 75%，但 A2/A4 改了口 → 不算收敛。这是靶子的关键一格。"""
        rounds = minutes()["rounds"]
        second = cv.judge_round(rounds[1], rounds[0])
        self.assertGreaterEqual(second["agreement"], 0.75)
        self.assertEqual(second["flipped"], 2)
        self.assertFalse(second["converged"])


class GateTakesTheNewPath(unittest.TestCase):
    """闸门真的按 rounds[] 判，而不是按轮数。"""

    @staticmethod
    def env(minutes_data: dict, open_count: int = 0):
        from scheduler.gate_check import GateEnv

        return GateEnv(artifacts={
            "discussion_minutes": {"data": minutes_data},
            "conflict_register": {"data": {"open_count": open_count}},
        })

    def test_converged_passes_and_says_why(self):
        from scheduler.gate_check import discussion_converged

        data = minutes()
        data["convergence"] = {"rounds": cv.evaluate(data["rounds"])["rounds"]}
        passed, detail = discussion_converged(self.env(data), {})
        self.assertTrue(passed)
        self.assertEqual(detail["basis"], "convergence")
        self.assertEqual(detail["decision"], cv.CONVERGE)
        self.assertEqual(detail["rounds"], 3)

    def test_current_b_format_falls_back_with_label(self):
        """B 现在的形状（只有 statements，没有 rounds）不许崩，也不许冒充收敛。"""
        from scheduler.gate_check import discussion_converged

        legacy = {k: v for k, v in minutes().items() if k != "rounds"}
        passed, detail = discussion_converged(self.env(legacy), {})
        self.assertTrue(passed)  # 兼容现状，不阻断链路
        self.assertEqual(detail["basis"], "legacy_round_limit")
        self.assertIn("不能据此声称已收敛", detail["note"])


class BadShapesAreRejectedWithReadableErrors(unittest.TestCase):
    """反例：报错必须能直接照着改（指出第几轮、哪个字段）。"""

    def _errors(self, mutate) -> list[str]:
        data = minutes()
        mutate(data["rounds"])
        return cv.validate_rounds(data["rounds"])

    def test_missing_stance(self):
        errors = self._errors(lambda r: r[0]["statements"][0].pop("stance"))
        self.assertTrue(any("stance" in e for e in errors), errors)

    def test_duplicate_agent_in_one_round(self):
        def mutate(rounds):
            rounds[0]["statements"][1]["agent_id"] = "A1"

        errors = self._errors(mutate)
        self.assertTrue(any("重复" in e for e in errors), errors)

    def test_round_index_must_increase(self):
        def mutate(rounds):
            rounds[2]["round_index"] = 2

        errors = self._errors(mutate)
        self.assertTrue(any("递增" in e for e in errors), errors)

    def test_similarity_out_of_range(self):
        def mutate(rounds):
            rounds[2]["similarity"] = 2.0

        errors = self._errors(mutate)
        self.assertTrue(any("0~1" in e for e in errors), errors)

    def test_empty_rounds(self):
        self.assertTrue(cv.validate_rounds([]))
        self.assertTrue(cv.validate_rounds(None))

    def test_unknown_stance_word(self):
        def mutate(rounds):
            rounds[0]["statements"][0]["stance"] = "再看看"

        errors = self._errors(mutate)
        self.assertTrue(any("认不出来" in e for e in errors), errors)

    def test_contract_text_is_present(self):
        """契约原文要能直接贴给 B，不是只存在于口头。"""
        self.assertIn("rounds[]", cv.ROUNDS_CONTRACT)
        self.assertIn("legacy_round_limit", cv.ROUNDS_CONTRACT)


class FixtureMatchesSchemaVersion(unittest.TestCase):
    """样例别被误改：轮数、角色数、收敛点都钉死。"""

    def test_shape(self):
        data = minutes()
        self.assertEqual(len(data["rounds"]), 3)
        self.assertEqual(len(data["rounds"][0]["statements"]), 4)
        self.assertEqual(copy.deepcopy(data)["rounds"][0]["conflicts"], ["CFL-001", "CFL-002"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
