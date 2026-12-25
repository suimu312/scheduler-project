"""Read saved Web/CLI runs without accepting a filesystem path from the browser."""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
from typing import Any

import runner


def read_json(path: pathlib.Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return default


def _inside(path: pathlib.Path, parent: pathlib.Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (OSError, ValueError, RuntimeError):
        return False


def safe_file(root: pathlib.Path, directory: pathlib.Path, name: str):
    if name not in runner.ARTIFACTS or not _inside(directory, root):
        return None
    path = directory / name
    try:
        if not _inside(path, directory) or not path.is_file():
            return None
        with path.open("rb"):
            pass
    except OSError:
        return None
    return path


def run_id(root: pathlib.Path, directory: pathlib.Path) -> str:
    # macOS 上 /var 是 /private/var 的符号链接：两边都 resolve() 再算相对路径，
    # 否则同一个目录会算出两个 id（历史记录里就再也找不回来）。
    relative = (pathlib.Path(directory).resolve()
                .relative_to(pathlib.Path(root).resolve()).as_posix())
    return hashlib.sha256(relative.encode("utf-8")).hexdigest()[:16]


def directories(root: pathlib.Path):
    root = pathlib.Path(root).absolute()
    candidates = [root / "outputs"]
    for base in (root / "outputs", root / "runs" / "web"):
        if not _inside(base, root) or not base.is_dir():
            continue
        try:
            candidates.extend(p for p in base.iterdir() if p.is_dir())
        except OSError:
            continue
    for directory in candidates:
        if not _inside(directory, root) or not directory.is_dir():
            continue
        # artifacts/ and arbitrary folders are not independent saved runs.
        if any(safe_file(root, directory, name) for name in
               ("run-summary.json", "run-state.json", "discussion-history.json",
                "requirement-spec.json", "design-spec.json")):
            yield directory


def resolve_run(root: pathlib.Path, token: str):
    if not re.fullmatch(r"[0-9a-f]{16}", str(token or "")):
        return None
    return next((p for p in directories(root) if run_id(root, p) == token), None)


def current_directory(root: pathlib.Path, value: str):
    if not value:
        return None
    # macOS 上 /var 是 /private/var 的符号链接：统一 resolve() 再比较，
    # 否则保存后的 out_dir 匹配不上，history_id 会丢。
    target = pathlib.Path(value).resolve()
    return next((p for p in directories(root) if p.resolve() == target), None)


def load_events(root: pathlib.Path, directory: pathlib.Path):
    path = safe_file(root, directory, "events.jsonl")
    events = []
    if path:
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    value = json.loads(line)
                    if isinstance(value, dict):
                        events.append(value)
                except ValueError:
                    continue  # A poll can coincide with the final append.
        except (OSError, UnicodeError):
            pass
    return events


def load_artifacts(root: pathlib.Path, directory: pathlib.Path):
    result = {"json": {}, "text": {}, "files": []}
    for name in runner.ARTIFACTS:
        path = safe_file(root, directory, name)
        if path is None:
            continue
        try:
            if name.endswith(".json"):
                result["json"][name] = json.loads(path.read_text(encoding="utf-8"))
            elif name.endswith(".md"):
                result["text"][name] = path.read_text(encoding="utf-8")
            result["files"].append(name)
        except (OSError, ValueError, UnicodeError):
            continue
    result["files"].sort()
    return result


def stages(artifacts: dict, events: list, status: str):
    docs = artifacts.get("json", {})
    history = docs.get("discussion-history.json")
    rows = {name: "pending" for name in
            ("idea", "discussion", "requirement", "design", "review")}
    for event in events:
        stage = event.get("stage")
        key = "discussion" if stage in ("proposal", "discussion") else stage
        if key == "tasks":
            key = "design"
        if key in rows:
            rows[key] = "running"
    if docs.get("raw-input.json") or any(e.get("stage") == "idea" for e in events):
        rows["idea"] = "completed"
    if history and history.get("status") != "running":
        rows["discussion"] = "completed"
    if docs.get("requirement-spec.json"):
        rows["requirement"] = "completed"
    if docs.get("design-spec.json"):
        rows["design"] = "draft"
    if docs.get("review-report.json"):
        rows["design"] = "completed"
        rows["review"] = "completed"
        if docs["review-report.json"].get("verdict") == "needs_revalidation":
            rows["design"] = "draft"
            rows["review"] = "pending"
    if status == "failed":
        for key in reversed(tuple(rows)):
            if rows[key] == "running":
                rows[key] = "failed"
                break
    return rows


def snapshot(root: pathlib.Path, directory: pathlib.Path):
    artifacts = load_artifacts(root, directory)
    docs = artifacts["json"]
    events = load_events(root, directory)
    saved = docs.get("run-state.json")
    saved = saved if isinstance(saved, dict) else {}
    summary = docs.get("run-summary.json")
    summary = summary if isinstance(summary, dict) else {}
    raw_input = docs.get("raw-input.json")
    raw_input = raw_input if isinstance(raw_input, dict) else None
    status = saved.get("status") or summary.get("status") or "saved"
    if summary and saved.get("status") != "failed":
        status = summary.get("status", "finished")
    history = docs.get("discussion-history.json") or {}
    history = history if isinstance(history, dict) else {}
    observed = [e.get("round", 0) for e in events if e.get("stage") in
                ("proposal", "discussion") and isinstance(e.get("round"), int)]
    rounds = max([len(history.get("rounds") or []), *observed, 0])
    title = (summary.get("title") or saved.get("title") or
             (raw_input or {}).get("title") or
             (docs.get("requirement-spec.json") or {}).get("title") or
             (docs.get("design-spec.json") or {}).get("title") or directory.name)
    metadata = {
        "id": run_id(root, directory),
        "run_id": summary.get("run_id") or saved.get("run_id") or
                  (events[0].get("run_id") if events else directory.name),
        "title": title, "mode": summary.get("mode") or saved.get("mode") or
                               (events[0].get("mode") if events else "offline"),
        "status": status, "started": summary.get("started") or saved.get("started") or
                       (events[0].get("ts") if events else ""),
        "finished": summary.get("finished") or saved.get("finished") or "",
        "files": artifacts["files"], "rounds_used": rounds,
    }
    return {**metadata, "history_id": metadata["id"], "summary": summary,
            "artifacts": artifacts, "events": events, "raw_input": raw_input,
            "input": raw_input, "out_dir": str(directory),
            "error": saved.get("error", ""),
            "stages": stages(artifacts, events, status)}


def list_runs(root: pathlib.Path):
    keys = ("id", "run_id", "title", "mode", "status", "started", "finished",
            "files", "rounds_used")
    result = [{key: row[key] for key in keys}
              for row in (snapshot(root, p) for p in directories(root))]
    return sorted(result, key=lambda row: (row["started"], row["run_id"]), reverse=True)
