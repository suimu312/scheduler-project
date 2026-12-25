# -*- coding: utf-8 -*-
"""作业1 本地 Web 界面：零依赖，只用标准库 http.server。

界面不复制任何流水线逻辑：点「开始运行」就是调 runner.run_from_dict()，
和 CLI 共用同一条流水线、同一套校验、同一套产物。Web 产物只写 runs/web/。
"""

from __future__ import annotations

import io
import json
import pathlib
import sys
import threading
import traceback
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

SRC_DIR = pathlib.Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import runner  # noqa: E402
import web_history  # noqa: E402
import confirmation_service  # noqa: E402
import requirement_service  # noqa: E402
from llm import LlmError  # noqa: E402

ROOT = SRC_DIR.parent
WEB_DIR = ROOT / "web"
SAMPLE_PATH = ROOT / "samples" / "inputs" / "lab-equipment.json"

_STATE_LOCK = threading.Lock()
_STATE = {
    "running": False,
    "model_calls": 0,
    "message": "",
    "mode": "offline",
    "run_id": "",
    "out_dir": "",
    "files": [],
    "events": [],
    "status": "idle",
    "error": "",
    "title": "",
    "raw_input": None,
    "confirming": False,
}


def _split_ideas(text: str) -> list[str]:
    """界面按行输入；顺手兼容逗号/分号分隔的短句。"""
    result: list[str] = []
    for line in str(text or "").splitlines():
        for part in line.replace("；", ";").replace("，", ",").split(";"):
            chunk = part.strip()
            if chunk:
                result.append(chunk)
    return result


def _sample_text() -> str:
    try:
        data = json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
        return "\n".join(str(x) for x in data.get("raw_requirements", []))
    except (OSError, ValueError):
        return ""


def _config_defaults() -> dict:
    try:
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    return {
        "title": "实验室设备借用登记",
        "consistency_threshold": cfg.get("consistency_threshold", 0.6),
        "candidate_count": cfg.get("candidate_count", 3),
        "max_rounds": cfg.get("max_rounds", 4),
        "review_pass_score": cfg.get("review_pass_score", 7.0),
    }


def _state(**changes) -> dict:
    with _STATE_LOCK:
        _STATE.update(changes)
        return dict(_STATE)


def _status() -> dict:
    """Read only the current run's files, including while its next phase runs."""
    with _STATE_LOCK:
        state = dict(_STATE)
        state["events"] = list(_STATE["events"])
    directory = web_history.current_directory(ROOT, state.get("out_dir", ""))
    saved = web_history.snapshot(ROOT, directory) if directory else {}
    artifacts = saved.get("artifacts", {"json": {}, "text": {}, "files": []})
    # Gateway restoration predates status/title/input fields; derive those from
    # the exact restored folder instead of exposing an unrelated previous run.
    status = "running" if state["running"] else (state.get("status") or "idle")
    if status == "idle" and saved:
        status = saved["status"]
    return {**state, "status": status, "history_id": saved.get("id"),
            "title": state.get("title") or saved.get("title", ""),
            "raw_input": state.get("raw_input") or saved.get("raw_input"),
            "input": state.get("raw_input") or saved.get("raw_input"),
            "artifacts": artifacts, "files": artifacts["files"],
            "summary": saved.get("summary", {}),
            "rounds_used": saved.get("rounds_used", 0),
            "stages": web_history.stages(artifacts, state["events"], status),
            "can_resume": _resume_id(directory)}


def _resume_id(directory) -> str:
    """这次失败运行是否留有可续跑的讨论进度，返回 run_id 或空串。"""
    if directory is None or not directory.is_dir():
        return ""
    snap = web_history.snapshot(ROOT, directory)
    if snap.get("status") != "failed":
        return ""
    if (snap.get("stages") or {}).get("discussion") != "completed":
        return ""
    return str(snap.get("id") or "")


def _selected_directory(query: dict):
    if "run" in query:
        return web_history.resolve_run(ROOT, query["run"][0])
    return web_history.current_directory(ROOT, _state().get("out_dir", ""))


class Handler(BaseHTTPRequestHandler):
    server_version = "A1-Web/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status: int, body: bytes, content_type: str, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict):
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _send_file(self, path: pathlib.Path, content_type: str):
        if not path.is_file():
            self._send_json(404, {"error": "文件不存在"})
            return
        self._send(200, path.read_bytes(), content_type)

    def do_GET(self):
        parsed = urlparse(self.path)
        route = unquote(parsed.path)
        query = parse_qs(parsed.query, keep_blank_values=True)
        if route in ("/", "/index.html"):
            self._send_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
        elif route == "/app.js":
            self._send_file(WEB_DIR / "app.js", "application/javascript; charset=utf-8")
        elif route == "/workflow.js":
            self._send_file(WEB_DIR / "workflow.js", "application/javascript; charset=utf-8")
        elif route == "/confirmations.js":
            self._send_file(WEB_DIR / "confirmations.js", "application/javascript; charset=utf-8")
        elif route in ("/enhancements.js", "/enhancements.css"):
            self._send_file(WEB_DIR / route[1:], "application/javascript; charset=utf-8" if route.endswith(".js") else "text/css; charset=utf-8")
        elif route == "/styles.css":
            self._send_file(WEB_DIR / "styles.css", "text/css; charset=utf-8")
        elif route == "/design-system.css":
            # 设计系统资产：界面直接用这一份，不复制、不改写。
            # 这样「界面长什么样」和「下游拿到的契约」永远是同一套 token。
            self._send_file(ROOT / "assets" / "design-system.css", "text/css; charset=utf-8")
        elif route == "/api/sample":
            self._send_json(200, {"ideas": _sample_text(), "config": _config_defaults()})
        elif route == "/api/status":
            self._send_json(200, _status())
        elif route == "/api/runs":
            self._send_json(200, {"items": web_history.list_runs(ROOT)})
        elif route == "/api/confirmations":
            token = query.get("run", [_status().get("history_id")])[0]
            try:
                self._send_json(200, confirmation_service.get_catalog(ROOT, token))
            except confirmation_service.ConfirmationError as exc:
                self._send_json(exc.status, {"error": str(exc), "kind": "confirmation"})
        elif route == "/api/requirements":
            token = query.get("run", [_status().get("history_id")])[0]
            try:
                self._send_json(200, requirement_service.catalog(ROOT, token))
            except requirement_service.RequirementError as exc:
                self._send_json(exc.status, {"error": str(exc), "kind": "requirement"})
        elif route.startswith("/api/runs/"):
            directory = web_history.resolve_run(ROOT, route[len("/api/runs/"):])
            if directory is None:
                self._send_json(404, {"error": "历史记录不存在"})
                return
            snap = web_history.snapshot(ROOT, directory)
            snap["can_resume"] = _resume_id(directory)
            self._send_json(200, snap)
        elif route.startswith("/api/file/"):
            name = route[len("/api/file/"):]
            out_dir = _selected_directory(query)
            path = web_history.safe_file(ROOT, out_dir, name) if out_dir else None
            if path is None:
                self._send_json(404, {"error": "产物不存在"})
                return
            content_type = ("text/css; charset=utf-8" if name.endswith(".css")
                            else "text/plain; charset=utf-8")
            self._send_file(path, content_type)
        elif route == "/api/download":
            out_dir = _selected_directory(query)
            if out_dir is None or not out_dir.is_dir():
                self._send_json(404, {"error": "还没有跑过一次，无法下载"})
                return
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for name in runner.ARTIFACTS:
                    item = web_history.safe_file(ROOT, out_dir, name)
                    if item:
                        archive.write(item, name)
            self._send(200, buffer.getvalue(), "application/zip",
                       {"Content-Disposition": 'attachment; filename="a1-run.zip"'})
        else:
            self._send_json(404, {"error": "未知路径"})

    def do_POST(self):
        route = urlparse(self.path).path
        if route not in ("/api/run", "/api/resume", "/api/confirmations", "/api/requirements"):
            self._send_json(404, {"error": "未知路径"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length < 0 or length > 2_000_000:
                raise ValueError("请求内容过长")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            self._send_json(400, {"error": f"请求不是合法 JSON：{exc}", "kind": "runner"})
            return

        if not isinstance(payload, dict):
            self._send_json(400, {"error": "请求必须是 JSON 对象", "kind": "runner"})
            return
        if route == "/api/confirmations":
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).netloc != self.headers.get("Host"):
                self._send_json(403, {"error": "请从当前网站提交确认。", "kind": "confirmation"})
                return
            with _STATE_LOCK:
                if _STATE["running"] or _STATE.get("confirming"):
                    self._send_json(409, {"error": "当前操作尚未完成，请稍后保存确认。", "kind": "busy"})
                    return
                _STATE["confirming"] = True
            try:
                result = confirmation_service.save(ROOT, payload.get("run"),
                                                   payload.get("version"), payload.get("decisions"))
                snapshot = result["snapshot"]
                _state(running=False, model_calls=0, message="已保存人工确认版本，规格待复核",
                       mode="manual", run_id=snapshot["run_id"], out_dir=snapshot["out_dir"],
                       files=snapshot["files"], events=snapshot["events"], status=snapshot["status"],
                       title=snapshot["title"], raw_input=snapshot["raw_input"], error="")
                self._send_json(200, result)
            except confirmation_service.ConfirmationError as exc:
                self._send_json(exc.status, {"error": str(exc), "kind": "confirmation"})
            except (OSError, ValueError) as exc:
                self._send_json(500, {"error": "确认版本保存失败：" + str(exc), "kind": "confirmation"})
            finally:
                _state(confirming=False)
            return
        if route == "/api/requirements":
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).netloc != self.headers.get("Host"):
                self._send_json(403, {"error": "请从当前网站提交修改。", "kind": "requirement"})
                return
            with _STATE_LOCK:
                if _STATE["running"] or _STATE.get("confirming"):
                    self._send_json(409, {"error": "当前操作尚未完成，请稍后再保存。", "kind": "busy"})
                    return
                _STATE["confirming"] = True
            try:
                result = requirement_service.save(
                    ROOT, payload.get("run"), payload.get("version"),
                    {"edits": payload.get("edits") or [],
                     "additions": payload.get("additions") or [],
                     "note": payload.get("note") or ""})
                snapshot = result["snapshot"]
                _state(running=False, model_calls=snapshot.get("summary", {}).get("llm", {}).get("calls", 0),
                       message="已保存需求修订" + ("，设计规格已重新生成"
                                                if result["design_regenerated"] else "，设计规格待重新生成"),
                       mode="manual", run_id=snapshot["run_id"], out_dir=snapshot["out_dir"],
                       files=snapshot["files"], events=snapshot["events"], status=snapshot["status"],
                       title=snapshot["title"], raw_input=snapshot["raw_input"], error="")
                self._send_json(200, result)
            except requirement_service.RequirementError as exc:
                self._send_json(exc.status, {"error": str(exc), "kind": "requirement"})
            except (OSError, ValueError) as exc:
                self._send_json(500, {"error": "需求修订保存失败：" + str(exc), "kind": "requirement"})
            finally:
                _state(confirming=False)
            return
        resume_id = ""
        resume_directory = None
        resume_snapshot = {}
        if route == "/api/resume":
            asked = str(payload.get("run_id") or "").strip()
            resume_id = _resume_id(web_history.resolve_run(ROOT, asked)) if asked else ""
            if not resume_id:
                self._send_json(400, {
                    "error": "这次运行没有可续跑的进度（需已产出讨论结果且状态为失败）",
                    "kind": "runner",
                })
                return
            resume_directory = web_history.resolve_run(ROOT, resume_id)
            resume_snapshot = web_history.snapshot(ROOT, resume_directory)
            mode = resume_snapshot.get("mode") or "live"
            raw_input = resume_snapshot.get("raw_input") or {}
            overrides = {}
        else:
            mode = payload.get("mode", "offline")
            if mode not in ("live", "offline"):
                self._send_json(400, {"error": "mode 只能是 live 或 offline", "kind": "runner"})
                return
            raw_input = {
                "title": payload.get("title", ""),
                "raw_requirements": _split_ideas(payload.get("ideas", "")),
                "notes": payload.get("notes", ""),
            }
            overrides = {
                "run_mode": mode,
                "consistency_threshold": payload.get("threshold"),
                "candidate_count": payload.get("candidate_count"),
                "max_rounds": payload.get("max_rounds"),
                "review_pass_score": payload.get("review_score"),
            }
            overrides = {k: v for k, v in overrides.items() if v is not None}

        def on_start(info: dict) -> None:
            _state(out_dir=info["out_dir"], run_id=info["run_id"],
                   title=info["title"], raw_input=info["raw_input"])

        def on_event(event: dict) -> None:
            with _STATE_LOCK:
                if event.get("model_called") and event.get("action") == "调用模型":
                    _STATE["model_calls"] += 1
                if event.get("round_status") == "moderating":
                    _STATE["message"] = (
                        f"第 {event.get('round', '?')} 轮：主持人正在合并上一轮方案与分歧"
                        "（模型调用中，请稍候）…"
                    )
                else:
                    _STATE["message"] = f"第 {event.get('seq', '?')} 步：{event.get('stage', '')} · {event.get('action', '')}"
                _STATE["run_id"] = event.get("run_id", _STATE["run_id"])
                _STATE["events"].append(event)

        # A new execution must never inherit files or events from its predecessor.
        # A resume (:route == /api/resume) intentionally keeps the same run and
        # replays its saved events so the UI never loses the earlier discussion.
        prior_events = (web_history.load_events(ROOT, resume_directory)
                        if resume_id and resume_directory else [])
        with _STATE_LOCK:
            if _STATE["running"] or _STATE.get("confirming"):
                self._send_json(409, {"error": "已有任务正在运行", "kind": "busy"})
                return
            _STATE.update(running=True, model_calls=sum(
                e.get("action") == "调用模型" for e in prior_events),
                message="正在从失败处继续…" if resume_id else "正在准备输入…",
                mode=mode, run_id=resume_id,
                out_dir=str(resume_directory) if resume_directory else "",
                events=list(prior_events), files=resume_snapshot.get("files", []),
                title=str(resume_snapshot.get("title") or raw_input.get("title", "")),
                raw_input=raw_input, status="running", error="")
        try:
            if not resume_id:
                runner.check_input(raw_input)
            summary = runner.run_from_dict(
                raw_input,
                out_dir=None,          # 默认 runs/web/<run_id>/，绝不写 outputs/
                overrides=overrides,
                on_event=on_event,
                on_start=on_start,
                quiet=True,
                input_name="<界面续跑>" if resume_id else "<界面输入>",
                resume_run_id=resume_directory.name if resume_directory else None,
            )
            artifacts = runner.load_artifacts(summary["out_dir"])
            _state(running=False, message="已完成", out_dir=summary["out_dir"],
                   files=artifacts["files"], run_id=summary["run_id"],
                   status=summary.get("status", "finished"))
            self._send_json(200, {
                "summary": summary,
                "artifacts": artifacts,
                "out_dir": summary["out_dir"],
            })
        except LlmError as exc:
            _state(running=False, message="模型调用失败", status="failed", error=str(exc))
            self._send_json(400, {
                "error": str(exc),
                "kind": "llm",
                "retry_offline": True,
                "resume_id": _resume_id(web_history.current_directory(ROOT, _state().get("out_dir", ""))),
            })
        except runner.RunnerError as exc:
            _state(running=False, message="输入或配置有误", status="failed", error=str(exc))
            self._send_json(400, {
                "error": str(exc),
                "kind": "runner",
                "retry_offline": mode == "live",
                "resume_id": _resume_id(web_history.current_directory(ROOT, _state().get("out_dir", ""))),
            })
        except Exception as exc:  # noqa: BLE001 - 不吞异常，把 traceback 交给界面折叠展示
            _state(running=False, message="运行失败", status="failed", error=str(exc))
            self._send_json(500, {
                "error": str(exc),
                "kind": "unknown",
                "traceback": traceback.format_exc(limit=8),
                "resume_id": _resume_id(web_history.current_directory(ROOT, _state().get("out_dir", ""))),
            })


def create_server(host="127.0.0.1", port=0):
    return ThreadingHTTPServer((host, port), Handler)


def serve(port: int = 8765, open_browser: bool = True):
    server = None
    for candidate in range(port, port + 51):
        try:
            server = create_server("127.0.0.1", candidate)
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit(f"端口 {port}-{port + 50} 均被占用")
    url = f"http://127.0.0.1:{server.server_address[1]}"
    # flush：重定向或 nohup 后台起服务时 stdout 是块缓冲，不刷就看不到地址
    print(f"作业1 可视化界面已启动：{url}", flush=True)
    print("按 Ctrl+C 停止", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()
