# -*- coding: utf-8 -*-
"""提示词结构化：把「一句大白话想法」整理成结构化提示词，再拿去讨论。

为什么要有这一步
----------------
原来的链路是「零散需求 → 直接开讨论」。讨论的输入是原始口语句，
三个视角各自从同一堆口语里读出各自的理解，聊出来的东西对不上号，
一致性分数长期在低位横盘——不是模型不行，是**输入没被整理过**。

这一步把原始想法先整理成一份结构化简报：
意图 / 角色 / 场景 / 能力项 / 约束 / 明确不做 / 歧义点 / 待确认问题，
再由程序拼成一段固定格式的「结构化提示词」交给讨论环节。

三条纪律：
1. **结构化之后才讨论**：讨论环节拿到的是简报，不是原始口语；
   原始需求仍然作为唯一事实来源附在简报后面，一句都不丢。
2. **简报由程序定型**：字段、顺序、拼装格式都写死，模型只负责填内容，
   两次跑出来的简报结构一致，便于核对。
3. **离线也有简报**：规则引擎同样产出结构化简报（关键词 + 句式规则），
   不因为「没联网」就少一道工序。
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional, Sequence

# 歧义信号：出现这些词，说明这条需求的口径还没定下来
_AMBIGUOUS_MARKERS = ("大概", "差不多", "之类", "等等", "可能", "也许", "好像",
                      "随便", "先这样", "看情况", "尽量", "应该要")
# 需要人来拍板的问句
_QUESTION_MARKERS = ("?", "？", "还是", "或者", "要不要", "能不能", "是否")

# 角色线索：出现在原始需求里就记下来，作为简报的角色清单
_ACTOR_HINTS = ("用户", "学生", "老师", "同学", "管理员", "成员", "员工",
                 "社员", "组织者", "负责人", "大家")
# 场景线索
_SCENE_HINTS = ("每天", "每周", "每月", "现场", "线上", "平时", "临时", "开学",
                "毕业", "月底", "打烊", "白天", "晚上", "周末")
# 约束口气：这类句子说的是「运行环境与范围」，不是一项能力
_CONSTRAINT_MARKERS = ("太老", "太旧", "太复杂", "别搞", "简单点", "简单",
                       "跑起来", "必须", "不用管", "不能", "不需要", "不支持",
                       "优先", "最好别")

_SPLIT = re.compile(r"[，。、；;：:\n]+")
_PREFIX = ("我们", "我", "希望", "需要", "想要", "要求", "应该", "最好",
           "系统", "这个系统", "另外", "还有", "而且", "能不能", "能不能")


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        out: List[str] = []
        for item in value:
            text = _text(item)
            if text and text not in out:
                out.append(text)
        return out
    text = _text(value)
    return [text] if text else []


def _dedupe(items: Sequence[str]) -> List[str]:
    out: List[str] = []
    for item in items:
        text = _text(item)
        if text and text not in out:
            out.append(text)
    return out


def _short_name(line: str, limit: int = 14) -> str:
    """从一条口语需求里压出一个短名词短语（能力项的名字）。"""
    head = _SPLIT.split(str(line).strip())[0].strip()
    head = head.strip("。；;,.，！!?？ ")
    for prefix in _PREFIX:
        if head.startswith(prefix) and len(head) > len(prefix):
            head = head[len(prefix):].strip("：:，, ")
            break
    return head[:limit] or str(line).strip()[:limit] or "未命名能力"


def _looks_ambiguous(line: str) -> bool:
    return (any(marker in line for marker in _AMBIGUOUS_MARKERS)
            or any(marker in line for marker in _QUESTION_MARKERS))


def _mentions(text: str, hints: Sequence[str]) -> List[str]:
    return [hint for hint in hints if hint in text]


def normalize_brief(raw: Dict[str, Any], raw_input: Dict[str, Any]) -> Dict[str, Any]:
    """把模型（或规则引擎）返回的简报整理成固定形状。

    字段缺失就补空、类型不对就修，修不了就留空数组——简报坏了也不该让流水线失败，
    最坏情况是退回「按原始需求直接讨论」。
    """
    data = raw if isinstance(raw, dict) else {}
    title = _text(data.get("title")) or _text(raw_input.get("title")) or "未命名项目"
    capabilities: List[Dict[str, str]] = []
    for index, item in enumerate(data.get("capabilities") or [], start=1):
        if isinstance(item, dict):
            name = _text(item.get("name") or item.get("title"))
            intent = _text(item.get("intent") or item.get("detail") or item.get("description"))
            source = _text(item.get("source"))
        else:
            name, intent, source = _text(item), "", ""
        if not name:
            continue
        capabilities.append({
            "id": f"C{index}",
            "name": name,
            "intent": intent,
            "source": source,
        })
    brief: Dict[str, Any] = {
        "brief_id": "PROMPT-" + hashlib.sha1(
            (title + "|".join(c["name"] for c in capabilities)).encode("utf-8")
        ).hexdigest()[:4].upper(),
        "title": title,
        "intent": _text(data.get("intent") or data.get("goal")),
        "actors": _list(data.get("actors")),
        "scenarios": _list(data.get("scenarios")),
        "capabilities": capabilities,
        "constraints": _list(data.get("constraints")),
        "out_of_scope": _list(data.get("out_of_scope")),
        "ambiguities": _list(data.get("ambiguities")),
        "questions": _list(data.get("questions")),
        "keywords": _list(data.get("keywords")) or [c["name"] for c in capabilities],
        "acceptance_hints": _list(data.get("acceptance_hints")),
    }
    brief["source_lines"] = [str(x) for x in (raw_input.get("raw_requirements") or [])]
    brief["capability_count"] = len(capabilities)
    brief["structured_prompt"] = structured_prompt(brief)
    return brief


def structured_prompt(brief: Dict[str, Any]) -> str:
    """简报 → 固定格式的结构化提示词。

    这段文本是讨论环节真正吃进去的东西。格式写死：段落顺序固定，
    没有内容也保留段落并写「（无）」——下游提示词不必分情况处理，
    两次跑出来的形状也完全一致，便于核对。
    """
    lines = [f"【项目】{brief.get('title', '')}"]
    lines.append(f"【意图】{brief.get('intent') or '（未整理出意图，按能力项讨论）'}")
    lines.append("【使用者】" + ("、".join(brief.get("actors") or []) or "（未指明）"))
    lines.append("【典型场景】" + ("；".join(brief.get("scenarios") or []) or "（未指明）"))
    lines.append("【能力项】")
    capabilities = brief.get("capabilities") or []
    if capabilities:
        for item in capabilities:
            detail = f" —— {item['intent']}" if item.get("intent") else ""
            source = f"（来源：{item['source']}）" if item.get("source") else ""
            lines.append(f"  {item['id']} {item['name']}{detail}{source}")
    else:
        lines.append("  （未识别出能力项，按原始需求直接讨论）")
    lines.append("【约束】" + ("；".join(brief.get("constraints") or []) or "（无）"))
    lines.append("【明确不做】" + ("；".join(brief.get("out_of_scope") or []) or "（无）"))
    lines.append("【口径不明】" + ("；".join(brief.get("ambiguities") or []) or "（无）"))
    lines.append("【待确认问题】" + ("；".join(brief.get("questions") or []) or "（无）"))
    lines.append("【统一措辞】能力项名字统一用："
                 + ("、".join(brief.get("keywords") or []) or "（无）"))
    return "\n".join(lines)


def offline_brief(raw_input: Dict[str, Any]) -> Dict[str, Any]:
    """规则引擎版的结构化：不联网也能把想法整理成结构化简报。

    能力项的取法与讨论环节一致（同一套关键词目录与同样的短名规则），
    所以简报里的能力项和最后收敛出来的功能点对得上，不会各说各话。
    """
    lines = [str(x).strip() for x in (raw_input.get("raw_requirements") or []) if str(x).strip()]
    text = "\n".join([str(raw_input.get("title") or "")] + lines)
    catalog: List[Dict[str, Any]] = []
    try:
        import offline as offline_mod
        catalog = offline_mod._pick_features(raw_input)
    except Exception:  # noqa: BLE001 - 目录缺失也不能让结构化这一步失败
        catalog = []

    capabilities: List[Dict[str, Any]] = []
    covered_keywords: List[str] = []
    constraint_lines: List[str] = []
    for item in catalog:
        covered_keywords.extend(item.get("keywords", []))
        capabilities.append({
            "id": f"C{len(capabilities) + 1}",
            "name": item["title"],
            "intent": item["ears"],
            "source": f"关键词：{'/'.join(item.get('keywords', []))}",
        })
    for index, line in enumerate(lines, start=1):
        if any(keyword in line for keyword in covered_keywords):
            continue
        if offline_mod_is_excluded(line):
            continue
        if any(marker in line for marker in _CONSTRAINT_MARKERS):
            constraint_lines.append(line)
            continue
        capabilities.append({
            "id": f"C{len(capabilities) + 1}",
            "name": _short_name(line),
            "intent": line.rstrip("。"),
            "source": f"原始需求第 {index} 条",
        })

    constraints: List[str] = []
    if any(word in text for word in ("旧", "老", "太老")):
        constraints.append("必须能在现有旧电脑上运行，不依赖额外中间件")
    if any(word in text for word in ("简单", "别搞", "跑起来", "轻量")):
        constraints.append("优先最小可用版本，不引入数据库服务与容器")
    if "手机" in text:
        constraints.append("移动端只要求能通过浏览器访问，不要求原生 App")
    # 原文里明说的限制原样收进约束，不改写
    constraints.extend(constraint_lines)

    ambiguities = [line for line in lines if _looks_ambiguous(line)]
    questions = [f"「{_short_name(line)}」的确切口径是什么（触发条件与系统行为分别是什么）？"
                 for line in ambiguities]
    actors = _mentions(text, _ACTOR_HINTS)
    scenarios = _mentions(text, _SCENE_HINTS)
    out_of_scope = [line for line in lines if offline_mod_is_excluded(line)]

    return normalize_brief({
        "title": raw_input.get("title"),
        "intent": (f"做一个{raw_input.get('title') or '内部'}工具，"
                   f"让{ '、'.join(actors[:2]) or '使用者'}能把"
                   f"{ '、'.join(c['name'] for c in capabilities[:3]) or '核心流程'}落到线上"),
        "actors": actors,
        "scenarios": scenarios,
        "capabilities": capabilities,
        "constraints": constraints,
        "out_of_scope": out_of_scope,
        "ambiguities": ambiguities,
        "questions": questions,
        "keywords": [c["name"] for c in capabilities],
        "acceptance_hints": [f"{c['name']}：主路径能跑通 + 缺参数有明确提示" for c in capabilities[:3]],
    }, raw_input)


def offline_mod_is_excluded(line: str) -> bool:
    """「明说不做」的那几条要单独拎出来，不算能力项。"""
    hints = ("不用管", "不做", "别做", "暂不", "先不", "不考虑", "别管", "无需", "不必")
    return any(hint in str(line) for hint in hints)


def structure(planner: Any, raw_input: Dict[str, Any], cfg: Dict[str, Any],
              events: Any) -> Dict[str, Any]:
    """跑一遍结构化。planner 没有这个能力就退回规则引擎版。"""
    raw: Dict[str, Any] = {}
    used_model = False
    if hasattr(planner, "structure_prompt"):
        try:
            raw = planner.structure_prompt(raw_input, cfg) or {}
            # 离线规划器也能产出简报，但那是规则整理，不能算「调了模型」
            used_model = bool(raw) and bool(getattr(planner, "is_live", False))
        except Exception as exc:  # noqa: BLE001 - 结构化失败不能让整条流水线失败
            events.log("idea", "prompt-structurer", "结构化失败，改用规则整理",
                       str(exc)[:200], model_called=False)
            raw = {}
    if not raw:
        raw = offline_brief(raw_input)
        used_model = False
    brief = normalize_brief(raw, raw_input)
    events.log("idea", "prompt-structurer", "提示词结构化",
               f"{brief['capability_count']} 个能力项，"
               f"{len(brief['ambiguities'])} 处口径不明，"
               f"{len(brief['questions'])} 个待确认问题",
               model_called=used_model,
               extra={"structured": True, "brief_id": brief["brief_id"],
                      "capabilities": brief["capabilities"]})
    return brief


def to_markdown(brief: Optional[Dict[str, Any]]) -> str:
    """结构化简报 → Markdown（人读版）。"""
    data = brief if isinstance(brief, dict) else {}
    lines = [
        f"# 提示词结构化简报：{data.get('title', '')}",
        "",
        f"- 简报编号：`{data.get('brief_id', '')}`",
        f"- 意图：{data.get('intent', '')}",
        f"- 能力项：{data.get('capability_count', 0)} 个　"
        f"口径不明：{len(data.get('ambiguities') or [])} 处　"
        f"待确认问题：{len(data.get('questions') or [])} 个",
        "",
        "## 一、能力项",
        "",
    ]
    if data.get("capabilities"):
        lines += ["| 编号 | 能力项 | 要达到什么 | 来源 |", "|---|---|---|---|"]
        for item in data["capabilities"]:
            lines.append(f"| {item.get('id', '')} | {item.get('name', '')} "
                         f"| {item.get('intent', '')} | {item.get('source', '')} |")
    else:
        lines.append("（未识别出能力项，按原始需求直接讨论）")
    lines += ["", "## 二、约束", ""]
    lines += ([f"- {item}" for item in (data.get("constraints") or [])] or ["（无）"])
    lines += ["", "## 三、明确不做", ""]
    lines += ([f"- {item}" for item in (data.get("out_of_scope") or [])] or ["（无）"])
    lines += ["", "## 四、口径不明与待确认问题", ""]
    lines += ([f"- {item}" for item in (data.get("ambiguities") or [])] or ["（无）"])
    if data.get("questions"):
        lines += ["", "需要跟人确认的问题：", ""]
        lines += [f"- {item}" for item in data["questions"]]
    lines += ["", "## 五、结构化提示词（讨论环节实际吃进去的内容）", "", "```text"]
    lines.append(data.get("structured_prompt", ""))
    lines.append("```")
    lines += ["", "## 六、原始需求原文（唯一事实来源）", ""]
    lines += [f"- {item}" for item in (data.get("source_lines") or [])] or ["（无）"]
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"
