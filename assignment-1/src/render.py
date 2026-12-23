# -*- coding: utf-8 -*-
"""Markdown 渲染统一入口。

规格 dict 和 trace 都可能缺字段，甚至整个为 None：渲染只负责把已有的信息
摆成人能看的表，缺什么就空着，不因为展示数据把流水线弄失败。
pipeline.py 里原来的 to_markdown 仍保留在 requirement.py / design.py，作为回退。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import design as design_mod
import frontend_spec as frontend_mod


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

    frontend = _dict(spec.get("frontend"))
    if frontend:
        lines += [
            "## 前端样式契约（固定）", "",
            f"- 设计系统：`{_text(frontend.get('id', ''))}`"
            f"（{_text(frontend.get('name', ''))}）",
            f"- 契约指纹：`{_text(frontend.get('fingerprint', ''))}`",
            f"- 样式资产：`{_text(frontend.get('asset', ''))}`",
            "- 完整契约见同目录 `frontend-spec.json` / `frontend-spec.md`，"
            "实现方只能引用里面的 token 与组件配方，不得自行发明样式。",
            "",
        ]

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

    frontend = _dict(spec.get("frontend"))
    if frontend:
        rows = frontend_mod.token_table(frontend)
        lines += [
            "## 七、前端样式契约（固定，界面必须长成同一副样子）", "",
            f"- 设计系统：`{_text(frontend.get('id', ''))}`"
            f"（{_text(frontend.get('name', ''))}，版本 {_text(frontend.get('version', ''))}）",
            f"- 契约指纹：`{_text(frontend.get('fingerprint', ''))}`",
            f"- 样式资产：`{_text(frontend.get('asset', ''))}`"
            "（完整内容见同目录 `frontend-style.css`）",
            "- 契约全文见 `frontend-spec.json` / `frontend-spec.md`；"
            "实现方只能引用下面的 token 与组件配方，不得自行发明色值、圆角与阴影。",
            "",
            "| token | 浅色 | 深色 |", "|---|---|---|",
        ]
        for row in rows:
            lines.append(f"| `{_cell(row['token'])}` | `{_cell(row['light'])}` "
                         f"| `{_cell(row['dark'])}` |")
        lines += ["", "组件配方："]
        for component in _list(frontend.get("components")):
            item = _dict(component)
            lines.append(f"- **{_text(item.get('name', ''))}**"
                         f"（`{_text(item.get('selector', ''))}`）：{_text(item.get('usage', ''))}")
        lines += ["", "硬性规则：", ""]
        for index, rule in enumerate(_list(frontend.get("rules")), start=1):
            lines.append(f"{index}. {_text(rule)}")
        lines.append("")
    return _finish(lines)


def render_proposal(solution: Optional[Dict[str, Any]],
                    meta: Optional[Dict[str, Any]] = None) -> str:
    """收敛出的建设方案 → Markdown。meta 可带 status / rounds / threshold 等运行信息。"""
    sol = _dict(solution)
    meta = _dict(meta)
    features = [_dict(f) for f in _list(sol.get("features"))]
    lines = [
        f"# 建设方案：{_text(meta.get('title', ''))}",
        "",
        f"- 方案编号：`{_text(sol.get('solution_id', ''))}`　"
        f"视角：{_text(sol.get('persona', ''))}",
        f"- 讨论状态：`{_text(meta.get('status', ''))}`　"
        f"一致性：{_text(meta.get('final_score', ''))}（阈值 {_text(meta.get('threshold', ''))}）",
        f"- 目标：{_text(sol.get('goal', ''))}",
        "",
        f"## 一、功能点（{len(features)} 个）",
        "",
        "| 编号 | 功能点 | 说明 |",
        "|---|---|---|",
    ]
    for i, f in enumerate(features, start=1):
        lines.append(f"| {_cell(f.get('id', f'F{i}'))} | {_cell(f.get('title', ''))} "
                     f"| {_cell(f.get('detail', ''))} |")
    if sol.get("constraints"):
        lines += ["", "## 二、约束", ""] + [f"- {_text(c)}" for c in _list(sol["constraints"])]
    if sol.get("non_goals"):
        lines += ["", "## 三、非目标（这一期不做）", ""] + [
            f"- {_text(c)}" for c in _list(sol["non_goals"])]
    if sol.get("acceptance"):
        lines += ["", "## 四、验收", ""] + [f"- {_text(a)}" for a in _list(sol["acceptance"])]
    if sol.get("open_questions"):
        lines += ["", "## 五、待确认问题", ""] + [
            f"- {_text(q)}" for q in _list(sol["open_questions"])]
    return _finish(lines)


def render_discussion(history: Optional[Dict[str, Any]]) -> str:
    """多轮讨论全过程 → Markdown：每轮得分、各视角主张对比、分歧账本。"""
    data = _dict(history)
    rounds = [_dict(r) for r in _list(data.get("rounds"))]
    ledger = [_dict(d) for d in _list(data.get("ledger"))]
    lines = ["# 讨论记录", ""]
    status = _text(data.get("status", ""))
    lines += [
        f"- 结论：`{status}`" + ("（未达阈值，已交人工）" if status == "unconverged" else ""),
        f"- 轮数：{len(rounds)}",
    ]
    if rounds:
        last = _dict(rounds[-1].get("consistency"))
        lines.append(f"- 最终一致性：{_text(last.get('mean', ''))}"
                     f"（阈值 {_text(last.get('threshold', ''))}，"
                     f"最低一对 {_text(last.get('min', ''))}）")
    lines += ["", "## 一、每轮得分", "",
              "| 轮次 | 一致性均值 | 最低一对 | 未决分歧 | 结论 |", "|---|---|---|---|---|"]
    for r in rounds:
        c = _dict(r.get("consistency"))
        lines.append(f"| {r.get('round', '')} | {_text(c.get('mean', ''))} "
                     f"| {_text(c.get('min', ''))} | {len(_list(r.get('open_disputes')))} "
                     f"| {_cell(r.get('decision', ''))} |")

    if rounds:
        # 首轮各视角的主张最能说明「分歧从哪来」，也是后面收敛的对照基线
        lines += ["", "## 二、首轮各视角的主张", "", "| 视角 | 目标 | 功能点 |", "|---|---|---|"]
        for s in _list(rounds[0].get("solutions")):
            item = _dict(s)
            titles = "、".join(_text(_dict(f).get("title", ""))
                              for f in _list(item.get("features")))
            lines.append(f"| {_cell(item.get('persona', ''))} | "
                         f"{_cell(item.get('goal', ''))} | {_cell(titles)} |")

    if ledger:
        lines += ["", "## 三、分歧账本", "",
                  "| 编号 | 方面 | 议题 | 支持 | 未提 | 状态 | 首见轮 | 关闭轮 |",
                  "|---|---|---|---|---|---|---|---|"]
        for d in ledger:
            lines.append(
                f"| {_cell(d.get('id', ''))} | {_cell(d.get('facet_label', d.get('facet', '')))} "
                f"| {_cell(d.get('topic', ''))} "
                f"| {', '.join(_text(x) for x in _list(d.get('holders'))) or '—'} "
                f"| {', '.join(_text(x) for x in _list(d.get('missing_in'))) or '—'} "
                f"| {_cell(d.get('status', ''))} | {_text(d.get('first_round', ''))} "
                f"| {_text(d.get('closed_round', '')) or '—'} |")
        opened = [d for d in ledger if d.get("status") == "open"]
        lines += ["", f"账本共 {len(ledger)} 条，其中 {len(opened)} 条未关闭"
                      "（未关闭的会进需求规格的未决项，交人拍板）。"]
    return _finish(lines)


def render_prompt(brief: Optional[Dict[str, Any]]) -> str:
    """结构化提示词简报 → Markdown（复用 prompt_structuring 的那份排版）。"""
    import prompt_structuring
    return prompt_structuring.to_markdown(brief)


def render_review(report: Optional[Dict[str, Any]]) -> str:
    """评审报告 → Markdown：结论、维度分、逐轮问题清单、需人工确认项。"""
    data = _dict(report)
    lines = [
        "# 评审报告",
        "",
        f"- 结论：`{_text(data.get('verdict', ''))}`"
        f"（{_text(data.get('verdict_label', ''))}）",
        f"- 得分：{_text(data.get('final_score', ''))}"
        f"（分数线 {_text(data.get('pass_score', ''))}）",
    ]
    dims = _dict(data.get("dimensions"))
    if dims:
        names = _dict(data.get("dimension_names"))
        lines += ["", "## 一、维度得分", "", "| 维度 | 得分 |", "|---|---|"]
        for key, value in dims.items():
            lines.append(f"| {_cell(names.get(key, key))} | {_text(value)} |")

    rounds = [_dict(r) for r in _list(data.get("rounds"))]
    if rounds:
        lines += ["", "## 二、逐轮评分", "",
                  "| 轮次 | 得分 | 阻塞 | 重要 | 次要 | 结论 |", "|---|---|---|---|---|---|"]
        for r in rounds:
            lines.append(
                f"| {r.get('round', '')} | {_text(r.get('score', ''))} "
                f"| {len(_list(r.get('blockers')))} | {len(_list(r.get('majors')))} "
                f"| {len(_list(r.get('minors')))} "
                f"| {'通过' if r.get('passed') else '驳回'} |")

    severity = (("blockers", "阻塞"), ("majors", "重要"), ("minors", "次要"))
    rows: List[str] = []
    for r in rounds:
        for key, label in severity:
            for f in _list(r.get(key)):
                item = _dict(f)
                rows.append(
                    f"| {label} | {_cell(item.get('target', ''))} "
                    f"| {_cell(item.get('message', ''))} "
                    f"| {_cell(item.get('fix', '')) or '—'} |")
    if rows:
        lines += ["", "## 三、问题清单", "",
                  "| 严重度 | 位置 | 问题 | 修正建议 |", "|---|---|---|---|"] + rows
        lines += ["", f"共 {len(rows)} 条（同一问题在返工后仍出现的，按轮次重复列出）。"]

    if data.get("open_for_human"):
        lines += ["", "## 四、需人工确认", ""] + [
            f"- {_text(x)}" for x in _list(data["open_for_human"])]
    return _finish(lines)
