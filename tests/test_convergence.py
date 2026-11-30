# -*- coding: utf-8 -*-
"""P3 讨论收敛判据单测（D｜判据层）。

七条用例，对应答辩时最容易被追问的七种情形：

1. 三轮才收敛：第 2 轮质询后 3:1，第 3 轮立场不动 → 判收敛、可进 P4；
2. 两轮就"全一致"→ **必须判继续**，这是假收敛（没人读过对方论点就复述初稿）；
3. 2:2 平票 → 判僵局，一致率 0.5 永远过不了 0.75，不会因为轮数到了就放行；
4. 第 3 轮有人反悔 → 翻转数 > 0，不判收敛；
5. 表面一致但本轮还新增冲突 → 不判收敛；
6. FI-07 假收敛：四个人立场都写"接受"、条款却各说各的（抄结论不抄依据）→ 靠条款重合度挡住；
7. 到 5 轮仍不收敛 → 交人，未收敛报告必须写清分歧方、卡住的冲突、每轮试过什么。

另测两条纪律：
8. 没有条款也没有相似度 → 标 unavailable 且判不收敛（算不出来不补，与 P5 四维打分同一口径）；
9. 认不出的立场不参与一致率，但记进 unavailable，不装作同意。

运行：python -m unittest tests.test_convergence -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from conflict_review import convergence as cv  # noqa: E402

AGENTS = ("A1", "A2", "A3", "A4")


def statements(stances: dict[str, str], clauses: dict[str, list[str]] | None = None) -> list[dict]:
    clauses = clauses or {}
    return [
        {"agent_id": agent, "stance": stances[agent], "clauses": clauses.get(agent, [])}
        for agent in stances
    ]


def rnd(index: int, stances: dict[str, str], *, clauses=None, conflicts=None, similarity=None) -> dict:
    return {
        "round_index": index,
        "statements": statements(stances, clauses),
        "conflicts": conflicts or [],
        "similarity": similarity,
    }


SHARED = ["CON-01", "CON-02"]          # 四个人都认的约束条款
SAME_CLAUSES = {a: SHARED for a in AGENTS}


class ConvergeAtThirdRound(unittest.TestCase):
    """用例 1：正常的"陈述 → 质询 → 稳定"三轮收敛。"""

    def setUp(self):
        self.rounds = [
            # 第 1 轮：各自表态，2:2
            rnd(1, {"A1": "接受", "A2": "反对", "A3": "修改后接受", "A4": "反对"},
                clauses={"A1": ["CON-01"], "A2": ["CON-09"], "A3": ["CON-01"], "A4": ["CON-09"]}),
            # 第 2 轮：质询后两人改口，但还在翻动
            rnd(2, {"A1": "接受", "A2": "修改后接受", "A3": "修改后接受", "A4": "修改后接受"},
                clauses=SAME_CLAUSES, similarity=0.88),
            # 第 3 轮：立场不再变
            rnd(3, {"A1": "接受", "A2": "修改后接受", "A3": "修改后接受", "A4": "修改后接受"},
                clauses=SAME_CLAUSES, similarity=0.91),
        ]

    def test_round1_not_converged(self):
        r1 = cv.judge_round(self.rounds[0])
        self.assertFalse(r1["converged"])
        self.assertIn("prev_round", " ".join(r1["unavailable"]))   # 第一轮没有可比对象

    def test_round2_flip_blocks(self):
        r2 = cv.judge_round(self.rounds[1], self.rounds[0])
        self.assertEqual(r2["flipped"], 2)          # A2 / A4 改口
        self.assertGreaterEqual(r2["agreement"], 0.75)
        self.assertFalse(r2["converged"])

    def test_round3_converges(self):
        r3 = cv.judge_round(self.rounds[2], self.rounds[1])
        self.assertTrue(r3["converged"])
        self.assertEqual(r3["flipped"], 0)
        self.assertEqual(r3["majority"], "revise")

    def test_decide_converge_at_round3(self):
        result = cv.evaluate(self.rounds)
        self.assertEqual(result["decision"]["decision"], cv.CONVERGE)
        self.assertEqual(result["decision"]["round_index"], 3)
        self.assertNotIn("report", result)          # 收敛了就不给未收敛报告
        self.assertEqual(len(result["curve"]), 3)


class FakeConvergenceInTwoRounds(unittest.TestCase):
    """用例 2：两轮就"全一致"，必须判继续——这是组长说的那种"假收敛"。"""

    def setUp(self):
        self.rounds = [
            rnd(1, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES),
            rnd(2, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES),
        ]

    def test_round2_converged_flag_true(self):
        r2 = cv.judge_round(self.rounds[1], self.rounds[0])
        self.assertTrue(r2["converged"])            # 单轮看它确实"像"收敛

    def test_decide_still_continue(self):
        result = cv.evaluate(self.rounds)
        self.assertEqual(result["decision"]["decision"], cv.CONTINUE)
        self.assertIn("下限", result["decision"]["reason"])
        self.assertIn("假收敛", result["decision"]["reason"])

    def test_even_three_identical_rounds_need_evidence(self):
        # 第 3 轮仍全一致 → 允许收敛（此时已满足下限，且条款有重合）
        result = cv.evaluate(self.rounds + [rnd(3, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES)])
        self.assertEqual(result["decision"]["decision"], cv.CONVERGE)


class TwoTwoTie(unittest.TestCase):
    """用例 3：2:2 是僵局，不是"分歧较小"。"""

    def test_deadlock(self):
        r = cv.judge_round(rnd(3, {"A1": "接受", "A2": "接受", "A3": "反对", "A4": "反对"},
                                clauses=SAME_CLAUSES))
        self.assertTrue(r["deadlock"])
        self.assertEqual(r["agreement"], 0.5)
        self.assertFalse(r["converged"])
        self.assertIn("僵局", r["reason"])

    def test_round_limit_does_not_rescue_tie(self):
        rounds = [rnd(i, {"A1": "接受", "A2": "接受", "A3": "反对", "A4": "反对"},
                      clauses=SAME_CLAUSES) for i in range(1, 4)]
        self.assertEqual(cv.evaluate(rounds)["decision"]["decision"], cv.CONTINUE)


class FlipAndNewConflict(unittest.TestCase):
    """用例 4 / 5：立场反悔、以及"表面一致但底下还挂着新冲突"。"""

    def test_flip_blocks_convergence(self):
        prev = rnd(2, {a: "修改后接受" for a in AGENTS}, clauses=SAME_CLAUSES)
        cur = rnd(3, {"A1": "修改后接受", "A2": "修改后接受", "A3": "修改后接受", "A4": "反对"},
                  clauses=SAME_CLAUSES)
        r = cv.judge_round(cur, prev)
        self.assertEqual(r["flipped"], 1)
        self.assertFalse(r["converged"])

    def test_new_conflict_blocks_convergence(self):
        prev = rnd(2, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES, conflicts=["CFL-001"])
        cur = rnd(3, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES,
                  conflicts=["CFL-001", "CFL-007"])
        r = cv.judge_round(cur, prev)
        self.assertEqual(r["new_conflicts"], ["CFL-007"])
        self.assertFalse(r["converged"])
        self.assertIn("CFL-007", r["reason"])


class FakeConvergenceFi07(unittest.TestCase):
    """用例 6（FI-07）：抄结论不抄依据——立场全一致、条款各说各的。"""

    def test_copy_paste_rejected_by_clause_overlap(self):
        cur = rnd(3, {a: "接受" for a in AGENTS},
                  clauses={"A1": ["CON-01"], "A2": ["CON-02"],
                           "A3": ["CON-03"], "A4": ["CON-04"]})
        prev = rnd(2, {a: "接受" for a in AGENTS},
                   clauses={"A1": ["CON-01"], "A2": ["CON-02"],
                            "A3": ["CON-03"], "A4": ["CON-04"]})
        r = cv.judge_round(cur, prev)
        self.assertEqual(r["agreement"], 1.0)
        self.assertEqual(r["flipped"], 0)
        self.assertEqual(r["clause_overlap"], 0.0)
        self.assertFalse(r["converged"])
        self.assertEqual(r["evidence"], "")
        self.assertIn("缺趋同证据", r["reason"])

    def test_similarity_alone_can_prove_evidence(self):
        # 条款缺失但发言相似度 ≥ 0.85：允许作为趋同证据（不补条款，只换一种证据）
        cur = rnd(3, {a: "接受" for a in AGENTS}, similarity=0.9)
        prev = rnd(2, {a: "接受" for a in AGENTS}, similarity=0.9)
        r = cv.judge_round(cur, prev)
        self.assertTrue(r["converged"])
        self.assertIn("similarity", r["evidence"])

    def test_same_shape_with_shared_clauses_does_converge(self):
        """同上三组数据，只把条款换成同一批 → 必须收敛。

        这是 FI-07 的对照组：没有它，"判据永远返回未收敛"也能让假收敛用例显示"检出"。
        一对用例一起看，才能说判据在**分辨**，而不是在拒绝。
        """
        rounds = [
            rnd(i, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES)
            for i in range(1, 4)
        ]
        fake = [
            rnd(i, {a: "接受" for a in AGENTS},
                clauses={"A1": ["CON-01"], "A2": ["CON-02"],
                         "A3": ["CON-03"], "A4": ["CON-04"]})
            for i in range(1, 4)
        ]
        judged = [cv.judge_round(rounds[0])]
        judged += [cv.judge_round(rounds[i], rounds[i - 1]) for i in (1, 2)]
        self.assertEqual(cv.decide(judged)["decision"], cv.CONVERGE)
        judged_fake = [cv.judge_round(fake[0])]
        judged_fake += [cv.judge_round(fake[i], fake[i - 1]) for i in (1, 2)]
        self.assertEqual(cv.decide(judged_fake)["decision"], cv.CONTINUE)


class EscalateAtLimit(unittest.TestCase):
    """用例 7：5 轮仍不收敛 → 交人，并给出可读的未收敛报告。"""

    def setUp(self):
        self.rounds = [
            rnd(i, {"A1": "接受", "A2": "接受", "A3": "反对", "A4": "反对"},
                clauses={"A1": SHARED, "A2": SHARED, "A3": ["CON-07"], "A4": ["CON-07"]},
                conflicts=["CFL-003"])
            for i in range(1, 6)
        ]

    def test_escalate(self):
        result = cv.evaluate(self.rounds)
        self.assertEqual(result["decision"]["decision"], cv.ESCALATE)
        self.assertIn("上限", result["decision"]["reason"])

    def test_report_is_actionable(self):
        report = cv.evaluate(self.rounds)["report"]
        self.assertEqual(report["stuck_issues"], ["CFL-003"])
        self.assertIn("接受", report["split"])
        self.assertIn("反对", report["split"])
        self.assertEqual(len(report["tried"]), 5)
        self.assertEqual(report["trend"], [0.5, 0.5, 0.5, 0.5, 0.5])


class NoEvidenceNoConvergence(unittest.TestCase):
    """用例 8 / 9：算不出来不补；认不出的立场不装作同意。"""

    def test_missing_evidence_is_not_filled(self):
        prev = rnd(2, {a: "接受" for a in AGENTS})
        cur = rnd(3, {a: "接受" for a in AGENTS})
        r = cv.judge_round(cur, prev)
        self.assertIsNone(r["clause_overlap"])
        self.assertIsNone(r["similarity"])
        self.assertFalse(r["converged"])
        self.assertTrue(any("clause_overlap" in x for x in r["unavailable"]))

    def test_unknown_stance_is_reported_not_counted(self):
        cur = {
            "round_index": 3,
            "statements": [
                {"agent_id": "A1", "stance": "接受", "clauses": SHARED},
                {"agent_id": "A2", "stance": "接受", "clauses": SHARED},
                {"agent_id": "A3", "stance": "接受", "clauses": SHARED},
                {"agent_id": "A4", "stance": "再看看吧", "clauses": SHARED},
            ],
        }
        prev = {**cur, "round_index": 2}
        r = cv.judge_round(cur, prev)
        self.assertNotIn("A4", r["stances"])
        self.assertTrue(any("stance:A4" in x for x in r["unavailable"]))
        # 4 人里只认了 3 人，一致率 1.0，但不能因此把 A4 算成同意
        self.assertEqual(r["agreement"], 1.0)
        self.assertNotIn("A4", r["agents"])


class ConfigurableLimits(unittest.TestCase):
    """轮次上下限可配，但换参数不换语义。"""

    def test_custom_min_rounds(self):
        rounds = [rnd(i, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES) for i in range(1, 4)]
        self.assertEqual(cv.evaluate(rounds)["decision"]["decision"], cv.CONVERGE)
        stricter = cv.evaluate(rounds, min_rounds=4)
        self.assertEqual(stricter["decision"]["decision"], cv.CONTINUE)

    def test_stance_synonyms(self):
        self.assertEqual(cv.canon_stance("接受"), cv.ACCEPT)
        self.assertEqual(cv.canon_stance("同意"), cv.ACCEPT)
        self.assertEqual(cv.canon_stance("accept_with_change"), cv.REVISE)
        self.assertEqual(cv.canon_stance("反对"), cv.REJECT)
        self.assertEqual(cv.canon_stance("再看看"), "")


class GateWiring(unittest.TestCase):
    """判据真的接进闸门了：gate_rule.yaml 引用的就是这两个函数。

    这一组不测"函数能不能算"，测"闸门会不会按算出来的结果放行 / 拦截"——
    否则判据写得再好，闸门还在看轮数，等于没改。
    """

    @staticmethod
    def env(minutes: dict | None = None, register: dict | None = None):
        from scheduler.gate_check import GateEnv

        arts = {}
        if minutes is not None:
            arts["discussion_minutes"] = {"data": minutes}
        if register is not None:
            arts["conflict_register"] = {"data": register}
        return GateEnv(artifacts=arts)

    def test_converged_advances(self):
        from scheduler.gate_check import discussion_converged

        rounds = [rnd(i, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES) for i in range(1, 4)]
        passed, detail = discussion_converged(
            self.env({"convergence": {"rounds": cv.evaluate(rounds)["rounds"]}},
                     {"open_count": 0}), {})
        self.assertTrue(passed)
        self.assertEqual(detail["basis"], "convergence")
        self.assertEqual(detail["rounds"], 3)

    def test_converged_but_open_conflict_blocks(self):
        from scheduler.gate_check import discussion_converged

        rounds = [rnd(i, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES) for i in range(1, 4)]
        passed, detail = discussion_converged(
            self.env({"convergence": {"rounds": cv.evaluate(rounds)["rounds"]}},
                     {"open_count": 1}), {})
        self.assertFalse(passed)
        self.assertIn("未决冲突", detail["reason"])

    def test_two_rounds_blocked_at_gate(self):
        from scheduler.gate_check import discussion_converged

        rounds = [rnd(i, {a: "接受" for a in AGENTS}, clauses=SAME_CLAUSES) for i in range(1, 3)]
        passed, detail = discussion_converged(
            self.env({"convergence": {"rounds": cv.evaluate(rounds)["rounds"]}},
                     {"open_count": 0}), {})
        self.assertFalse(passed)                 # 两轮一致不放行
        self.assertEqual(detail["decision"], cv.CONTINUE)

    def test_legacy_fallback_is_labeled(self):
        from scheduler.gate_check import discussion_converged

        passed, detail = discussion_converged(self.env({}, {"open_count": 0}), {})
        self.assertTrue(passed)                  # 兼容现状，不打破现有链路
        self.assertEqual(detail["basis"], "legacy_round_limit")
        self.assertIn("不能据此声称已收敛", detail["note"])

    def test_escalates_at_limit(self):
        from scheduler.gate_check import discussion_escalated

        rounds = [rnd(i, {"A1": "接受", "A2": "接受", "A3": "反对", "A4": "反对"},
                      clauses=SAME_CLAUSES, conflicts=["CFL-003"]) for i in range(1, 6)]
        passed, detail = discussion_escalated(
            self.env({"convergence": {"rounds": cv.evaluate(rounds)["rounds"]}}), {})
        self.assertTrue(passed)
        self.assertEqual(detail["report"]["stuck_issues"], ["CFL-003"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
