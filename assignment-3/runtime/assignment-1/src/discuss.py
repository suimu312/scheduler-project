# -*- coding: utf-8 -*-
"""多轮讨论与收敛：把「几个方案对不对得上」变成一条有时序的账。

一轮 = 生成一批候选方案 → 两两算一致性 → 提取分歧账本 → 判定
判定为一致（得分 ≥ 阈值）就收敛；不一致就把这批方案连同分歧账本
整体作为下一轮输入（规范 3.2 第 3 步），直到收敛或用完轮数。

分歧账本（D1/D2…）是这一层最值钱的东西：
- 每条分歧点记「谁有、谁没有、第几轮提出、哪一轮关掉」；
- 下一轮的提示词直接拿着这张账本要方案方逐条表态，多轮讨论才不是「再生成一遍」；
- 账本本身落盘（discussion-history.json），评审和作业3 都按它解释「为什么这轮没过」。

用完轮数还没收敛，不静默成功：挑最中间的方案当收敛稿，状态标 unconverged，
把还没关掉的分歧点原样交出去（规范 3.3）。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import consistency
import convergence_core
from schemas import FACET_LABEL, FACETS, facet_lists
from textsim import cluster_items, similarity

# 进账本的分歧面：只收「人能拍板」的项。
# 验收点的差异多半是功能差异的后果，逐条列出来只会把账本灌成噪声，
# 但它仍然参与一致性打分（份额不小），所以不会漏掉。
DISPUTE_FACETS = ("features", "constraints", "non_goals")


def update_ledger(solutions: Sequence[Dict[str, Any]], cfg: Dict[str, Any],
                  round_no: int, prev_ledger: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """根据本轮候选方案刷新分歧账本。

    - 本轮全体都有的条目 → 不是分歧（若上轮是未决，这里记 closed）；
    - 只有部分方案有的条目 → 未决，沿用上轮的 D 编号（文本相似度匹配），否则发新号；
    - 上轮未决、这轮所有方案里都不再出现 → 记 dropped（被放弃，也是结论，要留痕）。
    """
    n = len(solutions)
    match_t = float(cfg.get("match_threshold", 0.45))
    prev_open = [d for d in prev_ledger if d.get("status") == "open"]
    used_prev: set[str] = set()
    next_id = 1 + max([int(str(d["id"]).lstrip("D")) for d in prev_ledger
                       if str(d["id"]).lstrip("D").isdigit()] or [0])
    ledger: List[Dict[str, Any]] = []

    for facet in DISPUTE_FACETS:
        groups = [facet_lists(sol).get(facet, []) for sol in solutions]
        for cluster in cluster_items(groups, match_t):
            holders = sorted(cluster["holders"])
            text = cluster["text"]
            best, best_score = None, 0.0
            for item in prev_open:
                if item["id"] in used_prev or item.get("facet") != facet:
                    continue
                score = similarity(text, item.get("topic", ""))
                if score > best_score:
                    best, best_score = item, score
            matched = best if best_score >= 0.55 else None
            if matched:
                used_prev.add(matched["id"])

            all_have = len(holders) >= n
            if all_have:
                if matched:
                    ledger.append({
                        **matched,
                        "topic": matched.get("topic") or text,
                        "status": "closed",
                        "closed_round": round_no,
                    })
                continue

            did = matched["id"] if matched else f"D{next_id}"
            if not matched:
                next_id += 1
            ledger.append({
                "id": did,
                "facet": facet,
                "facet_label": FACET_LABEL[facet],
                "topic": text,
                "holders": [solutions[i]["solution_id"] for i in holders],
                "missing_in": [solutions[i]["solution_id"] for i in range(n) if i not in holders],
                "first_round": matched.get("first_round", round_no) if matched else round_no,
                "status": "open",
                "round_seen": round_no,
            })

    for item in prev_open:
        if item["id"] in used_prev:
            continue
        ledger.append({**item, "status": "dropped", "closed_round": round_no,
                       "note": "本轮所有方案都不再提这一条，按放弃处理，留痕备查"})
    return ledger


def open_disputes(ledger: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [d for d in ledger if d.get("status") == "open"]


def _titles(solution: Dict[str, Any]) -> List[str]:
    return [str(f.get("title") or "").strip()
            for f in solution.get("features") or [] if isinstance(f, dict)]


def common_features(solutions: Sequence[Dict[str, Any]]) -> List[str]:
    """本轮**所有**方案都有的功能点——这就是这一轮的共识核心。

    按第一个方案里的顺序返回，保证同一批方案每次算出来的顺序一样。
    """
    if not solutions:
        return []
    others = [set(_titles(s)) for s in solutions[1:]]
    return [t for t in _titles(solutions[0])
            if t and all(t in o for o in others)]


def next_dispute_no(ledger: Sequence[Dict[str, Any]]) -> int:
    """账本里下一个可用的 D 编号，让新分歧接着已有 D 号往下发。"""
    used = [int(str(d.get("id", "")).lstrip("D"))
            for d in ledger if str(d.get("id", "")).lstrip("D").isdigit()]
    return max(used or [0]) + 1


def run_discussion(planner: Any, raw_input: Dict[str, Any], cfg: Dict[str, Any],
                   events: Any, max_rounds: Optional[int] = None) -> Dict[str, Any]:
    """跑完整个「生成 → 比对 → 讨论」循环，返回可落盘的完整记录。"""
    limit = int(max_rounds if max_rounds is not None else cfg["max_rounds"])
    ledger: List[Dict[str, Any]] = []
    rounds: List[Dict[str, Any]] = []
    previous: Optional[List[Dict[str, Any]]] = None
    status = "unconverged"
    chosen: Optional[Dict[str, Any]] = None

    for round_no in range(1, limit + 1):
        events.log("discussion", f"round-{round_no}", "开始讨论轮次",
                   f"开始第 {round_no} 轮" + ("，上一轮一致性不足" if round_no > 1 else ""),
                   model_called=False, extra={"round": round_no, "round_status": "started"})
        ctx = None
        draft = None
        if round_no > 1:
            # 第二轮起先由「主持人」把上一轮方案 + 分歧账本蒸馏成一份合并稿，
            # 三个视角改成对合并稿做 review（接受/修改），避免各写各的永远对不上。
            if hasattr(planner, "moderate"):
                events.log("discussion", f"moderator-{round_no}", "准备蒸馏合并稿",
                           f"合并第 {round_no - 1} 轮方案与分歧账本（模型调用中，请稍候）",
                           model_called=False,
                           extra={"round": round_no, "round_status": "moderating"})
                draft = planner.moderate(previous or [], open_disputes(ledger), raw_input)
                if draft:
                    events.log("discussion", f"moderator-{round_no}", "蒸馏合并稿",
                               f"{len(draft.get('features', []))} 个功能点，"
                               f"裁决 {len(draft.get('decisions', [])) or 0} 条分歧",
                               model_called=planner.is_live, extra={"round": round_no, "draft": draft})
            ctx = {
                "round": round_no,
                "previous_solutions": previous or [],
                "disputes": open_disputes(ledger),
                "resolved": [d for d in ledger if d.get("status") == "closed"],
                "draft": draft,
            }
        emitted_objects: set[int] = set()

        def record_solution(sol: Dict[str, Any]) -> None:
            events.log("proposal", f"{sol['solution_id']}({sol['persona']})",
                       "生成候选方案",
                       f"{len(sol['features'])} 个功能点，" +
                       "、".join(f["title"] for f in sol["features"]),
                       model_called=planner.is_live,
                       extra={"round": round_no, "solution": sol})
            emitted_objects.add(id(sol))

        if getattr(planner, "supports_solution_callback", False):
            solutions = planner.propose_solutions(raw_input, ctx, on_solution=record_solution)
        else:
            solutions = planner.propose_solutions(raw_input, ctx)
        if not solutions:
            raise RuntimeError(f"第 {round_no} 轮没有产出任何候选方案")
        for sol in solutions:
            if id(sol) not in emitted_objects:
                record_solution(sol)

        score = consistency.score_round(solutions, cfg)
        ledger = update_ledger(solutions, cfg, round_no, ledger)
        opened = [d["id"] for d in ledger if d.get("status") == "open"]
        closed = [d["id"] for d in ledger if d.get("status") == "closed" and d.get("round_seen") != round_no]

        events.log("discussion", f"round-{round_no}", "一致性比对",
                   f"均值 {score['mean']:.2f}（阈值 {score['threshold']:.2f}），"
                   f"功能范围 {score['features_score']:.2f}（下限 {score['features_floor']:.2f}），"
                   f"最低一对 {score['min']:.2f}，未决分歧 {len(opened)} 条",
                   model_called=False, extra={"round": round_no, "consistency": score,
                       "decision": "converged" if score["consistent"] else
                                   ("unconverged" if round_no >= limit else "continue")})
        for dispute in ledger:
            if dispute.get("status") == "closed" and dispute.get("closed_round") == round_no:
                events.log("discussion", dispute["id"], "分歧点关闭",
                           f"「{dispute['topic']}」本轮全部方案已一致", model_called=False)
            elif dispute.get("status") == "open" and dispute.get("round_seen") == round_no:
                events.log("discussion", dispute["id"], "分歧点提出",
                           f"「{dispute['topic']}」只有 {'/'.join(dispute['holders'])} 提到，"
                           f"缺 {'/'.join(dispute['missing_in'])}", model_called=False)

        rounds.append({
            "round": round_no,
            "solutions": solutions,
            "draft": draft,
            "consistency": score,
            "open_disputes": opened,
            "closed_this_round": closed,
            "decision": "converged" if score["consistent"] else "continue",
        })

        if score["consistent"]:
            status = "converged"
            chosen = solutions[consistency.centroid(solutions, cfg)]
            events.log("discussion", "judge", "判定收敛",
                       f"第 {round_no} 轮一致性 {score['mean']:.2f} ≥ 阈值 "
                       f"{score['threshold']:.2f}，取最中间方案 {chosen['solution_id']}",
                       model_called=False)
            break

        if round_no >= limit:
            status = "unconverged"
            # 「轮数用尽」的判定交给 convergence_core：core 取本轮全体共有的功能点，
            # 所以它对方案功能点是无操作的，这里只借它的判定与单点分歧，
            # 免得这套逻辑在两处各写一遍。
            judge = convergence_core.converge(
                solutions, common_features(solutions), round_no,
                {**cfg, "max_rounds": limit,
                 "dispute_id_start": next_dispute_no(ledger)})
            chosen = judge[consistency.centroid(solutions, cfg)] if judge \
                else solutions[consistency.centroid(solutions, cfg)]
            # 只喂本轮方案。历轮摊平会把上一轮三个视角已一致放弃的提议
            # 重新标成「未决」——实测抬阈值时报出 5 条假分歧，而那一轮方案其实完全相同。
            known = {d["id"] for d in ledger}
            for item in chosen.get("open_disputes") or []:
                if item["id"] not in known:
                    ledger.append(item)
                    known.add(item["id"])
            opened = [d["id"] for d in ledger if d.get("status") == "open"]
            rounds[-1]["open_disputes"] = opened
            events.log("discussion", "judge", "判定未收敛",
                       f"已到最大轮数 {limit}，一致性仍只有 {score['mean']:.2f}；"
                       f"输出最中间方案 {chosen['solution_id']}，未决分歧 "
                       f"{len(opened)} 条交人工", model_called=False)
            break

        previous = solutions

    return {
        "status": status,
        "rounds": rounds,
        "final_solution": chosen,
        "ledger": ledger,
        "open_disputes": open_disputes(ledger),
        "final_consistency": rounds[-1]["consistency"] if rounds else None,
        "config": {
            "consistency_threshold": cfg["consistency_threshold"],
            "candidate_count": cfg["candidate_count"],
            "max_rounds": limit,
            "facet_weights": cfg["facet_weights"],
            "match_threshold": cfg.get("match_threshold"),
        },
    }
