"""Edit the actual S3 task envelopes and S4 plan inside the waiting web worker."""
import json
from pathlib import PureWindowsPath

import pipeline
import web_controls
from contracts import TaskEnvelope
from decomposer import ROLES, known_refs, validate_tasks, coverage_matrix, task_count_limit
from orchestrator import build_plan, validate_plan
from visual_reports import read, regular


def candidate(ctx, rows):
    limit = task_count_limit(ctx["spec"])
    if not isinstance(rows, list) or not 1 <= len(rows) <= limit:
        raise ValueError(f"请保留 1 至 {limit} 个任务（按规格规模计算）")
    spec = ctx["spec"]
    previous = {t.task_id: t for t in ctx["tasks"]}
    tasks, ids, paths = [], set(), set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("任务格式不正确")
        task_id, outputs = row.get("task_id"), row.get("outputs")
        web_controls.check_task(task_id, outputs)
        if task_id.casefold() in ids or task_id in ("__proto__", "constructor", "prototype"):
            raise ValueError(f"任务号重复或不可用：{task_id}")
        ids.add(task_id.casefold())
        for name in outputs:
            path = PureWindowsPath(name)
            if (path in paths or path.as_posix() != name or any(c in name for c in '<>"|?*')
                    or any(p in paths for p in path.parents) or any(path in p.parents for p in paths)):
                raise ValueError(f"产出文件冲突或路径不规范：{name}")
            paths.add(path)
        if not all(isinstance(row.get(key), str) for key in ("description", "spec_ref", "role")):
            raise ValueError(f"{task_id} 需要描述、需求引用和角色")
        for key in ("depends_on", "acceptance", "subtasks"):
            parts = row.get(key, [])
            if not isinstance(parts, list) or any(not isinstance(s, str) or not s.strip() for s in parts):
                raise ValueError(f"{task_id} 的 {key} 格式不正确")
        deps = row.get("depends_on", [])
        if len(set(deps)) != len(deps):
            raise ValueError(f"{task_id} 前置依赖重复")
        old = previous.get(task_id)
        inputs = dict(old.inputs) if old else {"spec_id": spec["spec_id"]}
        if not old or old.spec_ref != row["spec_ref"]:
            inputs["spec_ref"] = row["spec_ref"]
        tasks.append(TaskEnvelope(
            task_id=task_id, role=row["role"], description=row["description"].strip(),
            outputs=outputs, depends_on=deps, spec_ref=row["spec_ref"], inputs=inputs,
            subtasks=row.get("subtasks", []), acceptance=row.get("acceptance", []),
            phase=old.phase if old and old.role == row["role"] else "",
            estimate=old.estimate if old else 1,
        ))
    web_controls.check_page_files([name for task in tasks for name in task.outputs])
    errors = validate_tasks(tasks, spec)
    if errors:
        raise ValueError("\n".join(errors))
    current = ctx.get("plan")
    plan = build_plan(spec["spec_id"], tasks, policies=current.policies if current else None,
                      run_id=current.run_id if current else "")
    errors = validate_plan(plan)
    if errors:
        raise ValueError("\n".join(errors))
    plan.plan_version = ctx.get("plan_version", 0) + 1
    return tasks, plan


def impact(ctx, tasks, plan, state):
    before = {t.task_id: t for t in ctx["tasks"]}
    after = {t.task_id: t for t in tasks}
    removed = [key for key in before if key not in after]
    # S4 assigns a WBS phase. Its derived value alone never invalidates S3 work.
    def fields(t):
        return {k: v for k, v in t.to_dict().items() if k != "phase"}
    changed = [k for k, t in after.items() if k not in before or fields(before[k]) != fields(t)]
    affected = set(changed)
    for wave in plan.waves:
        for key in wave:
            if affected.intersection(plan.dag[key]):
                affected.add(key)
    done = {key for key, item in state.get("tasks", {}).items() if item.get("status") == "done"}
    return {"changed": changed, "removed": removed,
            "rerun": [key for key in after if key in done and key in affected],
            "reuse": [key for key in after if key in done and key not in affected],
            "pending": [key for key in after if key not in done]}


def save(runner, gate_state, tasks, plan, changes, state):
    ctx, folder = runner.context, runner.output_dir
    protected = set(read(folder / "human-edits.json").get("paths", []))
    if protected.difference(name for task in tasks for name in task.outputs):
        raise ValueError("不能移除人工修改过的产出文件，请保留对应文件")
    # Archive superseded outputs outside the working tree so tests and delivery
    # never see files from a removed task. Keep manually edited files in place.
    backup = folder / "plan-history" / str(plan.plan_version)
    backup.mkdir(parents=True, exist_ok=True)
    for filename in ("task-list.json", "task-list.md", "orchestration-plan.json", "orchestration-plan.md", "run-state.json"):
        src = folder / filename
        if regular(src):
            (backup / filename).write_bytes(src.read_bytes())
    for task in ctx["tasks"]:
        if task.task_id in changes["reuse"]:
            continue
        names = ["workspace/" + name for name in task.outputs if name not in protected]
        names.append(f"task-results/{task.task_id}.json")
        for name in names:
            src = folder / name
            if regular(src):
                target = backup / name
                target.parent.mkdir(parents=True, exist_ok=True)
                src.replace(target)

    def refresh(key, payload):
        stage = next(s for s in [*runner.history, gate_state] if s and s.key == key)
        stage.summary = payload["summary"]
        stage.artifacts = payload["artifacts"]
        stage.verification = payload["verification"]
        runner._save(stage)

    ctx.update(tasks=tasks, plan_version=plan.plan_version)
    refresh("decompose", pipeline.record_decomposition(ctx, "human"))
    if ctx.get("plan"):
        refresh("orchestrate", pipeline.record_plan(ctx, plan))
    if state:
        old = state["tasks"]
        state.update(plan_version=plan.plan_version, waves=plan.waves, critical_path=plan.critical_path,
                     resumed_tasks=changes["reuse"], tasks={})
        for index, wave in enumerate(plan.waves, 1):
            for key in wave:
                task = next(t for t in tasks if t.task_id == key)
                item = old[key] if key in changes["reuse"] else {"status": "pending", "attempts": 0}
                item.update(task_id=key, role=task.role, wave=index, outputs=task.outputs, depends_on=task.depends_on)
                state["tasks"][key] = item
        state["counters"] = dict.fromkeys(state.get("counters", {}), 0)
        state["counters"]["done"] = len(changes["reuse"])
        temp = folder / "run-state.tmp"
        temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(folder / "run-state.json")
    entry = {"version": plan.plan_version, **changes}
    with (folder / "plan-edits.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry, ensure_ascii=False) + "\n")
    runner.event_log.emit("decompose", "human", "修改任务分解", json.dumps(entry, ensure_ascii=False), mode="human")


def edit(runner, command, gate_state=None):
    ctx = runner.context
    version = ctx.get("plan_version", 0)
    if command["op"] == "read":
        return {"version": version, "refs": known_refs(ctx["spec"]), "roles": list(ROLES),
                "tasks": [t.to_dict() for t in ctx["tasks"]]}
    if command.get("version") != version:
        raise ValueError("任务分解已更新，请重新打开编辑器")
    tasks, plan = candidate(ctx, command.get("tasks"))
    state = read(runner.output_dir / "run-state.json")
    changes = impact(ctx, tasks, plan, state)
    result = {"waves": plan.waves, "critical_path": plan.critical_path,
              "coverage": coverage_matrix(tasks, ctx["spec"]), **changes}
    if command["op"] == "save":
        if not changes["changed"] and not changes["removed"]:
            raise ValueError("任务分解没有变化")
        save(runner, gate_state, tasks, plan, changes, state)
    return result
