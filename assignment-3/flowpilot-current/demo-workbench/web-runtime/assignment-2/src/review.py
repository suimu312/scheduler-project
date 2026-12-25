"""成员 A · 步骤 2：规格评审（Review）。

两道评审叠在一起，结论取更严的那个：

1. **规则评审（永远执行）**：按 docs/contract.md 查必填字段、REQ 编号可追溯性、
   验收标准可验收性、规格里自带任务的依赖合法性。确定性、可复现、不用模型。
2. **模型评审（live 模式）**：让模型以评审员身份挑缺口、歧义、不可验收点，
   只输出 JSON；模型挂了或输出不合法就退回纯规则评审，不让流程断掉。

产出 `outputs/review-report.json`：结论（go / no-go）、缺口、歧义、不可验收点、
评分、问题清单（带严重级别）、评审依据。评审 no-go 时 main 直接停下，不硬跑。
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from shared.observability import now_iso  # noqa: E402
from acceptance_matrix import classify  # noqa: E402  P1：可验收性用「能否生成可执行断言」判定

REQUIRED_FIELDS = ("spec_id", "title", "goal", "requirements", "acceptance")

# 需求编号：REQ-1 / FR-2 / US_3 / R4 都认，作业 1 的产物常见这几种写法
REQ_PATTERN = re.compile(r"\b(?:REQ|FR|US|SR|R)[-_]?\d+\b")

# 一条验收标准至少要能落到「跑一下看得出结果」，这些词是弱判据，只提示不阻塞
VERIFIABLE_WORDS = (
    "能", "可", "通过", "运行", "执行", "输出", "打印", "返回", "显示", "生成",
    "退出码", "报错", "命令行", "必须", "应当", "支持",
    "test", "assert", "pytest", "unittest", "exit",
)

MIN_ACCEPTANCE_LEN = 6


def _text(raw: Any) -> str:
    return raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)


def _finding(code: str, severity: str, message: str, ref: str = "") -> dict[str, str]:
    """一条评审发现。severity：blocker（no-go）/ warning / info。"""
    return {"code": code, "severity": severity, "message": message, "ref": ref}


def _req_id(text: str) -> str:
    match = REQ_PATTERN.search(text)
    return match.group(0) if match else ""


def _requirement_id(raw: Any) -> str:
    if isinstance(raw, dict):
        return str(raw.get("id") or raw.get("requirement_id") or "").strip()
    return _req_id(raw) if isinstance(raw, str) else ""


def _is_verifiable(text: str) -> bool:
    """能否落到一条可执行断言（P1 升级）。

    旧口径只查「能/可/通过」等关键词——太弱，「能运行」也算可验收。
    新口径要求文本能被归类成一种具体断言（CLI 命令 / 单测 / 退出码 /
    产物文件 / 输出匹配），归不出类就是不可验收。
    """
    return classify(text) != "unverifiable"


# ---------------------------------------------------------------- 规则评审

def _rule_review(spec: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, str]] = []

    for field_name in REQUIRED_FIELDS:
        if spec.get(field_name) in (None, "", [], {}):
            findings.append(
                _finding("missing_field", "blocker", f"缺少必填字段：{field_name}", field_name)
            )

    requirements = spec.get("requirements", [])
    if not isinstance(requirements, list):
        findings.append(_finding("bad_requirements", "blocker", "requirements 必须是数组", "requirements"))
        requirements = []

    seen_ids: dict[str, int] = {}
    for index, raw in enumerate(requirements):
        text = _text(raw).strip()
        ref = f"requirements[{index}]"
        if not text:
            findings.append(_finding("empty_requirement", "blocker", f"{ref} 是空的", ref))
            continue
        req_id = _requirement_id(raw)
        if not req_id:
            findings.append(
                _finding("no_requirement_id", "warning", f"{ref} 没有 REQ 编号，拆解后无法追溯到规格：{text[:40]}", ref)
            )
        elif req_id in seen_ids:
            findings.append(
                _finding("duplicate_requirement_id", "blocker", f"{ref} 与 requirements[{seen_ids[req_id]}] 编号重复：{req_id}", ref)
            )
        else:
            seen_ids[req_id] = index

    acceptance = spec.get("acceptance", [])
    if not isinstance(acceptance, list):
        findings.append(_finding("bad_acceptance", "blocker", "acceptance 必须是数组", "acceptance"))
        acceptance = []
    for index, item in enumerate(acceptance):
        text = str(item).strip()
        ref = f"acceptance[{index}]"
        if len(text) < MIN_ACCEPTANCE_LEN:
            findings.append(
                _finding("acceptance_too_short", "warning", f"{ref} 太短、不可验收：{text!r}", ref)
            )
        elif not _is_verifiable(text):
            findings.append(
                _finding("acceptance_not_checkable", "warning", f"{ref} 看不出怎么验证：{text[:40]}", ref)
            )

    # 规格里自带的任务（作业 1 可能给出草案）：只查结构，不替它拆解
    tasks = spec.get("tasks", [])
    if tasks and not isinstance(tasks, list):
        findings.append(_finding("bad_tasks", "blocker", "tasks 必须是数组", "tasks"))
    elif isinstance(tasks, list):
        ids = [str(task.get("task_id", "")).strip() for task in tasks if isinstance(task, dict)]
        if any(not task_id for task_id in ids):
            findings.append(_finding("task_without_id", "warning", "tasks 里有条目缺 task_id", "tasks"))
        duplicates = sorted({task_id for task_id in ids if task_id and ids.count(task_id) > 1})
        if duplicates:
            findings.append(_finding("duplicate_task_id", "blocker", f"tasks 里 task_id 重复：{', '.join(duplicates)}", "tasks"))
        known = set(ids)
        for task in tasks:
            if not isinstance(task, dict):
                continue
            for dep in task.get("depends_on", []) or []:
                if str(dep) not in known:
                    findings.append(
                        _finding(
                            "task_dependency_missing",
                            "blocker",
                            f"tasks 里 {task.get('task_id')} 依赖了不存在的任务 {dep}",
                            "tasks",
                        )
                    )

        cycle = _find_cycle({str(task.get("task_id", "")): [str(d) for d in (task.get("depends_on") or [])] for task in tasks if isinstance(task, dict)})
        if cycle:
            findings.append(
                _finding("task_cycle", "blocker", "tasks 依赖成环：" + "→".join(cycle), "tasks")
            )

    req_with_id = sum(1 for raw in requirements if _requirement_id(raw))
    testable = sum(1 for item in acceptance if len(str(item).strip()) >= MIN_ACCEPTANCE_LEN and _is_verifiable(str(item)))
    present = sum(1 for field_name in REQUIRED_FIELDS if spec.get(field_name) not in (None, "", [], {}))

    scores = {
        "completeness": round(present / len(REQUIRED_FIELDS), 3),
        "traceability": round(req_with_id / len(requirements), 3) if requirements else 0.0,
        "testability": round(testable / len(acceptance), 3) if acceptance else 0.0,
    }
    scores["overall"] = round(
        scores["completeness"] * 0.4 + scores["traceability"] * 0.3 + scores["testability"] * 0.3, 3
    )

    return {"findings": findings, "scores": scores, "requirement_ids": sorted(seen_ids)}


def _find_cycle(dag: dict[str, list[str]]) -> list[str]:
    """返回具体环路径（如 T3→T5→T3）；无环返回空列表。"""
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str]:
        state[node] = 1
        stack.append(node)
        for dep in dag.get(node, []):
            if dep not in dag:
                continue
            if state.get(dep) == 1:
                return stack[stack.index(dep):] + [dep]
            if state.get(dep, 0) == 0:
                found = visit(dep)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return []

    for node in dag:
        if state.get(node, 0) == 0:
            found = visit(node)
            if found:
                return found
    return []


# ---------------------------------------------------------------- 模型评审

def _strip_fence(text: str) -> str:
    text = text.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()[1:]
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip().startswith("```"):
        lines.pop()
    return "\n".join(lines).strip()


def _llm_review(spec: dict[str, Any], client: Any) -> Optional[dict[str, Any]]:
    """让模型挑问题。返回 None 表示没评（没模型/调用失败/输出不合法）。"""
    if client is None or getattr(client, "mode", "offline") != "live":
        return None
    prompt = (
        "你是软件需求评审员。请评审下面这份设计规格，只输出一个 JSON 对象，字段：\n"
        '{"conclusion": "go 或 no-go", "gaps": ["阻塞性缺口"], '
        '"ambiguities": ["有歧义、但还能确定实现方式的点"], '
        '"non_acceptable": ["写了但没法验收的验收标准"], '
        '"suggestions": ["可以写得更细、但不影响开工的建议"]}\n\n'
        "判定口径（很重要，请严格区分）：\n"
        "- gaps 只放**阻塞项**：缺核心功能、需求自相矛盾、技术上不可实现、完全没有验收标准。\n"
        "- 只是「没写细、可以补充、建议加字段/加异常处理」→ 放 suggestions，**不要放 gaps**。\n"
        "- 有歧义但开发者能自己定一个合理做法 → 放 ambiguities。\n"
        "- conclusion 只有存在真正阻塞项时才写 no-go；只是不够详细一律写 go。\n\n"
        "设计规格：\n" + json.dumps(spec, ensure_ascii=False)[:8000]
    )
    try:
        response = client.call(prompt, system="你是严谨但务实的评审员，只输出 JSON。", json_mode=True)
    except Exception:
        return None
    if not getattr(response, "called", False):
        return None
    try:
        data = json.loads(_strip_fence(response.text))
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    for key in ("gaps", "ambiguities", "non_acceptable", "suggestions"):
        if not isinstance(data.get(key), list):
            data[key] = []
    data["conclusion"] = "no-go" if str(data.get("conclusion", "")).lower().startswith("no") else "go"
    data["model"] = getattr(response, "model", None)
    return data


# ---------------------------------------------------------------- 对外入口

def review_spec(
    spec: dict[str, Any],
    mode: str = "offline",
    client: Any = None,
    strict: bool = False,
) -> dict[str, Any]:
    """评审设计规格，返回结构化评审记录。

    结论分三档：
    - no-go：规则发现硬缺口（缺字段、编号重复、依赖非法…），或者 strict=True 且模型判 no-go；
    - go-with-risks：规则通过，但模型提了风险（歧义/建议/它认为的缺口），记录但不拦流程；
    - go：两边都没意见。

    为什么默认不让模型的 no-go 直接拦流程：门禁必须确定性、可复现；
    模型负责「发现问题」，规则负责「决定能不能开工」，模型意见全部进 risks 供人判断。
    想按模型意见严格拦截，加 --strict-review。
    """
    rule = _rule_review(spec)
    findings: list[dict[str, str]] = list(rule["findings"])
    model_review = _llm_review(spec, client) if mode == "live" else None
    reviewer = "rules"
    model_called = False
    model: Optional[str] = None
    risks: list[str] = []
    model_conclusion: Optional[str] = None

    if model_review is not None:
        reviewer = "rules+llm"
        model_called = True
        model = model_review.get("model")
        model_conclusion = model_review["conclusion"]
        for gap in model_review["gaps"]:
            risks.append(str(gap))
            findings.append(_finding("llm_gap", "risk", str(gap)))
        for item in model_review["ambiguities"]:
            risks.append(str(item))
            findings.append(_finding("llm_ambiguity", "warning", str(item)))
        for item in model_review["non_acceptable"]:
            risks.append(str(item))
            findings.append(_finding("llm_non_acceptable", "warning", str(item)))
        for item in model_review["suggestions"]:
            findings.append(_finding("llm_suggestion", "info", str(item)))
        if strict and model_conclusion == "no-go":
            findings.append(_finding("llm_no_go", "blocker", "模型评审判定不可进入拆解（严格模式）"))
    elif mode == "live":
        findings.append(
            _finding("llm_unavailable", "info", "模型评审没有返回可用结果，已退回规则评审")
        )

    gaps = [f["message"] for f in findings if f["severity"] == "blocker"]
    ambiguities = [f["message"] for f in findings if f["code"] in ("no_requirement_id", "llm_ambiguity")]
    non_acceptable = [
        f["message"]
        for f in findings
        if f["code"] in ("acceptance_too_short", "acceptance_not_checkable", "llm_non_acceptable")
    ]
    suggestions = [f["message"] for f in findings if f["severity"] == "info"]

    if gaps:
        conclusion = "no-go"
        summary = f"发现 {len(gaps)} 处缺口，需先补齐规格"
    elif risks:
        conclusion = "go-with-risks"
        summary = f"规则校验通过，模型提出 {len(risks)} 条风险（已记录，不拦流程）"
    else:
        conclusion = "go"
        summary = "规格完整，可进入任务拆解"

    return {
        "spec_id": spec.get("spec_id", ""),
        "conclusion": conclusion,
        "model_conclusion": model_conclusion,
        "strict": strict,
        "gaps": gaps,
        "risks": risks,
        "ambiguities": ambiguities,
        "non_acceptable": non_acceptable,
        "suggestions": suggestions,
        "findings": findings,
        "scores": rule["scores"],
        "requirement_ids": rule["requirement_ids"],
        "reviewer": reviewer,
        "model_called": model_called,
        "model": model,
        # mode 记的是「实际有没有调到模型」；requested_mode 记的是调用方要的模式
        "mode": "live" if model_called else "offline",
        "requested_mode": mode,
        "checked_at": now_iso(),
        "summary": summary,
    }


def validate_spec_schema(spec: dict[str, Any]) -> list[dict[str, str]]:
    """S1 设计规格模板校验。

    兼容旧口径（requirements 为 "REQ-1 ..." 字符串），同时支持标准对象格式：
      {"id": "REQ-1", "text": "...", "acceptance": ["可执行断言"]}
    返回 findings；severity=blocker 的项会让 S1 直接失败，不进入评审。
    """
    findings: list[dict[str, str]] = []
    if not isinstance(spec, dict):
        return [_finding("spec_not_object", "blocker", "设计规格顶层必须是 JSON 对象", "spec")]
    for field_name in ("spec_id", "title", "goal"):
        value = spec.get(field_name)
        if not isinstance(value, str) or not value.strip():
            findings.append(_finding("missing_field", "blocker", f"缺少必填字段：{field_name}", field_name))
    for field_name in ("requirements", "acceptance"):
        value = spec.get(field_name)
        if not isinstance(value, list) or not value:
            findings.append(_finding("missing_field", "blocker", f"缺少必填字段或不是非空数组：{field_name}", field_name))

    requirements = spec.get("requirements") if isinstance(spec.get("requirements"), list) else []
    seen_requirements: dict[str, int] = {}
    legacy_requirements = 0
    for index, raw in enumerate(requirements):
        ref = f"requirements[{index}]"
        if isinstance(raw, str):
            legacy_requirements += 1
            text = raw.strip()
            if not text:
                findings.append(_finding("empty_requirement", "blocker", f"{ref} 是空的", ref))
                continue
            req_id = _req_id(text)
            if not req_id:
                findings.append(_finding("no_requirement_id", "blocker", f"{ref} 没有需求编号（如 REQ-1）", ref))
            elif req_id in seen_requirements:
                findings.append(_finding(
                    "duplicate_requirement_id", "blocker",
                    f"{ref} 与 requirements[{seen_requirements[req_id]}] 编号重复：{req_id}", ref,
                ))
            else:
                seen_requirements[req_id] = index
            continue
        if not isinstance(raw, dict):
            findings.append(_finding("bad_requirement", "blocker", f"{ref} 必须是字符串或对象", ref))
            continue
        req_id = str(raw.get("id") or raw.get("requirement_id") or "").strip()
        text = str(raw.get("text") or raw.get("description") or "").strip()
        if not req_id:
            findings.append(_finding("no_requirement_id", "blocker", f"{ref} 缺少 id", ref))
        elif req_id in seen_requirements:
            findings.append(_finding(
                "duplicate_requirement_id", "blocker",
                f"{ref} 与 requirements[{seen_requirements[req_id]}] 编号重复：{req_id}", ref,
            ))
        else:
            seen_requirements[req_id] = index
        if not text:
            findings.append(_finding("empty_requirement", "blocker", f"{ref} 缺少 text/description", ref))
        req_acceptance = raw.get("acceptance")
        if not isinstance(req_acceptance, list) or not [item for item in req_acceptance if str(item).strip()]:
            findings.append(_finding(
                "requirement_without_acceptance", "blocker",
                f"{ref}（{req_id or '无编号'}）缺少可测的 acceptance", ref,
            ))
        elif not any(_is_verifiable(str(item)) for item in req_acceptance):
            findings.append(_finding(
                "requirement_acceptance_not_verifiable", "warning",
                f"{ref} 的 acceptance 看不出可执行验证方式", ref,
            ))
    if legacy_requirements:
        findings.append(_finding(
            "legacy_requirement_format", "warning",
            "requirements 仍是字符串格式；新规格请用 {id, text, acceptance[]} 对象格式", "requirements",
        ))

    acceptance = spec.get("acceptance") if isinstance(spec.get("acceptance"), list) else []
    for index, item in enumerate(acceptance):
        if isinstance(item, str) and item.strip() and not _is_verifiable(item):
            findings.append(_finding(
                "acceptance_not_verifiable", "warning",
                f"acceptance[{index}] 看不出如何验证：{item[:60]}", f"acceptance[{index}]",
            ))

    plans = spec.get("execution_plan") or spec.get("tasks") or []
    if plans and not isinstance(plans, list):
        findings.append(_finding("bad_execution_plan", "blocker", "execution_plan/tasks 必须是数组", "execution_plan"))
        plans = []
    if isinstance(plans, list) and plans:
        task_ids: list[str] = []
        for index, raw in enumerate(plans):
            ref = f"execution_plan[{index}]"
            if not isinstance(raw, dict):
                findings.append(_finding("bad_execution_plan_task", "blocker", f"{ref} 必须是对象", ref))
                continue
            task_id = str(raw.get("task_id") or "").strip()
            if not task_id:
                findings.append(_finding("task_without_id", "blocker", f"{ref} 缺少 task_id", ref))
                continue
            if task_id in task_ids:
                findings.append(_finding("duplicate_task_id", "blocker", f"execution_plan 里 task_id 重复：{task_id}", ref))
            task_ids.append(task_id)
        known_tasks = set(task_ids)
        known_requirements = set(seen_requirements)
        for index, raw in enumerate(plans):
            if not isinstance(raw, dict):
                continue
            ref = f"execution_plan[{index}]"
            for dep in raw.get("depends_on") or []:
                if str(dep) not in known_tasks:
                    findings.append(_finding(
                        "task_dependency_missing", "blocker",
                        f"{ref}（{raw.get('task_id')}）依赖了不存在的任务：{dep}", ref,
                    ))
            spec_ref = str(raw.get("spec_ref") or "").strip()
            if spec_ref and known_requirements and spec_ref not in known_requirements:
                findings.append(_finding(
                    "spec_ref_not_traceable", "blocker",
                    f"{ref}（{raw.get('task_id')}）的 spec_ref 不在需求编号里：{spec_ref}", ref,
                ))
        cycle = _find_cycle({
            str(task.get("task_id", "")): [str(dep) for dep in (task.get("depends_on") or [])]
            for task in plans if isinstance(task, dict)
        })
        if cycle:
            findings.append(_finding("task_cycle", "blocker", "execution_plan 依赖成环：" + "→".join(cycle), "execution_plan"))
    return findings


def review_checks(report: dict[str, Any], spec: dict[str, Any]) -> list[dict[str, Any]]:
    """S2 的结构化验证项（供阶段 verification.checks 落盘）。"""
    findings = report.get("findings") or []
    blockers = [item for item in findings if isinstance(item, dict) and item.get("severity") == "blocker"]
    expected_ids: set[str] = set()
    for raw in spec.get("requirements") or []:
        rid = _requirement_id(raw)
        if rid:
            expected_ids.add(rid)
    reported_ids = {str(item) for item in (report.get("requirement_ids") or [])}
    missing_ids = sorted(expected_ids - reported_ids)
    scores = report.get("scores") or {}
    score_keys = {"completeness": "完整性", "traceability": "可追溯性", "testability": "可测试性", "overall": "综合"}
    scores_ok = all(
        isinstance(scores.get(key), (int, float)) and 0 <= float(scores.get(key)) <= 1
        for key in score_keys
    )
    conclusion = report.get("conclusion")
    return [
        {"name": "结论合法", "passed": conclusion in {"go", "go-with-risks", "no-go"},
         "detail": f"conclusion={conclusion}"},
        {"name": "无 blocker 阻断项", "passed": not blockers,
         "detail": f"blocker {len(blockers)} 条"},
        {"name": "需求编号全部进入报告", "passed": not missing_ids,
         "detail": f"缺少 {missing_ids}" if missing_ids else f"{len(expected_ids)} 个需求编号均在报告中"},
        {"name": "评分完整且合法", "passed": scores_ok,
         "detail": "、".join(f"{label} {scores.get(key, '未提供')}" for key, label in score_keys.items())},
    ]


def _md_text(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return str(text).replace("|", "\\|").replace("\n", " ")


def render_review_markdown(report: dict[str, Any]) -> str:
    """把 review-report.json 转成可读的 Markdown（长文本可视化用）。"""
    lines: list[str] = ["# 规格评审报告", ""]
    lines.append(f"- 规格：`{report.get('spec_id', '—')}`")
    lines.append(f"- 结论：**{report.get('conclusion', '—')}** — {report.get('summary', '')}")
    lines.append(f"- 评审方：{report.get('reviewer', '—')}　模式：{report.get('mode', '—')}"
                 f"　模型：{report.get('model') or '未调用在线模型'}")
    lines.append(f"- 检查时间：{report.get('checked_at', '—')}")
    scores = report.get("scores") or {}
    if scores:
        lines += ["", "## 评分", "", "| 维度 | 分数 |", "|---|---|"]
        for key, value in scores.items():
            lines.append(f"| {_md_text(key)} | {_md_text(value)} |")
    findings = report.get("findings") or []
    if findings:
        lines += ["", "## 问题清单", ""]
        for severity in ("blocker", "warning", "info"):
            group = [item for item in findings if isinstance(item, dict) and item.get("severity") == severity]
            if not group:
                continue
            lines.append(f"### {severity}（{len(group)}）")
            for item in group:
                ref = item.get("ref") or ""
                suffix = f"（{ref}）" if ref else ""
                lines.append(f"- `{item.get('code', '')}` {item.get('message', '')}{suffix}")
            lines.append("")
    for label, key in (("缺口", "gaps"), ("风险", "risks"), ("歧义", "ambiguities"),
                       ("不可验收", "non_acceptable"), ("建议", "suggestions")):
        items = report.get(key) or []
        if not items:
            continue
        lines += ["", f"## {label}", ""]
        lines += [f"- {_md_text(item)}" for item in items]
    requirement_ids = report.get("requirement_ids") or []
    if requirement_ids:
        lines += ["", "## 需求编号", "", ", ".join(f"`{item}`" for item in requirement_ids)]
    return "\n".join(lines) + "\n"


def write_review_report(report: dict[str, Any], output_dir: str | Path) -> Path:
    target = Path(output_dir) / "review-report.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown = Path(output_dir) / "review-report.md"
    markdown.write_text(render_review_markdown(report), encoding="utf-8")
    return target


def load_spec(path: str | Path) -> dict[str, Any]:
    """读取设计规格；文件不存在或不是 JSON 对象时明确报错。"""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"设计规格不存在：{source}")
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"设计规格不是合法 JSON：{source}（{exc}）") from exc
    if not isinstance(data, dict):
        raise ValueError(f"设计规格顶层必须是 JSON 对象：{source}")
    return data
