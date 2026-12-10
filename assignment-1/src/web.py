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
from urllib.parse import urlparse

SRC_DIR = pathlib.Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import runner  # noqa: E402
from llm import LlmError  # noqa: E402

ROOT = SRC_DIR.parent
WEB_DIR = ROOT / "web"
SAMPLE_PATH = ROOT / "samples" / "inputs" / "club-signup.json"

_STATE_LOCK = threading.Lock()
_STATE = {
    "running": False,
    "model_calls": 0,
    "message": "",
    "mode": "offline",
    "run_id": "",
    "out_dir": "",
    "files": [],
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
        "title": "社团活动报名与签到",
        "consistency_threshold": cfg.get("consistency_threshold", 0.6),
        "candidate_count": cfg.get("candidate_count", 3),
        "max_rounds": cfg.get("max_rounds", 4),
        "review_pass_score": cfg.get("review_pass_score", 7.0),
    }


def _state(**changes) -> dict:
    with _STATE_LOCK:
        _STATE.update(changes)
        return dict(_STATE)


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
        route = urlparse(self.path).path
        if route in ("/", "/index.html"):
            self._send_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
        elif route == "/app.js":
            self._send_file(WEB_DIR / "app.js", "application/javascript; charset=utf-8")
        elif route == "/styles.css":
            self._send_file(WEB_DIR / "styles.css", "text/css; charset=utf-8")
        elif route == "/api/sample":
            self._send_json(200, {"ideas": _sample_text(), "config": _config_defaults()})
        elif route == "/api/status":
            with _STATE_LOCK:
                self._send_json(200, dict(_STATE))
        elif route.startswith("/api/file/"):
            name = pathlib.Path(route[len("/api/file/"):]).name
            current = _state()
            out_dir = pathlib.Path(current["out_dir"]) if current["out_dir"] else None
            path = (out_dir / name) if out_dir else None
            if name not in runner.ARTIFACTS or path is None or not path.is_file():
                self._send_json(404, {"error": "产物不存在"})
                return
            self._send_file(path, "text/plain; charset=utf-8")
        elif route == "/api/download":
            current = _state()
            out_dir = pathlib.Path(current["out_dir"]) if current["out_dir"] else None
            if out_dir is None or not out_dir.is_dir():
                self._send_json(404, {"error": "还没有跑过一次，无法下载"})
                return
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for item in sorted(out_dir.iterdir()):
                    if item.is_file():
                        archive.write(item, item.name)
            self._send(200, buffer.getvalue(), "application/zip",
                       {"Content-Disposition": 'attachment; filename="a1-run.zip"'})
        else:
            self._send_json(404, {"error": "未知路径"})

    def do_POST(self):
        if urlparse(self.path).path != "/api/run":
            self._send_json(404, {"error": "未知路径"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            self._send_json(400, {"error": f"请求不是合法 JSON：{exc}", "kind": "runner"})
            return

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

        def on_event(event: dict) -> None:
            with _STATE_LOCK:
                if event.get("model_called") and event.get("action") == "调用模型":
                    _STATE["model_calls"] += 1
                _STATE["message"] = f"第 {event.get('seq', '?')} 步：{event.get('stage', '')} · {event.get('action', '')}"
                _STATE["run_id"] = event.get("run_id", _STATE["run_id"])

        # 失败时保留上一次成功的产物，文件/下载按钮不会突然变成 404。
        _state(running=True, model_calls=0, message="正在准备输入…", mode=mode, run_id="")
        try:
            runner.check_input(raw_input)
            summary = runner.run_from_dict(
                raw_input,
                out_dir=None,          # 默认 runs/web/<run_id>/，绝不写 outputs/
                overrides=overrides,
                on_event=on_event,
                quiet=True,
                input_name="<界面输入>",
            )
            artifacts = runner.load_artifacts(summary["out_dir"])
            _state(running=False, message="已完成", out_dir=summary["out_dir"],
                   files=artifacts["files"], run_id=summary["run_id"])
            self._send_json(200, {
                "summary": summary,
                "artifacts": artifacts,
                "out_dir": summary["out_dir"],
            })
        except LlmError as exc:
            _state(running=False, message="模型调用失败")
            self._send_json(400, {
                "error": str(exc),
                "kind": "llm",
                "retry_offline": True,
            })
        except runner.RunnerError as exc:
            _state(running=False, message="输入或配置有误")
            self._send_json(400, {
                "error": str(exc),
                "kind": "runner",
                "retry_offline": mode == "live",
            })
        except Exception as exc:  # noqa: BLE001 - 不吞异常，把 traceback 交给界面折叠展示
            _state(running=False, message="运行失败")
            self._send_json(500, {
                "error": str(exc),
                "kind": "unknown",
                "traceback": traceback.format_exc(limit=8),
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
