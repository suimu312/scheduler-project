"""Local visual demo adapter, using the team's actual assignment-2 engine.

Requires only Python 3.10+. Run ``python server.py --open``. No packages are
installed, no API key is required, and the default demo runs fully offline.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import zipfile
import importlib.util
import json
import mimetypes
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse
import webbrowser
import visual_reports
import web_controls
import web_recovery

HERE = Path(__file__).resolve().parent
WEB_ROOT = HERE / "dist"


def find_backend() -> Path:
    candidates = [HERE / "backend"]
    candidates.extend(sorted((HERE.parent / "verification-latest").glob("scheduler-project-*"), reverse=True))
    for candidate in candidates:
        if (candidate / "assignment-2" / "workbench" / "server.py").is_file():
            return candidate.resolve()
    raise RuntimeError("Missing backend: keep the backend folder next to server.py.")


BACKEND_ROOT = find_backend()
_module_spec = importlib.util.spec_from_file_location(
    "scheduler_workbench", BACKEND_ROOT / "assignment-2" / "workbench" / "server.py"
)
assert _module_spec and _module_spec.loader
engine = importlib.util.module_from_spec(_module_spec)
sys.modules[_module_spec.name] = engine
_module_spec.loader.exec_module(engine)
from shared.llm import load_dotenv  # noqa: E402

# The shared loader also searches parent folders; explicitly support the portable
# app's own .env without changing the engine's existing environment precedence.
load_dotenv(str(HERE / ".env"))
load_dotenv()
_control_lock = threading.RLock()
OriginalRun = engine.Run
ASSIGNMENT = engine.ROOT / "assignment-2"
WEB_DEMO = ASSIGNMENT / "outputs" / "web-premium"
WEB_REFERENCE = ASSIGNMENT / "outputs" / "交付样例-网页"
_preview_server = None


class PreviewHandler(BaseHTTPRequestHandler):
    """Keep generated scripts and localStorage on a separate loopback origin."""

    def do_GET(self):
        match = re.fullmatch(r"/([a-f0-9]{32})/(index\.html|app\.js|styles\.css)",
                             urlparse(self.path).path)
        if not match or match[1] not in self.server.published:
            self.send_error(404)
            return
        folder = self.server.published[match[1]]
        path = folder / match[2]
        if path.resolve() != path or not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] + "; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none'")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def preview_url(folder: Path) -> str:
    global _preview_server
    with _control_lock:
        if _preview_server is None:
            _preview_server = ThreadingHTTPServer(("127.0.0.1", 0), PreviewHandler)
            _preview_server.published = {}
            threading.Thread(target=_preview_server.serve_forever, daemon=True).start()
        project = folder / "deliverables"
        if not visual_reports.regular(project / "index.html"):
            project = folder / "final-project"
        token = hashlib.sha256(str(project).encode()).hexdigest()[:32]
        _preview_server.published[token] = project
        return f"http://127.0.0.1:{_preview_server.server_port}/{token}/index.html"


def web_passed(folder: Path) -> bool:
    integration = engine._read_json(folder / "integration-report.json")
    test = engine._read_json(folder / "test-report.json")
    from release_guard import evidence_status
    return (evidence_status(folder)["passed"] and integration.get("passed") is True and not integration.get("interface_failures")
            and test.get("passed") is True
            and not any(c.get("passed") is False for c in test.get("review", {}).get("checklist", []))
            and engine._read_json(folder / "delivery-report.json").get("passed") is True
            and engine._read_json(folder / "stages/06-test.json").get("decision") == "approve"
            and engine._read_json(folder / "evaluation-report.json").get("north_star", {}).get("gate_passed") is True
            and engine._read_json(folder / "remediation-report.json").get("verdict") == "accepted"
            and engine._read_json(folder / "online-eval-report.json").get("regression_gate", {}).get("passed") is True
            and engine._read_json(folder / "pipeline-report.json").get("passed") is True
            and web_deliverable(folder))


def web_deliverable(folder: Path) -> bool:
    """是否存在实际可预览的网页产物（不代表自动验收通过）。"""
    return any(visual_reports.regular(folder / sub / "index.html")
               for sub in ("deliverables", "final-project"))


class DemoRun(OriginalRun):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.web_pipeline = self.id.startswith("web-")
        self.review_mode = "test"
        self.test_confirmed = False
        self.pause_edits = set()
        self.plan_editable = False
        self.plan_replies = queue.Queue()
        self.pause_after_decompose = False
        self.checkpoint = False
        self.pace_seconds = 0

    def start(self) -> None:
        """Historical command-line records are viewable but cannot start new jobs."""
        if not self.web_pipeline:
            raise ValueError("工作台只生成网页，请用原规格新建网页运行")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._launch([sys.executable, "-u", str(HERE / "web_review.py"),
                      str(self.spec), str(self.output_dir), self.mode, self.review_mode,
                      str(self.pace_seconds),
                      *(["--pause-after-decompose"] if self.pause_after_decompose else []),
                      *(["--checkpoint"] if self.checkpoint else [])])

    def _launch(self, cmd: list[str]) -> None:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        self.proc = subprocess.Popen(
            cmd, cwd=str(engine.ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
            bufsize=1, env=env,
        )
        self.status = "running"
        threading.Thread(target=self._pump, name=f"run-{self.id}", daemon=True).start()

    def _pump(self) -> None:
        if self.web_pipeline:
            web_controls.pump(self, _control_lock)
            return
        super()._pump()
        state = engine._read_json(self.output_dir / "run-state.json")
        if self.exit_code == 5 and state.get("status") == "paused":
            self.status = "paused"

    def stop(self) -> None:
        if self.web_pipeline and self.proc and self.status == "paused":
            self.proc.terminate()
        else:
            super().stop()

    def request_pause(self) -> None:
        # A second pause must not erase the resume plan or protected human edits.
        target = self.output_dir / "control.json"
        control = engine._read_json(target)
        control["pause"] = True
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(control, ensure_ascii=False), encoding="utf-8")
        temp.replace(target)
        if self.web_pipeline and self.gate:
            self.status = "paused"
        self.logs.append("[控制] 已请求暂停，等待当前任务或阶段结束")

    def write_workspace_file(self, relative: str, content: str) -> tuple[bool, str]:
        if self.web_pipeline:
            try:
                web_controls.check_output(relative)
            except ValueError as exc:
                return False, str(exc)
            target = self.output_dir / "workspace" / relative
            if not visual_reports.regular(target):
                return False, "只能修改当前工作区已生成的文件"
            if target.match("test_*.py"):
                try:
                    web_controls.check_script(content, target.name)
                except ValueError as exc:
                    return False, str(exc)
        ok, message = super().write_workspace_file(relative, content)
        if ok:
            ledger_path = self.output_dir / "human-edits.json"
            ledger = engine._read_json(ledger_path)
            paths = set(ledger.get("paths") or [])
            paths.add(relative)
            if self.web_pipeline:
                self.pause_edits.add(relative)
                web_controls.mark_human(self.output_dir, relative)
            ledger_path.write_text(json.dumps({"paths": sorted(paths)}, ensure_ascii=False), encoding="utf-8")
        return ok, message

    def snapshot(self) -> dict:
        payload = super().snapshot()
        if self.web_pipeline or payload["test"].get("protocol"):
            folder = self.output_dir
            payload.update(
                web_pipeline=self.web_pipeline,
                can_edit_plan=self.plan_editable,
                plan_edits=visual_reports.lines(folder / "plan-edits.jsonl"),
                review_mode=self.review_mode,
                evidence=engine._read_json(folder / "evidence/evidence-report.json"),
                delivery=engine._read_json(folder / "delivery-report.json"),
                test_stage=engine._read_json(folder / "stages/06-test.json"),
                decisions=visual_reports.lines(folder / "review-decisions.jsonl"),
            )
            if payload["integration"].get("interface_failures"):
                payload["integration"]["passed"] = False
            if self.web_pipeline and self.status in ("done", "failed") and web_deliverable(folder):
                payload["preview_url"] = preview_url(folder)
                payload["has_archive"] = (folder / "deliverables.zip").is_file()
                if not web_passed(folder):
                    payload["delivery_warning"] = (
                        "已按你的选择继续跑完并产出网页，但自动验收仍有未通过项；"
                        "当前结果供查看与手工核对，不代表自动测试通过。"
                    )
        workspace = self.output_dir / "workspace"
        payload["workspace_files"] = sorted(
            str(path.relative_to(workspace)).replace("\\", "/")
            for path in workspace.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
        ) if workspace.exists() else []
        visual_reports.attach(payload, ASSIGNMENT, self.output_dir)
        # Upstream writes the state before launching a batch, then after it
        # completes. Its real event stream supplies the intermediate running
        # state without modifying or replacing the scheduler.
        if self.status == "running" and not self.plan_editable:
            for event in payload["events"]:
                task_id = event.get("task_id")
                info = payload.get("state", {}).get("tasks", {}).get(task_id)
                status = event.get("status")
                if info is not None and status in {"running", "done", "failed", "retrying", "needs_human"}:
                    info["status"] = status
        payload["task_results"] = {
            path.stem: engine._read_json(path)
            for path in (self.output_dir / "task-results").glob("*.json")
        }
        human_paths = set(engine._read_json(self.output_dir / "human-edits.json").get("paths") or [])
        payload["human_edited"] = sorted(human_paths)
        for task_id, result in payload["task_results"].items():
            edited = [path for path in result.get("outputs", []) if path in human_paths]
            if edited:
                result["source"] = "human"
                result["source_detail"] = "人工修改：" + ", ".join(edited)
                result.setdefault("file_sources", {}).update({path: "human" for path in edited})
            info = payload.get("state", {}).get("tasks", {}).get(task_id)
            if info is not None:
                for key in ("source", "source_detail", "functional_status", "file_sources"):
                    if key in result:
                        info[key] = result[key]
        payload["pause_requested"] = bool(engine._read_json(self.output_dir / "control.json").get("pause"))
        payload["pace_seconds"] = self.pace_seconds
        if self.web_pipeline:
            payload["can_pause"] = not self.test_confirmed
            if self.status == "paused":
                payload["gate"] = None
        elif payload.get("state", {}).get("status") == "paused" and self.status not in {"running", "starting"}:
            payload["status"] = "paused"
        return payload


engine.Run = DemoRun


def copy_paused_web_run(source_id):
    """Open an isolated S5 checkpoint on an updated server without resuming the original."""
    folder = engine.OUT_BASE / source_id
    state = engine._read_json(folder / "run-state.json")
    if (folder.resolve() != folder or state.get("status") != "paused"
            or not engine._read_json(folder / "control.json").get("pause")
            or engine._read_json(folder / "stages/05-execute.json").get("status") != "running"
            or not engine._read_json(folder / "orchestration-plan.json").get("tasks")):
        raise ValueError("只可从智能体执行中已暂停的网页项目创建副本")
    mode = state.get("mode")
    if mode not in ("live", "offline") or (mode == "live" and not os.getenv("LLM_EXEC_API_KEY")):
        raise ValueError("当前服务无法沿用原执行模式")
    new_id = "web-" + uuid.uuid4().hex[:12]
    dest = engine.OUT_BASE / new_id
    dest.mkdir()
    for src in folder.rglob("*"):
        if visual_reports.regular(src):
            target = dest / src.relative_to(folder)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
    if (engine._read_json(folder / "run-state.json") != state
            or not engine._read_json(folder / "control.json").get("pause")):
        raise ValueError("原运行已变化，不能加载此暂停点")
    run = DemoRun(new_id, dest / "input-spec.json", mode, "")
    run.checkpoint = True
    run.pace_seconds = 0.55
    run.review_mode = "step" if visual_reports.lines(dest / "review-decisions.jsonl") else "test"
    run.pause_edits.update(engine._read_json(dest / "human-edits.json").get("paths", []))
    run.start()
    with engine.RUNS_LOCK:
        engine.RUNS[run.id] = run
    return run.id


def web_history() -> dict | None:
    spec = WEB_DEMO / "input-spec.json"
    if not spec.is_file():
        return None
    run = DemoRun("web-premium", spec, "offline", "")
    run.output_dir = WEB_DEMO
    run.status = "done" if web_passed(WEB_DEMO) else "failed"
    run.started_at = engine._read_json(WEB_DEMO / "run-state.json").get("started_at", "")
    snapshot = run.snapshot()
    snapshot["files"] = [
        {"path": name, "content": (WEB_DEMO / "final-project" / name).read_text(encoding="utf-8")}
        for name in snapshot["final_files"] if Path(name).suffix in {".html", ".css", ".js", ".md", ".py"}
    ]
    return snapshot


def _selected_seed() -> dict | None:
    items = engine._history_items()
    target = next((item for item in items if item["name"] == "demo-seed"), None)
    target = target or next((item for item in items if item.get("task_count", 0) >= 6), None)
    target = target or (items[0] if items else None)
    if not target:
        return None
    snapshot = engine._external_snapshot(target["dir"])
    snapshot["events"] = engine._read_events(engine.ROOT / target["dir"] / "events.jsonl", 240)
    snapshot["task_results"] = {
        path.stem: engine._read_json(path)
        for path in (engine.ROOT / target["dir"] / "task-results").glob("*.json")
    }
    snapshot["workspace_files"] = snapshot.get("final_files", [])
    return snapshot


def ensure_seed() -> None:
    """Keep the startup hook compatible without creating a legacy CLI run."""
    engine.OUT_BASE.mkdir(parents=True, exist_ok=True)


EDIT_ROOT = HERE / "edited-files"
EDIT_SUFFIXES = {".md", ".txt", ".html", ".htm", ".js", ".css", ".json", ".py", ".ts", ".jsx", ".tsx", ".csv"}


def artifact_copy(run_key: str, name: str, update: dict | None = None) -> dict:
    """Keep user edits apart from the sealed project, reports and served previews."""
    if not isinstance(run_key, str) or not isinstance(name, str):
        raise ValueError("缺少项目或文件名")
    folder = visual_reports.folders(ASSIGNMENT).get(run_key)
    if folder is None or Path(name).suffix.lower() not in EDIT_SUFFIXES:
        raise ValueError("当前项目没有可修改的文件")
    web_controls.check_output(name)
    original = folder / "final-project" / name
    if not visual_reports.regular(original):
        raise ValueError("只能修改本次运行中已生成的文本文件")
    target = EDIT_ROOT / run_key / name
    if target.resolve() != target or EDIT_ROOT not in target.parents:
        raise ValueError("副本路径无效")
    saved = visual_reports.regular(target)
    current = target if saved else original
    if current.stat().st_size > 400_000:
        raise ValueError("当前文件超过编辑器的 400 KB 限制")
    content = current.read_bytes()
    revision = hashlib.sha256(content).hexdigest()
    if update is not None:
        if update.get("revision") != revision:
            raise FileExistsError("文件已在其他窗口修改。请下载当前内容，再重新打开核对。")
        if not isinstance(update.get("content"), str):
            raise ValueError("请提交文本内容")
        content = update["content"].encode("utf-8")
        if len(content) > 400_000:
            raise ValueError("修改后的文件超过 400 KB")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name("." + uuid.uuid4().hex + ".tmp")
        try:
            with tmp.open("xb") as out:
                out.write(content)
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
        revision = hashlib.sha256(content).hexdigest()
        saved = True
    return {"saved": saved, "content": content.decode("utf-8"), "revision": revision,
            "target": "demo-workbench/" + target.relative_to(HERE).as_posix()}


class Handler(engine.Handler):
    server_version = "SchedulerDemo/1.0"

    def _body(self) -> dict:
        if hasattr(self, "_cached_body"):
            return self._cached_body
        return super()._body()

    def _static(self, name: str, content_type: str = "") -> None:
        target = (WEB_ROOT / unquote(name)).resolve()
        if WEB_ROOT.resolve() not in target.parents or not target.is_file():
            self._json({"error": "File not found"}, 404)
            return
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type or mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _artifact_copy(self, url, update=None):
        query = parse_qs(url.query)
        try:
            data = artifact_copy(query.get("run", [""])[0], query.get("path", [""])[0], update)
        except FileExistsError as exc:
            self._json({"error": str(exc)}, 409)
        except (OSError, UnicodeError):
            self._json({"error": "无法读写副本，请检查文件权限和 UTF-8 编码"}, 400)
        except ValueError as exc:
            self._json({"error": str(exc)}, 400)
        else:
            self._json(data)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path == "/api/artifact-copy":
            return self._artifact_copy(url)
        scripts = re.fullmatch(r"/api/run/(web-[a-f0-9]{12})/test-scripts", url.path)
        if scripts:
            run = engine.RUNS.get(scripts[1])
            gate = run.gate if run else None
            if not gate or gate.get("stage") != "test" or not gate.get("ready"):
                self._json({"error": "请在测试阶段等待人工审查时编辑脚本"}, 409)
                return
            try:
                files = web_controls.scripts(run.output_dir)
                self._json({"gate_id": gate["task_id"], "scripts": [
                    web_controls.script_data(files[name]) for name in sorted(files)]})
            except (OSError, UnicodeError):
                self._json({"error": "无法读取当前测试脚本，请检查文件和 UTF-8 编码"}, 409)
            return
        if url.path == "/api/visual/runs":
            self._json({"contract": visual_reports.contract(ASSIGNMENT),
                        "runs": list(visual_reports.folders(ASSIGNMENT))})
            return
        if url.path == "/api/visual/report":
            key = parse_qs(url.query).get("run", [""])[0]
            folder = visual_reports.folders(ASSIGNMENT).get(key)
            if folder is None:
                self._json({"error": "未找到所选运行目录"}, 404)
                return
            data = visual_reports.archive(ASSIGNMENT, folder)
            if data["web_pipeline"] and web_passed(folder):
                data["preview_url"] = preview_url(folder)
            elif data["web_pipeline"]:
                data["has_archive"] = False
            self._json(data)
            return
        if url.path == "/api/delivery.zip":
            self._download_project(parse_qs(url.query).get("dir", [""])[0])
            return
        if url.path == "/api/demo/bootstrap":
            self._json({
                "specs": engine._specs(), "history": engine._history_items(),
                "selected": _selected_seed(),
                "web_demo": web_history(),
                "model": {
                    "provider": os.getenv("FLOWPILOT_PROVIDER", ""),
                    "planning_configured": bool(os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")),
                    "execution_configured": bool(os.getenv("LLM_EXEC_API_KEY")),
                    "planning_model": os.getenv("LLM_MODEL") or os.getenv("OPENAI_MODEL") or "",
                    "execution_model": os.getenv("LLM_EXEC_MODEL") or "",
                },
                "backend": {"connected": True, "web_pause": True, "web_plan": True, "version": "a0b6875", "default_mode": "offline", "default_pace_seconds": 1.2},
            })
            return
        if url.path == "/api/spec":
            relative = (parse_qs(url.query).get("path") or [""])[0]
            target = (engine.ROOT / relative).resolve()
            if engine.ROOT not in target.parents or target.suffix != ".json" or not target.is_file():
                self._json({"error": "Invalid spec path"}, 400)
                return
            self._json({"spec": engine._read_json(target)})
            return
        if not url.path.startswith("/api/"):
            name = url.path.lstrip("/") or "index.html"
            self._static(name)
            return
        super().do_GET()

    def _download_project(self, relative: str) -> None:
        outputs = (engine.ROOT / "assignment-2" / "outputs").resolve()
        folder = (engine.ROOT / relative).resolve()
        if outputs in folder.parents and (
                visual_reports.regular(folder / "deliverables.zip") or
                engine._read_json(folder / "test-report.json").get("protocol", {}).get("product_kind") == "web"):
            archive = folder / "deliverables.zip"
            is_web = (visual_reports.read(folder / "test-report.json").get("protocol", {}).get("product_kind") == "web"
                      or visual_reports.regular(folder / "final-project/index.html"))
            if ((is_web and not web_passed(folder)) or not visual_reports.regular(archive)
                    or visual_reports.read(folder / "delivery-report.json").get("passed") is not True
                    or visual_reports.read(folder / "test-report.json").get("passed") is not True
                    or visual_reports.read(folder / "integration-report.json").get("passed") is not True
                    or visual_reports.read(folder / "stages/06-test.json").get("decision") == "reject"):
                self._json({"error": "项目尚未完成封存"}, 409)
                return
            data = archive.read_bytes()
            expected = engine._read_json(folder / "delivery-report.json").get("zip_sha256")
            if hashlib.sha256(data).hexdigest() != expected:
                self._json({"error": "封存包校验失败"}, 409)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", 'attachment; filename="deliverables.zip"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        project = (folder / "final-project").resolve()
        if outputs not in folder.parents or project.parent != folder or not project.is_dir():
            self._json({"error": "没有可交付的项目"}, 404)
            return
        report = engine._read_json(folder / "test-report.json")
        integration = engine._read_json(folder / "integration-report.json")
        state = engine._read_json(folder / "run-state.json")
        if (report.get("passed") is not True or integration.get("passed") is not True
                or state.get("status") != "done"
                or any(c.get("passed") is False for c in report.get("checks", []))):
            self._json({"error": "项目尚未通过验收"}, 409)
            return
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(project.rglob("*")):
                name = path.relative_to(project)
                if (not path.is_file() or path.resolve() != path or path.suffix == ".pyc"
                        or any(part.startswith(".") or part == "__pycache__" for part in name.parts)):
                    continue
                archive.write(path, name.as_posix())
            if not archive.namelist():
                self._json({"error": "项目为空"}, 409)
                return
            if "todo.py" in archive.namelist() and "Run-Todo.bat" not in archive.namelist():
                archive.writestr("Run-Todo.bat", '@echo off\r\ncd /d "%~dp0"\r\nset PYTHONUTF8=1\r\npython todo.py list\r\npause\r\n')
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", 'attachment; filename="FlowPilot-project.zip"')
        self.send_header("Content-Length", str(data.tell()))
        self.end_headers()
        self.wfile.write(data.getvalue())

    def do_POST(self) -> None:
        # Control requests are short, and serializing them prevents a rapid
        # double click from starting two resume processes for the same run.
        with _control_lock:
            self._handle_post()

    def _handle_post(self) -> None:
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            self._json({"error": "Only same-origin requests are allowed"}, 403)
            return
        if int(self.headers.get("Content-Length") or 0) > 1_000_000:
            self._json({"error": "Request too large"}, 413)
            return
        self._cached_body = super()._body()
        data = self._cached_body
        if not isinstance(data, dict):
            self._json({"error": "Expected a JSON object"}, 400)
            return
        url = urlparse(self.path)
        draft_tests = re.fullmatch(r"/api/run/(web-[a-f0-9]{12})/acceptance-tests", url.path)
        if draft_tests:
            run = engine.RUNS.get(draft_tests[1])
            gate = run.gate if run else None
            if (not run or run.status != "running" or not gate or not gate.get("ready")
                    or gate.get("stage") != "test" or data.get("gate_id") != gate.get("task_id")):
                self._json({"error": "请在当前运行的测试审查阶段补齐测试；历史记录需新建运行。"}, 409)
                return
            existing = web_controls.scripts(run.output_dir)
            script = existing.get("test_web.py") or next(iter(existing.values()), None)
            if not script:
                self._json({"error": "本次工作区没有可修订的测试脚本。"}, 409)
                return
            generator = HERE / "upstream/assignment-2/tools/gen_web_acceptance_tests.py"
            command = (
                "import sys,runpy,json;sys.path.insert(0,sys.argv[1]);"
                "m=runpy.run_path(sys.argv[2]);"
                "spec=json.load(open(sys.argv[3],encoding='utf-8'));"
                "print(m['render_acceptance_tests'](spec))"
            )
            try:
                generated = subprocess.run(
                    [sys.executable, "-X", "utf8", "-c", command,
                     str(HERE / "upstream"), str(generator), str(run.output_dir / "input-spec.json")],
                    capture_output=True, text=True, encoding="utf-8", timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                if generated.returncode:
                    raise ValueError("组二补测工具未能生成脚本：" + generated.stderr[-700:])
                web_controls.check_script(generated.stdout, script.name)
                result = web_controls.script_data(script)
                result["content"] = generated.stdout
                self._json({"edit": result, "gate_id": gate["task_id"],
                            "source": "assignment-2/tools/gen_web_acceptance_tests.py",
                            "note": "这是待复测的测试脚本，不代表验收通过；检查范围以脚本断言为准。"})
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                self._json({"error": str(exc)}, 400)
            return
        if url.path == "/api/artifact-copy":
            if self.headers.get_content_type() != "application/json":
                self._json({"error": "请求需要 JSON 格式"}, 415)
                return
            return self._artifact_copy(url, data)
        if url.path in ("/api/run", "/api/run/web-premium", "/api/web/validate"):
            if self.headers.get_content_type() != "application/json":
                self._json({"error": "请求需要 JSON 格式"}, 415)
                return
            mode = data.get("mode", "offline")
            if url.path == "/api/run" and mode == "auto":
                mode = "offline"
            control = data.get("review_mode", "test")
            if mode not in ("offline", "live") or control not in ("test", "step"):
                self._json({"error": "运行模式或审查方式不正确"}, 400)
                return
            if mode == 'live':
                try:
                    dependency = subprocess.run(['node', '-e', "require('playwright-core')"], cwd=HERE,
                                                capture_output=True, timeout=10)
                    if dependency.returncode:
                        raise RuntimeError('playwright-core 未安装')
                except (OSError, RuntimeError, subprocess.TimeoutExpired):
                    self._json({'error': '在线网页验收需要 Node.js 20+ 与 Edge。请在 flowpilot-current 目录运行 npm ci --ignore-scripts 后再开始；尚未调用模型。'}, 409)
                    return
            base = (WEB_REFERENCE if data.get("reference") else WEB_DEMO) / "input-spec.json"
            if data.get("tasks") or data.get("dry_run"):
                self._json({"error": "请先导入网页规格，再在任务分解阶段编辑网页计划"}, 400)
                return
            try:
                if "spec_json" in data or url.path == "/api/web/validate":
                    raw = data.get("spec_json")
                    if isinstance(raw, str):
                        raw = json.loads(raw)
                elif url.path == "/api/run":
                    raise ValueError("请通过 spec_json 提供网页规格")
                else:
                    raw = engine._read_json(base)
                prepared = web_controls.with_frontend(web_controls.page_spec(raw), data.get("frontend"))
            except ValueError as exc:
                self._json({"error": str(exc)}, 400)
                return
            if url.path == "/api/web/validate":
                self._json({"ok": True, "product_kind": "web"})
                return
            if mode == "live" and not os.getenv("LLM_EXEC_API_KEY", "").strip():
                self._json({"error": "执行侧模型尚未配置。请在后端设置 LLM_EXEC_API_KEY 并重启服务，或选择离线模式。"}, 409)
                return
            if not (HERE / "web-runtime/assignment-2/src/pipeline.py").is_file():
                self._json({"error": "未安装网页流水线"}, 503)
                return
            run = DemoRun("web-" + uuid.uuid4().hex[:12], base, mode, "")
            run.review_mode = control
            run.pause_after_decompose = data.get("pause_after_decompose") is True
            run.pace_seconds = 0.55 if data.get("slow") is True else 0
            run.output_dir.mkdir(parents=True, exist_ok=False)
            run.spec = run.output_dir / "custom-spec.json"
            run.spec.write_text(json.dumps(prepared, ensure_ascii=False, indent=2), encoding="utf-8")
            if prepared.get("frontend_contract"):
                (run.output_dir / "frontend-spec.json").write_text(
                    json.dumps(prepared["frontend_contract"], ensure_ascii=False, indent=2), encoding="utf-8")
                (run.output_dir / "frontend-style.css").write_text(prepared["frontend_css"], encoding="utf-8", newline="")
            run.start()
            with engine.RUNS_LOCK:
                engine.RUNS[run.id] = run
            self._json({"id": run.id})
            return
        web_action = re.fullmatch(r"/api/run/(web-[a-f0-9]{12})/(.+)", url.path)
        if web_action and web_action[2] == "recover":
            try:
                self._json(web_recovery.recover(web_action[1], engine, DemoRun))
            except (ValueError, OSError) as exc:
                self._json({"error": str(exc)}, 409)
            return
        if web_action and web_action[2] == "copy-checkpoint" and self.headers.get_content_type() == "application/json":
            try:
                self._json({"id": copy_paused_web_run(web_action[1])})
            except (ValueError, OSError) as exc:
                self._json({"error": str(exc)}, 409)
            return
        if web_action and web_action[2] not in {"stop", "pause", "workspace-file", "resume"}:
            run = engine.RUNS.get(web_action[1])
            if not run or web_action[2] not in ("gate", "plan"):
                self._json({"error": "没有等待中的阶段审查"}, 409)
                return
            if self.headers.get_content_type() != "application/json":
                self._json({"error": "请求需要 JSON 格式"}, 415)
                return
            if web_action[2] == "plan":
                status, response = web_controls.edit_plan(run, data)
            else:
                status, response = web_controls.decide(run, data)
            self._json(response, status)
            return
        match = re.fullmatch(r"/api/run/([^/]+)/(pause|resume|workspace-file|rerun)", url.path)
        if match:
            run = engine.RUNS.get(match[1])
            action = match[2]
            if run is None:
                self._json({"error": "运行不存在"}, 404)
                return
            if not run.web_pipeline:
                self._json({"error": "历史命令行记录仅供查看，请用原规格新建网页运行"}, 409)
                return
            if action == "pause" and run.test_confirmed:
                self._json({"error": "测试已确认，后续阶段使用已审查的产物"}, 409)
                return
            if action == "pause" and run.status != "running":
                self._json({"error": "只有执行中的任务可以暂停"}, 409)
                return
            if action in {"resume", "rerun"} and run.status in {"running", "starting"}:
                self._json({"error": "请等当前任务结束并进入暂停后再继续"}, 409)
                return
            if action == "resume" and run.status != "paused":
                self._json({"error": "只有已暂停的运行可以继续；完成后请使用重跑任务"}, 409)
                return
            if action == "rerun":
                self._json({"error": "请在当前阶段审查中选择重试；已结束的网页运行请按原规格新建一轮。"}, 409)
                return
            if action == "workspace-file":
                if run.status != "paused":
                    self._json({"error": "请先暂停，再修改产物"}, 409)
                    return
                ok, message = run.write_workspace_file(str(data.get("path") or ""), str(data.get("content") or ""))
                self._json({"ok": ok, "message": message}, 200 if ok else 400)
                return
            if action == "resume":
                artifact = data.get("artifact") or {}
                if not isinstance(artifact, dict):
                    self._json({"error": "修改内容格式不正确"}, 400)
                    return
                if artifact.get("path"):
                    ok, message = run.write_workspace_file(str(artifact["path"]), str(artifact.get("content") or ""))
                    if not ok:
                        self._json({"ok": False, "message": message}, 400)
                        return
                human_paths = engine._read_json(run.output_dir / "human-edits.json").get("paths") or []
                status, response = web_controls.resume(run, human_paths)
                self._json(response, status)
                return
        super().do_POST()


def main() -> int:
    parser = argparse.ArgumentParser(description="Interactive scheduler demo (local, portable)")
    parser.add_argument("--port", type=int, default=8877)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--no-seed", action="store_true", help="Skip first-run offline seed generation")
    args = parser.parse_args()
    engine.OUT_BASE.mkdir(parents=True, exist_ok=True)
    if not args.no_seed:
        ensure_seed()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as exc:
        print(f"Cannot open port {args.port}: {exc}")
        print("Try: python server.py --port 8878 --open")
        return 1
    address = f"http://127.0.0.1:{args.port}/"
    print(f"Scheduler demo: {address}")
    print("Default: offline mode. No API key or third-party packages required.")
    print("Keep this window open. Press Ctrl+C to stop.")
    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(address)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        for run in list(engine.RUNS.values()):
            run.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
