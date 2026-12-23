"""One local origin for both existing FlowPilot workbenches (standard library only)."""
from __future__ import annotations

import argparse
import http.client
import importlib.util
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode, urlsplit
import webbrowser

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent / "runtime"
APPS = {
    "assignment-1": WORKSPACE / "assignment-1" / "src" / "web.py",
    "assignment-2": WORKSPACE / "assignment-2" / "server.py",
}
HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
               "te", "trailer", "transfer-encoding", "upgrade"}


def restore_saved_results(module, app: str) -> None:
    """Keep finished and failed runs inspectable after restarting the site."""
    if app == "assignment-1":
        from handoff import list_specs

        items = list_specs(WORKSPACE)
        if not items:
            return
        folder = (WORKSPACE / items[0]["path"]).parent
        artifacts = module.runner.load_artifacts(folder)
        summary = artifacts["json"].get("run-summary.json", {})
        if summary.get("status") != "finished":
            return
        try:
            events = [json.loads(line) for line in (folder / "events.jsonl").read_text(
                encoding="utf-8").splitlines() if line.strip()]
            events = [event for event in events if isinstance(event, dict)]
        except (OSError, ValueError):
            events = []
        module._state(running=False, mode=summary.get("mode", "offline"),
                      run_id=summary.get("run_id", ""), out_dir=str(folder),
                      message="已恢复最近一次完成的运行", files=artifacts["files"], events=events,
                      model_calls=sum(event.get("action") == "调用模型" for event in events))
        return
    engine = module.engine
    for folder in sorted(engine.OUT_BASE.iterdir()):
        if not folder.is_dir() or folder.resolve().parent != engine.OUT_BASE.resolve():
            continue
        state = engine._read_json(folder / "run-state.json")
        test = engine._read_json(folder / "test-report.json")
        spec_path = next((folder / name for name in ("custom-spec.json", "input-spec.json")
                          if (folder / name).is_file()), None)
        status = state.get("status")
        # Task generation can fail before the tester runs, so failed runs may
        # have no test report. They still need a Run object for inspection and
        # task reruns. Never infer completion from a stale report on active runs.
        if status not in {"done", "failed"} or spec_path is None:
            continue
        if status == "done" and not test:
            continue
        run = module.DemoRun(folder.name, spec_path, state.get("mode", "offline"), "",
                             plan_payload=engine._read_json(folder / "edited-plan.json") or None)
        passed = status == "done" and bool(test.get("passed"))
        if getattr(run, "web_pipeline", False):
            passed = passed and module.web_passed(folder)
        run.status = "done" if passed else "failed"
        run.exit_code = 0 if passed else 1
        run.started_at = str(state.get("started_at", "")).replace("T", " ")[:19]
        engine.RUNS[run.id] = run


def worker(app: str) -> None:
    """Separate imports and runtime state while reusing each original handler."""
    path = APPS[app]
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("flowpilot_app", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    if app == "assignment-2":
        module.engine.OUT_BASE.mkdir(parents=True, exist_ok=True)
        module.ensure_seed()
    restore_saved_results(module, app)
    server = ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    print(json.dumps({"port": server.server_port}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if app == "assignment-2":
            for run in list(module.engine.RUNS.values()):
                run.stop()


def model_settings() -> dict:
    settings_path = HERE / "model-config.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.exists() else {}
    if not isinstance(settings, dict):
        raise RuntimeError("model-config.json must contain a JSON object")
    selected_model = settings.get("model")
    if selected_model is not None and (not isinstance(selected_model, str) or not selected_model.strip()):
        raise RuntimeError("model-config.json model must be a nonempty string")
    if settings.get("provider") not in (None, "ark", "codex"):
        raise RuntimeError("Unknown provider in model-config.json")
    if settings.get("provider") == "codex":
        timeout = settings.setdefault("timeout_s", 300)
        if not selected_model or type(timeout) is not int or timeout <= 0:
            raise RuntimeError("Codex requires a model and positive integer timeout_s")
    return settings


def worker_environment(name: str, settings: dict | None = None, bridge=None) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    settings = model_settings() if settings is None else settings
    selected_model = settings.get("model")
    if settings.get("provider") == "codex":
        if bridge is None:
            raise RuntimeError("Codex requires the local FlowPilot adapter")
        # Workers receive only a per-launch loopback token, never Codex credentials.
        for key in list(env):
            if key.startswith(("LLM_", "ARK_", "OPENAI_")) or key == "CODEX_API_KEY":
                del env[key]
        if hasattr(bridge,"control"):
            env["FLOWPILOT_LINK_PORT"] = str(bridge.port)
            env["FLOWPILOT_LINK_TOKEN"] = bridge.control
        env["FLOWPILOT_PROVIDER"] = bridge.public()["provider"] if hasattr(bridge,"control") else "codex"
        env["NO_PROXY"] = (env.get("NO_PROXY", "") + ",127.0.0.1,localhost").lstrip(",")
        for prefix in ("LLM_", "LLM_EXEC_"):
            env[prefix + "MODEL"] = bridge.model
            env[prefix + "BASE_URL"] = bridge.base_url
            env[prefix + "API_KEY"] = bridge.token
        # Leave time for process startup, the login check and error delivery.
        env["LLM_TIMEOUT_S"] = str(bridge.timeout + 30)
        return env
    if selected_model:
        env["ARK_MODEL"] = selected_model.strip()
    # Use the user's existing Ark credentials only in child-process memory.
    # Explicit project configuration keeps precedence; no key is written to disk.
    a1_env = WORKSPACE / "assignment-1" / ".env"
    a2_env = WORKSPACE / "assignment-2" / ".env"
    project_env = a1_env if name == "assignment-1" else a2_env
    if not env.get("LLM_API_KEY") and not env.get("OPENAI_API_KEY") and not project_env.exists():
        if env.get("ARK_API_KEY") and env.get("ARK_MODEL"):
            env["LLM_API_KEY"] = env["ARK_API_KEY"]
            env["LLM_BASE_URL"] = env.get("ARK_BASE_URL") or "https://ark.cn-beijing.volces.com/api/v3"
            env["LLM_MODEL"] = env["ARK_MODEL"]
            if env["ARK_MODEL"].lower().startswith("kimi-"):
                env.setdefault("LLM_TEMPERATURE", "0.6")
                env.setdefault("LLM_THINKING", "disabled")
                env.setdefault("LLM_MAX_TOKENS", "8192")
                env.setdefault("LLM_TIMEOUT_S", "180")
            for suffix in ("API_KEY", "BASE_URL", "MODEL"):
                env.setdefault("LLM_EXEC_" + suffix, env["LLM_" + suffix])
    # Project-wide model choice wins over inherited model names; credentials
    # continue to come from the user's existing environment or private .env.
    if selected_model:
        env["LLM_MODEL"] = selected_model.strip()
        env["LLM_EXEC_MODEL"] = selected_model.strip()
        for setting, variable in {
            "temperature": "LLM_TEMPERATURE", "thinking": "LLM_THINKING",
            "max_tokens": "LLM_MAX_TOKENS", "timeout_s": "LLM_TIMEOUT_S",
        }.items():
            if setting in settings:
                env[variable] = str(settings[setting])
    return env


class AppWorker:
    def __init__(self, name: str):
        self.name = name
        self.port = 0
        self.ready = queue.Queue()
        self.process: subprocess.Popen | None = None

    def start(self, settings: dict, bridge) -> None:
        if not APPS[self.name].is_file():
            raise RuntimeError(f"Missing workbench: {APPS[self.name]}")
        env = worker_environment(self.name, settings, bridge)
        self.process = subprocess.Popen(
            [sys.executable, "-u", str(HERE / "server.py"), "--worker", self.name],
            cwd=str(WORKSPACE), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        threading.Thread(target=self._read_output, daemon=True).start()
        try:
            result = self.ready.get(timeout=60)
        except queue.Empty as exc:
            raise RuntimeError(f"{self.name} did not start within 60 seconds") from exc
        if not result:
            raise RuntimeError(f"{self.name} exited before becoming ready")
        self.port = result

    def _read_output(self) -> None:
        assert self.process and self.process.stdout
        for line in self.process.stdout:
            try:
                payload = json.loads(line)
            except (ValueError, TypeError):
                payload = {}
            if isinstance(payload, dict) and payload.get("port"):
                self.ready.put(int(payload["port"]))
            else:
                print(f"[{self.name}] {line.rstrip()}", flush=True)
        if not self.port:
            self.ready.put(None)

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            # Include assignment-2 execution processes when closing the launcher.
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()


class Handler(BaseHTTPRequestHandler):
    server_version = "FlowPilot/2.0"

    def log_message(self, *_args):
        pass

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, path: str) -> None:
        self.send_response(302)
        self.send_header("Location", path)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        bridge = self.server.codex
        if bridge and self.path == bridge.route:
            self._codex_completion(bridge)
            return
        self._dispatch()

    def _codex_completion(self, bridge):
        from codex_bridge import CodexError

        if not bridge.authorized(self.headers):
            self._json(403, {"error": {"message": "仅限本机工作台调用。"}})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4_000_000:
                self._json(413, {"error": {"message": "模型请求为空或过大。"}})
                return
            result = bridge.complete(json.loads(self.rfile.read(length)))
        except ValueError:
            self._json(400, {"error": {"message": "模型请求格式或模型名称不符。"}})
        except CodexError as exc:
            self._json(exc.status, {"error": {"message": str(exc), "code": "codex_error"}})
        else:
            self._json(200, result)

    def _model_request(self, path):
        from codex_bridge import CodexError
        from model_gateway import SettingsError, ApiError
        gateway = getattr(self.server, "models", None)
        if gateway is None:
            self._json(503, {"error":"请用 FlowPilot 统一启动脚本打开系统设置。"})
            return
        internal = path.startswith("/internal/")
        if internal:
            auth = self.headers.get("Authorization","")
            if self.command!="POST" or "Origin" in self.headers or not auth.startswith("Bearer "):
                self._json(403, {"error":"仅限后台调用。"})
                return
            token = auth[7:]
        else:
            host = self.headers.get("Host","")
            if (host not in (f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}")
                    or self.headers.get("Origin", "http://"+host)!="http://"+host
                    or self.headers.get("Sec-Fetch-Site","same-origin") not in ("same-origin","none")):
                self._json(403, {"error":"仅限本机同源请求。"})
                return
            if self.command=="GET" and path=="/api/model/settings":
                self._json(200,gateway.public())
                return
            if (self.command!="POST" or self.headers.get("X-FlowPilot-Settings")!="1"
                    or self.headers.get_content_type()!="application/json"):
                self._json(403, {"error":"请通过系统设置操作。"})
                return
        try:
            if path=="/internal/model/snapshot":
                import secrets
                if not secrets.compare_digest(token.encode(),gateway.control.encode()):
                    self._json(403, {"error":"无权读取运行配置。"})
                    return
                self._json(200,gateway.snapshot())
                return
            size = int(self.headers.get("Content-Length","0"))
            if not 0<size<=(4_000_000 if internal else 16384):
                self._json(413,{"error":"请求为空或超出大小限制。"})
                return
            data = json.loads(self.rfile.read(size))
            if not isinstance(data,dict):
                raise ValueError
            if internal:
                result = gateway.complete(token,data)
            elif path=="/api/model/test":
                result = gateway.test(data)
            else:
                result = gateway.save(data)
        except SettingsError as exc:
            self._json(400,{"error":str(exc)})
        except (ValueError,RecursionError):
            self._json(400,{"error":"模型请求格式不正确。"})
        except CodexError as exc:
            code = "api_error" if isinstance(exc,ApiError) else "codex_error"
            self._json(exc.status,{"error":{"message":str(exc),"code":code} if internal else str(exc)})
        except OSError:
            self._json(500,{"error":"无法处理本机配置，请检查 Windows 账户和目录权限。"})
        else:
            self._json(200,result)

    def _assignment_one_specs(self, path: str) -> None:
        from handoff import list_specs, load_spec

        prefix = "/assignment-2/api/assignment-1/specs"
        if self.command != "GET":
            self._json(405, {"error": "此接口只支持查看作业一产物。"})
            return
        if path == prefix:
            current = None
            running = False
            app = self.server.workers["assignment-1"]
            connection = http.client.HTTPConnection("127.0.0.1", app.port, timeout=3)
            try:
                connection.request("GET", "/api/status")
                response = connection.getresponse()
                if response.status == 200:
                    state = json.loads(response.read().decode("utf-8"))
                    current = state.get("out_dir")
                    running = bool(state.get("running"))
            except (OSError, ValueError, http.client.HTTPException):
                pass
            finally:
                connection.close()
            self._json(200, {"items": list_specs(WORKSPACE, current), "running": running})
            return
        try:
            self._json(200, load_spec(WORKSPACE, path[len(prefix) + 1:]))
        except FileNotFoundError as exc:
            self._json(404, {"error": str(exc)})

    def _dispatch(self):
        url = urlsplit(self.path)
        if url.path in ("/api/model/settings","/api/model/test","/internal/model/snapshot",
                        "/internal/model/v1/chat/completions"):
            self._model_request(url.path)
            return
        spec_route = "/assignment-2/api/assignment-1/specs"
        if url.path == spec_route or url.path.startswith(spec_route + "/"):
            self._assignment_one_specs(url.path)
            return
        if self.command == "GET" and url.path == "/":
            self._redirect("/assignment-2/workbench.html")
            return
        if self.command == "GET" and url.path == "/api/health":
            self._json(200, {"ok": all(w.process.poll() is None for w in self.server.workers.values()),
                             "apps": list(self.server.workers)})
            return
        name = url.path.split("/", 2)[1] if url.path.startswith("/") else ""
        if name not in self.server.workers:
            self._json(404, {"error": "页面不存在，请从作业一或作业二入口访问。"})
            return
        if url.path == "/" + name:
            self._redirect("/" + name + "/" + ("?" + url.query if url.query else ""))
            return
        if self.command == "POST":
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                self._json(403, {"error": "Only same-origin requests are allowed"})
                return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 1_000_000:
                self._json(413, {"error": "Request too large"})
                return
        except ValueError:
            self._json(400, {"error": "Invalid Content-Length"})
            return
        body = self.rfile.read(length) if length else None
        target = url.path[len(name) + 1:] or "/"
        if url.query:
            target += "?" + url.query
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_HEADERS}
        headers["Connection"] = "close"
        app = self.server.workers[name]
        connection = http.client.HTTPConnection("127.0.0.1", app.port, timeout=3600)
        headers_sent = False
        try:
            # Preserve public Host/Origin so the original A2 same-origin check applies.
            connection.request(self.command, target, body=body, headers=headers)
            response = connection.getresponse()
            self.send_response(response.status)
            for key, value in response.getheaders():
                if key.lower() in HOP_HEADERS | {"server", "date", "cache-control"}:
                    continue
                if key.lower() == "location" and value.startswith("/"):
                    value = "/" + name + value
                self.send_header(key, value)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            headers_sent = True
            while chunk := response.read(65536):
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # A tab switch can close the HTTP request; workers keep the workflow running.
            pass
        except (OSError, http.client.HTTPException) as exc:
            if not headers_sent:
                self._json(502, {"error": f"工作台连接失败：{exc}"})
            else:
                self.close_connection = True
        finally:
            connection.close()


def serves_run(port: int, run_id: str) -> bool:
    """Reuse the site only when the requested record is already available."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1.5)
    try:
        conn.request("GET", "/assignment-2/api/run/" + run_id)
        response = conn.getresponse()
        if response.status != 200 or not response.getheader("Server", "").startswith("FlowPilot/"):
            return False
        data = json.loads(response.read())
        return isinstance(data, dict) and data.get("id") == run_id
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="FlowPilot · 作业一与作业二统一网站")
    parser.add_argument("--port", type=int, default=os.getenv("FLOWPILOT_PORT", "8880"))
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--worker", choices=APPS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.worker)
        return 0
    route = "assignment-2/?view=pipeline" if os.getenv("FLOWPILOT_WEB_DEMO") == "1" else ""
    run_id = os.getenv("FLOWPILOT_OPEN_RUN", "") if args.open else ""
    if run_id and all(c.isalnum() or c in "-_" for c in run_id):
        route = "assignment-2/workbench.html#" + urlencode({"page": "execute", "project": "a2:" + run_id})
        for port in dict.fromkeys((args.port, 8880)):
            if serves_run(port, run_id):
                url = f"http://127.0.0.1:{port}/" + route
                print(f"已找到本机运行记录，请在浏览器打开 {url}", flush=True)
                webbrowser.open(url)
                return 0
    workers = {name: AppWorker(name) for name in APPS}
    server = None
    try:
        for port in range(args.port, min(args.port + 21, 65536)):
            try:
                server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
                break
            except OSError:
                continue
        if server is None:
            raise RuntimeError("No available local port; try --port 9000")
        settings = model_settings()
        server.codex = None
        server.models = None
        if settings.get("provider") == "codex":
            from model_gateway import ModelGateway
            server.models = ModelGateway(server.server_port, settings)
            current = server.models.public()
            print("在线模型方式：" + ("直连 API" if current["provider"]=="api" else "本机 Codex")
                  + "。可在系统设置中更改，离线使用无需配置。", flush=True)
        for app in workers.values():
            app.start(settings, getattr(server, "models", None))
        server.workers = workers
        address = f"http://127.0.0.1:{server.server_port}/"
        print(f"FlowPilot 统一网站已启动：{address}", flush=True)
        print("作业一：需求讨论与规格；作业二：任务编排与执行。按 Ctrl+C 停止。", flush=True)
        if args.open:
            if run_id:
                print(f"本次运行记录 {address + route}", flush=True)
            webbrowser.open(address + route)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError) as exc:
        print(f"启动失败：{exc}", file=sys.stderr, flush=True)
        return 1
    finally:
        if server:
            server.server_close()
        for app in workers.values():
            app.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
