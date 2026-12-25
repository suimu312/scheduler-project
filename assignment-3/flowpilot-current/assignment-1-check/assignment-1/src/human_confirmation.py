"""Apply explicit human decisions to a new, auditable specification revision.

This module is deliberately pure: callers choose a new directory and persist the
returned artifacts atomically. It never calls a model, edits source files, changes
task dependencies, or claims that a revised specification has passed review.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import difflib
import hashlib
import json
import re
from typing import Any


_BASE_FILES = (
    "requirement-spec.json", "design-spec.json", "design-spec.trace.json",
    "review-report.json", "run-summary.json", "gates.json", "raw-input.json",
)
_CONTRACT_FIELDS = {"spec_id", "title", "goal", "requirements", "tasks", "acceptance"}
_TASK_FIELDS = {"task_id", "name", "depends_on", "description"}
_ACTIONS = {"accept", "reject", "modify"}
_PRECEDENCE = ("以下是人工确认后的有效口径。如与本文件其他需求、任务原描述或验收口径冲突，"
               "以对应的人工确认口径为准；未采纳项不得作为本期新增实现要求。"
               "这些是规格决定，尚未经模型重新评审或代码测试。")


class ConfirmationError(ValueError):
    """A malformed, stale, ambiguous or empty confirmation request."""


def _digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _json(artifacts: dict[str, Any]) -> dict[str, Any]:
    return artifacts["json"] if isinstance(artifacts.get("json"), dict) else artifacts


def _baseline(artifacts: dict[str, Any]) -> dict[str, Any]:
    values = _json(artifacts)
    audit = values.get("human-decisions.json") or {}
    baseline = audit.get("baseline")
    if isinstance(baseline, dict):
        return deepcopy(baseline)
    return {name: deepcopy(values[name]) for name in _BASE_FILES if name in values}


def _clean(text: str) -> tuple[str, str]:
    """Remove discussion provenance, retaining the actual proposed business rule."""
    text = text.strip()
    match = re.match(r"^D\d+\s*\[([^]]+)\]\s*(.*)$", text, re.S)
    facet = ""
    if match:
        facet, text = match.groups()
    text = re.split(r"[；;（(]\s*(?:支持方|支持|第\s*\d+\s*轮提出)", text, maxsplit=1)[0]
    text = re.sub(r"[（(]第\s*\d+\s*轮提出[）)]\s*$", "", text).strip()
    return facet, text


def _needs_text(text: str, proposal: str, facet: str) -> bool:
    # A question is not an answer. Decorated proposal statements may mention a
    # later confirmation in commentary; do not turn a question into a default.
    return (not proposal or "二选一" in proposal or bool(re.search(r"[?？]|待.{0,24}确认|需.{0,24}确认", proposal)) or
            (not facet and bool(re.search(r"[?？]|是否|还是|能否|需.{0,6}确认", text))))


def _items(baseline: dict[str, Any]) -> list[dict[str, Any]]:
    requirement = baseline.get("requirement-spec.json") or {}
    review = baseline.get("review-report.json") or {}
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for index, raw in enumerate(requirement.get("open_items") or []):
        text = str(raw.get("text") or raw.get("message") or "") if isinstance(raw, dict) else str(raw)
        if not text.strip():
            continue
        facet, proposal = _clean(text)
        question = _needs_text(text, proposal, facet)
        kind = {"约束": "constraint", "非目标": "non_goal", "验收": "acceptance",
                "功能": "requirement", "目标": "requirement"}.get(facet, "question" if question else "requirement")
        target = raw.get("target", "") if isinstance(raw, dict) else ""
        if not target:
            targets = re.findall(r"\b[RT]\d+\b", text)
            target = ",".join(dict.fromkeys(targets))
        items.append({
            "id": "REQ-" + _digest([index, text])[:12],
            "source": "requirement-spec.open_items", "category": "requirement",
            "required": True, "text": text, "proposal": "" if question else proposal,
            "kind": kind, "target": target, "requires_text": question,
            "requires_note": False, "original_index": index,
        })
    # Only the final review round remains actionable; earlier findings may have
    # already been repaired. open_for_human duplicates final majors in real runs.
    rounds = review.get("rounds") or []
    latest = rounds[-1] if rounds and isinstance(rounds[-1], dict) else review
    for field in ("majors", "minors", "open_for_human"):
        entries = review.get(field, []) if field == "open_for_human" else latest.get(field, [])
        for raw in entries or []:
            if not isinstance(raw, dict):
                raw = {"message": str(raw)}
            text, proposal, target = (str(raw.get(key) or "").strip() for key in ("message", "fix", "target"))
            if not text:
                continue
            identity = (target, text, proposal)
            if identity in seen:
                continue
            seen.add(identity)
            items.append({
                "id": "RVW-" + _digest(identity)[:12],
                "source": "review-report." + field, "category": "review",
                "required": False, "text": text, "proposal": proposal,
                "kind": "review", "target": target,
                "requires_text": _needs_text(proposal, proposal, "review"),
                "requires_note": False,
            })
    return items


def _subject(text: str) -> str:
    text = re.split(r"[：:；;，,。]", text, maxsplit=1)[0]
    text = re.sub(r"[（(][^）)]*[）)]", "", text)
    return re.sub(r"\s|固定且|本期|不额外|暂不|不做|不提供|禁止|无需", "", text)[:60]


def _polarity(kind: str, text: str) -> str:
    # A constraint saying "do not implement X" agrees with a non-goal X.
    if kind == "non_goal" or re.search(r"不做|不提供|不实现|不引入|不额外|禁止|无需|暂不|不承诺", text):
        return "exclude"
    return "include"


def _conflicts(items: list[dict[str, Any]], decisions: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    # Conservative detection of mutually accepted inclusion/exclusion of the
    # same subject. This is an aid, not a substitute for semantic revalidation.
    adopted = [(item, decisions[item["id"]]) for item in items if item["id"] in decisions
               and decisions[item["id"]]["action"] in ("accept", "modify")]
    result = []
    for index, (left, ld) in enumerate(adopted):
        for right, rd in adopted[index + 1:]:
            if {left["kind"], right["kind"]} != {"constraint", "non_goal"}:
                continue
            if _polarity(left["kind"], ld.get("text") or left["proposal"]) == _polarity(
                    right["kind"], rd.get("text") or right["proposal"]):
                continue
            ls = _subject(ld.get("text") or left["proposal"])
            rs = _subject(rd.get("text") or right["proposal"])
            similarity = difflib.SequenceMatcher(None, ls, rs)
            match = similarity.find_longest_match(0, len(ls), 0, len(rs)).size
            if min(len(ls), len(rs)) >= 6 and (similarity.ratio() >= .72 or match >= 10):
                result.append({"ids": [left["id"], right["id"]],
                               "message": "同一事项同时被列为实施约束和非目标，请修改为一致的明确结论。"})
    return result


def _structure_findings(baseline: dict[str, Any]) -> list[dict[str, Any]]:
    """Use existing core validators; a confirmation cannot erase old blockers."""
    from requirement import validate_requirement
    from design import validate_design

    req = baseline.get("requirement-spec.json") or {}
    rich = baseline.get("design-spec.trace.json")
    summary = baseline.get("run-summary.json") or {}
    config = deepcopy(summary.get("config") or {})
    config.setdefault("min_requirements", 1)
    config.setdefault("min_tasks", 1)
    config.setdefault("max_tasks", max(1, len((rich or {}).get("tasks") or [])))
    raw = baseline.get("raw-input.json") or {}
    try:
        problems = validate_requirement(req, config, available_lines=len(raw.get("raw_requirements") or []))
        if not isinstance(rich, dict):
            problems.append({"severity": "blocker", "target": "design-spec.trace.json",
                             "message": "缺少含需求引用的设计溯源文件，无法验证每条需求有任务承接。",
                             "fix": "先生成完整设计规格后再完成人工确认。"})
        else:
            problems += validate_design(rich, req, config)
        return [problem for problem in problems if problem.get("severity") == "blocker"]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return [{"severity": "blocker", "target": "specification",
                 "message": "规格结构不完整，无法完成原有校验：" + str(exc),
                 "fix": "先修复原规格的结构问题，再保存确认版本。"}]


def catalog(artifacts: dict[str, Any]) -> dict[str, Any]:
    """Return a stable, optimistic-versioned catalog and saved decisions."""
    values = _json(artifacts)
    baseline = _baseline(artifacts)
    if not isinstance(baseline.get("requirement-spec.json"), dict):
        raise ConfirmationError("本次运行尚未生成需求规格，暂不能人工确认。")
    audit = values.get("human-decisions.json") or {}
    decisions = deepcopy(audit.get("decisions") or [])
    decision_map = {row["id"]: row for row in decisions}
    items = _items(baseline)
    for item in items:
        item["decision"] = deepcopy(decision_map.get(item["id"]))
    required = [item for item in items if item["required"]]
    resolved = sum(item["id"] in decision_map for item in items)
    required_resolved = sum(item["id"] in decision_map for item in required)
    conflicts = _conflicts(items, decision_map)
    blockers = _structure_findings(baseline)
    counts = {"total": len(items), "required": len(required), "advisory": len(items) - len(required),
              "resolved": resolved, "required_resolved": required_resolved,
              "advisory_resolved": resolved - required_resolved,
              "pending": len(required) - required_resolved,
              "advisory_pending": len(items) - len(required) - resolved + required_resolved,
              "conflicts": len(conflicts), "blockers": len(blockers)}
    return {
        "version": _digest({"baseline": baseline, "decisions": decisions,
                            "revision_id": audit.get("revision_id"),
                            "effective_docs": {name: values.get(name) for name in (
                                "requirement-spec.json", "design-spec.json", "design-spec.trace.json",
                                "review-report.json")}}),
        "items": items, "decisions": decisions, "counts": counts,
        "conflicts": conflicts, "blockers": blockers,
        "status": "draft" if counts["pending"] or conflicts or blockers else "confirmed",
        "needs_revalidation": True, "revision_id": audit.get("revision_id"),
        "parent_run_id": audit.get("parent_run_id"),
    }


def _validate_contract(spec: Any) -> None:
    if not isinstance(spec, dict) or set(spec) != _CONTRACT_FIELDS:
        raise ConfirmationError("设计规格必须严格包含约定的六个字段。")
    for key in ("spec_id", "title", "goal"):
        if not isinstance(spec[key], str) or not spec[key].strip():
            raise ConfirmationError(f"设计规格 {key} 必须是非空文本。")
    for key in ("requirements", "acceptance"):
        if not isinstance(spec[key], list) or not spec[key]:
            raise ConfirmationError(f"设计规格 {key} 必须是非空文本数组。")
        ids_seen = set()
        for value in spec[key]:
            if isinstance(value, str) and value.strip():
                continue
            if key == "requirements" and isinstance(value, dict):
                rid, text, acceptance = value.get("id"), value.get("text"), value.get("acceptance")
                if (isinstance(rid, str) and rid.strip() and rid not in ids_seen
                        and isinstance(text, str) and text.strip()
                        and isinstance(acceptance, list) and acceptance
                        and all(isinstance(line, str) and line.strip() for line in acceptance)):
                    ids_seen.add(rid)
                    continue
            raise ConfirmationError(f"设计规格 {key} 的条目无效；需求对象须有唯一 id、text 与验收数组。")
    tasks = spec["tasks"]
    if not isinstance(tasks, list) or not tasks:
        raise ConfirmationError("设计规格缺少可执行任务。")
    ids = set()
    for task in tasks:
        if not isinstance(task, dict) or set(task) != _TASK_FIELDS:
            raise ConfirmationError("任务必须严格包含 task_id、name、depends_on、description。")
        if not all(isinstance(task[key], str) and task[key].strip() for key in ("task_id", "name", "description")):
            raise ConfirmationError("任务编号、名称和描述必须是非空文本。")
        tid, deps = task["task_id"], task["depends_on"]
        if tid in ids:
            raise ConfirmationError("设计规格包含重复任务编号。")
        ids.add(tid)
        if not isinstance(deps, list) or not all(isinstance(dep, str) and dep.strip() for dep in deps):
            raise ConfirmationError("任务依赖必须是文本数组。")
        if len(deps) != len(set(deps)):
            raise ConfirmationError("任务依赖重复。")
    graph = {task["task_id"]: set(task["depends_on"]) for task in tasks}
    if any(not deps <= ids for deps in graph.values()):
        raise ConfirmationError("任务依赖引用不存在的编号。")
    done = set()
    while len(done) < len(ids):
        ready = {tid for tid, deps in graph.items() if tid not in done and deps <= done}
        if not ready:
            raise ConfirmationError("任务依赖存在循环。")
        done.update(ready)


def _line(item: dict[str, Any], decision: dict[str, Any]) -> str:
    action = decision["action"]
    original = item["proposal"] or item["text"]
    effective = decision.get("text") or original
    scope = "（适用 " + item["target"] + "）" if item["target"] else "（全局）"
    if action == "reject":
        line = f"[{item['id']}] 不采纳{scope}：{original}。理由：{decision['note']}。"
        if decision.get("text"):
            line += "替代口径：" + decision["text"]
        else:
            line += "该候选约定不构成本期实现要求，不据此自动采用相反方案。"
        return line
    return f"[{item['id']}] {'修改后采用' if action == 'modify' else '采用'}{scope}：{effective}"


def _remove_rule(values: list[Any], original: str) -> list[Any]:
    normalized = re.sub(r"\s|[。；;]$", "", original)
    return [value for value in values if re.sub(r"\s|[。；;]$", "", str(value)) != normalized]


def apply(artifacts: dict[str, Any], decisions: list[dict[str, Any]], expected_version: str, *,
          revision_id: str, parent_run_id: str, decided_at: str | None = None,
          parent_history_id: str | None = None) -> dict[str, Any]:
    """Build an independent draft/confirmed revision without mutating input.

    Decisions are a patch: unspecified previously saved decisions remain. Each
    save regenerates effective files from the original baseline, avoiding stale
    accepted clauses when somebody later changes their decision.
    """
    current = catalog(artifacts)
    if not isinstance(expected_version, str) or expected_version != current["version"]:
        raise ConfirmationError("确认列表已经更新，请刷新后重新提交。")
    if not isinstance(revision_id, str) or not revision_id.strip() or not parent_run_id:
        raise ConfirmationError("人工确认版本缺少运行来源。")
    if not isinstance(decisions, list) or not decisions:
        raise ConfirmationError("请至少决定一项后再保存。")
    at = decided_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    known = {item["id"]: item for item in current["items"]}
    saved = {row["id"]: deepcopy(row) for row in current["decisions"]}
    touched = set()
    changes = []
    for row in decisions:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] not in known:
            raise ConfirmationError("提交包含未知确认事项。")
        iid = row["id"]
        if iid in touched:
            raise ConfirmationError("同一确认事项不能重复提交。")
        touched.add(iid)
        action = row.get("action")
        if not isinstance(action, str) or action not in _ACTIONS:
            raise ConfirmationError("请选择接受、不采纳或修改。")
        text, note = row.get("text", ""), row.get("note", "")
        if not isinstance(text, str) or not isinstance(note, str):
            raise ConfirmationError("决定内容与说明必须是文本。")
        text, note = text.strip(), note.strip()
        if len(text) > 8000 or len(note) > 4000:
            raise ConfirmationError("决定内容过长，请简化后保存。")
        item = known[iid]
        if (action == "modify" or item["requires_text"]) and not text:
            raise ConfirmationError("该事项需要填写明确结论，不能只接受一个问题或未定方案。")
        if action == "reject" and not note:
            raise ConfirmationError("不采纳时请填写原因。")
        if text and (text == item["text"] or re.search(r"[?？]\s*$", text)):
            raise ConfirmationError("请填写明确答案，不要原样保存未决问题。")
        before = saved.get(iid)
        if before and all(before.get(key, "") == value for key, value in (("action", action), ("text", text), ("note", note))):
            continue
        decision = {"id": iid, "action": action, "text": text, "note": note,
                    "decided_by": "human", "decided_at": at, "revision_id": revision_id}
        changes.append({"id": iid, "previous": deepcopy(before), "decision": deepcopy(decision)})
        saved[iid] = decision
    if not changes:
        raise ConfirmationError("本次没有新的决定，无需重复保存。")
    baseline = _baseline(artifacts)
    _validate_contract(baseline.get("design-spec.json"))
    result = deepcopy(artifacts)
    values = _json(result)
    for name, value in baseline.items():
        values[name] = deepcopy(value)
    previous_audit = _json(artifacts).get("human-decisions.json") or {}
    ordered = [saved[item["id"]] for item in current["items"] if item["id"] in saved]
    values["human-decisions.json"] = {
        "schema": "human-confirmation/v1", "revision_id": revision_id,
        "parent_run_id": parent_run_id, "parent_history_id": parent_history_id,
        "root_run_id": previous_audit.get("root_run_id") or parent_run_id,
        "created_at": at, "decided_by": "human", "baseline": deepcopy(baseline),
        "decisions": ordered,
        "history": deepcopy(previous_audit.get("history") or []) + [{
            "revision_id": revision_id, "parent_run_id": parent_run_id, "decided_at": at,
            "changes": changes,
        }],
    }
    updated = catalog(result)
    audit = values["human-decisions.json"]
    audit.update({"status": updated["status"], "counts": deepcopy(updated["counts"]),
                  "conflicts": deepcopy(updated["conflicts"]), "blockers": deepcopy(updated["blockers"]),
                  "needs_revalidation": True})
    requirement, spec = values["requirement-spec.json"], values["design-spec.json"]
    rules = []
    rule_by_id = {}
    resolved_indices = set()
    for item in current["items"]:
        decision = saved.get(item["id"])
        if not decision:
            continue
        line = _line(item, decision)
        rules.append(line)
        rule_by_id[item["id"]] = line
        if item["required"]:
            resolved_indices.add(item["original_index"])
            field = "non_goals" if item["kind"] == "non_goal" else "constraints"
            requirement[field] = _remove_rule(requirement.get(field) or [], item["proposal"])
            # A rejection of an optional proposal is not an instruction to
            # implement its inverse. Keep that distinction in the effective text.
            if decision["action"] != "reject":
                requirement[field].append("人工确认：" + (decision.get("text") or item["proposal"]))
    requirement["open_items"] = [deepcopy(raw) for index, raw in enumerate(
        baseline["requirement-spec.json"].get("open_items") or []) if index not in resolved_indices]
    requirement["human_decisions"] = deepcopy(ordered)
    requirement["status"] = "human_confirmed_needs_revalidation" if updated["status"] == "confirmed" else "human_confirmation_draft"
    requirement["human_confirmation"] = {
        "revision_id": revision_id, "status": updated["status"],
        "counts": deepcopy(updated["counts"]), "needs_revalidation": True,
    }
    section = "\n\n【人工确认优先规则】\n" + _PRECEDENCE + "\n" + "\n".join(rules)
    requirement["goal"] = str(requirement.get("goal") or "") + section
    spec["goal"] += section
    # Keep requirement/task counts stable: assignment two may limit the number
    # of requirements included in prompts or turn each one into a fallback task.
    first = spec["requirements"][0]
    rule_note = "\n全局及定点人工确认规则见 goal 中【人工确认优先规则】，冲突时以人工规则为准。"
    if isinstance(first, dict):
        first["text"] += rule_note
    else:
        spec["requirements"][0] += rule_note
    global_lines = [rule_by_id[item["id"]] for item in current["items"]
                    if item["id"] in saved and not item["target"]]
    for task in spec["tasks"]:
        local_lines = [rule_by_id[item["id"]] for item in current["items"] if item["id"] in saved
                       and task["task_id"] in re.findall(r"\bT\d+\b", item["target"])]
        selected = global_lines + local_lines
        if selected:
            task["description"] += "\n\n【人工确认优先规则】\n" + _PRECEDENCE + "\n" + "\n".join(selected)
        else:
            task["description"] += "\n人工确认的全局及定点有效规则见规格 goal，适用时优先于原描述及验收口径。"
    for index, raw in enumerate(spec["requirements"]):
        match = re.match(r"\s*(R\d+)\b", raw.get("id", "") if isinstance(raw, dict) else raw)
        if not match:
            continue
        local_lines = [rule_by_id[item["id"]] for item in current["items"] if item["id"] in saved
                       and match.group(1) in re.findall(r"\bR\d+\b", item["target"])]
        if local_lines:
            note = "\n人工确认优先：" + "\n".join(local_lines)
            if isinstance(raw, dict):
                raw["text"] += note
            else:
                spec["requirements"][index] += note
    for index, row in enumerate(requirement.get("requirements") or []):
        if not isinstance(row, dict):
            continue
        local_lines = [rule_by_id[item["id"]] for item in current["items"] if item["id"] in saved
                       and str(row.get("id")) in re.findall(r"\bR\d+\b", item["target"])]
        if local_lines:
            row["human_confirmed_rules"] = local_lines
            row["ears"] = str(row.get("ears") or "") + "\n人工确认优先：" + "\n".join(local_lines)
    trace = values.get("design-spec.trace.json")
    if isinstance(trace, dict):
        trace["goal"] = spec["goal"]
        trace["requirements"] = deepcopy(spec["requirements"])
        for task in trace.get("tasks") or []:
            effective = next((row for row in spec["tasks"] if row["task_id"] == task.get("task_id")), None)
            if effective:
                task["description"] = effective["description"]
        trace["human_confirmation"] = deepcopy(requirement["human_confirmation"])
    _validate_contract(spec)
    validation = {"structural": "failed" if updated["blockers"] else "passed", "contract": "six-fields", "dependencies": "acyclic",
                  "semantic": "needs_revalidation", "model_review_rerun": False,
                  "code_tests_rerun": False, "conflicts": deepcopy(updated["conflicts"]),
                  "blockers": deepcopy(updated["blockers"])}
    audit["validation"] = validation
    review = values.setdefault("review-report.json", {})
    review["pre_confirmation"] = deepcopy(baseline.get("review-report.json") or {})
    review["verdict"] = "needs_revalidation"
    review["verdict_label"] = "人工确认版，待复核"
    review["score_scope"] = "pre_confirmation"
    review["human_confirmation"] = deepcopy(requirement["human_confirmation"])
    # The old rounds/scores are evidence from before this revision, not a new
    # judgment. Preserve them and make the temporal scope explicit.
    for round_ in review.get("rounds") or []:
        if isinstance(round_, dict):
            round_["scope"] = "pre_confirmation"
    prior_summary = baseline.get("run-summary.json") or {}
    summary = values.setdefault("run-summary.json", {})
    summary.update({"run_id": revision_id, "mode": "manual", "model": "human-confirmation",
                    "started": at, "finished": at, "duration_s": 0,
                    "status": "finished" if updated["status"] == "confirmed" else "draft",
                    "stopped_at": None, "human_confirmation": deepcopy(requirement["human_confirmation"]),
                    "lineage": {"parent_run_id": parent_run_id, "parent_history_id": parent_history_id,
                                "root_run_id": audit["root_run_id"], "kind": "human_confirmation"},
                    "pre_confirmation": {"run_id": prior_summary.get("run_id"),
                                         "review": deepcopy(prior_summary.get("review") or {}),
                                         "llm": deepcopy(prior_summary.get("llm") or {}),
                                         "mode": prior_summary.get("mode"), "model": prior_summary.get("model")},
                    "llm": {"mode": "manual", "model": "human-confirmation", "calls": 0,
                            "ok": 0, "fail": 0, "prompt_tokens": 0, "completion_tokens": 0,
                            "total_tokens": 0, "seconds": 0, "last_error": ""},
                    "validation": validation})
    summary.setdefault("requirement", {})["open_items"] = len(requirement["open_items"])
    summary["review"] = {"verdict": "needs_revalidation",
                         "score": review.get("final_score"), "score_scope": "pre_confirmation",
                         "rounds": 0}
    gates_doc = values.setdefault("gates.json", {})
    previous_gates = deepcopy((baseline.get("gates.json") or {}).get("gates") or [])
    gate = {"id": "gate_human_confirmation", "name": "细节人工确认", "after": "human_confirmation",
            "artifact": "requirement", "check": "human_confirmation", "status": "approved" if updated["status"] == "confirmed" else "open",
            "decided_by": "human", "decided_at": at,
            "note": "必要细节已确认；规格待复核，未重新评审或测试。" if updated["status"] == "confirmed" else "仍有待决定事项或互相冲突的口径，当前仅保存草稿。",
            "facts": deepcopy(updated["counts"])}
    structure_gate = {
        "id": "gate_design_structure", "name": "人工修订版结构检查", "after": "human_confirmation",
        "artifact": "design", "check": "design_structure", "status": "rejected" if updated["blockers"] else "approved",
        "decided_by": "program", "decided_at": at,
        "note": ("原规格仍有结构阻塞问题，需先修复。" if updated["blockers"] else
                 "严格六字段契约、任务依赖无环、原有需求验收与任务覆盖结构检查通过；未重新模型评审或执行代码测试。"),
        "facts": {"contract_fields": 6, "tasks": len(spec["tasks"]),
                  "dependencies": "acyclic", "semantic": "needs_revalidation",
                  "blockers": deepcopy(updated["blockers"])},
    }
    gates_doc.update({"run_id": revision_id, "schema": "gates/v1", "stopped_at": None,
                      "pre_confirmation": {"gates": previous_gates}, "gates": [structure_gate, gate]})
    rows = gates_doc["gates"]
    gates_doc["summary"] = {"total": len(rows), "approved": sum(r.get("status") == "approved" for r in rows),
                            "open": sum(r.get("status") == "open" for r in rows),
                            "rejected": sum(r.get("status") == "rejected" for r in rows),
                            "by_human": sum(r.get("decided_by") == "human" for r in rows)}
    summary["gates"] = deepcopy(gates_doc["summary"])
    return {"artifacts": result, "confirmation": catalog(result), "validation": validation}


apply_decisions = apply
