# -*- coding: utf-8 -*-
"""产物结构定义与归一化。

三类对象，全部用 dict 表示（模型输出就是 JSON，转 dataclass 只是多一层出错概率）：
- Solution        候选方案：一个视角对同一堆零散需求给出的一版做法
- RequirementSpec 需求规格：收敛后唯一方案，条目按 EARS 写，带验收（设计图）
- DesignSpec      设计规格：需求规格翻译成可执行任务（施工图），最终按 contract.md 落盘

normalize_* 的职责是把「模型大概写对了但格式不齐」的输出整理成固定形状，
缺字段补空、类型错就修，修不了就抛 ValueError 让上层重问一次。
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List

FACETS = ("goal", "features", "constraints", "acceptance", "non_goals")
FACET_LABEL = {
    "goal": "目标",
    "features": "功能范围",
    "constraints": "约束",
    "acceptance": "验收点",
    "non_goals": "非目标",
}


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "；".join(_as_text(v) for v in value if _as_text(v))
    if isinstance(value, dict):
        return "；".join(f"{k}:{_as_text(v)}" for k, v in value.items() if _as_text(v))
    return str(value).strip()


def _as_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = re.split(r"[\n；;]+", value)
        return [p.strip(" -·*\t") for p in parts if p.strip(" -·*\t")]
    if isinstance(value, dict):
        return [_as_text(v) for v in value.values() if _as_text(v)]
    out: List[str] = []
    for item in value:
        text = _as_text(item)
        if text and text not in out:
            out.append(text)
    return out


def _as_items(value: Any) -> List[Any]:
    """取「一组对象」：列表原样返回，单个对象/字符串包成列表。

    注意与 _as_list 的区别：_as_list 把每项压成字符串（用于纯文本清单），
    这里保留原始结构，交给 normalize_task / normalize_feature 自己解析。
    """
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def normalize_feature(item: Any) -> Dict[str, str]:
    """功能点：允许 "借用登记" / {"title":..,"detail":..} / {"name":..} 三种写法。"""
    if isinstance(item, dict):
        title = _as_text(item.get("title") or item.get("name") or item.get("feature")
                        or item.get("功能") or "")
        detail = _as_text(item.get("detail") or item.get("description")
                          or item.get("desc") or item.get("说明") or "")
        fid = _as_text(item.get("id") or item.get("feature_id") or "")
        if not title and detail:
            title, detail = detail, ""
        return {"id": fid, "title": title, "detail": detail}
    text = _as_text(item)
    parts = re.split(r"[：:]", text, maxsplit=1)
    if len(parts) == 2:
        return {"id": "", "title": _as_text(parts[0]), "detail": _as_text(parts[1])}
    return {"id": "", "title": text, "detail": ""}


def normalize_solution(raw: Dict[str, Any], index: int, persona: str = "") -> Dict[str, Any]:
    """候选方案归一化。solution_id 缺失就按顺序补 S1/S2…"""
    if not isinstance(raw, dict):
        raise ValueError(f"候选方案 #{index} 不是 JSON 对象")
    features = [normalize_feature(f) for f in _as_items(raw.get("features"))]
    features = [f for f in features if f["title"]]
    for i, feat in enumerate(features, start=1):
        if not feat["id"]:
            feat["id"] = f"F{i}"
    if not features:
        raise ValueError(f"候选方案 #{index} 没有可用的功能点（features 为空）")
    return {
        "solution_id": _as_text(raw.get("solution_id") or raw.get("id") or f"S{index}"),
        "persona": _as_text(raw.get("persona") or raw.get("role") or persona or f"视角{index}"),
        "goal": _as_text(raw.get("goal") or raw.get("objective") or ""),
        "features": features,
        "constraints": _as_list(raw.get("constraints")),
        "non_goals": _as_list(raw.get("non_goals")),
        "acceptance": _as_list(raw.get("acceptance")),
        "open_questions": _as_list(raw.get("open_questions")),
    }


def facet_lists(solution: Dict[str, Any]) -> Dict[str, List[str]]:
    """把方案摊平成「每个维度一组可比条目」，打分与分歧聚类都用它。"""
    return {
        "goal": [solution.get("goal", "")] if solution.get("goal") else [],
        "features": [f"{f['title']} {f['detail']}".strip() for f in solution.get("features", [])],
        "constraints": list(solution.get("constraints", [])),
        "acceptance": list(solution.get("acceptance", [])),
        "non_goals": list(solution.get("non_goals", [])),
    }


def normalize_requirement(raw: Dict[str, Any]) -> Dict[str, Any]:
    """需求规格归一化：条目必须有 EARS 主句 + 至少一条验收。"""
    if not isinstance(raw, dict):
        raise ValueError("需求规格不是 JSON 对象")
    items: List[Dict[str, Any]] = []
    for i, item in enumerate(_as_items(raw.get("requirements")), start=1):
        if isinstance(item, dict):
            rid = _as_text(item.get("id") or f"R{i}")
            text = _as_text(item.get("ears") or item.get("text") or item.get("statement") or "")
            acceptance = _as_list(item.get("acceptance"))
            priority = _as_text(item.get("priority") or "must").lower()
            source = _as_text(item.get("source") or "")
            title = _as_text(item.get("title") or "")
        else:
            rid = f"R{i}"
            text = _as_text(item)
            acceptance, priority, source, title = [], "must", "", ""
        if not text:
            continue
        items.append({
            "id": rid,
            "title": title or text.split("，")[0][:24],
            "ears": text,
            "priority": priority if priority in ("must", "should", "could") else "must",
            "source": source,
            "acceptance": acceptance,
        })
    return {
        "spec_id": _as_text(raw.get("spec_id") or "REQ-001"),
        "title": _as_text(raw.get("title") or ""),
        "goal": _as_text(raw.get("goal") or ""),
        "background": _as_text(raw.get("background") or ""),
        "requirements": items,
        "constraints": _as_list(raw.get("constraints")),
        "non_goals": _as_list(raw.get("non_goals")),
        "open_items": _as_list(raw.get("open_items")),
        "open_questions": _as_list(raw.get("open_questions")),
        "status": _as_text(raw.get("status") or "converged"),
    }


def normalize_task(raw: Any, index: int) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"任务 #{index} 不是 JSON 对象")
    tid = _as_text(raw.get("task_id") or raw.get("id") or f"T{index}")
    name = _as_text(raw.get("name") or raw.get("title") or "")
    if not tid or not name:
        raise ValueError(f"任务 #{index} 缺 task_id 或 name")
    deps = _as_list(raw.get("depends_on"))
    return {
        "task_id": tid,
        "name": name,
        "depends_on": [d for d in deps if d and d != tid],
        "description": _as_text(raw.get("description") or raw.get("detail") or ""),
        "module": _as_text(raw.get("module") or ""),
        "kind": _as_text(raw.get("kind") or "code"),
        "requirement_refs": [r for r in _as_list(raw.get("requirement_refs") or raw.get("refs"))],
        "acceptance": _as_list(raw.get("acceptance")),
        "verification": _as_text(raw.get("verification") or ""),
        "effort": _as_text(raw.get("effort") or "M"),
    }


def normalize_design(raw: Dict[str, Any], requirement: Dict[str, Any]) -> Dict[str, Any]:
    """设计规格（含追踪信息的完整版）。对外落盘时再由 to_contract() 收敛成契约字段。"""
    if not isinstance(raw, dict):
        raise ValueError("设计规格不是 JSON 对象")
    tasks = [normalize_task(t, i) for i, t in enumerate(_as_items(raw.get("tasks")), start=1)]
    req_lines: List[str] = []
    for item in requirement.get("requirements", []):
        req_lines.append(f"{item['id']} {item['ears']}")
    return {
        "spec_id": _as_text(raw.get("spec_id") or "SPEC-001"),
        "title": _as_text(raw.get("title") or requirement.get("title") or ""),
        "goal": _as_text(raw.get("goal") or requirement.get("goal") or ""),
        "requirements": req_lines,
        "tasks": tasks,
        "acceptance": _as_list(raw.get("acceptance")) or [
            f"{t['task_id']} 通过：{t['verification'] or '自动化测试通过'}" for t in tasks
        ],
        "requirement_id": requirement.get("spec_id", ""),
        "milestones": _as_list(raw.get("milestones")),
    }


def dedupe(items: Iterable[str]) -> List[str]:
    out: List[str] = []
    for item in items:
        text = _as_text(item)
        if text and text not in out:
            out.append(text)
    return out
