"""人工交互协议（architecture §9.3 / §9.4）。

人只做两件事：提想法（P1）、做取舍（P7 / 挂起裁决）。
human 命令只写 human_decisions，必须再 resume 才继续，避免误触。
"""

from __future__ import annotations

from typing import Any

from .context import CONTROL_PHASES, RunConfig, RunState, now_iso

HUMAN_ACTIONS = ("approve", "reject", "comment", "sign", "adjudicate", "abort")

# 阶段在流程里的先后顺序（flow.yaml 的 stages 是线性 P1→P7，未经 flow_loader 也能判前后）
_STAGE_ORDER = ("P1", "P2", "P3", "P4", "P5", "P6", "P7")


def _next_stage(phase: str) -> str | None:
    if phase in _STAGE_ORDER:
        index = _STAGE_ORDER.index(phase)
        if index + 1 < len(_STAGE_ORDER):
            return _STAGE_ORDER[index + 1]
    return None


def approve_target(phase: str, config: RunConfig) -> str | None:
    """人工批准后的落点：这道闸门原本要放行到哪儿，就放行到哪儿。

    不能直接拿 pending["to"] 当落点，两种停法都会错：
      ① 四个 wait_human 闸门（G_P3_HUMAN / G_P3_CONV_HUMAN / G_P5_HUMAN / G_P6_HUMAN）
         的规则一律写 to: HUMAN_GATE —— 拿它当阶段会把 P3 的批准送去 P6；
      ② 守卫信号触发的 stop 是自环（to == from）—— 拿它当落点会让 P3 原地重跑。
    正向边在 gate_rule.yaml 里有可判别的特征：目标阶段比当前阶段靠后、priority 为 10。
    所以这里查规则表，不写死阶段映射。
    """
    gates = []
    try:
        from .gate_rule import load_rules

        gates = load_rules(config.gate_ref).gates_from(phase)
    except Exception:  # 规则表读不出来时退回直线顺序，批准不能因此把流程卡死
        return _next_stage(phase)

    if phase in _STAGE_ORDER:
        here = _STAGE_ORDER.index(phase)
        forward = [g for g in gates
                   if g.to_phase in _STAGE_ORDER and _STAGE_ORDER.index(g.to_phase) > here]
        if forward:
            return min(forward, key=lambda g: g.priority).to_phase

    # 已是最后一阶段（P7）：批准的含义是放行到终态，而不是退回回炉边
    terminal = [g for g in gates
                if g.to_phase in CONTROL_PHASES and g.to_phase != "HUMAN_GATE"]
    if terminal:
        return min(terminal, key=lambda g: g.priority).to_phase

    return _next_stage(phase)


def apply_human_decision(
    state: RunState,
    action: str,
    reason: str = "",
    payload_ref: str = "",
    by: str = "user",
    at_phase: str | None = None,
) -> dict[str, Any]:
    if action not in HUMAN_ACTIONS:
        raise ValueError(f"非法人工动作 {action}，允许：{HUMAN_ACTIONS}")
    decision = {
        "decision_id": f"HD-{len(state.human_decisions) + 1:03d}",
        "run_id": state.run_id,
        "at_phase": at_phase or state.phase,
        "action": action,
        "reason": reason,
        "payload_ref": payload_ref,
        "decided_by": by,
        "decided_at": now_iso(),
    }
    state.human_decisions.append(decision)
    if action == "reject" and reason:
        state.constraints.append(reason)
    return decision


def build_rework_order(
    state: RunState,
    reason: str,
    max_reworks: int,
    carry_over: list[str] | None = None,
) -> dict[str, Any]:
    """打回不是从头重来：带原因 + 已有方案 + 已有意见回 P3，原因作为新约束广播（§9.3）。"""
    return {
        "to_phase": "P3",
        "reason": reason,
        "carry_over": carry_over or ["solution_comparison", "review_sheet", "opinion_handling", "conflict_register"],
        "new_constraints": [reason] if reason else [],
        "rework_count": state.ledger.rework_count + 1,
        "max_reworks": max_reworks,
    }


def resolve_after_decision(state: RunState, config: RunConfig) -> dict[str, Any]:
    """把最近一次人工动作翻译成状态机动作（不直接跑，等 resume）。"""
    if not state.human_decisions:
        raise ValueError("没有可解析的人工动作")
    decision = state.human_decisions[-1]
    action = str(decision.get("action"))
    reason = str(decision.get("reason") or "")
    max_reworks = int(config.limit("max_reworks", 2))

    effect: dict[str, Any]
    if action == "abort":
        state.status = "aborted"
        state.phase = "ABORTED"
        state.termination_reason = "human_abort"
        effect = {"action": "abort", "phase": "ABORTED", "status": "aborted"}

    elif action == "sign":
        # 签署后回到 P7 再跑一次 F：由 F 冻结 baseline，随后 G_P7_BASELINE 放行
        state.status = "running"
        state.phase = "P7"
        effect = {"action": "sign", "phase": "P7", "status": "running"}

    elif action == "approve":
        # 批准 = 放行到这道闸门原本的目的地；pending.to 是 HUMAN_GATE 或自环，不能当阶段用。
        blocked = str((state.pending or {}).get("from") or "")
        target = approve_target(blocked, config) if blocked else None
        if not target or target == "HUMAN_GATE":
            # 推不出前进边时留在原地，让人从 pending 上看到到底卡在哪，而不是被送到不相干的阶段
            target = state.phase
        state.status = "frozen" if target == "BASELINE_FROZEN" else "running"
        state.phase = target
        effect = {"action": "approve", "phase": state.phase, "status": state.status,
                  "blocked_from": blocked, "landed_by": "forward_gate"}

    elif action == "reject":
        # 打回要不要回 P3、计数是否超限，由 G_P7_REWORK 判（§4.1 判定权在代码），
        # 这里只把人送回被阻塞的那个阶段，让闸门看到这条未被消费的人工动作。
        target = str((state.pending or {}).get("from") or "P7")
        state.status = "running"
        state.phase = target if target and target not in CONTROL_PHASES else "P7"
        effect = {
            "action": "reject",
            "phase": state.phase,
            "status": "running",
            "rework_order": build_rework_order(state, reason, max_reworks),
            "note": "由 G_P7_REWORK 判定回 P3 与计数",
        }

    elif action == "adjudicate":
        if reason and reason not in state.constraints:
            state.constraints.append(reason)
        state.status = "running"
        state.phase = "P3"
        effect = {"action": "adjudicate", "phase": "P3", "status": "running"}

    else:  # comment：只留痕，仍等人下一次动作
        state.status = "waiting_human"
        state.phase = "HUMAN_GATE"
        effect = {"action": "comment", "phase": "HUMAN_GATE", "status": "waiting_human"}

    state.touch()
    return effect
