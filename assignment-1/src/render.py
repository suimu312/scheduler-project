# -*- coding: utf-8 -*-
"""Markdown 渲染统一入口。

规格 dict 和 trace 都可能缺字段，甚至整个为 None：渲染只负责把已有的信息
摆成人能看的表，缺什么就空着，不因为展示数据把流水线弄失败。
pipeline.py 里原来的 to_markdown 仍保留在 requirement.py / design.py，作为回退。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import design as design_mod


def _dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _cell(value: Any) -> str:
    """表格单元格里的竖线会破坏 Markdown 表格，统一替换掉。"""
    return str(value if value is not None else "").replace("|", "／")


def _text(value: Any) -> str:
    return str(value if value is not None else "")


def _finish(lines: List[str]) -> str:
    return "\n".join(lines).rstrip() + "\n"


def render_requirement(spec: Optional[Dict[str, Any]],
                       trace: Optional[List[Dict[str, Any]]] = None) -> str:
    """需求规格 → Markdown。trace 为 None / 缺字段时跳过对应内容，不抛异常。"""
    spec = _dict(spec)
    lines = [f"# 需求规格：{_text(spec.get('title', ''))}", ""]
    lines += [
        f"- 规格编号：`{_text(spec.get('spec_id', ''))}`",
        f"- 状态：`{_text(spec.get('status', ''))}`",
        f"- 目标：{_text(spec.get('goal', ''))}",
        f"- 来源：{_text(spec.get('background', ''))}", "",
    ]
    lines += ["## 需求条目", ""]
    for raw in _list(spec.get("requirements")):
        item = _dict(raw)
        lines.append(
            f"### {_text(item.get('id', ''))} {_text(item.get('title', ''))}"
            f"（{_text(item.get('priority', 'must'))}）")
        lines.append("")
        lines.append(f"- 需求：{_text(item.get('ears', ''))}")
        if item.get("source"):
            lines.append(f"- 溯源：{_text(item['source'])}")
        lines.append("- 验收：")
        for acc in _list(item.get("acceptance")):
            lines.append(f"  - {_text(acc)}")
        lines.append("")
    if spec.get("constraints"):
        lines += ["## 约束", ""] + [f"- {_text(c)}" for c in _list(spec["constraints"])] + [""]
    if spec.get("non_goals"):
        lines += ["## 非目标（这一期不做）", ""] + [f"- {_text(c)}" for c in _list(spec["non_goals"])] + [""]
    if spec.get("open_items"):
        lines += ["## 未决项（需人拍板，未并入正文）", ""] + [
            f"- {_text(c)}" for c in _list(spec["open_items"])] + [""]

    rows = [_dict(row) for row in _list(trace)]
    if rows:
        lost = [row for row in rows if not row.get("landed_on")]
        # 原始需求溯源表必须保留：它是「每条零散需求有没有落地」的唯一人读证据。
        lines += ["## 原始需求溯源", "",
                  "每条零散需求落到哪条需求/约束/非目标上；"
                  f"落不上的共 {len(lost)} 条，标 `未落地`。", "",
                  "| 原始需求 | 落到 | 得分 | 依据 |", "|---|---|---|---|"]
        for row in rows:
            landed = row.get("landed_on") or "未落地"
            lines.append(
                f"| {_cell(row.get('line', ''))} | `{_cell(landed)}` "
                f"| {_cell(row.get('score', 0))} | {_cell(row.get('by', '')) or '—'} |")
        lines.append("")
    return _finish(lines)


def _requirement_of(trace: Any) -> Dict[str, Any]:
    """render_design 的第二个参数既可能是需求规格，也可能是包了一层的 trace dict。"""
    if isinstance(trace, dict):
        if "requirements" in trace:
            return trace
        inner = trace.get("spec")
        if isinstance(inner, dict) and "requirements" in inner:
            return inner
    return {}


def _tasks_of(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    tasks: List[Dict[str, Any]] = []
    for index, raw in enumerate(_list(spec.get("tasks"))):
        if isinstance(raw, dict):
            task = dict(raw)
            task.setdefault("task_id", f"T{index + 1}")
            tasks.append(task)
    return tasks


def _graph(tasks: List[Dict[str, Any]]) -> Tuple[List[List[str]], List[str], int]:
    try:
        waves, _order = design_mod.topological_waves(tasks)
        path, points = design_mod.critical_path(tasks)
        return waves, path, points
    except (KeyError, TypeError, ValueError):
        return [], [], 0


def _coverage(tasks: List[Dict[str, Any]], requirement: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for raw in _list(requirement.get("requirements")):
        item = _dict(raw)
        rid = item.get("id", "")
        owners = [t.get("task_id", "") for t in tasks
                  if rid in _list(t.get("requirement_refs"))]
        rows.append({"requirement": rid, "title": item.get("title", ""),
                     "tasks": owners, "covered": bool(owners)})
    return rows


def render_design(spec: Optional[Dict[str, Any]],
                  trace: Optional[Dict[str, Any]] = None) -> str:
    """设计规格 → Markdown。trace 取需求规格（或含 spec 的字典），缺字段时降级。"""
    spec = _dict(spec)
    requirement = _requirement_of(trace)
    tasks = _tasks_of(spec)
    waves, path, points = _graph(tasks)
    rows = _coverage(tasks, requirement)
    lines = [
        f"# 设计规格（施工图）：{_text(spec.get('title', ''))}",
        "",
        f"- 规格编号：`{_text(spec.get('spec_id', ''))}`　"
        f"需求基线：`{_text(spec.get('requirement_id', ''))}`",
        f"- 目标：{_text(spec.get('goal', ''))}",
        f"- 任务数：{len(tasks)}　并行波次：{len(waves)}　"
        f"关键路径：{' → '.join(path)}（{points} 点）",
        "",
        "## 一、任务清单",
        "",
        "| 任务 | 名称 | 模块 | 依赖 | 承接需求 | 验证方式 | 工作量 |",
        "|---|---|---|---|---|---|---|",
    ]
    for t in tasks:
        lines.append(
            f"| {_cell(t.get('task_id', ''))} | {_cell(t.get('name', ''))} | "
            f"{_cell(t.get('module', ''))} | "
            f"{', '.join(_text(d) for d in _list(t.get('depends_on', []))) or '—'} | "
            f"{', '.join(_text(r) for r in _list(t.get('requirement_refs', []))) or '—'} | "
            f"{_cell(t.get('verification', ''))} | {_cell(t.get('effort', 'M'))} |")
    lines += ["", "## 二、依赖与并行波次", ""]
    for i, wave in enumerate(waves, start=1):
        lines.append(f"- 波次 {i}（可并行）：{'、'.join(wave)}")
    if path:
        lines.append(f"- 关键路径（决定工期）：{' → '.join(path)}")
    lines += ["", "```mermaid", "flowchart LR"]
    for t in tasks:
        for dep in _list(t.get("depends_on", [])):
            lines.append(f"    {_text(dep)} --> {_text(t.get('task_id', ''))}")
    lines += ["```", "", "## 三、需求覆盖矩阵", "",
              "| 需求 | 内容 | 承接任务 | 覆盖 |", "|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {_cell(row['requirement'])} | {_cell(row['title'])} | "
                     f"{', '.join(_text(t) for t in row['tasks']) or '—'} | "
                     f"{'是' if row['covered'] else '否'} |")
    lines += ["", "## 四、每个任务的施工说明", ""]
    for t in tasks:
        lines.append(f"### {_text(t.get('task_id', ''))} {_text(t.get('name', ''))}")
        lines.append("")
        lines.append(f"- 做法：{_text(t.get('description', ''))}")
        lines.append(f"- 验证：`{_text(t.get('verification', ''))}`")
        for acc in _list(t.get("acceptance", [])):
            lines.append(f"- 验收：{_text(acc)}")
        lines.append("")
    if spec.get("milestones"):
        lines += ["## 五、里程碑", ""] + [f"- {_text(m)}" for m in _list(spec["milestones"])] + [""]
    if spec.get("acceptance"):
        lines += ["## 六、整体验收", ""] + [f"- {_text(a)}" for a in _list(spec["acceptance"])] + [""]
    return _finish(lines)
