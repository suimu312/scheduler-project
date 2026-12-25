"""作业 2 操作台后端：本地起一个 Web 服务，把流水线拆成可逐阶段触发的接口。

前端（assignment-3/ui/index.html）通过下面这些接口跟它对接：

    GET  /api/state                 当前会话快照（前端轮询）
    GET  /api/sources               内置样例与作业 1 产物探测
    POST /api/init                  按来源新建一次运行
    POST /api/stage/<key>           执行某个阶段
    POST /api/decision/<key>        阶段人工门：approve / reject / retry
    POST /api/rerun/<task_id>       单独重跑某个智能体任务
    POST /api/regenerate-test       重新生成测试脚本
    POST /api/retest                不重新生成，只重新跑一遍测试
    GET  /api/artifacts/<scope>/<path>  读取某作用域下的产物文件

业务逻辑全部复用 src/ 下既有的评审、分解、编排、执行、集成、测试、封存模块，
这里只做状态机、会话与 HTTP 适配，不另写一套演示逻辑。

用法：

    python assignment-2/src/server.py                # 默认 127.0.0.1:8766
    python assignment-2/src/server.py --port 9000
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
SRC = HERE
UI_DIR = REPO_ROOT / "assignment-3" / "ui"
SAMPLES_DIR = REPO_ROOT / "assignment-2" / "samples" / "design-specs"
OUT_BASE = REPO_ROOT / "assignment-2" / "outputs" / "ui-run"
A1_SPEC = REPO_ROOT / "assignment-1" / "outputs" / "design-spec.json"

for _path in (str(SRC), str(REPO_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from shared.llm import get_client, load_dotenv  # noqa: E402
from events import get_event_log  # noqa: E402
from review import review_spec, write_review_report  # noqa: E402
from decompose_extended import decompose_extended  # noqa: E402
from orchestrator import build_plan, validate_plan, run_plan, write_plan  # noqa: E402
from integrator import integrate  # noqa: E402
from tester import test_project  # noqa: E402
from delivery import deliver  # noqa: E402
from contracts import TaskEnvelope, TaskResult  # noqa: E402
from main import _resolve_modes  # noqa: E402
from agents import specialists  # noqa: F401,E402  导入即注册扩展角色
from agents.registry import dispatch, registered_roles  # noqa: E402


STAGES: tuple[tuple[str, str, str], ...] = (
    ("intake", "规格读入", "A"),
    ("review", "规格评审", "A"),
    ("decompose", "任务分解", "A"),
    ("orchestrate", "编排计划（DAG/波次/关键路径）", "A"),
    ("execute", "多智能体分工执行", "B"),
    ("test", "自动化测试（未过可重生成重测）", "B"),
    ("integrate", "集成各智能体产出", "B"),
    ("output", "成果封存与交付", "B"),
)

SCOPES = ("workspace", "final-project", "deliverables")


def _auto_gate(_env: TaskEnvelope, _result: TaskResult) -> dict[str, Any]:
    return {"action": "approve", "feedback": "自动通过"}


class Session:
    """一次运行的内存状态；产物同时落盘到 outputs/ui-run/<run_id>/。"""

    def __init__(self) -> None:
        self.ready = False
        self.mode = "offline"
        self.planning_mode = "offline"
        self.exec_mode = "offline"
        self.spec: dict[str, Any] = {}
        self.spec_title = ""
        self.spec_id = ""
        self.spec_source = ""
        self.run_id = ""
        self.output_dir: Optional[Path] = None
        self.workspace: Optional[Path] = None
        self.event_log = None
        self.tasks: list[TaskEnvelope] = []
        self.plan = None
        self.results: list[TaskResult] = []
        self.review: Optional[dict[str, Any]] = None
        self.integration: Optional[dict[str, Any]] = None
        self.test: Optional[dict[str, Any]] = None
        self.delivery: Optional[dict[str, Any]] = None
        self.test_regen = 0
        self.role_map: dict[str, str] = {}
        self.stages: list[dict[str, Any]] = []

    # ---------------------------------------------------------- 初始化

    def init(self, source: str, sample: Optional[str], spec_json: Optional[str], mode: str) -> None:
        load_dotenv()
        spec = self._load_spec(source, sample, spec_json)
        planning_mode, exec_mode = _resolve_modes(mode)

        run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + spec.get("spec_id", "SPEC")[:20]
        output_dir = OUT_BASE / run_id
        output_dir.mkdir(parents=True, exist_ok=True)
        workspace = output_dir / "workspace"
        workspace.mkdir(parents=True, exist_ok=True)

        self.__init__()
        self.ready = True
        self.mode = mode
        self.planning_mode = planning_mode
        self.exec_mode = exec_mode
        self.spec = spec
        self.spec_id = str(spec.get("spec_id", ""))
        self.spec_title = str(spec.get("title", ""))
        self.spec_source = source
        self.run_id = run_id
        self.output_dir = output_dir
        self.workspace = workspace
        self.event_log = get_event_log(output_dir, run_id=run_id)
        self.stages = [
            {"key": key, "name": name, "side": side, "status": "pending",
             "summary": "", "artifacts": [], "decision": "", "mode": "",
             "attempts": 1, "error": ""}
            for key, name, side in STAGES
        ]

        self.event_log.emit(
            "intake", self.spec_id, "规格读入",
            f"{self.spec_title}，需求 {len(spec.get('requirements', []))} 条",
            mode=planning_mode,
        )
        self._mark("intake", "done",
                   f"读入规格 {self.spec_id}，需求 {len(spec.get('requirements', []))} 条",
                   ["输入设计规格 JSON"], planning_mode)

    def _load_spec(self, source: str, sample: Optional[str], spec_json: Optional[str]) -> dict[str, Any]:
        if source == "sample":
            if not sample:
                raise ValueError("样例来源缺少 sample 文件名")
            path = (SAMPLES_DIR / sample).resolve()
            if not path.exists():
                raise FileNotFoundError(f"样例规格不存在：{sample}")
            return json.loads(path.read_text(encoding="utf-8"))
        if source == "a1":
            if not A1_SPEC.exists():
                raise FileNotFoundError("作业 1 产物 design-spec.json 尚不存在")
            return json.loads(A1_SPEC.read_text(encoding="utf-8"))
        if source == "json":
            if not spec_json:
                raise ValueError("自定义来源缺少 spec_json")
            data = json.loads(spec_json)
            if not isinstance(data, dict):
                raise ValueError("规格顶层必须是 JSON 对象")
            return data
        raise ValueError(f"未知规格来源：{source}")

    # ---------------------------------------------------------- 阶段执行

    def run_stage(self, key: str) -> dict[str, Any]:
        stage = self._stage(key)
        stage["status"] = "running"
        stage["mode"] = self.planning_mode if stage["side"] == "A" else self.exec_mode
        started = time.monotonic()
        try:
            payload = self._execute_stage(key) or {}
            status = str(payload.get("status", "done"))
            stage["summary"] = str(payload.get("summary", ""))
            stage["artifacts"] = [str(x) for x in payload.get("artifacts", [])]
            stage["error"] = ""
        except Exception as exc:  # 阶段失败也留痕，不吞异常细节
            status = "failed"
            stage["summary"] = f"{type(exc).__name__}: {exc}"
            stage["artifacts"] = []
            stage["error"] = str(exc)
        stage["duration_s"] = round(time.monotonic() - started, 3)
        stage["status"] = status
        self.event_log.emit(
            "stage", f"stage-{key}", f"阶段结束：{stage['name']}",
            f"{status} | {stage['summary']}", mode=stage["mode"],
        )
        return {"state": self.snapshot(), "stage": stage}

    def decide(self, key: str, action: str, feedback: str = "") -> dict[str, Any]:
        stage = self._stage(key)
        if action == "retry":
            stage["attempts"] += 1
            return self.run_stage(key)
        if action == "reject":
            stage["status"] = "rejected"
            stage["decision"] = "reject"
        elif action == "skip":
            stage["status"] = "skipped"
            stage["decision"] = "skip"
        else:
            stage["status"] = "approved"
            stage["decision"] = "approve"
        if feedback:
            stage["summary"] = stage["summary"] + f"（反馈：{feedback}）"
        self.event_log.emit(
            "gate", key, f"阶段决策：{stage['decision']}", stage["summary"],
            mode=stage["mode"],
        )
        return {"state": self.snapshot(), "stage": stage}

    def _execute_stage(self, key: str) -> dict[str, Any]:
        if key == "intake":
            return {"summary": f"读入规格 {self.spec_id}，需求 {len(self.spec.get('requirements', []))} 条"}

        if key == "review":
            client = self._planning_client()
            report = review_spec(self.spec, mode=self.planning_mode, client=client)
            write_review_report(report, self.output_dir)
            self.review = report
            return {
                "status": "done" if report["conclusion"] != "no-go" else "failed",
                "summary": f"{report['conclusion']}：{report['summary']}",
                "artifacts": ["review-report.json"],
            }

        if key == "decompose":
            client = self._planning_client()
            self.tasks = decompose_extended(self.spec, mode=self.planning_mode, client=client)
            roles = [f"{t.task_id}:{t.role}" for t in self.tasks]
            return {
                "summary": f"拆出 {len(self.tasks)} 个任务 → " + ", ".join(roles),
                "artifacts": ["orchestration-plan.json（编排阶段生成）"],
            }

        if key == "orchestrate":
            self.plan = build_plan(str(self.spec_id), self.tasks)
            errors = validate_plan(self.plan)
            if errors:
                raise ValueError("计划校验失败：" + "; ".join(errors))
            write_plan(self.plan, self.output_dir)
            return {
                "summary": (
                    f"{len(self.tasks)} 任务 / {len(self.plan.waves)} 波次 / "
                    f"关键路径 {'→'.join(self.plan.critical_path)}"
                ),
                "artifacts": ["orchestration-plan.json"],
            }

        if key == "execute":
            results = run_plan(
                self.plan, dispatch, self.workspace, self.output_dir,
                self.event_log, mode=self.exec_mode, gate=_auto_gate,
            )
            self.results = results
            self.role_map = {t["task_id"]: t["role"] for t in self.plan.tasks}
            agents = [f"{r.task_id}:{r.summary[:20]}" for r in results]
            return {
                "summary": f"{len(results)} 个智能体任务执行完成：" + " | ".join(agents[:4]),
                "artifacts": ["task-results/", "workspace/"],
            }

        if key == "test":
            self.test = test_project(self.workspace, self.output_dir)
            return {
                "status": "done" if self.test.get("passed") else "failed",
                "summary": self.test["summary"],
                "artifacts": ["test-report.json"],
            }

        if key == "integrate":
            self.integration = integrate(self.results, self.workspace, self.output_dir)
            return {
                "status": "done" if self.integration.get("passed") else "failed",
                "summary": self.integration["summary"],
                "artifacts": ["integration-report.json", "final-project/"],
            }

        if key == "output":
            final_project = self.output_dir / "final-project"
            self.delivery = deliver(final_project, self.output_dir)
            return {
                "status": "done" if self.delivery.get("passed") else "failed",
                "summary": self.delivery["summary"],
                "artifacts": self.delivery.get("artifacts", []),
            }

        raise ValueError(f"未知阶段：{key}")

    def _planning_client(self):
        if self.planning_mode != "live":
            return None
        try:
            return get_client(self.planning_mode)
        except Exception:
            self.planning_mode = "offline"
            return None

    # ---------------------------------------------------------- 任务级操作

    def rerun_task(self, task_id: str) -> dict[str, Any]:
        env = self._envelope(task_id)
        result = dispatch(env, self.workspace, self.exec_mode)
        self.role_map[task_id] = env.role
        self.results = [r for r in self.results if r.task_id != task_id]
        self.results.append(result)
        (self.output_dir / "task-results").mkdir(parents=True, exist_ok=True)
        (self.output_dir / "task-results" / f"{task_id}.json").write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self.event_log.emit(
            "execute", task_id, "重跑该任务", result.summary,
            mode=self.exec_mode, task_id=task_id,
        )
        return {"state": self.snapshot()}

    def regenerate_test(self) -> dict[str, Any]:
        test_task = next(
            (t for t in self.plan.tasks if t["role"] == "test-engineer"), None
        )
        if test_task is None:
            raise ValueError("计划里没有测试工程角色任务，无法重生成测试")
        self.test_regen += 1
        return self.rerun_task(test_task["task_id"])

    def retest(self) -> dict[str, Any]:
        self.test = test_project(self.workspace, self.output_dir)
        self.event_log.emit(
            "test", "tester", "重新跑测试", self.test["summary"], mode=self.exec_mode,
        )
        return {"state": self.snapshot()}

    def _envelope(self, task_id: str) -> TaskEnvelope:
        for task in self.plan.tasks:
            if task["task_id"] == task_id:
                return TaskEnvelope.from_dict(task)
        raise KeyError(f"任务不存在：{task_id}")

    # ---------------------------------------------------------- 产物读取

    def list_artifacts(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        if self.output_dir is None:
            return items
        for scope in SCOPES:
            root = self.output_dir / scope
            if not root.exists():
                continue
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    rel = path.relative_to(root).as_posix()
                    items.append({"scope": scope, "path": rel, "bytes": path.stat().st_size})
        return items

    def read_artifact(self, scope: str, rel_path: str) -> dict[str, Any]:
        if scope not in SCOPES:
            raise ValueError("非法产物作用域")
        root = (self.output_dir / scope).resolve()
        target = (root / rel_path).resolve()
        if not str(target).startswith(str(root)):
            raise ValueError("禁止访问产物目录之外的文件")
        if not target.exists():
            raise FileNotFoundError(f"产物不存在：{scope}/{rel_path}")
        if target.is_dir():
            return {"scope": scope, "path": rel_path, "is_dir": True,
                    "entries": [p.name for p in sorted(target.iterdir())]}
        return {"scope": scope, "path": rel_path, "is_dir": False,
                "content": target.read_text(encoding="utf-8", errors="replace")}

    # ---------------------------------------------------------- 快照

    def _stage(self, key: str) -> dict[str, Any]:
        for stage in self.stages:
            if stage["key"] == key:
                return stage
        raise KeyError(f"未知阶段：{key}")

    def _mark(self, key: str, status: str, summary: str, artifacts: list[str], mode: str) -> None:
        stage = self._stage(key)
        stage["status"] = status
        stage["summary"] = summary
        stage["artifacts"] = artifacts
        stage["mode"] = mode

    def snapshot(self) -> dict[str, Any]:
        events = self.event_log.read_all() if self.event_log else []
        return {
            "ready": self.ready,
            "mode": self.mode,
            "planning_mode": self.planning_mode,
            "exec_mode": self.exec_mode,
            "spec_id": self.spec_id,
            "spec_title": self.spec_title,
            "spec_source": self.spec_source,
            "spec": self.spec,
            "test_regen": self.test_regen,
            "roles": registered_roles(),
            "samples": sorted(p.name for p in SAMPLES_DIR.glob("*.json")),
            "a1": self._a1_info(),
            "artifacts": self.list_artifacts(),
            "stages": self.stages,
            "plan": self.plan.to_dict() if self.plan else None,
            "results": [self._result_dict(r) for r in self.results],
            "review": self.review,
            "integration": self.integration,
            "test": self.test,
            "delivery": self.delivery,
            "event_count": len(events),
            "events": events[-200:],
        }

    def _result_dict(self, result: TaskResult) -> dict[str, Any]:
        data = result.to_dict()
        data["role"] = self.role_map.get(result.task_id) or getattr(result, "role", None)
        return data

    def _a1_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {"exists": A1_SPEC.exists(), "path": str(A1_SPEC), "spec_id": None}
        if A1_SPEC.exists():
            try:
                data = json.loads(A1_SPEC.read_text(encoding="utf-8"))
                info["spec_id"] = data.get("spec_id")
            except (ValueError, OSError):
                info["spec_id"] = None
        return info


SESSION = Session()


class Handler(BaseHTTPRequestHandler):
    server_version = "A2Workbench/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # 静态资源刷屏忽略
        if "/api/" in (self.path or ""):
            sys.stderr.write("[http] " + (fmt % args) + "\n")

    # ---- 响应 ---------------------------------------------------------

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: Any, status: int = 200) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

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

    # ---- GET ----------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        from urllib.parse import urlparse, unquote
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            index = UI_DIR / "index.html"
            if index.exists():
                self._send(200, index.read_bytes(), "text/html; charset=utf-8")
            else:
                self._json({"error": "前端页面不存在"}, 404)
            return

        if path == "/api/state":
            self._json(SESSION.snapshot())
            return

        if path == "/api/sources":
            self._json({
                "samples": sorted(p.name for p in SAMPLES_DIR.glob("*.json")),
                "a1": SESSION._a1_info(),
            })
            return

        if path.startswith("/api/artifacts/"):
            rest = unquote(path[len("/api/artifacts/"):])
            scope, _, rel = rest.partition("/")
            try:
                self._json(SESSION.read_artifact(scope, rel))
            except (ValueError, FileNotFoundError, OSError) as exc:
                self._json({"error": str(exc)}, 404)
            return

        self._json({"error": "页面不存在"}, 404)

    # ---- POST ---------------------------------------------------------

    def do_POST(self) -> None:  # noqa: N802
        from urllib.parse import urlparse
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/init":
                data = self._body()
                SESSION.init(
                    str(data.get("source", "sample")),
                    data.get("sample"),
                    data.get("spec_json"),
                    str(data.get("mode", "auto")),
                )
                self._json(SESSION.snapshot())
                return

            if path.startswith("/api/stage/"):
                key = path[len("/api/stage/"):]
                self._json(SESSION.run_stage(key))
                return

            if path.startswith("/api/decision/"):
                key = path[len("/api/decision/"):]
                data = self._body()
                self._json(SESSION.decide(key, str(data.get("action", "approve")),
                                           str(data.get("feedback", ""))))
                return

            if path.startswith("/api/rerun/"):
                task_id = path[len("/api/rerun/"):]
                self._json(SESSION.rerun_task(task_id))
                return

            if path == "/api/regenerate-test":
                self._json(SESSION.regenerate_test())
                return

            if path == "/api/retest":
                self._json(SESSION.retest())
                return

            self._json({"error": "接口不存在"}, 404)
        except Exception as exc:  # noqa: BLE001 - 统一回 500，前端弹错误条
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="作业 2 操作台后端")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args(argv)

    OUT_BASE.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}/"
    print(f"[作业2操作台] 服务已启动：{url}")
    print(f"[作业2操作台] 产物目录：{OUT_BASE}")
    print("[作业2操作台] Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[作业2操作台] 已停止")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
