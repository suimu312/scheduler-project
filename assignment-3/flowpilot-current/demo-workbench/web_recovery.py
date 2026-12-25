"""Recover failed business generation into a clean, traceable execution attempt."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import uuid

import visual_reports


def recover(source_id, engine, run_factory):
    if not re.fullmatch(r"web-[a-f0-9]{12}", source_id):
        raise ValueError("运行编号无效")
    folder = engine.OUT_BASE / source_id
    if folder.resolve().parent != engine.OUT_BASE.resolve() or not folder.is_dir():
        raise ValueError("原运行不存在")
    existing = engine.RUNS.get(source_id)
    if existing and existing.proc and existing.proc.poll() is None:
        raise ValueError("原运行仍在执行，请先处理当前审查")
    previous = engine._read_json(folder / "run-state.json")
    mode = previous.get("mode")
    if mode not in ("live", "offline"):
        raise ValueError("原执行模式缺失")
    plan = engine._read_json(folder / "orchestration-plan.json")
    if not plan.get("tasks"):
        raise ValueError("原编排计划缺失")
    stage_names = [f"{i:02d}-{key}.json" for i, key in enumerate(
        ("intake", "review", "decompose", "orchestrate"), 1)]
    if any(engine._read_json(folder / "stages" / name).get("status") != "done" for name in stage_names):
        raise ValueError("前四阶段不完整，请先修正规格与编排计划")
    if not visual_reports.regular(folder / "input-spec.json"):
        raise ValueError("原规格缺失")
    new_id = "web-" + uuid.uuid4().hex[:12]
    dest = engine.OUT_BASE / new_id
    dest.mkdir()
    for area in ("workspace", "task-results", "stages"):
        (dest / area).mkdir()
    for name in ("input-spec.json", "custom-spec.json", "frontend-spec.json", "frontend-style.css",
                 "spec-validation.json", "review-report.json", "review-report.md", "task-list.json",
                 "task-list.md", "orchestration-plan.json", "orchestration-plan.md"):
        if visual_reports.regular(folder / name):
            shutil.copy2(folder / name, dest / name)
    for name in stage_names:
        shutil.copy2(folder / "stages" / name, dest / "stages" / name)
    kept, saved_tasks = [], {}
    frontend = engine._read_json(folder / "frontend-spec.json")
    for task in plan["tasks"]:
        tid = task["task_id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", tid):
            raise ValueError("原任务编号无效")
        result = engine._read_json(folder / "task-results" / (tid + ".json"))
        outputs = task.get("outputs") or []
        approved_doc = (task.get("role") in {"analyst", "architect"}
                        and result.get("status") == "done" and result.get("source") == "llm"
                        and outputs and all(Path(n).name == n and n.endswith(".md") for n in outputs))
        approved_css = (outputs == ["styles.css"] and frontend.get("asset_sha256")
                        and visual_reports.regular(folder / "workspace/styles.css")
                        and hashlib.sha256((folder / "workspace/styles.css").read_bytes()).hexdigest() == frontend["asset_sha256"])
        approved_html = (outputs == ["index.html"] and result.get("status") == "done"
                         and result.get("source") == "llm"
                         and visual_reports.regular(folder / "workspace/index.html")
                         and "TaskFlow" not in (folder / "workspace/index.html").read_text(encoding="utf-8", errors="replace"))
        if not (approved_doc or approved_css or approved_html) or not all(visual_reports.regular(folder / "workspace" / n) for n in outputs):
            continue
        for name in outputs:
            shutil.copy2(folder / "workspace" / name, dest / "workspace" / name)
        shutil.copy2(folder / "task-results" / (tid + ".json"), dest / "task-results" / (tid + ".json"))
        saved_tasks[tid] = {**(previous.get("tasks", {}).get(tid) or result), "status": "done"}
        kept.append(tid)
    lineage = {"parent_run": source_id, "resume_stage": "execute", "kept_tasks": kept,
               "rerun_tasks": [t["task_id"] for t in plan["tasks"] if t["task_id"] not in kept],
               "reason": "在线回退模板或旧产物污染；原记录保留，新副本从执行阶段重试"}
    for name, data in (("recovery.json", lineage),
                       ("run-state.json", {**previous, "status": "paused", "tasks": saved_tasks}),
                       ("control.json", {"pause": True, "rerun": lineage["rerun_tasks"]})):
        (dest / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    run = run_factory(new_id, dest / "input-spec.json", mode, "")
    run.checkpoint = True
    run.review_mode = "test"
    run.start()
    with engine.RUNS_LOCK:
        engine.RUNS[new_id] = run
    return {"id": new_id, **lineage}
