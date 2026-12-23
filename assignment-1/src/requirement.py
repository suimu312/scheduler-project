# -*- coding: utf-8 -*-
"""需求规格：收敛方案 → 设计图（可评审的需求基线）。

需求规格不是「把三个方案拼起来」，而是把已经谈拢的口径固定下来：
- 每条需求一句 EARS（WHEN … THE SYSTEM SHALL …），触发条件与系统行为分开，避免写成口号；
- 每条需求至少一条 GIVEN/WHEN/THEN 验收，验收必须能被测试执行；
- 未决分歧不进正文，进 open_items——不替人拍板（这一条比「写得全」更重要）。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

from schemas import normalize_requirement
from textsim import similarity

import frontend_spec as frontend_mod

_EARS_MARKERS = ("shall", "must", "应当", "必须", "应")

# 验收要能判：三段缺一不可（英文或中文任一套），且不能是回指/空话。
_ACCEPTANCE_SEGMENTS = (("given", "when", "then"), ("给定", "当", "则"))
_BACKREF_WORDS = (
    "该需求", "上述行为", "上述需求", "上述功能", "相关操作", "相应操作",
    "该功能", "正确实现", "功能正常", "符合预期", "已实现",
)

# 原始需求 → 需求条目的溯源阈值。宁多标不漏标：0.25 只要求有共同的字/词。
TRACE_THRESHOLD = 0.25
_TRACE_PUNCT = "，。、：；（）「」,.!?！？"


def _acceptance_findings(rid: str, index: int, text: str) -> List[Dict[str, str]]:
    """单条验收是否可判定：三段齐 + 不空话。

    这两条都是 blocker——验收判定不了，整条需求就无法「验完算完成」，
    作业1 要求的「每条需求有可执行验收」当场失效。
    """
    findings: List[Dict[str, str]] = []
    low = text.lower()
    if not any(all(marker in low for marker in group) for group in _ACCEPTANCE_SEGMENTS):
        findings.append({
            "severity": "blocker", "target": rid,
            "message": f"第 {index} 条验收缺 GIVEN/WHEN/THEN 三段，没法照着测",
            "fix": "补成 GIVEN <前提> WHEN <动作> THEN <可观察的结果>",
        })
    hit = [w for w in _BACKREF_WORDS if w in text]
    if hit:
        findings.append({
            "severity": "blocker", "target": rid,
            "message": f"第 {index} 条验收用「{hit[0]}」回指，等于没写结论，无法判定通过与否",
            "fix": "换成可观察的结果：谁做了什么、系统返回什么、在哪能看到",
        })
    return findings


def _clauses(text: str) -> List[str]:
    """按标点切成短句，丢掉不足 3 个字的分句。

    长度门槛是必要的：不切句时「借用登记」这种短标题被长句稀释到 0.13，
    切句后不设门槛又会出现「设备」两字命中所有句子的假阳性。
    """
    out: List[str] = []
    for piece in re.split(r"[，。、；,.!?！？\s]+", str(text)):
        chars = [c for c in piece if c.strip() and c not in _TRACE_PUNCT]
        if len(chars) >= 3:
            out.append(piece)
    return out


def _coverage(needle: str, haystack: str, min_overlap: int) -> float:
    """needle 里的字有多大比例在 haystack 里出现过（0-1，可复算）。

    min_overlap 是绝对重叠下限：不设它，「设备」两字就能对上任何句子，
    标题级 1.0 全落在同一条需求上（实测 5 条原始需求全被划给 R1）。
    """
    chars = {c for c in needle if c.strip() and c not in _TRACE_PUNCT}
    if len(chars) < min_overlap:
        return 0.0
    overlap = sum(1 for c in chars if c in haystack)
    if overlap < min_overlap:
        return 0.0
    return overlap / len(chars)


def _trace_score(title: str, target: str, line: str) -> tuple:
    """字面命中为主、整段相似度为辅，返回 (得分, 依据)。

    零散需求是口语长句、需求条目是书面短句，纯相似度会被长度稀释
    （实测 8 条原始需求全部落在 0.11–0.22，全都判成「未落地」）。
    所以：标题按 2 字重叠算（标题短，允许更松），需求正文与约束/非目标按分句 3 字重叠算
    （分句短，不设门槛就会被「设备名称」这种四字短语骗到）。
    """
    best_clause = 0.0
    if title:
        best_clause = max(best_clause, _coverage(title, line, 2))
    for clause in _clauses(target):
        best_clause = max(best_clause, _coverage(clause, line, 3))
    sim = similarity(line, target)
    if best_clause >= sim:
        return round(best_clause, 3), "字面"
    return round(sim, 3), "相似度"


def trace_requirements(spec: Dict[str, Any], raw_input: Dict[str, Any],
                       threshold: float = TRACE_THRESHOLD) -> List[Dict[str, Any]]:
    """每条原始零散需求落到哪条需求/约束/非目标上，落不上的标 null。

    只做标注、不做拦截：漏标一条不该让整条流水线失败，但必须让人一眼看出漏了。
    落进 non_goals 也算「有交代」——明说不做，比悄悄丢掉好。
    """
    targets: List[tuple] = []
    for item in spec.get("requirements", []):
        # 「固定前端样式」那条不是从原始需求来的，不参与溯源，避免抢走真实需求的落点
        if item.get("origin") == "design-system":
            continue
        targets.append((item.get("id", "?"), str(item.get("title", "")),
                        f"{item.get('title', '')} {item.get('ears', '')}"))
    for i, text in enumerate(spec.get("constraints") or []):
        targets.append((f"constraints[{i}]", "", str(text)))
    for i, text in enumerate(spec.get("non_goals") or []):
        targets.append((f"non_goals[{i}]", "", str(text)))

    trace: List[Dict[str, Any]] = []
    for line in raw_input.get("raw_requirements") or []:
        text = str(line)
        best_id, best_score, best_by = None, 0.0, ""
        for tid, title, target in targets:
            score, by = _trace_score(title, target, text)
            if score > best_score:
                best_id, best_score, best_by = tid, score, by
        landed = best_id if best_score >= threshold else None
        trace.append({"line": text, "landed_on": landed,
                      "score": round(best_score, 3), "by": best_by if landed else ""})
    return trace


def validate_requirement(spec: Dict[str, Any], cfg: Dict[str, Any],
                         expected_features: int = 0,
                         available_lines: int = 0) -> List[Dict[str, str]]:
    """结构校验由程序做，模型只负责写正文。"""
    findings: List[Dict[str, str]] = []
    reqs = spec.get("requirements", [])
    need = int(cfg.get("min_requirements", 3))
    if available_lines:
        # 输入本身只有 N 条零散需求时，硬要求 3 条只能靠编。
        # 下限跟着「输入能支撑几条」走，但至少 1 条。
        need = min(need, max(1, available_lines))
    if len(reqs) < need:
        findings.append({"severity": "blocker", "target": "requirements",
                         "message": f"需求只有 {len(reqs)} 条，少于要求的 {need} 条",
                         "fix": "把遗漏的功能点补成独立需求条目"})
    if expected_features and len(reqs) < expected_features:
        findings.append({"severity": "blocker", "target": "requirements",
                         "message": f"收敛方案有 {expected_features} 个功能点，需求规格只写了 "
                                    f"{len(reqs)} 条，有功能点被丢掉了",
                         "fix": "一条功能点写一条需求，全部补齐"})
    ids: List[str] = []
    for item in reqs:
        rid = item.get("id", "?")
        if rid in ids:
            findings.append({"severity": "blocker", "target": rid,
                             "message": f"需求编号 {rid} 重复", "fix": "重新连续编号"})
        ids.append(rid)
        ears = str(item.get("ears", ""))
        if len(ears) < 12:
            findings.append({"severity": "major", "target": rid,
                             "message": "需求描述过短，构不成一句可执行的 EARS",
                             "fix": "补成 WHEN <触发>, THE SYSTEM SHALL <行为>"})
        elif not any(marker in ears.lower() for marker in _EARS_MARKERS):
            findings.append({"severity": "minor", "target": rid,
                             "message": "没有「SHALL/应」这类强制语气，读起来像愿望而不是约束",
                             "fix": "改成 WHEN … THE SYSTEM SHALL …"})
        if not item.get("acceptance"):
            findings.append({"severity": "blocker", "target": rid,
                             "message": "没有任何验收条目，这条需求无法判定是否做完",
                             "fix": "补至少一条 GIVEN/WHEN/THEN"})
        for index, acc in enumerate(item.get("acceptance") or [], start=1):
            findings.extend(_acceptance_findings(rid, index, str(acc)))
    return findings


def build_requirement_spec(planner: Any, chosen: Dict[str, Any], raw_input: Dict[str, Any],
                           ledger: Sequence[Dict[str, Any]], status: str,
                           cfg: Dict[str, Any], events: Any) -> Dict[str, Any]:
    """生成 + 自检 + 一次返工机会。"""
    findings: List[Dict[str, str]] = []
    spec: Dict[str, Any] = {}
    for attempt in range(2):
        raw = planner.synthesize_requirement(chosen, raw_input, ledger, status, findings or None)
        spec = normalize_requirement(raw)
        spec["status"] = status
        findings = validate_requirement(spec, cfg,
                                        expected_features=len(chosen.get("features", [])),
                                        available_lines=len(raw_input.get("raw_requirements") or []))
        blockers = [f for f in findings if f["severity"] == "blocker"]
        events.log("requirement", "writer", "生成需求规格",
                   f"{len(spec['requirements'])} 条需求，"
                   f"{sum(len(r['acceptance']) for r in spec['requirements'])} 条验收，"
                   f"结构问题 {len(findings)} 条",
                   model_called=planner.is_live)
        if not blockers:
            return spec
        if attempt == 0:
            events.log("requirement", "checker", "要求返工",
                       "；".join(f"{f['target']}: {f['message']}" for f in blockers),
                       model_called=False)
    events.log("requirement", "checker", "返工后仍有阻塞问题",
               "；".join(f"{f['target']}: {f['message']}" for f in findings
                        if f["severity"] == "blocker") or "无", model_called=False)
    return spec


def apply_frontend_requirement(spec: Dict[str, Any],
                                frontend: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """把「固定前端样式」这条需求追加进需求规格，并把前端契约挂到规格上。

    两条都是程序做的，不交给模型：
    - 这条需求的措辞必须每次一样，否则「固定」这件事本身就不成立了；
    - 前端契约（token、组件配方、规则）写进需求规格，设计环节与下游才有据可依。

    需求编号接着已有条目往下排（R1、R2… → R{n+1}），不重排已有编号——
    重排会让已经落盘的溯源与确认记录对不上。
    """
    contract = frontend or frontend_mod.build()
    items = spec.setdefault("requirements", [])
    if any(isinstance(item, dict) and item.get("origin") == "design-system" for item in items):
        spec["frontend"] = contract
        return spec
    used = []
    for item in items:
        match = re.match(r"^R(\d+)$", str(item.get("id", "")))
        if match:
            used.append(int(match.group(1)))
    next_id = f"R{max(used) + 1 if used else 1}"
    entry = frontend_mod.requirement_item(contract)
    items.append({
        "id": next_id,
        "title": entry["title"],
        "ears": entry["ears"],
        "priority": entry["priority"],
        "source": entry["source"],
        "origin": entry["origin"],
        "design_system": entry["design_system"],
        "acceptance": list(entry["acceptance"]),
    })
    spec["frontend"] = contract
    return spec


def to_markdown(spec: Dict[str, Any], trace: Optional[List[Dict[str, Any]]] = None) -> str:
    lines = [f"# 需求规格：{spec.get('title', '')}", ""]
    lines += [f"- 规格编号：`{spec.get('spec_id', '')}`",
              f"- 状态：`{spec.get('status', '')}`",
              f"- 目标：{spec.get('goal', '')}",
              f"- 来源：{spec.get('background', '')}", ""]
    lines += ["## 需求条目", ""]
    for item in spec.get("requirements", []):
        lines.append(f"### {item['id']} {item.get('title', '')}（{item.get('priority', 'must')}）")
        lines.append("")
        lines.append(f"- 需求：{item['ears']}")
        if item.get("source"):
            lines.append(f"- 溯源：{item['source']}")
        lines.append("- 验收：")
        for acc in item.get("acceptance", []):
            lines.append(f"  - {acc}")
        lines.append("")
    if spec.get("constraints"):
        lines += ["## 约束", ""] + [f"- {c}" for c in spec["constraints"]] + [""]
    if spec.get("non_goals"):
        lines += ["## 非目标（这一期不做）", ""] + [f"- {c}" for c in spec["non_goals"]] + [""]
    if spec.get("open_items"):
        lines += ["## 未决项（需人拍板，未并入正文）", ""] + [f"- {c}" for c in spec["open_items"]] + [""]
    if trace:
        lost = [row for row in trace if not row.get("landed_on")]
        lines += ["## 原始需求溯源", "",
                  f"每条零散需求落到哪条需求/约束/非目标上；"
                  f"落不上的共 {len(lost)} 条，标 `未落地`。", "",
                  "| 原始需求 | 落到 | 得分 | 依据 |", "|---|---|---|---|"]
        for row in trace:
            landed = row.get("landed_on") or "未落地"
            line = str(row.get("line", "")).replace("|", "／")
            lines.append(f"| {line} | `{landed}` | {row.get('score', 0)} | {row.get('by', '') or '—'} |")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
