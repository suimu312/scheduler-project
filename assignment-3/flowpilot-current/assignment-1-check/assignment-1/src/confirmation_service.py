"""Persist human-confirmed specifications as new, bounded, immutable revisions."""
from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
import tempfile
import threading
import uuid

import human_confirmation
import artifacts as artifacts_mod
import gates
import render
import web_history


_LOCK = threading.Lock()


class ConfirmationError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _source(root: Path, token: str):
    directory = web_history.resolve_run(root, token)
    if directory is None:
        raise ConfirmationError("运行记录不存在，请重新选择历史项目。", 404)
    snapshot = web_history.snapshot(root, directory)
    if snapshot.get("status") == "running":
        raise ConfirmationError("请等待当前运行完成后再保存人工确认。", 409)
    docs = snapshot["artifacts"]["json"]
    if not isinstance(docs.get("requirement-spec.json"), dict) or not isinstance(
            docs.get("design-spec.json"), dict):
        raise ConfirmationError("需求和设计规格尚未生成，暂时无法保存确认。", 409)
    return directory, snapshot


def _root_id(snapshot):
    human = snapshot.get("summary", {}).get("human_confirmation") or {}
    return human.get("root_history_id") or snapshot["history_id"]


def _head(root: Path, root_id: str):
    """Discover a project head from published metadata, without editing its source."""
    rows = []
    for directory in web_history.directories(root):
        summary = web_history.read_json(directory / "run-summary.json", {})
        if not isinstance(summary, dict):
            continue
        human = summary.get("human_confirmation")
        if isinstance(human, dict) and human.get("root_history_id") == root_id:
            rows.append((str(summary.get("finished", "")), directory.name,
                         web_history.run_id(root, directory)))
    return max(rows)[2] if rows else root_id


def get_catalog(root: Path, token: str):
    root = Path(root).resolve()
    _directory, snapshot = _source(root, token)
    try:
        result = human_confirmation.catalog(snapshot["artifacts"])
    except ValueError as exc:
        raise ConfirmationError(str(exc)) from exc
    result.update(run=token, title=snapshot["title"], source_run_id=snapshot["run_id"])
    latest = _head(root, _root_id(snapshot))
    if latest != token:
        latest_dir = web_history.resolve_run(root, latest)
        if latest_dir:
            result["latest_history_id"] = latest
            result["latest_snapshot"] = web_history.snapshot(root, latest_dir)
    return result


def _write_json(path: Path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def save(root: Path, token: str, version: str, decisions: list):
    """Validate before publishing a new run; never change the selected original."""
    root = Path(root).resolve()
    with _LOCK:
        _directory, source = _source(root, token)
        root_id = _root_id(source)
        latest = _head(root, root_id)
        if latest != token:
            raise ConfirmationError("此项目已有更新的确认版本，请打开左侧最新确认记录后再修改。", 409)
        current = human_confirmation.catalog(source["artifacts"])
        if not isinstance(version, str) or version != current["version"]:
            raise ConfirmationError("确认事项已变化，请刷新列表后重新提交。", 409)
        stamp = datetime.datetime.now().astimezone()
        decided_at = stamp.isoformat(timespec="microseconds")
        revision_id = "a1-confirm-" + stamp.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
        try:
            result = human_confirmation.apply(
                source["artifacts"], decisions, version, revision_id=revision_id,
                parent_run_id=source["run_id"], decided_at=decided_at,
                parent_history_id=token)
        except ValueError as exc:
            raise ConfirmationError(str(exc)) from exc
        artifacts = result["artifacts"]
        docs = artifacts["json"]
        summary = docs["run-summary.json"]
        summary.setdefault("human_confirmation", {}).update(
            root_history_id=root_id, parent_history_id=token,
            parent_run_id=source["run_id"], created_at=decided_at)
        summary.update(started=decided_at, finished=decided_at, run_id=revision_id,
                       model="human-confirmation", mode="manual")
        # Retain old events as source evidence, then record only a real human action.
        original_events = source.get("events", [])
        events = [dict(event, source_run_id=event.get("run_id"),
                       source_seq=event.get("seq"), run_id=revision_id,
                       inherited=True) for event in original_events]
        events.append({"ts": decided_at, "stage": "requirement", "actor": "human",
                       "action": "保存人工确认", "result": "已创建规格修订版本；尚未重新模型评审",
                       "model_called": False, "mode": "manual", "run_id": revision_id,
                       "seq": max((e.get("seq", 0) for e in events), default=0) + 1,
                       "parent_run_id": source["run_id"]})
        docs["run-state.json"] = {"run_id": revision_id, "title": summary.get("title", source["title"]),
                                  "mode": "manual", "status": summary["status"],
                                  "started": decided_at, "finished": decided_at}
        # The renderer uses the same machine-readable specifications as both apps.
        text = dict(artifacts.get("text", {}))
        requirement = docs["requirement-spec.json"]
        design = docs.get("design-spec.trace.json") or docs["design-spec.json"]
        trace = docs.get("requirement-spec.trace.json", {}).get("traceability", [])
        text["requirement-spec.md"] = render.render_requirement(requirement, trace)
        text["design-spec.md"] = render.render_design(design, requirement)
        if "gates.json" in docs:
            text["gates.md"] = gates.to_markdown(docs["gates.json"])
        item_map = {row["id"]: row for row in result["confirmation"]["items"]}
        records = []
        for decision in result["confirmation"].get("decisions", []):
            item = item_map[decision["id"]]
            action = {"accept": "采纳", "reject": "不采纳", "modify": "修改"}[decision["action"]]
            records.append("- " + decision["id"] + " · " + action + "\n  原事项：" + item["text"] +
                           "\n  处理结论：" + str(decision.get("text") or item.get("proposal") or "") +
                           ("\n  说明：" + decision["note"] if decision.get("note") else ""))
        text["human-decisions.md"] = "# 人工确认记录\n\n本版本由人工决策修订，未重新调用模型评审。\n\n" + "\n\n".join(records) + "\n"
        target_base = root / "runs" / "web"
        staging_base = root / "runs" / "confirmation-staging"
        target_base.mkdir(parents=True, exist_ok=True)
        staging_base.mkdir(parents=True, exist_ok=True)
        if not web_history._inside(target_base, root) or not web_history._inside(staging_base, root):
            raise ConfirmationError("修订目录超出项目范围。", 400)
        target = target_base / revision_id
        # TemporaryDirectory only cleans this verified staging folder on failure.
        with tempfile.TemporaryDirectory(prefix="revision-", dir=staging_base) as temporary:
            stage = Path(temporary)
            if not web_history._inside(stage, staging_base):
                raise ConfirmationError("临时目录无效。", 400)
            for name, content in docs.items():
                if Path(name).name != name or not name.endswith(".json"):
                    raise ConfirmationError("修订文件名称无效。", 400)
                if name != "run-summary.json":
                    _write_json(stage / name, content)
            for name, content in text.items():
                if Path(name).name != name or not name.endswith(".md"):
                    continue
                (stage / name).write_text(str(content), encoding="utf-8")
            css_source = web_history.safe_file(root, _directory, "frontend-style.css")
            if css_source:
                (stage / "frontend-style.css").write_bytes(css_source.read_bytes())
            (stage / "events.jsonl").write_text("".join(
                json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8")
            store = artifacts_mod.ArtifactStore(stage, revision_id)
            req_record = store.write("requirement", text["requirement-spec.md"], inputs=[],
                                     status="approved" if summary["status"] == "finished" else "draft")
            design_record = store.write("design", text["design-spec.md"],
                                        inputs=[artifacts_mod.ref("requirement", req_record["version"])],
                                        status="draft")
            store.write("review", "# 人工修订后的评审状态\n\n待复核；未重新调用模型评审或运行代码测试。\n",
                        inputs=[artifacts_mod.ref("design", design_record["version"])], status="draft")
            summary["artifact_chain"] = store.chain()
            summary["artifacts"] = sorted([p.name for p in stage.iterdir() if p.is_file()] + ["run-summary.json"])
            _write_json(stage / "run-summary.json", summary)
            os.replace(stage, target)
        published = web_history.snapshot(root, target)
        return {"snapshot": published, "confirmation": human_confirmation.catalog(published["artifacts"])}
