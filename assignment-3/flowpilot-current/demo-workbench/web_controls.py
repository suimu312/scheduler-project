"""Local web pipeline inputs and review commands, scoped to one waiting run."""
import hashlib
import json
import queue
import re
import uuid
from pathlib import Path, PureWindowsPath

import visual_reports


def check_output(name):
    if not isinstance(name, str) or not name:
        raise ValueError("任务产物必须是工作区内的相对文件名")
    path = PureWindowsPath(name)
    if (path.anchor or ":" in name or not path.parts or path.is_reserved()
            or any(part.startswith(".") or part.endswith((" ", ".")) for part in path.parts)
            or any(ch in name for ch in ("\x00", "\r", "\n"))):
        raise ValueError(f"产物路径不合法：{name}")


def check_task(task_id, outputs):
    if not isinstance(task_id, str) or not re.fullmatch(r"[\w-][\w.-]*", task_id):
        raise ValueError("任务编号只能包含文字、数字、点、下划线和连字符")
    check_output(task_id + ".json")
    if not isinstance(outputs, list) or not outputs:
        raise ValueError(f"{task_id} 缺少 outputs 文件列表")
    for name in outputs:
        check_output(name)


def validate_spec(data):
    if not isinstance(data, dict):
        raise ValueError("设计规格应为 JSON 对象")
    for key in ("spec_id", "title", "goal"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"{key} 需要非空文本")
    # S1 owns requirement IDs, traceability and per-requirement acceptance.
    # Keep these errors in the run's validation report so the UI can show them.
    items = data.get("requirements")
    if not isinstance(items, list) or not items or any(not isinstance(t, (str, dict)) for t in items):
        raise ValueError("requirements 需要非空数组，每项为需求文本或需求对象")
    criteria = data.get("acceptance")
    if not isinstance(criteria, list) or not criteria or not all(isinstance(t, str) and t.strip() for t in criteria):
        raise ValueError("acceptance 需要非空文本数组")
    if "web_app" in data and not isinstance(data["web_app"], dict):
        raise ValueError("web_app 应为对象")
    tasks = data.get("execution_plan", [])
    if not isinstance(tasks, list):
        raise ValueError("execution_plan 应为任务数组")
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError("任务应为对象")
        check_task(task.get("task_id"), task.get("outputs"))
        if not isinstance(task.get("depends_on", []), list):
            raise ValueError("depends_on 应为任务编号数组")
    # Configuration never belongs in a design spec, including nested fields.
    def check_keys(value):
        if isinstance(value, list):
            for item in value:
                check_keys(item)
        if isinstance(value, dict):
            for key, item in value.items():
                if re.search(r"(?:api[_-]?key|access[_-]?token|secret[_-]?key|authorization)$", key, re.I):
                    raise ValueError("请移除规格中的密钥或访问凭据，模型配置仅保存在后端")
                check_keys(item)
    check_keys(data)


def check_page_files(files):
    """Every executable plan produces a single page, plus tests and documentation."""
    for name in files:
        if name not in {"index.html", "app.js", "styles.css"} and not (
                name.lower().endswith(".md") or re.fullmatch(r"test_[\w-]+\.py", name)):
            raise ValueError(f"单页网页不支持产物 {name}，请使用 index.html、styles.css、app.js、测试脚本或 Markdown 文档")
    for name in ("index.html", "styles.css", "app.js"):
        if files.count(name) != 1:
            raise ValueError(f"网页计划必须包含且仅包含一个 {name}")


def page_spec(data):
    """Keep the design intact, rebuilding a legacy command-line plan from its requirements."""
    validate_spec(data)
    spec = dict(data, product_kind="web")
    plan = spec.get("execution_plan") or []
    if plan:
        files = [name for task in plan for name in task["outputs"]]
        if "index.html" in files:
            check_page_files(files)
        else:
            spec.pop("execution_plan")
    return spec


def with_frontend(spec, bundle):
    """Carry only the selected A1 run's verified contract into this execution."""
    if bundle is None:
        return spec
    if not isinstance(bundle, dict) or not isinstance(bundle.get("spec"), dict):
        raise ValueError("前端样式契约格式不正确")
    css = bundle.get("css")
    contract = bundle["spec"]
    if not isinstance(css, str) or len(css.encode("utf-8")) > 300_000:
        raise ValueError("样式资产缺失或超过 300 KB")
    expected = contract.get("asset_sha256")
    if not expected or hashlib.sha256(css.encode("utf-8")).hexdigest() != expected:
        raise ValueError("样式资产指纹与作业一契约不一致，请重新导入")
    return dict(spec, frontend_contract=contract, frontend_css=css)


def scripts(folder: Path):
    workspace = folder / "workspace"
    if workspace.resolve() != workspace:
        return {}
    return {file.name: file for file in workspace.glob("test_*.py")
            if visual_reports.regular(file) and file.stat().st_size <= 400_000}


def script_data(path):
    raw = path.read_bytes()
    return {"name": path.name, "content": raw.decode("utf-8-sig"), "sha256": hashlib.sha256(raw).hexdigest()}


def script_edit(run, edit):
    if not isinstance(edit, dict) or not isinstance(edit.get("name"), str):
        raise ValueError("没有选择测试脚本")
    target = scripts(run.output_dir).get(edit["name"])
    if not target or script_data(target)["sha256"] != edit.get("sha256"):
        raise ValueError("测试脚本不存在或版本已改变，请重新打开")
    content = edit.get("content")
    check_script(content, target.name)
    return {"name": target.name, "content": content, "sha256": edit["sha256"]}


def check_script(content, name):
    if not isinstance(content, str) or not content.strip() or len(content.encode()) > 400_000:
        raise ValueError("脚本不能为空或超过 400 KB")
    try:
        compile(content, name, "exec")
    except (SyntaxError, ValueError) as exc:
        raise ValueError(f"测试脚本语法错误：{exc}") from exc


def mark_human(folder, name):
    for path in (folder / "task-results").glob("*.json"):
        item = visual_reports.read(path)
        if name in item.get("outputs", []):
            item.update(source="human", source_detail="人工修改：" + name)
            item.setdefault("file_sources", {})[name] = "human"
            path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    if name.endswith(".py"):
        target = folder / "workspace" / name
        for cache in (target.parent / "__pycache__").glob(target.stem + ".*.pyc"):
            if visual_reports.regular(cache):
                cache.unlink(missing_ok=True)


def resume(run, human_paths):
    """The original process owns the stage context and may already be at a review."""
    gate = run.gate
    affected = [] if gate else sorted({task for path in run.pause_edits
                                       for task in run.affected_downstream(path)})
    control = {"pause": False, "rerun": affected, "human_edited": human_paths}
    (run.output_dir / "control.json").write_text(json.dumps(control, ensure_ascii=False), encoding="utf-8")
    # Approval cannot be reused after an edit. Retest and ask again.
    if gate and gate["stage"] == "test" and run.pause_edits:
        result = send_command(run, {"action": "retry", "feedback": "人工修改产物后重新测试"})
    elif gate:
        result = (200, {"ok": True})
    else:
        result = send_command(run, {"action": "resume"})
    if result[0] == 200:
        run.pause_edits.clear()
        run.status = "running"
        result[1]["affected"] = affected
    return result


def decide(run, data):
    """Validate once under the HTTP control lock and send one complete command."""
    gate = run.gate
    if not gate or not gate.get("ready") or run.status != "running" or data.get("gate_id") != gate["task_id"]:
        return 409, {"error": "审查轮次已更新，请重新核对"}
    action = data.get("action")
    if action not in ("approve", "reject", "retry", "skip", "continue"):
        return 400, {"error": "未知审查操作"}
    command = {"action": action, "feedback": " ".join(str(data.get("feedback") or "").splitlines())[:500]}
    if "choices" in data:
        if action != "continue" or not isinstance(data["choices"], dict):
            return 400, {"error": "版本选择只能在「继续跑完」时提交"}
        if not isinstance(gate.get("conflict_choices"), dict):
            return 409, {"error": "当前没有需要选择的冲突版本"}
        command["choices"] = data["choices"]
    if "edit" in data:
        if gate["stage"] != "test" or action != "retry":
            return 409, {"error": "仅可在测试审查时保存并重新测试"}
        try:
            command["edit"] = script_edit(run, data["edit"])
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}
    elif action == "retry" and not gate["can_retry"]:
        return 409, {"error": "本阶段已达到重试上限"}
    result = send_command(run, command)
    if result[0] == 200 and gate["stage"] == "test" and action in ("approve", "skip", "continue"):
        run.test_confirmed = True
    return result


def edit_plan(run, data):
    if not run.plan_editable or run.status not in ("paused", "running") or not run.proc or run.proc.poll() is not None:
        return 409, {"error": "请在任务分解或编排计划审查时修改，执行期间请先暂停"}
    if data.get("op") not in ("read", "preview", "save"):
        return 400, {"error": "未知任务分解操作"}
    request = uuid.uuid4().hex
    command = {"action": "plan", "request": request, "op": data["op"],
               "version": data.get("version"), "tasks": data.get("tasks")}
    try:
        run.proc.stdin.write(json.dumps(command, ensure_ascii=False) + "\n")
        run.proc.stdin.flush()
        while True:
            reply = run.plan_replies.get(timeout=10)
            if reply.pop("request") == request:
                return (400 if "error" in reply else 200), reply
    except (OSError, ValueError, queue.Empty):
        return 409, {"error": "未收到编排器答复，请刷新后核对当前计划"}


def send_command(run, command):
    run.gate = None
    try:
        run.proc.stdin.write(json.dumps(command, ensure_ascii=False) + "\n")
        run.proc.stdin.flush()
        run.plan_editable = False
    except (OSError, ValueError):
        return 409, {"error": "运行进程已结束"}
    return 200, {"ok": True}


def pump(run, lock):
    for raw in run.proc.stdout:
        line = raw.rstrip("\r\n")
        if line.startswith("FLOWPILOT_PLAN "):
            # The HTTP control lock stays held until the matching reply arrives.
            run.plan_replies.put(json.loads(line.split(" ", 1)[1]))
        elif line.startswith("FLOWPILOT_GATE "):
            gate = json.loads(line.split(" ", 1)[1])
            with lock:
                run.gate = gate
                run.plan_editable = gate["stage"] in ("decompose", "orchestrate")
                if visual_reports.read(run.output_dir / "control.json").get("pause"):
                    run.status = "paused"
        elif line in ("FLOWPILOT_PAUSED", "FLOWPILOT_PAUSED plan"):
            with lock:
                run.plan_editable = line.endswith(" plan")
                run.status = "paused"
        else:
            run.logs.append(line)
            if len(run.logs) > 800:
                del run.logs[:200]
    run.exit_code = run.proc.wait()
    with lock:
        run.gate = None
        run.plan_editable = False
        run.status = "done" if run.exit_code == 0 else "failed"
