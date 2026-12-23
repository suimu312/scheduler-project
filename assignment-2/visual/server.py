"""作业 2 可视化界面后端（零第三方依赖，仅标准库）。

启动：
    python assignment-2/visual/server.py --port 8765

提供静态页面与 JSON API：
    GET  /api/state                 当前流程状态（前端轮询）
    GET  /api/specs                 可用设计规格列表
    POST /api/configure             设置规格与运行参数
    POST /api/run                   启动全流程（后台线程）
    POST /api/step                  单步执行下一阶段
    POST /api/decision              人工门决策 approve/retry/reject/skip
    POST /api/reset                 重置流程
    GET  /api/tests                 列出测试脚本及其内容
    POST /api/tests/save            保存修改后的测试脚本
    POST /api/tests/run             单独重跑测试
    GET  /api/artifact?name=xxx     读取产物文件内容
"""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
REPO = SRC.parent.parent
for candidate in (str(HERE), str(SRC), str(REPO)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from engine import DEFAULT_OUTPUT, DEFAULT_SPEC, VisualEngine  # noqa: E402

WEB_DIR = HERE / "web"
SPEC_DIR = SRC.parent / "samples" / "design-specs"

ENGINE: VisualEngine | None = None


def _engine() -> VisualEngine:
    global ENGINE
    if ENGINE is None:
        ENGINE = VisualEngine(DEFAULT_OUTPUT)
    return ENGINE


def _json_bytes(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = "A2Visual/1.0"

    # ---- 基础响应 ---------------------------------------------------

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: Any, status: int = 200) -> None:
        self._send(status, _json_bytes(data), "application/json; charset=utf-8")

    def _error(self, message: str, status: int = 400) -> None:
        self._json({"ok": False, "error": message}, status)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(f"请求体不是合法 JSON：{exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return data

    def log_message(self, fmt: str, *args: Any) -> None:
        # 只记录 API 请求，静态资源刷屏忽略
        if "/api/" in (self.path or ""):
            sys.stderr.write("[http] " + (fmt % args) + "\n")

    # ---- GET --------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/state":
            return self._json(_engine().snapshot())

        if path == "/api/specs":
            specs = []
            for spec_file in sorted(SPEC_DIR.glob("*.json")):
                try:
                    data = json.loads(spec_file.read_text(encoding="utf-8"))
                    specs.append({
                        "name": spec_file.name,
                        "spec_id": data.get("spec_id", ""),
                        "title": data.get("title", ""),
                        "requirements": len(data.get("requirements", [])),
                        "tasks": len(data.get("execution_plan", [])),
                    })
                except (ValueError, OSError):
                    continue
            return self._json({"ok": True, "specs": specs, "default": DEFAULT_SPEC.name})

        if path == "/api/spec":
            name = parse_qs(parsed.query).get("name", [""])[0]
            target = (SPEC_DIR / name).resolve()
            if not name.endswith(".json") or not str(target).startswith(str(SPEC_DIR)) or not target.is_file():
                return self._error("规格不存在", 404)
            return self._json({
                "ok": True,
                "name": name,
                "content": target.read_text(encoding="utf-8"),
            })

        if path == "/api/tests":
            scripts = _engine().list_test_scripts()
            return self._json({"ok": True, "scripts": scripts})

        if path == "/api/artifact":
            name = parse_qs(parsed.query).get("name", [""])[0]
            return self._serve_artifact(unquote(name))

        if path == "/" or path == "":
            return self._serve_file(WEB_DIR / "index.html")
        if path == "/app.js":
            return self._serve_file(WEB_DIR / "app.js")
        if path == "/style.css":
            return self._serve_file(WEB_DIR / "style.css")
        return self._error("页面不存在", 404)

    def _serve_file(self, path: Path) -> None:
        if not path.exists():
            return self._error("文件不存在", 404)
        suffix = path.suffix.lower()
        mime = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
        }.get(suffix, "application/octet-stream")
        self._send(200, path.read_bytes(), mime)

    def _serve_artifact(self, name: str) -> None:
        """只允许读产物目录内的文件，防目录穿越。"""
        if not name:
            return self._error("缺少 name 参数")
        engine = _engine()
        output = engine.output_dir
        target = (output / name).resolve()
        if not str(target).startswith(str(output)):
            return self._error("禁止访问产物目录之外的文件", 403)
        if not target.is_file():
            return self._error("产物不存在", 404)
        try:
            text = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return self._error("产物不是文本文件", 415)
        self._json({"ok": True, "name": name, "content": text})

    # ---- POST -------------------------------------------------------

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            data = self._body()
        except ValueError as exc:
            return self._error(str(exc))

        engine = _engine()
        try:
            if path == "/api/configure":
                spec = data.get("spec")
                if isinstance(spec, str):
                    try:
                        spec = json.loads(spec)
                    except ValueError as exc:
                        return self._error(f"规格 JSON 解析失败：{exc}")
                engine.configure(
                    spec=spec,
                    mode=str(data.get("mode", "auto")),
                    auto_approve=bool(data.get("auto_approve", True)),
                    pause_at_test=bool(data.get("pause_at_test", True)),
                    max_retry=int(data.get("max_retry", 1)),
                )
                return self._json({"ok": True, "state": engine.snapshot()})

            if path == "/api/run":
                single = bool(data.get("single", False))
                started = engine.start(single=single)
                if not started:
                    return self._error("流程正在运行或等待决策，无法重复启动", 409)
                return self._json({"ok": True, "state": engine.snapshot()})

            if path == "/api/step":
                started = engine.start(single=True)
                if not started:
                    return self._error("流程正在运行或等待决策", 409)
                return self._json({"ok": True, "state": engine.snapshot()})

            if path == "/api/decision":
                decision = str(data.get("decision", ""))
                if not engine.decide(decision):
                    return self._error("当前没有等待中的人工门，或决策非法", 409)
                return self._json({"ok": True, "state": engine.snapshot()})

            if path == "/api/reset":
                return self._json({"ok": True, "state": engine.reset()})

            if path == "/api/tests/save":
                name = str(data.get("name", ""))
                content = str(data.get("content", ""))
                if not engine.save_test_script(name, content):
                    return self._error("保存失败：只允许修改已存在的 test_*.py，且内容需通过 Python 语法检查")
                return self._json({"ok": True, "scripts": engine.list_test_scripts()})

            if path == "/api/tests/run":
                report = engine.run_tests()
                return self._json({"ok": True, "report": report})

            return self._error("接口不存在", 404)
        except Exception as exc:  # noqa: BLE001
            return self._error(f"{type(exc).__name__}: {exc}", 500)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="作业 2 可视化界面服务")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)

    global ENGINE
    ENGINE = VisualEngine(args.output_dir)

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}/"
    print(f"[作业2可视化] 服务已启动：{url}")
    print(f"[作业2可视化] 产物目录：{ENGINE.output_dir}")
    print("[作业2可视化] Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[作业2可视化] 已停止")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
