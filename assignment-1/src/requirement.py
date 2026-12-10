# -*- coding: utf-8 -*-
"""需求规格：收敛方案 → 设计图（可评审的需求基线）。

需求规格不是「把三个方案拼起来」，而是把已经谈拢的口径固定下来：
- 每条需求一句 EARS（WHEN … THE SYSTEM SHALL …），触发条件与系统行为分开，避免写成口号；
- 每条需求至少一条 GIVEN/WHEN/THEN 验收，验收必须能被测试执行；
- 未决分歧不进正文，进 open_items——不替人拍板（这一条比「写得全」更重要）。
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from schemas import normalize_requirement

_EARS_MARKERS = ("shall", "must", "应当", "必须", "应")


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


def to_markdown(spec: Dict[str, Any]) -> str:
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
    return "\n".join(lines).rstrip() + "\n"
