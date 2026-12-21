"""Local visual demo adapter, using the team's actual assignment-2 engine.

Requires only Python 3.10+. Run ``python server.py --open``. No packages are
installed, no API key is required, and the default demo runs fully offline.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import mimetypes
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse
import webbrowser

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
from rework import build_rework_request  # noqa: E402
from integrator import archive_delivery  # noqa: E402

# The shared loader also searches parent folders; explicitly support the portable
# app's own .env without changing the engine's existing environment precedence.
load_dotenv(str(HERE / ".env"))
load_dotenv()
_request_options = threading.local()
_control_lock = threading.RLock()
OriginalRun = engine.Run


class DemoRun(OriginalRun):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.pace_seconds = float(getattr(_request_options, "pace_seconds", 1.2))

    def start(self) -> None:
        """Use the same CLI, optionally adding its existing debug delay hook."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        if self.resume:
            archive_delivery(self.output_dir)
        cmd = [sys.executable, "-u", str(engine.MAIN)]
        if self.plan_payload:
            plan_file = self.output_dir / "edited-plan.json"
            plan_file.write_text(json.dumps(self.plan_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            cmd += ["--plan", str(plan_file)]
        else:
            cmd += ["--spec", str(self.spec)]
        cmd += ["--mode", self.mode, "--output-dir", str(self.output_dir), "--interactive"]
        if self.resume:
            cmd += ["--resume"]
        if self.dry_run:
            cmd += ["--dry-run"]
        if self.gates.strip():
            cmd += ["--gates", self.gates.strip()]
        if self.pace_seconds > 0:
            spec = engine._read_json(self.spec)
            rows = (self.plan_payload or {}).get("tasks") or spec.get("execution_plan") or spec.get("tasks") or []
            ids = [str(task.get("task_id", "")) for task in rows if isinstance(task, dict)]
            # Rule-based decomposition uses T1...; explicit full-flow plans use
            # A1... . This only delays execution; it never replaces dispatch.
            ids = list(dict.fromkeys(ids + [f"T{i}" for i in range(1, 25)] + [f"A{i}" for i in range(1, 25)]))
            delay = ",".join(f"{task_id}=slow:{self.pace_seconds}" for task_id in ids if re.fullmatch(r"[A-Za-z0-9_-]+", task_id))
            if delay:
                cmd += ["--debug-task", delay]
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
        super()._pump()
        state = engine._read_json(self.output_dir / "run-state.json")
        if self.exit_code == 5 and state.get("status") == "paused":
            self.status = "paused"

    def write_workspace_file(self, relative: str, content: str) -> tuple[bool, str]:
        ok, message = super().write_workspace_file(relative, content)
        if ok:
            ledger_path = self.output_dir / "human-edits.json"
            ledger = engine._read_json(ledger_path)
            paths = set(ledger.get("paths") or [])
            paths.add(relative)
            ledger_path.write_text(json.dumps({"paths": sorted(paths)}, ensure_ascii=False), encoding="utf-8")
        return ok, message

    def snapshot(self) -> dict:
        payload = super().snapshot()
        workspace = self.output_dir / "workspace"
        payload["workspace_files"] = sorted(
            str(path.relative_to(workspace)).replace("\\", "/")
            for path in workspace.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
        ) if workspace.exists() else []
        payload["events"] = engine._read_events(self.output_dir / "events.jsonl", limit=240)
        # Upstream writes the state before launching a batch, then after it
        # completes. Its real event stream supplies the intermediate running
        # state without modifying or replacing the scheduler.
        if self.status == "running":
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
        if payload.get("state", {}).get("status") == "paused" and self.status not in {"running", "starting"}:
            payload["status"] = "paused"
        return payload


engine.Run = DemoRun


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
    """Create genuine offline engine evidence, never synthetic success states."""
    target = engine.ROOT / "assignment-2" / "outputs" / "demo-seed"
    if engine._read_json(target / "test-report.json").get("passed"):
        return
    spec = engine.SAMPLES / "todo-cli-full.json"
    if not spec.exists():
        return
    target.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        result = subprocess.run(
            [sys.executable, "-u", str(engine.MAIN), "--spec", str(spec), "--mode", "offline", "--output-dir", str(target)],
            cwd=str(engine.ROOT), env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=45,
        )
        (target / "demo-console.log").write_text(result.stdout, encoding="utf-8")
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Seed preparation skipped: {exc}")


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

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path == "/api/demo/bootstrap":
            self._json({
                "specs": engine._specs(), "history": engine._history_items(),
                "selected": _selected_seed(),
                "model": {
                    "planning_configured": bool(os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")),
                    "execution_configured": bool(os.getenv("LLM_EXEC_API_KEY")),
                    "planning_model": os.getenv("LLM_MODEL") or os.getenv("OPENAI_MODEL") or "",
                    "execution_model": os.getenv("LLM_EXEC_MODEL") or "",
                },
                "backend": {"connected": True, "version": "a0b6875", "default_mode": "offline", "default_pace_seconds": 1.2},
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
        if url.path == "/api/run":
            if data.get("mode", "offline") not in {"offline", "auto", "live"}:
                self._json({"error": "Invalid mode"}, 400)
                return
            # Download-and-double-click demos always start offline unless the
            # user explicitly selects another mode in the interface.
            data.setdefault("mode", "offline")
            try:
                _request_options.pace_seconds = min(5.0, max(0.0, float(data.get("pace_seconds", 1.2))))
            except (TypeError, ValueError):
                self._json({"error": "Invalid pace_seconds"}, 400)
                return
        match = re.fullmatch(r"/api/run/([^/]+)/(pause|resume|workspace-file|rerun)", url.path)
        if match:
            run = engine.RUNS.get(match[1])
            action = match[2]
            if run is None:
                self._json({"error": "运行不存在"}, 404)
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
            _request_options.pace_seconds = run.pace_seconds
            if action == "workspace-file":
                if run.status in {"running", "starting"}:
                    self._json({"error": "请先暂停，再修改产物"}, 409)
                    return
                ok, message = run.write_workspace_file(str(data.get("path") or ""), str(data.get("content") or ""))
                self._json({"ok": ok, "message": message}, 200 if ok else 400)
                return
            if action == "resume":
                artifact = data.get("artifact") or {}
                if artifact.get("path"):
                    ok, message = run.write_workspace_file(str(artifact["path"]), str(artifact.get("content") or ""))
                    if not ok:
                        self._json({"ok": False, "message": message}, 400)
                        return
                human_paths = engine._read_json(run.output_dir / "human-edits.json").get("paths") or []
                affected = sorted({task_id for path in human_paths for task_id in run.affected_downstream(path)})
                control = {"pause": False, "rerun": affected, "human_edited": human_paths}
                (run.output_dir / "control.json").write_text(json.dumps(control, ensure_ascii=False), encoding="utf-8")
                resumed = DemoRun(run.id, run.spec, run.mode, run.gates, plan_payload=run.plan_payload, resume=True)
                engine.RUNS[run.id] = resumed
                resumed.start()
                self._json({"ok": True, "message": "已保存修改并继续", "affected": affected, "rerun": affected})
                return
            if action == "rerun":
                task_id = str(data.get("task_id") or "")
                tasks = engine._read_json(run.output_dir / "orchestration-plan.json").get("tasks", [])
                task_results = {
                    path.stem: engine._read_json(path)
                    for path in (run.output_dir / "task-results").glob("*.json")
                }
                try:
                    rework = build_rework_request(
                        tasks, engine._read_json(run.output_dir / "run-state.json"),
                        task_results, task_id,
                    )
                except ValueError as exc:
                    self._json({"error": str(exc)}, 400)
                    return
                human_paths = engine._read_json(run.output_dir / "human-edits.json").get("paths") or []
                control = {"pause": False, "rerun": rework["rerun"],
                           "human_edited": human_paths, "feedback": rework["feedback"]}
                (run.output_dir / "control.json").write_text(json.dumps(control, ensure_ascii=False), encoding="utf-8")
                (run.output_dir / "rework-request.json").write_text(json.dumps(rework, ensure_ascii=False, indent=2), encoding="utf-8")
                resumed = DemoRun(run.id, run.spec, run.mode, run.gates, plan_payload=run.plan_payload, resume=True)
                engine.RUNS[run.id] = resumed
                resumed.start()
                self._json({"ok": True, "rerun": rework["rerun"],
                            "repair_task_ids": rework["repair_task_ids"],
                            "affected": [item for item in rework["rerun"] if item != task_id]})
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
