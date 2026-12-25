# -*- coding: utf-8 -*-
"""需求规格可编辑：改条目、追加新需求，并把改动落成一个新的修订版本。

为什么需要这一层
----------------
需求规格是「设计图」，画错了就得能改。原来只有「人工确认」能改口径（accept /
reject / modify），但它改的是**未决项与评审意见**，没有一条正经的「我在网页上改
需求正文，再追加一条新需求」的通路。结果就是：成果出来了，用户只能重跑一遍。

这一层提供的就是那条通路：
- 编辑已有条目（标题 / EARS 正文 / 优先级 / 验收）；
- 追加新需求（自然语言一句话就行，程序补 EARS 句式与验收草稿，并标出「需人工细化」）；
- 保存后重新跑设计规格与评审，让成果和新的要求对得上；
- 全程不动原件：每次保存都写一个新的修订目录，版本链留痕。

三条纪律，和流水线其他地方一致：
1. **判定归程序**：改完的规格要过一遍原有的结构校验（validate_requirement），
   有阻塞问题就不让保存，并把问题原样报回去。
2. **不替人拍板**：程序补的验收只是草稿，会进 open_items 标明「需人工细化」。
3. **原件只读**：永远写新目录，不覆盖上一次运行的产物。
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import uuid
from typing import Any

import artifacts as artifacts_mod
import design as design_mod
import gates
import requirement as requirement_mod
import render
import web_history

_LOCK = threading.Lock()

# 可编辑的字段：只放行这几个，其余字段由程序维护
EDITABLE_FIELDS = ("title", "ears", "priority", "acceptance")
PRIORITIES = ("must", "should", "could")


class RequirementError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _source(root: Path, token: str):
    directory = web_history.resolve_run(root, token)
    if directory is None:
        raise RequirementError("运行记录不存在，请重新选择历史项目。", 404)
    snapshot = web_history.snapshot(root, directory)
    if snapshot.get("status") == "running":
        raise RequirementError("请等待当前运行完成后再修改需求规格。", 409)
    docs = snapshot["artifacts"]["json"]
    if not isinstance(docs.get("requirement-spec.json"), dict):
        raise RequirementError("本次运行尚未生成需求规格，暂时无法修改。", 409)
    return directory, snapshot


def _config_of(snapshot: dict) -> dict:
    """沿用原运行的配置（阈值、任务数下限等），改需求不该悄悄换规则。"""
    config = dict((snapshot.get("summary") or {}).get("config") or {})
    config.setdefault("min_requirements", 1)
    config.setdefault("min_tasks", 4)
    config.setdefault("max_tasks", 12)
    config.setdefault("consistency_threshold", 0.6)
    config.setdefault("candidate_count", 3)
    config.setdefault("max_rounds", 4)
    config.setdefault("review_pass_score", 7)
    config.setdefault("max_review_rounds", 2)
    config.setdefault("facet_weights", {})
    source_mode = (snapshot.get("summary") or {}).get("llm", {}).get("mode") or snapshot.get("mode")
    config.setdefault("run_mode", source_mode if source_mode in ("live", "offline") else "offline")
    return config


def _next_requirement_id(items: list) -> str:
    used = []
    for item in items:
        match = re.match(r"^R(\d+)$", str(item.get("id", "")))
        if match:
            used.append(int(match.group(1)))
    return f"R{max(used) + 1 if used else 1}"


def _draft_addition(raw: dict, index: int, requirement_id: str) -> dict:
    """把一句自然语言的新要求补成一条完整的需求条目。

    程序只做「句式补全」：EARS 主句套模板、验收给两条草稿。
    草稿会在 open_items 里标成「需人工细化」——不假装这就是人能直接验收的口径。
    """
    title = str(raw.get("title") or "").strip()
    text = str(raw.get("ears") or raw.get("text") or raw.get("description") or "").strip()
    if not title and text:
        head = re.split(r"[，。、；;：:\n]", text)[0].strip()
        title = head[:24] or f"追加需求 {index}"
    if not text:
        text = title
    acceptance = [str(item).strip() for item in (raw.get("acceptance") or []) if str(item).strip()]
    if not acceptance:
        acceptance = [
            f"GIVEN 「{title}」入口可访问, WHEN 按这条要求走一遍主路径, "
            f"THEN 返回成功结果且能在列表中查到这一次记录",
            f"GIVEN 必填项缺失或输入非法, WHEN 再次提交「{title}」, "
            f"THEN 拒绝保存并指出具体缺哪一项",
        ]
    ears = text
    if not re.search(r"when\b|当", text, re.I) or "shall" not in text.lower():
        ears = f"WHEN 用户触发「{title}」, THE SYSTEM SHALL {text.rstrip('。')}"
    priority = str(raw.get("priority") or "must").lower()
    if priority not in PRIORITIES:
        priority = "must"
    return {
        "id": requirement_id,
        "title": title,
        "ears": ears,
        "priority": priority,
        "source": str(raw.get("source") or "人工追加（作业1 需求规格编辑器）"),
        "origin": "human-addition",
        "acceptance": acceptance,
    }


def _apply_edits(spec: dict, edits: list, additions: list) -> tuple[dict, list[str]]:
    """改条目 + 追加新需求。返回改好的规格与「草稿验收」清单。"""
    items = spec.get("requirements") or []
    by_id = {str(item.get("id")): item for item in items if isinstance(item, dict)}
    draft_ids: list[str] = []
    for edit in edits or []:
        if not isinstance(edit, dict):
            raise RequirementError("编辑内容必须是对象。")
        rid = str(edit.get("id") or "")
        target = by_id.get(rid)
        if target is None:
            raise RequirementError(f"需求 {rid} 不存在，可能已被别人改过，请刷新后重试。", 409)
        for field in EDITABLE_FIELDS:
            if field not in edit:
                continue
            value = edit[field]
            if field == "acceptance":
                acceptance = [str(item).strip() for item in (value or []) if str(item).strip()]
                target["acceptance"] = acceptance
                continue
            if field == "priority":
                priority = str(value).lower()
                if priority not in PRIORITIES:
                    raise RequirementError(f"优先级只能是 {'/'.join(PRIORITIES)}。")
                target["priority"] = priority
                continue
            text = str(value).strip()
            if not text:
                raise RequirementError(f"需求 {rid} 的{field}不能清空。")
            target[field] = text
    for index, addition in enumerate(additions or [], start=1):
        if not isinstance(addition, dict):
            raise RequirementError("追加的需求必须是对象。")
        rid = _next_requirement_id(items)
        entry = _draft_addition(addition, index, rid)
        items.append(entry)
        by_id[rid] = entry
        draft_ids.append(rid)
    spec["requirements"] = items
    return spec, draft_ids


def catalog(root: Path, token: str) -> dict:
    """给界面用的可编辑清单 + 版本号。"""
    root = Path(root).resolve()
    _directory, snapshot = _source(root, token)
    docs = snapshot["artifacts"]["json"]
    spec = docs["requirement-spec.json"]
    items = []
    for item in spec.get("requirements") or []:
        if not isinstance(item, dict):
            continue
        items.append({
            "id": item.get("id", ""),
            "title": item.get("title", ""),
            "ears": item.get("ears", ""),
            "priority": item.get("priority", "must"),
            "acceptance": list(item.get("acceptance") or []),
            "source": item.get("source", ""),
            "origin": item.get("origin", "model"),
            "design_system": item.get("design_system", ""),
            "editable": item.get("origin") != "design-system",
        })
    design = docs.get("design-spec.trace.json") or docs.get("design-spec.json") or {}
    frontend = spec.get("frontend") or {}
    version = _digest({
        "requirement": spec,
        "trace": docs.get("requirement-spec.trace.json"),
        "design": design,
    })
    return {
        "version": version,
        "run": token,
        "run_id": snapshot.get("run_id", ""),
        "title": snapshot.get("title", ""),
        "status": snapshot.get("status", ""),
        "mode": snapshot.get("mode", ""),
        "items": items,
        "counts": {
            "total": len(items),
            "editable": sum(1 for item in items if item["editable"]),
            "acceptance": sum(len(item["acceptance"]) for item in items),
        },
        "constraints": list(spec.get("constraints") or []),
        "non_goals": list(spec.get("non_goals") or []),
        "open_items": list(spec.get("open_items") or []),
        "frontend": {"id": frontend.get("id", ""), "fingerprint": frontend.get("fingerprint", "")},
        "design": {
            "tasks": len(design.get("tasks") or []),
            "stale": bool(docs.get("review-report.json", {}).get("verdict") == "needs_revalidation"),
        },
    }


def _build_planner(config: dict):
    """按原运行的模式重建规划器。live 模式没有 key 就返回 None（走降级）。"""
    try:
        if config.get("run_mode") == "live":
            import llm
            import llm_planner
            client = llm.LlmClient(config)
            return llm_planner.build(config, client)
        import offline
        return offline.build(config)
    except Exception:  # noqa: BLE001 - 规划器建不起来就降级，不让保存失败
        return None


def _regenerate_design(spec: dict, config: dict, root: Path):
    """按改好的需求规格重跑设计规格与评审。返回 (design_spec, review_report, 说明)。"""
    config["_regeneration_usage"] = {"mode": config.get("run_mode", "offline"),
                                     "calls": 0, "total_tokens": 0}
    planner = _build_planner(config)
    if planner is None:
        return None, None, "没能重建规划器（live 模式缺模型配置），设计规格待重新生成。"
    import events as events_mod
    import review as review_mod

    run_id = "a1-req-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    scratch = root / "runs" / ".scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    log = events_mod.EventLog(scratch / f"{run_id}-events.jsonl",
                              run_id=run_id, mode=config.get("run_mode", "offline"),
                              model=getattr(planner, "model", "offline-rule-engine"), fresh=True)
    try:
        design_spec = design_mod.build_design_spec(planner, spec, config, log)
        result = review_mod.review_design(planner, design_spec, spec, config, log)
        report = review_mod.to_report(result, spec, result["design"])
        return result["design"], report, ""
    except Exception as exc:  # noqa: BLE001 - 重新生成失败也要把需求改动保住
        return None, None, f"重新生成设计规格失败：{str(exc)[:200]}"
    finally:
        client = getattr(planner, "client", None)
        if client is not None and hasattr(client, "ledger"):
            config["_regeneration_usage"] = client.ledger()
        else:
            config["_regeneration_usage"]["model"] = getattr(planner, "model", "offline-rule-engine")
        try:
            log.path.unlink()
        except OSError:
            pass


def save(root: Path, token: str, version: str, payload: dict) -> dict:
    """改完的需求规格 → 一个新的修订版本。原件不动。"""
    root = Path(root).resolve()
    with _LOCK:
        _directory, source = _source(root, token)
        docs = source["artifacts"]["json"]
        current = catalog(root, token)
        if not isinstance(version, str) or version != current["version"]:
            raise RequirementError("需求规格已经变了，请刷新后重新提交。", 409)

        spec = json.loads(json.dumps(docs["requirement-spec.json"], ensure_ascii=False))
        edits = payload.get("edits") or []
        additions = payload.get("additions") or []
        if not edits and not additions:
            raise RequirementError("没有改动可保存。")

        spec, draft_ids = _apply_edits(spec, edits, additions)

        # 结构校验：过不了就不让保存，把问题原样报回去
        config = _config_of(source)
        raw = docs.get("raw-input.json") or {}
        problems = requirement_mod.validate_requirement(
            spec, config, available_lines=len(raw.get("raw_requirements") or []))
        blockers = [p for p in problems if p.get("severity") == "blocker"]
        if blockers:
            raise RequirementError(
                "需求规格还有阻塞问题，没法保存：" + "；".join(
                    f"{p.get('target')} {p.get('message')}" for p in blockers), 400)

        # 草稿验收要标出来，不假装是能直接验收的口径
        if draft_ids:
            spec.setdefault("open_items", []).append(
                "以下追加需求的验收由程序补成草稿，需人工细化到可判定：" + "、".join(draft_ids))

        # 溯源重算：需求改了，原始需求的落点也要跟着重算
        trace = requirement_mod.trace_requirements(spec, raw)
        uncovered = [row["line"] for row in trace if not row["landed_on"]]

        stamp = datetime.datetime.now().astimezone()
        decided_at = stamp.isoformat(timespec="microseconds")
        revision_id = "a1-req-" + stamp.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]

        design_spec, review_report, warning = _regenerate_design(spec, config, root)
        stale = design_spec is None

        if stale:
            # 设计没重新生成：沿用旧设计，但明确标成待重新生成
            design_spec = docs.get("design-spec.trace.json") or docs.get("design-spec.json") or {}
            review_report = docs.get("review-report.json") or {}
            spec.setdefault("open_items", []).append(
                "需求规格已修改，但设计规格尚未重新生成：" + warning)

        contract = design_mod.to_contract(design_spec, spec) if design_spec.get("tasks") else {
            "spec_id": "", "title": spec.get("title", ""), "goal": spec.get("goal", ""),
            "requirements": [], "tasks": [], "acceptance": [],
        }

        new_docs = {
            "requirement-spec.json": spec,
            "requirement-spec.trace.json": {
                "spec_id": spec.get("spec_id", ""),
                "title": spec.get("title", ""),
                "threshold": requirement_mod.TRACE_THRESHOLD,
                "traceability": trace,
                "uncovered": uncovered,
            },
            "design-spec.json": contract,
            "design-spec.trace.json": design_spec,
            "review-report.json": review_report,
            "run-summary.json": {},
            "raw-input.json": raw,
        }
        previous_gates = (docs.get("gates.json") or {}).get("gates") or []
        gates_doc = gates.compose(revision_id, [{
            "id": "gate_requirement_revision",
            "name": "需求修订",
            "after": "requirement",
            "artifact": "requirement",
            "check": "requirement_revision",
            "status": "approved" if not stale else "open",
            "decided_by": "human",
            "decided_at": decided_at,
            "note": ("需求已改并按新需求重新生成了设计规格与评审。"
                     if not stale else "需求已改，但设计规格还没重新生成，待补。"),
            "facts": {"edits": len(edits), "additions": len(additions),
                      "requirements": len(spec.get("requirements") or []),
                      "uncovered": len(uncovered),
                      "design_regenerated": not stale},
        }], "")
        gates_doc["pre_revision"] = {"gates": previous_gates}
        new_docs["gates.json"] = gates_doc
        if isinstance(docs.get("prompt-spec.json"), dict):
            new_docs["prompt-spec.json"] = docs["prompt-spec.json"]
        if isinstance(docs.get("frontend-spec.json"), dict):
            new_docs["frontend-spec.json"] = docs["frontend-spec.json"]

        new_text = {
            "requirement-spec.md": render.render_requirement(spec, trace),
            "design-spec.md": render.render_design(design_spec, spec),
        }
        if isinstance(docs.get("prompt-spec.json"), dict):
            new_text["prompt-spec.md"] = render.render_prompt(docs["prompt-spec.json"])
        if isinstance(docs.get("frontend-spec.json"), dict):
            import frontend_spec as frontend_mod
            new_text["frontend-spec.md"] = frontend_mod.to_markdown(docs["frontend-spec.json"])
        new_text["gates.md"] = gates.to_markdown(gates_doc)

        summary = json.loads(json.dumps(docs.get("run-summary.json") or {}, ensure_ascii=False))
        summary.update({
            "run_id": revision_id, "mode": "manual", "model": "human-requirement-edit",
            "pre_revision_llm": docs.get("run-summary.json", {}).get("llm", {}),
            "llm": config.get("_regeneration_usage", {"mode": config.get("run_mode"), "calls": 0}),
            "started": decided_at, "finished": decided_at, "duration_s": 0,
            "status": "draft" if stale else "finished",
            "requirement": {
                "spec_id": spec.get("spec_id", ""),
                "count": len(spec.get("requirements") or []),
                "acceptance_count": sum(len(r.get("acceptance") or [])
                                        for r in spec.get("requirements") or []),
                "open_items": len(spec.get("open_items") or []),
                "uncovered": len(uncovered),
            },
            "requirement_revision": {
                "parent_run_id": source.get("run_id", ""),
                "parent_history_id": token,
                "created_at": decided_at,
                "edits": len(edits), "additions": len(additions),
                "draft_acceptance": draft_ids,
                "design_regenerated": not stale,
                "warning": warning,
            },
            "lineage": {"parent_run_id": source.get("run_id", ""),
                        "parent_history_id": token,
                        "root_run_id": (summary.get("lineage") or {}).get("root_run_id")
                        or source.get("run_id", ""),
                        "kind": "requirement_revision"},
            "gates": gates_doc["summary"],
        })
        if stale:
            summary["review"] = {"verdict": "needs_revalidation", "score": None,
                                 "rounds": 0}
        else:
            summary["review"] = {"verdict": review_report.get("verdict"),
                                 "score": review_report.get("final_score"),
                                 "rounds": len(review_report.get("rounds") or [])}
        new_docs["run-summary.json"] = summary

        # 事件流：继承原运行的事件，只追加这次真实的人工动作
        original_events = source.get("events", [])
        events = [dict(event, source_run_id=event.get("run_id"), source_seq=event.get("seq"),
                       run_id=revision_id, inherited=True) for event in original_events]
        events.append({"ts": decided_at, "stage": "requirement", "actor": "human",
                       "action": "修改需求规格",
                       "result": f"改 {len(edits)} 条、追加 {len(additions)} 条"
                                 + ("；设计规格已重新生成" if not stale else "；设计规格待重新生成"),
                       "model_called": False, "mode": "manual", "run_id": revision_id,
                       "seq": max((e.get("seq", 0) for e in events), default=0) + 1,
                       "parent_run_id": source.get("run_id", "")})

        target_base = root / "runs" / "web"
        staging_base = root / "runs" / "requirement-staging"
        target_base.mkdir(parents=True, exist_ok=True)
        staging_base.mkdir(parents=True, exist_ok=True)
        if not web_history._inside(target_base, root) or not web_history._inside(staging_base, root):
            raise RequirementError("修订目录超出项目范围。", 400)
        target = target_base / revision_id
        with tempfile.TemporaryDirectory(prefix="revision-", dir=staging_base) as temporary:
            stage = Path(temporary)
            if not web_history._inside(stage, staging_base):
                raise RequirementError("临时目录无效。", 400)
            for name, content in new_docs.items():
                if Path(name).name != name or not name.endswith(".json"):
                    raise RequirementError("修订文件名称无效。", 400)
                if name != "run-summary.json":
                    _write_json(stage / name, content)
            for name, content in new_text.items():
                if Path(name).name != name or not name.endswith(".md") or not content:
                    continue
                (stage / name).write_text(str(content), encoding="utf-8")
            # The contract's SHA identifies the original CSS bytes. Do not
            # regenerate or newline-normalize this asset when publishing edits.
            css_source = web_history.safe_file(root, _directory, "frontend-style.css")
            if css_source:
                (stage / "frontend-style.css").write_bytes(css_source.read_bytes())
            (stage / "events.jsonl").write_text("".join(
                json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8")
            store = artifacts_mod.ArtifactStore(stage, revision_id)
            req_record = store.write("requirement", new_text["requirement-spec.md"], inputs=[],
                                     status="draft")
            design_record = store.write("design", new_text["design-spec.md"],
                                        inputs=[artifacts_mod.ref("requirement", req_record["version"])],
                                        status="draft")
            store.write("review", "# 需求修订后的评审状态\n\n"
                                   + ("需求已修改，设计规格与评审已按新需求重新生成。\n"
                                      if not stale else "需求已修改，设计规格待重新生成。\n"),
                        inputs=[artifacts_mod.ref("design", design_record["version"])], status="draft")
            summary["artifact_chain"] = store.chain()
            summary["artifacts"] = sorted([p.name for p in stage.iterdir() if p.is_file()]
                                          + ["run-summary.json"])
            _write_json(stage / "run-summary.json", summary)
            os.replace(stage, target)
        published = web_history.snapshot(root, target)
        return {
            "snapshot": published,
            "spec": spec,
            "trace": {"traceability": trace, "uncovered": uncovered},
            "design_regenerated": not stale,
            "warning": warning,
            "revision_id": revision_id,
            "gates": gates_doc,
        }
