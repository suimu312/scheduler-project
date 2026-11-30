# -*- coding: utf-8 -*-
"""P3 群体讨论的收敛判据（D｜判据层）。

为什么要有这个文件
------------------
原来的做法是"轮到第 3 轮就放行"（`context.py: max_discussion_rounds = 3`，
`gate_rule.yaml: no_open_conflict, or_round_limit: 3`）。那是**到点下班**，不是**达成共识**：
四个人还 2:2 对着，只要轮数到了照样进 P4。

组长的要求是"不要规定死几轮，符合条件才收敛"，对应老师说的参考 AutoGen v0.2
`GroupChatManager` 组织评审会议、收敛到共识性决策。AutoGen 那边给的是两件事——
**谁下一个说**（`speaker_selection_method`）和**什么时候停**（`max_round` /
`is_termination_msg`），但它**没有**"共识"这个概念：`max_round` 数的是消息条数，
四个角色各说一次就是 4 条消息，写 `max_round=2` 只是"总共说两句"，不是"讨论两轮"。

所以"什么时候停"必须自己算。本模块就是这个算式：

    一轮讨论 = {每人立场, 每人条款, 本轮冲突, (可选)发言相似度}
    收敛 = 立场一致率 ≥ 3/4
         且 相邻两轮无立场翻转
         且 本轮无新增冲突
         且 至少一项"趋同证据"（条款重合度 ≥ 0.6 或 发言相似度 ≥ 0.85）

轮次只当兜底：**下限 3 轮、上限 5 轮**。少于 3 轮的"收敛"一律不算（那是假收敛：
第二轮之前没人读过对方的论点）；到 5 轮还不收敛就交人（`G_P3_HUMAN`），
输出未收敛报告，写清谁和谁不一致、卡在哪条、试过什么。

口径纪律（与 P5 四维打分同一条）
-------------------------------
**算不出来不补。** 没有条款、没有相似度，就标 `unavailable` 且判不收敛，
不许默认"差不多就是收敛"。宁可交人，不许把没谈拢写成谈拢。

本模块纯函数，不调模型、不计预算，可被 `gate_rule.py` 直接注册成闸门函数。
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Sequence

# ---------------------------------------------------------------- 阈值（可配置，但默认值写在这里）

MIN_ROUNDS = 3          # 下限：第一轮陈述、第二轮质询、第三轮立场才可能稳定
MAX_ROUNDS = 5          # 上限：到顶仍不收敛 → 交人，不再自动加轮
AGREEMENT_THRESHOLD = 0.75   # 4 人里至少 3 人同立场（3/4）
CLAUSE_JACCARD = 0.60        # 4 人约束条款两两重合度均值
SIMILARITY_THRESHOLD = 0.85  # 复用 ctx.limits["similarity_threshold"]

# ---------------------------------------------------------------- 立场枚举

ACCEPT = "accept"        # 接受
REVISE = "revise"        # 修改后接受
REJECT = "reject"        # 反对
STANCES = (ACCEPT, REVISE, REJECT)
STANCE_LABEL = {ACCEPT: "接受", REVISE: "修改后接受", REJECT: "反对"}

# 收敛决策三态，与闸门/状态机对接
CONTINUE = "continue"    # 继续下一轮
CONVERGE = "converge"    # 收敛，可进 P4
ESCALATE = "escalate"    # 交人（未收敛报告）

# ---------------------------------------------------------------- 字段归一


_STANCE_SYNONYMS = {
    "accept": ACCEPT, "accepted": ACCEPT, "agree": ACCEPT, "agree_with": ACCEPT,
    "接受": ACCEPT, "同意": ACCEPT, "采纳": ACCEPT, "赞成": ACCEPT,
    "revise": REVISE, "revised": REVISE, "accept_with_change": REVISE, "conditional": REVISE,
    "修改后接受": REVISE, "有条件接受": REVISE, "部分接受": REVISE, "需修改": REVISE,
    "reject": REJECT, "rejected": REJECT, "oppose": REJECT, "disagree": REJECT,
    "反对": REJECT, "不接受": REJECT, "否决": REJECT, "不赞同": REJECT,
}


def canon_stance(raw: Any) -> str:
    """把各种写法收敛成三态之一；认不出来的返回空串（交给调用方标 unavailable）。"""
    if raw is None:
        return ""
    key = str(raw).strip().lower().replace("-", "_").replace(" ", "_")
    return _STANCE_SYNONYMS.get(key, "")


def _as_list(raw: Any) -> list[str]:
    """条款 / 冲突 id 列表归一：接受 str、list、set，去空、去重、保序。"""
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    out: list[str] = []
    for item in raw:
        text = str(item).strip()
        if text and text not in out:
            out.append(text)
    return out


def _field(obj: Any, name: str, default: Any = None) -> Any:
    """同时吃 dataclass 与 dict。"""
    if isinstance(obj, dict):
        value = obj.get(name, default)
    else:
        value = getattr(obj, name, default)
    return default if value is None else value


def round_state(raw: Any) -> dict[str, Any]:
    """把一轮讨论归一成判据需要的形状。

    入参可以是 dict，也可以是 B 那边产出的对象；至少要有：
        round_index  int
        statements   [{agent_id, stance, clauses[]}]  —— 也可直接给 stances / clauses 两个映射
        conflicts    [CFL-001, ...]   本轮仍未解决的冲突 id
        similarity   float            可选，发言人两两相似度均值

    返回：
        {round_index, stances{agent: stance}, clauses{agent: [clause]},
         conflicts[], similarity, unknown[]}
    """
    round_index = int(_field(raw, "round_index", 1) or 1)

    stances: dict[str, str] = {}
    clauses: dict[str, list[str]] = {}
    unknown: list[str] = []

    for item in _as_iter(_field(raw, "statements", [])):
        agent = str(_field(item, "agent_id", "") or _field(item, "agent", "") or "").strip()
        if not agent:
            continue
        stance = canon_stance(_field(item, "stance", ""))
        if stance:
            stances[agent] = stance
        else:
            unknown.append(agent)          # 说了话但说不清立场 → 不参与一致率，但不装作同意
        clause = _as_list(_field(item, "clauses", None) or _field(item, "clause_refs", None))
        if clause:
            clauses[agent] = clause

    # 也接受直接给映射的写法（B 若已算好，就不必再包 statements）
    for agent, stance in (_field(raw, "stances", {}) or {}).items():
        canon = canon_stance(stance)
        if canon:
            stances[str(agent)] = canon
    for agent, clause in (_field(raw, "clauses", {}) or {}).items():
        merged = _as_list(clause)
        if merged:
            clauses[str(agent)] = merged

    similarity = _field(raw, "similarity", None)
    try:
        similarity = float(similarity) if similarity is not None else None
    except (TypeError, ValueError):
        similarity = None

    return {
        "round_index": round_index,
        "stances": stances,
        "clauses": clauses,
        "conflicts": _as_list(_field(raw, "conflicts", [])),
        "similarity": similarity,
        "unknown": unknown,
    }


def _as_iter(raw: Any) -> Iterable[Any]:
    if raw is None:
        return ()
    if isinstance(raw, dict):
        return (raw,)
    if isinstance(raw, (list, tuple, set)):
        return raw
    return (raw,)


# ---------------------------------------------------------------- 三个可复算指标


def agreement(stances: dict[str, str]) -> tuple[float | None, str, list[str]]:
    """立场一致率 = 最多的一档占比；同时给出多数立场与异议者。

    返回 (rate, majority, dissent)。有效立场少于 2 人时 rate 为 None（算不出来，不补）。
    """
    valid = {a: s for a, s in (stances or {}).items() if s in STANCES}
    if len(valid) < 2:
        return None, "", []
    counter = Counter(valid.values())
    majority, top = counter.most_common(1)[0]
    dissent = sorted(a for a, s in valid.items() if s != majority)
    return round(top / len(valid), 3), majority, dissent


def jaccard(left: Sequence[str], right: Sequence[str]) -> float:
    """两个条款集合的 Jaccard 相似度；任一为空返回 0.0（空集不算重合）。"""
    a, b = set(left or ()), set(right or ())
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def mean_pairwise_jaccard(clause_map: dict[str, list[str]]) -> float | None:
    """4 人条款两两重合度均值。不足 2 人有条款时返回 None（算不出来，不补）。"""
    agents = [a for a, c in (clause_map or {}).items() if c]
    if len(agents) < 2:
        return None
    pairs = 0
    total = 0.0
    for i, a in enumerate(agents):
        for b in agents[i + 1:]:
            total += jaccard(clause_map[a], clause_map[b])
            pairs += 1
    return round(total / pairs, 3) if pairs else None


def flipped_count(prev: dict[str, str], cur: dict[str, str]) -> int:
    """相邻两轮立场翻转的人数（只数两轮都有立场的人）。"""
    common = set(prev or {}) & set(cur or {})
    return sum(1 for a in common if prev[a] != cur[a])


# ---------------------------------------------------------------- 单轮判定


def judge_round(
    current: Any,
    previous: Any = None,
    *,
    agreement_threshold: float = AGREEMENT_THRESHOLD,
    clause_jaccard: float = CLAUSE_JACCARD,
    similarity_threshold: float = SIMILARITY_THRESHOLD,
) -> dict[str, Any]:
    """判一轮讨论是否已经收敛。

    收敛要求五项同时成立（缺证据就判不收敛，绝不默认通过）：
      1. 立场一致率 ≥ agreement_threshold
      2. 有上一轮可比，且翻转人数 = 0        —— 立场稳定，不是刚被说服又反悔
      3. 本轮新增冲突 = 0                    —— 没有一边说一致、一边还挂着没解决的冲突
      4. 条款重合度 ≥ clause_jaccard  或  相似度 ≥ similarity_threshold
                                             —— 挡住"四个人抄同一句话"的假趋同
      5. 有效立场 ≥ 2 人

    返回的 dict 直接就是 `discussion_minutes.rounds[]` 的一项。
    """
    cur = round_state(current)
    prev = round_state(previous) if previous is not None else None

    rate, majority, dissent = agreement(cur["stances"])
    overlap = mean_pairwise_jaccard(cur["clauses"])
    similarity = cur["similarity"]

    if prev is None:
        flipped = None
    else:
        flipped = flipped_count(prev["stances"], cur["stances"])

    prev_conflicts = set(prev["conflicts"]) if prev else set()
    new_conflicts = [c for c in cur["conflicts"] if c not in prev_conflicts]

    # 趋同证据：条款重合度与发言相似度任一成立即可，都没有就判"证据缺失"
    if overlap is not None and overlap >= clause_jaccard:
        evidence = f"clause_overlap={overlap}"
    elif similarity is not None and similarity >= similarity_threshold:
        evidence = f"similarity={similarity}"
    else:
        evidence = ""

    unavailable: list[str] = []
    if rate is None:
        unavailable.append("agreement（有效立场不足 2 人）")
    if prev is None:
        unavailable.append("prev_round（第一轮没有可比对象）")
    if overlap is None:
        unavailable.append("clause_overlap（有条款的人不足 2 人）")
    if similarity is None:
        unavailable.append("similarity（本轮没算发言相似度）")
    for agent in cur["unknown"]:
        unavailable.append(f"stance:{agent}（发言里没有可识别的立场）")

    checks = {
        "agreement": bool(rate is not None and rate >= agreement_threshold),
        "stable": bool(flipped == 0),
        "no_new_conflict": not new_conflicts,
        "convergent_evidence": bool(evidence),
    }
    converged = all(checks.values())

    # 2:2 平票不是"分歧较小"，是僵局，单独标出来给未收敛报告用
    deadlock = bool(rate is not None and rate == 0.5 and len(cur["stances"]) >= 4)

    if converged:
        reason = "一致率 %.0f%%、无翻转、无新增冲突，%s" % (rate * 100, evidence)
    elif deadlock:
        reason = "2:2 平票，属僵局不属趋同；异议方：%s" % "、".join(dissent)
    elif flipped:
        reason = "%d 人立场翻转，未稳定" % flipped
    elif new_conflicts:
        reason = "本轮新增 %d 条冲突：%s" % (len(new_conflicts), "、".join(new_conflicts))
    elif rate is not None and rate < agreement_threshold:
        reason = "一致率 %.0f%% 未达 %.0f%%；异议方：%s" % (
            rate * 100, agreement_threshold * 100, "、".join(dissent) or "—")
    else:
        reason = "缺趋同证据（条款重合度与发言相似度都不足），不判收敛"

    return {
        "round_index": cur["round_index"],
        "agents": sorted(cur["stances"]),
        "stances": cur["stances"],
        "agreement": rate,
        "majority": majority,
        "dissent": dissent,
        "flipped": flipped,
        "conflicts": cur["conflicts"],
        "new_conflicts": new_conflicts,
        "clause_overlap": overlap,
        "similarity": similarity,
        "checks": checks,
        "converged": converged,
        "deadlock": deadlock,
        "evidence": evidence,
        "unavailable": unavailable,
        "reason": reason,
    }


# ---------------------------------------------------------------- 轮次决策


def decide(
    rounds: Sequence[dict[str, Any]],
    *,
    min_rounds: int = MIN_ROUNDS,
    max_rounds: int = MAX_ROUNDS,
) -> dict[str, Any]:
    """根据已有各轮报告，决定继续 / 收敛 / 交人。

    顺序不能换：**先判轮次下限，再判收敛**。两轮就"完全一致"的，一律退回继续——
    第二轮之前没人读过对方论点，那种一致多半是各自复述自己的初稿。
    """
    rounds = list(rounds or [])
    count = len(rounds)
    if not rounds:
        return {"decision": CONTINUE, "round_index": 0, "reason": "尚未开始讨论",
                "next_round": 1}

    last = rounds[-1]
    idx = int(last.get("round_index", count))

    if count < min_rounds:
        why = "第 %d 轮未到下限 %d 轮" % (idx, min_rounds)
        if last.get("converged"):
            why += "；本轮虽已趋同，但两轮内的趋同按假收敛处理"
        return {"decision": CONTINUE, "round_index": idx, "reason": why,
                "next_round": idx + 1}

    if last.get("converged"):
        return {"decision": CONVERGE, "round_index": idx,
                "reason": last.get("reason", "已收敛"), "next_round": None}

    if count >= max_rounds:
        return {"decision": ESCALATE, "round_index": idx,
                "reason": "已到上限 %d 轮仍未收敛，转人工裁决" % max_rounds,
                "next_round": None}

    return {"decision": CONTINUE, "round_index": idx,
            "reason": last.get("reason", "未收敛"), "next_round": idx + 1}


def unconverged_report(rounds: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """未收敛报告：交人时要说清"卡在哪、谁和谁不一致、试过什么"。

    没有这三段，人就只能从头读聊天记录——那等于没做观测。
    """
    rounds = list(rounds or [])
    if not rounds:
        return {"stuck_issues": [], "split": {}, "tried": [], "trend": []}

    last = rounds[-1]
    stances = last.get("stances") or {}
    # 按立场分组，直接给出"谁站哪边"
    split: dict[str, list[str]] = {}
    for agent, stance in stances.items():
        split.setdefault(stance, []).append(agent)

    tried = [
        {
            "round": r.get("round_index"),
            "agreement": r.get("agreement"),
            "flipped": r.get("flipped"),
            "new_conflicts": r.get("new_conflicts"),
            "reason": r.get("reason"),
        }
        for r in rounds
    ]

    trend = [r.get("agreement") for r in rounds]

    return {
        # 一直没消掉的冲突 + 最后一轮新增的，就是真正卡住的东西
        "stuck_issues": sorted(set(last.get("conflicts") or [])),
        "split": {STANCE_LABEL.get(k, k): sorted(v) for k, v in split.items()},
        "dissent": last.get("dissent") or [],
        "tried": tried,
        "trend": trend,
        "note": "一致率按轮次趋势见 trend；still_open 即最后一轮仍挂着的冲突",
    }


def convergence_curve(rounds: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """给可视化的收敛曲线：每轮一个点，够 E 直接画折线。"""
    return [
        {
            "round": r.get("round_index"),
            "agreement": r.get("agreement"),
            "clause_overlap": r.get("clause_overlap"),
            "flipped": r.get("flipped"),
            "converged": bool(r.get("converged")),
        }
        for r in rounds or []
    ]


def evaluate(
    rounds: Sequence[Any],
    *,
    min_rounds: int = MIN_ROUNDS,
    max_rounds: int = MAX_ROUNDS,
) -> dict[str, Any]:
    """一把梭：逐轮判 + 出决策 + 出曲线，直接写进 discussion_minutes。

    入参是最原始的各轮记录（每项同 `round_state` 的入参），顺序即讨论顺序。
    返回：
        {rounds[], decision, curve[], report?, limits{}}
    其中 `report` 只在 escalate 时给（未收敛报告），continue 时不给，避免调用方误用。
    """
    judged: list[dict[str, Any]] = []
    prev_raw = None
    for raw in rounds or []:
        judged.append(judge_round(raw, prev_raw))
        prev_raw = raw

    verdict = decide(judged, min_rounds=min_rounds, max_rounds=max_rounds)
    out: dict[str, Any] = {
        "rounds": judged,
        "decision": verdict,
        "curve": convergence_curve(judged),
        "limits": {"min_rounds": min_rounds, "max_rounds": max_rounds},
    }
    if verdict["decision"] == ESCALATE:
        out["report"] = unconverged_report(judged)
    return out


# ---------------------------------------------------------------- 契约校验（给 B 用）

ROUNDS_CONTRACT = """\
discussion_minutes.rounds[] 的字段契约（B 产出，D 判）：

  rounds[]                     每轮一条，按时间顺序，round_index 从 1 递增
    round_index   int          必填，>=1，且严格递增
    statements[]  list         必填，本轮各角色的发言
      agent_id    str          必填，A1..A6 之一（同一轮不重复）
      stance      str          必填，accept / revise / reject（也认 接受/修改后接受/反对）
      clauses     list[str]    建议填：本轮坚持的约束条款 id（CON-*），用来算重合度
    conflicts     list[str]    必填，本轮结束时仍未解决的冲突 id（CFL-*）；没有就给 []
    similarity    float        可选，本轮发言两两相似度均值（0~1）

只给 statements 不给 rounds[] 时，闸门退回旧规则并标 basis=legacy_round_limit——
不会报错，但也不算收敛。
"""


def validate_rounds(rounds: Any) -> list[str]:
    """校验 rounds[] 是否满足契约，返回错误列表（空 = 通过）。

    只查"能不能判"，不查"结论对不对"：结论由 `evaluate` 算。
    报错要能被 B 直接照着改，所以每条都写清第几轮、缺哪个字段。
    """
    errors: list[str] = []
    if not isinstance(rounds, list) or not rounds:
        return ["rounds[] 不存在或为空：discussion_minutes 需要逐轮记录才判得了收敛"]

    last_index = 0
    for pos, raw in enumerate(rounds, start=1):
        where = f"rounds[{pos - 1}]"
        if not isinstance(raw, dict):
            errors.append(f"{where}: 必须是对象，实际是 {type(raw).__name__}")
            continue

        index = raw.get("round_index")
        if not isinstance(index, int) or index < 1:
            errors.append(f"{where}: round_index 必须是 >=1 的整数，实际是 {index!r}")
        elif index <= last_index:
            errors.append(f"{where}: round_index 必须递增（上一条是 {last_index}，这条是 {index}）")
        else:
            last_index = index

        statements = raw.get("statements")
        if not isinstance(statements, list) or not statements:
            errors.append(f"{where}: statements 不能为空（本轮谁说了什么）")
            statements = []

        seen_agents: set[str] = set()
        for si, stmt in enumerate(statements):
            if not isinstance(stmt, dict):
                errors.append(f"{where}.statements[{si}]: 必须是对象")
                continue
            agent = str(stmt.get("agent_id") or "").strip()
            if not agent:
                errors.append(f"{where}.statements[{si}]: 缺 agent_id")
            elif agent in seen_agents:
                errors.append(f"{where}.statements[{si}]: agent_id {agent} 在同一轮重复")
            else:
                seen_agents.add(agent)

            if not canon_stance(stmt.get("stance")):
                errors.append(
                    f"{where}.statements[{si}]: stance 认不出来（{stmt.get('stance')!r}），"
                    "只能是 accept/revise/reject 或 接受/修改后接受/反对"
                )

            clauses = stmt.get("clauses")
            if clauses is not None and not isinstance(clauses, (list, tuple)):
                errors.append(f"{where}.statements[{si}]: clauses 必须是列表")

        conflicts = raw.get("conflicts", [])
        if conflicts is not None and not isinstance(conflicts, (list, tuple)):
            errors.append(f"{where}: conflicts 必须是列表（没有就写 []）")

        similarity = raw.get("similarity")
        if similarity is not None:
            try:
                value = float(similarity)
                if not 0.0 <= value <= 1.0:
                    errors.append(f"{where}: similarity 必须在 0~1 之间，实际是 {value}")
            except (TypeError, ValueError):
                errors.append(f"{where}: similarity 不是数字（{similarity!r}）")

    return errors
