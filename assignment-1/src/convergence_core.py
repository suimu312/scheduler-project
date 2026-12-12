# -*- coding: utf-8 -*-
"""收敛核心：只处理 dict，不依赖 models.py / dataclass。

给讨论层用的一轮收敛动作：把上一轮公认的 core 强制带进每个方案，
轮数用尽时把「只被 1 个方案选中的功能点」作为未决分歧交出去，
状态标 unconverged —— 不假装收敛，也不静默成功。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _features(solution: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [f for f in _list(solution.get("features")) if isinstance(f, dict)]


def _title(feature: Dict[str, Any]) -> str:
    return _text(feature.get("title") or feature.get("name"))


def minority_features(solutions: Sequence[Dict[str, Any]],
                      id_start: int = 1) -> List[Dict[str, Any]]:
    """只被 1 个方案选中的功能点 -> 未决分歧条目。

    返回值和 discuss.update_ledger 的账本条目同形，能直接并进 ledger。
    id_start 是账本里已有的最大编号 + 1：新条目接着 D 编号往下发，
    不要让同一张账本里混着 D1 和 M1 两套号。

    只该喂**同一轮**的方案。把历轮方案摊平再算，会把上一轮已被三个视角
    一致放弃的提议重新标成「未决」——实测抬阈值时报出 5 条假分歧，
    而那一轮三个方案其实完全相同。
    """
    holders: Dict[str, List[str]] = {}
    for solution in solutions:
        if not isinstance(solution, dict):
            continue
        sid = _text(solution.get("solution_id")) or "?"
        for feature in _features(solution):
            title = _title(feature)
            if title:
                holders.setdefault(title, []).append(sid)

    all_ids = [_text(s.get("solution_id")) or "?" for s in solutions if isinstance(s, dict)]
    rows: List[Dict[str, Any]] = []
    for title, owners in sorted(holders.items()):
        if len(set(owners)) != 1:
            continue
        rows.append({
            "id": f"D{id_start + len(rows)}",
            "facet": "features",
            "facet_label": "功能点",
            "topic": title,
            "holders": sorted(set(owners)),
            "missing_in": [sid for sid in all_ids if sid not in owners],
            "first_round": None,
            "status": "open",
            "reason": "轮数用尽时只被 1 个方案选中，需人工拍板",
        })
    return rows


def _one_solution(solution: Dict[str, Any], core: Sequence[str], index: int,
                  extras: Dict[str, Any]) -> Dict[str, Any]:
    original = _features(solution)
    existing = {_title(f) for f in original}
    features: List[Dict[str, Any]] = []
    for c in core:
        title = _text(c)
        if not title or title in existing or any(_title(f) == title for f in features):
            continue
        features.append({"id": f"C{len(features) + 1}", "title": title,
                         "detail": "上一轮全体认可的共识核心，必须保留"})
    # 原方案的功能点整体保留在后面：core 只是「补充进来的必选项」，
    # 不替换、不删减方案自己的判断。
    features.extend(dict(f) for f in original)
    return {
        "solution_id": _text(solution.get("solution_id")) or f"S{index}",
        "persona": _text(solution.get("persona")),
        "goal": _text(solution.get("goal")),
        "features": features,
        "constraints": list(_list(solution.get("constraints"))),
        "non_goals": list(_list(solution.get("non_goals"))),
        "acceptance": list(_list(solution.get("acceptance"))),
        "open_questions": list(_list(solution.get("open_questions"))),
        **extras,
    }


def converge(solutions: Sequence[Dict[str, Any]], core: Optional[Sequence[str]],
             round_no: int, cfg: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """一轮收敛：core 里的功能点必须出现在每个方案里；轮数用尽返回 unconverged。

    返回结构与 llm_planner.propose_solutions 一致（solution_id / persona /
    goal / features / constraints / non_goals / acceptance / open_questions），
    额外挂 mode / converged / open_disputes 供讨论层判定，不引入任何模型类。

    core 是**追加**到每个方案功能点前面的必选项，不是替换：方案原有的功能点
    整体保留。所以当 core 完全取自「本轮全体共有的功能点」时，本函数对方案
    的功能点是无操作的——这正是讨论层在末轮调它的用法，只借它的判定结果。

    cfg 里认两个键：max_rounds（判定轮数是否用尽）、dispute_id_start
    （新分歧的起始编号，接在账本已有 D 号后面）。
    """
    cfg = cfg or {}
    clean = [s for s in solutions if isinstance(s, dict)]
    core_titles = [_text(item) for item in _list(core) if _text(item)] if core is not None else []
    limit = int(cfg.get("max_rounds", 4))
    exhausted = int(round_no) >= limit
    disputes = minority_features(clean, int(cfg.get("dispute_id_start", 1))) if exhausted else []
    extras = {
        "mode": "unconverged" if exhausted else "discussion",
        "converged": False if exhausted else None,
        "open_disputes": disputes,
    }
    return [_one_solution(s, core_titles, i, extras) for i, s in enumerate(clean, start=1)]
