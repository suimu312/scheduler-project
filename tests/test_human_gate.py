# -*- coding: utf-8 -*-
"""人工闸门落点单测（A｜编排层）。

这个文件的存在理由：`resolve_after_decision` 此前**没有任何测试**，
而它把 `pending["to"]` 直接当阶段用 —— 四个 wait_human 闸门的规则一律写
`to: HUMAN_GATE`，于是 P3 上点「批准」会被送去 P6，P5 的批准也是 P6。
守卫信号触发的自环（`to == from`）更糟：P3 批准后原地重跑 P3，点一次跑一次。

用例对应四种停法：

1. `pending.to = HUMAN_GATE`（G_P3_HUMAN）→ 批准进 P4，不是 P6；
2. `pending.to == from == P3`（CONTROVERSIAL 自环，CFL-REAL 的真实停点）→ 批准进 P4；
3. P5 有三条出边（P6 / P4 回炉 / P3 回炉）→ 批准只走正向边 G_P5_P6；
4. P6 人工闸门 → P7；P7 批准 → 终态 BASELINE_FROZEN，不回 P3；
5. reject / abort / sign 的落点不受本次修改影响。

运行：python -m unittest tests.test_human_gate -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.scheduler.context import RunConfig, RunState  # noqa: E402
from src.scheduler.human_gate import (  # noqa: E402
    apply_human_decision,
    approve_target,
    resolve_after_decision,
)

GATE_REF = str(ROOT / "src" / "scheduler" / "gate_rule.yaml")


def config() -> RunConfig:
    return RunConfig(run_id="R-T", idea_text="人工闸门落点测试", gate_ref=GATE_REF)


def waiting(pending: dict, phase: str = "HUMAN_GATE") -> RunState:
    return RunState(run_id="R-T", phase=phase, status="waiting_human", pending=dict(pending))


def decide(state: RunState, action: str, reason: str = "已裁决") -> dict:
    apply_human_decision(state, action, reason=reason)
    return resolve_after_decision(state, config())


class ApproveLandingTest(unittest.TestCase):
    def test_p3_gate_lands_p4_not_p6(self):
        """G_P3_HUMAN 的 pending.to 是 HUMAN_GATE，不能拿它当阶段。"""
        state = waiting({"from": "P3", "to": "HUMAN_GATE", "gate_id": "G_P3_HUMAN"})
        effect = decide(state, "approve")
        self.assertEqual("P4", effect["phase"])
        self.assertEqual("P4", state.phase)
        self.assertEqual("P3", effect["blocked_from"])
        self.assertEqual("running", state.status)

    def test_p3_self_loop_lands_p4_not_p3(self):
        """守卫信号自环：CFL-REAL 就停在这里（pending 为 P3→P3）。"""
        state = waiting({"from": "P3", "to": "P3", "reason": "need_human"})
        effect = decide(state, "approve")
        self.assertEqual("P4", effect["phase"])
        self.assertNotEqual("P3", state.phase, "批准后不能原地重跑 P3")

    def test_p3_with_escalated_conflict_still_lands_p4(self):
        """冲突已挂起时，人批准的含义就是带着它继续，而不是回到 P3 再吵一遍。"""
        state = waiting({"from": "P3", "to": "HUMAN_GATE", "gate_id": "G_P3_CONV_HUMAN"})
        effect = decide(state, "approve", "2:2 平票，人工裁定按 A1 方案继续")
        self.assertEqual("P4", effect["phase"])

    def test_p5_forward_edge_only(self):
        """P5 还有 P5→P4、P5→P3 两条回炉边，批准不能走它们。"""
        state = waiting({"from": "P5", "to": "HUMAN_GATE", "gate_id": "G_P5_HUMAN"})
        effect = decide(state, "approve")
        self.assertEqual("P6", effect["phase"])
        self.assertNotIn(state.phase, ("P4", "P3"))

    def test_p6_lands_p7(self):
        state = waiting({"from": "P6", "to": "HUMAN_GATE", "gate_id": "G_P6_HUMAN"})
        self.assertEqual("P7", decide(state, "approve")["phase"])

    def test_p7_approve_freezes_baseline(self):
        """P7 已是最后一阶段：批准等于放行到终态，不能退回回炉边 P3。"""
        state = waiting({"from": "P7", "to": "HUMAN_GATE", "gate_id": "G_P7_REWORK"})
        effect = decide(state, "approve")
        self.assertEqual("BASELINE_FROZEN", effect["phase"])
        self.assertEqual("frozen", state.status)
        self.assertNotEqual("P3", state.phase)

    def test_unknown_blocked_phase_stays_put(self):
        """推不出前进边时留在原地，不要瞎跳一个不相干的阶段。"""
        state = waiting({"from": "HUMAN_GATE", "to": "HUMAN_GATE"})
        self.assertEqual("HUMAN_GATE", decide(state, "approve")["phase"])

    def test_no_pending_falls_back_to_current_phase(self):
        state = RunState(run_id="R-T", phase="HUMAN_GATE", status="waiting_human")
        self.assertEqual("HUMAN_GATE", decide(state, "approve")["phase"])


class OtherActionsTest(unittest.TestCase):
    def test_reject_returns_to_blocked_stage(self):
        state = waiting({"from": "P3", "to": "HUMAN_GATE", "gate_id": "G_P3_HUMAN"})
        effect = decide(state, "reject", "证据不足，退回补充")
        self.assertEqual("P3", effect["phase"])
        self.assertEqual("P3", effect["rework_order"]["to_phase"])
        self.assertIn("证据不足，退回补充", state.constraints)

    def test_abort_marks_aborted(self):
        state = waiting({"from": "P3", "to": "HUMAN_GATE"})
        decide(state, "abort", "不做了")
        self.assertEqual("ABORTED", state.phase)
        self.assertEqual("aborted", state.status)

    def test_sign_returns_to_p7(self):
        state = waiting({"from": "P7", "to": "HUMAN_GATE"})
        effect = decide(state, "sign", "确认单已签")
        self.assertEqual("P7", effect["phase"])
        self.assertEqual("running", effect["status"])


class ApproveTargetUnitTest(unittest.TestCase):
    """直接测落点函数：七个阶段的正向边都要能从规则表里读出来。"""

    def test_forward_edges(self):
        cfg = config()
        self.assertEqual("P2", approve_target("P1", cfg))
        self.assertEqual("P3", approve_target("P2", cfg))
        self.assertEqual("P4", approve_target("P3", cfg))
        self.assertEqual("P5", approve_target("P4", cfg))
        self.assertEqual("P6", approve_target("P5", cfg))
        self.assertEqual("P7", approve_target("P6", cfg))
        self.assertEqual("BASELINE_FROZEN", approve_target("P7", cfg))


if __name__ == "__main__":
    unittest.main(verbosity=2)
