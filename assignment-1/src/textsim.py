# -*- coding: utf-8 -*-
"""中文文本相似度：不引第三方分词库，用「ASCII 词 + 汉字二元组」做 token。

为什么不用向量 / 模型判定：
一致性得分要能被人当场复核——「0.62 是怎么来的」必须能指着逐维度数字讲清楚。
模型算分是黑盒，而且同一份输入两次跑出两个阈值边界的分数，演示时会翻车。
所以判分是纯确定性函数，模型只负责生成方案，不负责给自己打分。

分词规则：
- ASCII 片段按词切分，小写；
- 连续汉字取二元组（"借用登记" -> 借用,用登,登记），单字串保留单字；
- 去掉高频虚词二元组，避免"系统的""可以"这类噪声把分数抬高。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Sequence, Tuple

_ASCII_RE = re.compile(r"[a-z0-9_]+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")

# 明显不承载语义的二元组/词，参与计算只会稀释差异
_STOP = {
    "我们", "这个", "那个", "可以", "需要", "一个", "以及", "或者", "如果",
    "然后", "现在", "目前", "就是", "还是", "这样", "那样", "什么", "怎么",
    "应该", "能够", "进行", "通过", "对于", "关于", "不是", "没有", "已经",
    "系统", "功能", "需求", "用户", "首先", "其次", "另外", "同时",
}

# 单字层要去掉的虚字，避免「的/了/和」把任意两句话都连起来
_STOP_CHARS = set("的了和与及或是个这那有能被把为在对从到就都也很更最可以要会我你他它上下中内外时前后")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = text.replace("（", "(").replace("）", ")").replace("，", ",")
    return text.strip().lower()


def tokens(text: str) -> set[str]:
    """把一个短语拆成可比较的 token 集合（汉字二元组 + ASCII 词）。"""
    return _token_sets(text)[1]


def _token_sets(text: str) -> Tuple[set[str], set[str]]:
    """返回 (汉字单字集合, 二元组+ASCII 词集合)。

    两套都要：二元组区分力强但怕改写（「月报导出」对「月度借用报表导出」几乎不重叠），
    单字召回高但容易误配。所以相似度取两套的平均，兼顾两端。
    """
    text = normalize(text)
    chars: set[str] = set()
    grams: set[str] = set()
    for word in _ASCII_RE.findall(text):
        if len(word) > 1 or word.isdigit():
            grams.add(word)
    for run in _CJK_RE.findall(text):
        for ch in run:
            if ch not in _STOP_CHARS:
                chars.add(ch)
        if len(run) == 1:
            continue
        for i in range(len(run) - 1):
            bigram = run[i:i + 2]
            if bigram not in _STOP:
                grams.add(bigram)
    return chars, grams


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _contain(a: set[str], b: set[str]) -> float:
    """重叠系数：短的那边有多少被长的那边包含。改写/加词时比 Jaccard 稳。"""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def similarity(a: str | set[str], b: str | set[str]) -> float:
    """两段中文短语的相似度，取值 0-1，可复算。

    = 单字层 (Jaccard + 包含度)/2 与 二元组层 (Jaccard + 包含度)/2 的平均。
    「借用登记」对「设备借用登记」得 0.82；「权限分级」对「借用登记」得 0。
    """
    if isinstance(a, str) and isinstance(b, str):
        ca, ga = _token_sets(a)
        cb, gb = _token_sets(b)
    else:
        ca = ga = a if isinstance(a, set) else set()
        cb = gb = b if isinstance(b, set) else set()
    char_part = (_jaccard(ca, cb) + _contain(ca, cb)) / 2
    gram_part = (_jaccard(ga, gb) + _contain(ga, gb)) / 2
    return round((char_part + gram_part) / 2, 4)


def jaccard(a: str | set[str], b: str | set[str]) -> float:
    """保留旧接口：纯 Jaccard（给需要「严格」口径的地方用）。"""
    ta = tokens(a) if isinstance(a, str) else a
    tb = tokens(b) if isinstance(b, str) else b
    return round(_jaccard(ta, tb), 4)


def list_similarity(items_a: Sequence[str], items_b: Sequence[str],
                    match_threshold: float = 0.45) -> Tuple[float, List[Tuple[int, int]], List[int]]:
    """两个条目列表的相似度（Dice 口径）+ 匹配关系 + 未匹配下标。

    逐条贪心匹配：每条 a 找相似度最高且未被占用的 b，超过阈值算配对。
    得分 = 2*配对数 / (len(a)+len(b))，两边条目数差得多会给低分，
    这正是我们想要的——遗漏功能点必须体现在分数上。
    """
    a = [x for x in items_a if str(x).strip()]
    b = [x for x in items_b if str(x).strip()]
    if not a and not b:
        return 1.0, [], []
    if not a or not b:
        return 0.0, [], list(range(len(a)))
    used: set[int] = set()
    pairs: List[Tuple[int, int]] = []
    unmatched_a: List[int] = []
    for i, item in enumerate(a):
        best_score = 0.0
        best_j = -1
        for j, other in enumerate(b):
            if j in used:
                continue
            score = similarity(item, other)
            if score > best_score:
                best_score, best_j = score, j
        if best_j >= 0 and best_score >= match_threshold:
            used.add(best_j)
            pairs.append((i, best_j))
        else:
            unmatched_a.append(i)
    unmatched_b = [j for j in range(len(b)) if j not in used]
    score = 2 * len(pairs) / (len(a) + len(b))
    return score, pairs, unmatched_a


def cluster_items(grouped: Sequence[Sequence[str]],
                  match_threshold: float = 0.45) -> List[Dict]:
    """把多个方案的条目聚成「同一件事」的簇，用于分歧账本。

    返回每个簇：{text, members: {方案下标: 原文}, holders: [方案下标]}
    只在部分方案里出现的簇 = 分歧点；全部方案都有的簇 = 已达成的共识。
    """
    clusters: List[Dict] = []
    for idx, items in enumerate(grouped):
        for item in items:
            text = str(item).strip()
            if not text:
                continue
            best, best_score = None, 0.0
            for cluster in clusters:
                score = similarity(text, cluster["text"])
                if score > best_score:
                    best, best_score = cluster, score
            if best is not None and best_score >= match_threshold:
                if idx not in best["members"]:
                    best["members"][idx] = text
                    best["holders"].append(idx)
            else:
                clusters.append({"text": text, "members": {idx: text}, "holders": [idx]})
    return clusters
