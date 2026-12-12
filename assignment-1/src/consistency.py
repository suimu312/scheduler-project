# -*- coding: utf-8 -*-
"""一致性打分：候选方案两两比对，给出可复核的分数。

口径（这是作业1 的核心判据，写在代码里方便当面算给人看）：
- 每个维度单独算相似度：目标（句子 Jaccard）、功能范围 / 约束 / 验收点 / 非目标
  （条目列表 Dice，逐条贪心匹配，阈值以下算没对上）；
- 单对方案得分 = 各维度得分按 facet_weights 加权；
- 本轮一致性得分 = 所有两两得分的算术平均（同时报最低的一对，防止「平均分够、有一对完全对立」被放过）；
- **双条件判定**：总分 ≥ consistency_threshold，**且功能范围这一维 ≥ features_floor**（默认 0.6）。
  为什么加后一条：约束、非目标、验收这些维度很容易写成一模一样的套话，
  三个方案功能范围完全不同、但都写着「优先最小可用版本」，加权分照样能到 0.65——
  那不是谈拢，那是套话对上了。功能范围谈不拢就不算收敛，这条不能被平均分掩盖。

模型只生成方案，不参与打分——分必须能复算。
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from schemas import FACETS, facet_lists
from textsim import jaccard, list_similarity


def pair_score(a: Dict[str, Any], b: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    weights: Dict[str, float] = cfg["facet_weights"]
    match_t = float(cfg.get("match_threshold", 0.45))
    fa, fb = facet_lists(a), facet_lists(b)
    facets: Dict[str, float] = {}
    detail: Dict[str, Any] = {}
    for facet in FACETS:
        items_a, items_b = fa.get(facet, []), fb.get(facet, [])
        if facet == "goal":
            score = jaccard(items_a[0], items_b[0]) if items_a and items_b else (
                1.0 if not items_a and not items_b else 0.0)
            facets[facet] = round(score, 4)
            detail[facet] = {"score": round(score, 4)}
            continue
        score, pairs, missing = list_similarity(items_a, items_b, match_t)
        facets[facet] = round(score, 4)
        detail[facet] = {
            "score": round(score, 4),
            "matched": len(pairs),
            "only_in_a": [items_a[i] for i in missing],
            "only_in_b": [items_b[j] for j in range(len(items_b)) if j not in {p[1] for p in pairs}],
        }
    total = sum(facets[f] * float(weights.get(f, 0)) for f in FACETS)
    weight_sum = sum(float(weights.get(f, 0)) for f in FACETS) or 1.0
    return {
        "a": a.get("solution_id"),
        "b": b.get("solution_id"),
        "score": round(total / weight_sum, 4),
        "facets": facets,
        "detail": detail,
    }


def score_round(solutions: Sequence[Dict[str, Any]], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """一轮里所有方案的一致性得分。n<2 时视为单方案，直接 1.0。"""
    pairs: List[Dict[str, Any]] = []
    n = len(solutions)
    matrix = [[1.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            result = pair_score(solutions[i], solutions[j], cfg)
            result["i"], result["j"] = i, j
            pairs.append(result)
            matrix[i][j] = matrix[j][i] = result["score"]

    if not pairs:
        return {
            "pairs": [], "matrix": matrix, "mean": 1.0, "min": 1.0,
            "facet_means": {f: 1.0 for f in FACETS},
            "threshold": float(cfg["consistency_threshold"]),
            "features_score": 1.0, "features_floor": float(cfg.get("features_floor", 0.6)),
            "consistent": True,
        }

    mean = round(sum(p["score"] for p in pairs) / len(pairs), 4)
    low = round(min(p["score"] for p in pairs), 4)
    facet_means = {
        f: round(sum(p["facets"][f] for p in pairs) / len(pairs), 4) for f in FACETS
    }
    threshold = float(cfg["consistency_threshold"])
    floor = float(cfg.get("features_floor", 0.6))
    features_ok = facet_means["features"] >= floor
    return {
        "pairs": pairs,
        "matrix": matrix,
        "mean": mean,
        "min": low,
        "facet_means": facet_means,
        "threshold": threshold,
        "features_score": facet_means["features"],
        "features_floor": floor,
        # 双条件：总分过线 + 功能范围过线。最低分只作报告，不参与判定
        "consistent": mean >= threshold and features_ok,
    }


def centroid(solutions: Sequence[Dict[str, Any]], cfg: Dict[str, Any]) -> int:
    """最「中间」的方案：与其他方案平均相似度最高者。未收敛时拿它当收敛稿。"""
    if len(solutions) <= 1:
        return 0
    best_idx, best_score = 0, -1.0
    for i in range(len(solutions)):
        total = 0.0
        for j in range(len(solutions)):
            if i == j:
                continue
            total += pair_score(solutions[i], solutions[j], cfg)["score"]
        avg = total / max(1, len(solutions) - 1)
        if avg > best_score:
            best_idx, best_score = i, avg
    return best_idx
