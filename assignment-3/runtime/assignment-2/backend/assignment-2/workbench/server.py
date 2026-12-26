"""作业 2 编排工作台：本地起一个 Web 服务，在浏览器里跑完整流程。

它本身不实现业务逻辑，只是把 `assignment-2/src/main.py` 跑起来，并把过程可视化：

    规格读入 → 规格评审 → 任务分解 → 编排计划 → 多智能体执行（可人工介入）
    → 集成 → 测试 → 最终成果

用法：

    python assignment-2/workbench/server.py            # 默认 http://127.0.0.1:8766
    python assignment-2/workbench/server.py --open     # 起服务并自动打开浏览器
    python assignment-2/workbench/server.py --port 9000

为什么用子进程而不是 import：main.py 的交互式人工门走标准输入，
工作台通过管道把「通过 / 驳回 / 重跑」写回去，CLI 和 Web 用的是同一条代码路径，
不存在「演示版另写一套逻辑」的问题。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SRC = ROOT / "assignment-2" / "src"
MAIN = ROOT / "assignment-2" / "src" / "main.py"
SAMPLES = ROOT / "assignment-2" / "samples" / "design-specs"
OUT_BASE = ROOT / "assignment-2" / "outputs" / "workbench"
ASSIGNMENT1_SPEC = ROOT / "assignment-1" / "outputs" / "design-spec.json"

for _path in (str(SRC), str(ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from contracts import TaskEnvelope  # noqa: E402
from decomposer import validate_tasks  # noqa: E402
from orchestrator import build_plan, validate_plan  # noqa: E402

RUNS: dict[str, "Run"] = {}
RUNS_LOCK = threading.Lock()


# ---------------------------------------------------------------- 运行对象

class Run:
    def __init__(
        self,
        run_id: str,
        spec: Path,
        mode: str,
        gates: str,
        plan_payload: dict | None = None,
        dry_run: bool = False,
        resume: bool = False,
    ) -> None:
        self.resume = resume
        self.id = run_id
        self.spec = spec
        self.mode = mode
        self.gates = gates
        self.plan_payload = plan_payload
        self.dry_run = dry_run
        self.output_dir = OUT_BASE / run_id
        self.logs: list[str] = []
        self.status = "starting"
        self.exit_code: int | None = None
        self.gate: dict | None = None
        self.proc: subprocess.Popen | None = None
        self.started_at = time.strftime("%Y-%m-%d %H:%M:%S")

    # -- 生命周期 --------------------------------------------------------
    def start(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, "-u", str(MAIN)]
        if self.plan_payload:
            plan_file = self.output_dir / "edited-plan.json"
            plan_file.write_text(
                json.dumps(self.plan_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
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
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        self.status = "running"
        threading.Thread(target=self._pump, name=f"run-{self.id}", daemon=True).start()

    def _pump(self) -> None:
        assert self.proc and self.proc.stdout
        for raw in self.proc.stdout:
            line = raw.rstrip("\n")
            self.logs.append(line)
            if len(self.logs) > 800:
                del self.logs[:200]
            match = re.search(r"\[人工门\]\s*(\S+?)（", line)
            if match:
                self.gate = {"task_id": match.group(1), "prompt": line, "ready": False}
            if line.startswith("[y] 通过") and self.gate:
                self.gate["ready"] = True
            if line.startswith("[最终验收门]") and self.gate is None:
                self.gate = {"task_id": "__final__", "prompt": line, "ready": True}
        self.proc.wait()
        self.exit_code = self.proc.returncode
        self.status = "done" if self.exit_code == 0 else "failed"
        self.gate = None

    def decide(self, action: str, feedback: str = "") -> tuple[bool, str]:
        if not self.proc or not self.proc.stdin or self.status != "running":
            return False, "这次运行已经结束"
        if not self.gate or not self.gate.get("ready"):
            return False, "当前没有等待中的人工门"
        try:
            if action == "approve":
                self.proc.stdin.write("y\n")
            elif action == "reject":
                self.proc.stdin.write("n\n")
                self.proc.stdin.write((feedback or "请按评审意见返工") + "\n")
            elif action == "retry":
                self.proc.stdin.write("r\n")
                self.proc.stdin.write((feedback or "") + "\n")
            else:
                return False, f"不认识的动作：{action}"
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            return False, f"写入执行进程失败：{exc}"
        self.gate = None
        return True, "已提交"

    def write_workspace_file(self, relative: str, content: str) -> tuple[bool, str]:
        """人工门里“改产物再通过”：只允许改 workspace 下的文本文件。"""
        base = (self.output_dir / "workspace").resolve()
        target = (base / relative).resolve()
        if base not in target.parents and target != base:
            return False, "越界路径"
        if target.suffix.lower() not in {".py", ".md", ".txt", ".json", ".js", ".ts", ".html", ".css"}:
            return False, "不允许修改这种文件类型"
        if len(content) > 1_000_000:
            return False, "内容太长"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        self.logs.append(f"[人工修改] 已修改 {relative}，来源标记为人工修改")
        return True, "已保存"

    def request_pause(self) -> None:
        """默认自动跑；写控制文件后，当前任务完成即停，不再启动后续任务。"""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / "control.json").write_text(
            json.dumps({"pause": True}, ensure_ascii=False), encoding="utf-8"
        )
        self.logs.append("[控制] 已请求暂停：当前任务完成后停止，后续任务不再启动")

    def clear_pause(self) -> None:
        control = self.output_dir / "control.json"
        if control.exists():
            control.unlink()

    def affected_downstream(self, changed_path: str) -> list[str]:
        """改了某个产物后，哪些已完成任务的下游必须重跑（按依赖传递）。"""
        plan_file = self.output_dir / "orchestration-plan.json"
        if not plan_file.exists() or not changed_path:
            return []
        try:
            tasks = json.loads(plan_file.read_text(encoding="utf-8")).get("tasks") or []
        except (OSError, ValueError):
            return []
        owner = next(
            (str(t.get("task_id")) for t in tasks if changed_path in (t.get("outputs") or [])),
            None,
        )
        if not owner:
            return []
        children: dict[str, list[str]] = {}
        for task in tasks:
            for dep in task.get("depends_on") or []:
                children.setdefault(str(dep), []).append(str(task.get("task_id")))
        seen: set[str] = set()
        stack = children.get(owner, [])
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(children.get(current, []))
        return sorted(seen)

    def stop(self) -> None:
        if self.proc and self.status == "running":
            self.proc.terminate()

    # -- 序列化 ----------------------------------------------------------
    def snapshot(self) -> dict:
        files = {
            "review": "review-report.json",
            "task_list": "task-list.json",
            "plan": "orchestration-plan.json",
            "state": "run-state.json",
            "integration": "integration-report.json",
            "test": "test-report.json",
        }
        payload = {key: _read_json(self.output_dir / name) for key, name in files.items()}
        final_dir = self.output_dir / "final-project"
        final_files = sorted(
            str(path.relative_to(final_dir)).replace("\\", "/")
            for path in final_dir.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        ) if final_dir.exists() else []
        return {
            "id": self.id,
            "spec": str(self.spec.relative_to(ROOT)) if str(self.spec).startswith(str(ROOT)) else str(self.spec),
            "spec_id": (payload["plan"] or {}).get("spec_id") or (payload["review"] or {}).get("spec_id", ""),
            "mode": self.mode,
            "gates": self.gates,
            "edited": bool(self.plan_payload),
            "dry_run": self.dry_run,
            "status": self.status,
            "exit_code": self.exit_code,
            "started_at": self.started_at,
            "output_dir": str(self.output_dir.relative_to(ROOT)),
            "gate": self.gate,
            "logs": self.logs[-160:],
            "stages": _stages(self, payload),
            "review": payload["review"],
            "task_list": payload["task_list"],
            "plan": payload["plan"],
            "state": payload["state"],
            "spec_data": _read_json(self.spec),
            "integration": payload["integration"],
            "test": payload["test"],
            "final_files": final_files,
            "summary": _summary(payload),
        }


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _read_events(path: Path, limit: int = 120) -> list[dict]:
    if not path.exists():
        return []
    events: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events[-limit:]


def _stages(run: Run, payload: dict) -> dict[str, str]:
    """八步流水线各自的状态：pending / running / done。前端画进度条用。"""
    plan = payload["plan"] or {}
    state = payload["state"] or {}
    stages: dict[str, str] = {}

    def mark(name: str, done: bool, running: bool = False) -> None:
        stages[name] = "done" if done else ("running" if running else "pending")

    log_text = "\n".join(run.logs)
    mark("规格读入", bool(plan) or "[1/6]" in log_text, "[1/6]" in log_text and not plan)
    mark("规格评审", bool(payload["review"]), "[2/6]" in log_text and not payload["review"])
    mark("任务分解", bool(payload["task_list"]), "[3/6]" in log_text and not payload["task_list"])
    mark("编排计划", bool(plan), "[4/6]" in log_text and not plan)
    mark(
        "智能体执行",
        bool(state) and state.get("status") in ("done", "failed", "blocked"),
        "执行" in log_text and (not state or state.get("status") in (None, "running")),
    )
    mark("集成", bool(payload["integration"]), False)
    mark("测试", bool(payload["test"]), False)
    mark("最终成果", run.status == "done" and payload["test"].get("passed") is True
         and payload["integration"].get("passed") is True and (run.output_dir / "final-project").is_dir(), False)
    if payload["test"].get("passed") is False or run.status == "failed":
        stages["最终成果"] = "failed"
    return stages


def _summary(payload: dict) -> dict:
    state = payload["state"] or {}
    test = payload["test"] or {}
    plan = payload["plan"] or {}
    return {
        "task_count": len((payload["task_list"] or {}).get("tasks", []) or plan.get("tasks", [])),
        "wave_count": len(plan.get("waves", []) or []),
        "max_parallel": (plan.get("metrics") or {}).get("max_parallel", 0),
        "parallel_gain": (plan.get("metrics") or {}).get("parallel_gain", 0),
        "done": (state.get("counters") or {}).get("done", 0),
        "failed": (state.get("counters") or {}).get("failed", 0),
        "skipped": (state.get("counters") or {}).get("skipped", 0),
        "test_passed": test.get("passed"),
        "test_summary": test.get("summary", ""),
        "conclusion": (payload["review"] or {}).get("conclusion", ""),
    }


# ---------------------------------------------------------------- HTTP

def _specs() -> list[dict]:
    items: list[dict] = []
    if ASSIGNMENT1_SPEC.exists():
        data = _read_json(ASSIGNMENT1_SPEC)
        items.append(
            {
                "id": data.get("spec_id") or "assignment-1",
                "title": data.get("title") or "作业 1 产出的设计规格",
                "path": str(ASSIGNMENT1_SPEC.relative_to(ROOT)),
                "source": "作业 1 产物",
            }
        )
    for path in sorted(SAMPLES.glob("*.json")):
        data = _read_json(path)
        items.append(
            {
                "id": data.get("spec_id") or path.stem,
                "title": data.get("title") or path.stem,
                "path": str(path.relative_to(ROOT)),
                "source": "自带样例",
            }
        )
    return items


def _validate_plan_payload(spec_path: Path, raw_tasks: list, spec_data: dict | None = None) -> tuple[list[str], dict]:
    """人工调整后的任务清单 → 走和 CLI 完全一样的八条校验 + 计划校验。"""
    spec = spec_data if isinstance(spec_data, dict) else _read_json(spec_path)
    envelopes: list[TaskEnvelope] = []
    for raw in raw_tasks or []:
        if not isinstance(raw, dict) or not str(raw.get("task_id") or "").strip():
            return ["有任务缺少 task_id"], {}
        envelopes.append(TaskEnvelope.from_dict(raw))
    errors = validate_tasks(envelopes, spec)
    plan: dict = {}
    if not errors:
        try:
            built = build_plan(str(spec.get("spec_id", "")), envelopes)
            errors = validate_plan(built)
            plan = built.to_dict()
        except ValueError as exc:
            errors = [str(exc)]
    return errors, plan


def _history_items() -> list[dict]:
    """扫描 outputs/ 下已经跑完的目录（含 B 侧 pipeline/visual 的产物），供只读回看。"""
    items: list[dict] = []
    outputs = ROOT / "assignment-2" / "outputs"
    for plan_path in sorted(outputs.glob("*/orchestration-plan.json")):
        folder = plan_path.parent
        if "workbench" in folder.parts:
            continue
        plan = _read_json(plan_path)
        report = _read_json(folder / "pipeline-report.json")
        state = _read_json(folder / "run-state.json")
        stage_names = [stage.get("name", "") for stage in (report.get("stages") or [])]
        status = state.get("status") or ("done" if report.get("passed") else "")
        items.append(
            {
                "dir": str(folder.relative_to(ROOT)).replace("\\", "/"),
                "name": folder.name,
                "kind": "pipeline" if report else "main",
                "spec_id": plan.get("spec_id", ""),
                "task_count": len(plan.get("tasks") or []),
                "stage_count": len(stage_names),
                "status": status,
            }
        )
    return items


def _external_snapshot(relative: str) -> dict:
    """把任意一次已有运行的产物读成和实时运行一样的快照结构（只读）。"""
    outputs = (ROOT / "assignment-2" / "outputs").resolve()
    folder = (ROOT / relative).resolve()
    if outputs not in folder.parents and folder != outputs:
        raise ValueError("目录越界")
    plan = _read_json(folder / "orchestration-plan.json")
    review = _read_json(folder / "review-report.json")
    test = _read_json(folder / "test-report.json")
    integration = _read_json(folder / "integration-report.json")
    report = _read_json(folder / "pipeline-report.json")
    spec_data = _read_json(folder / "input-spec.json") or _read_json(folder / "design-spec.json")

    tasks: dict[str, dict] = {}
    for task in plan.get("tasks") or []:
        task_id = task.get("task_id")
        result = _read_json(folder / "task-results" / f"{task_id}.json")
        tasks[task_id] = {
            "task_id": task_id,
            "role": task.get("role", ""),
            "status": result.get("status", "done"),
            "attempts": result.get("attempts", 1),
            "outputs": result.get("outputs") or task.get("outputs") or [],
            "summary": result.get("summary", ""),
            "model_called": bool(result.get("model_called")),
            "model": result.get("model"),
            "mode": result.get("mode", ""),
            "source": result.get("source", ""),
            "source_detail": result.get("source_detail", ""),
            "functional_status": result.get("functional_status", ""),
            "file_sources": result.get("file_sources", {}),
            "duration_s": result.get("duration_s", 0),
            "gate_action": "",
        }

    stages: dict[str, str] = {}
    stage_names: list[str] = []
    if report.get("stages"):
        for stage in report["stages"]:
            name = stage.get("name", "")
            stage_names.append(name)
            stages[name] = "done" if stage.get("status") == "done" else (
                "running" if stage.get("status") == "running" else "pending"
            )
    else:
        stages = {
            "规格读入": "done" if plan else "pending",
            "规格评审": "done" if review else "pending",
            "任务分解": "done" if plan else "pending",
            "编排计划": "done" if plan else "pending",
            "智能体执行": "done" if tasks else "pending",
            "集成": "done" if integration else "pending",
            "测试": "done" if test else "pending",
            "最终成果": "done" if (folder / "final-project").exists() else "pending",
        }
        stage_names = list(stages)

    if test.get("passed") is False or integration.get("passed") is False:
        stages["最终成果"] = "failed"
    elif not (test.get("passed") and integration.get("passed") and (folder / "final-project").is_dir()):
        stages["最终成果"] = "pending"
    finished = all(value == "done" for value in stages.values()) if stages else False
    final_dir = folder / "final-project"
    final_files = sorted(
        str(path.relative_to(final_dir)).replace("\\", "/")
        for path in final_dir.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ) if final_dir.exists() else []
    events = _read_events(folder / "events.jsonl", limit=120)
    state = {
        "run_id": plan.get("run_id", ""),
        "status": "done" if finished else "unknown",
        "plan_version": plan.get("plan_version", 0),
        "tasks": tasks,
        "counters": {
            "done": sum(1 for item in tasks.values() if item["status"] == "done"),
            "failed": sum(1 for item in tasks.values() if item["status"] == "failed"),
            "skipped": sum(1 for item in tasks.values() if item["status"] == "skipped"),
            "retried": sum(max(0, int(item.get("attempts") or 1) - 1) for item in tasks.values()),
            "gated": 0,
        },
    }
    payload = {
        "id": folder.name,
        "external": True,
        "spec": str(folder.relative_to(ROOT)).replace("\\", "/"),
        "spec_id": plan.get("spec_id", ""),
        "mode": (report.get("stages") or [{}])[0].get("mode", "") if report.get("stages") else "",
        "gates": "",
        "edited": False,
        "dry_run": False,
        "status": state["status"],
        "exit_code": 0,
        "started_at": "",
        "output_dir": str(folder.relative_to(ROOT)).replace("\\", "/"),
        "gate": None,
        "logs": [f"[只读] 加载自 {relative}"] + [
            f'{event.get("ts", "")[11:19]} [{event.get("stage")}] {event.get("action")} {event.get("result")}'
            for event in events
        ],
        "stages": stages,
        "stage_names": stage_names,
        "review": review,
        "task_list": {"tasks": plan.get("tasks") or []},
        "plan": plan,
        "state": state,
        "spec_data": spec_data,
        "integration": integration,
        "test": test,
        "final_files": final_files,
        "summary": _summary(
            {
                "state": state,
                "plan": plan,
                "task_list": {"tasks": plan.get("tasks") or []},
                "review": review,
                "test": test,
            }
        ),
    }
    return payload


class Handler(BaseHTTPRequestHandler):
    server_version = "A2Workbench/1.0"

    def log_message(self, fmt: str, *args) -> None:  # 别把每个请求都打到控制台
        return

    # -- 工具 ------------------------------------------------------------
    def _json(self, data, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _static(self, name: str, content_type: str) -> None:
        path = HERE / name
        if not path.exists():
            self._json({"error": "not found"}, 404)
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    # -- 路由 ------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        path = url.path
        if path in ("/", "/index.html"):
            self._static("index.html", "text/html; charset=utf-8")
            return
        if path == "/app.js":
            self._static("app.js", "application/javascript; charset=utf-8")
            return
        if path == "/style.css":
            self._static("style.css", "text/css; charset=utf-8")
            return
        if path == "/api/specs":
            self._json({"specs": _specs()})
            return
        if path == "/api/history":
            self._json({"items": _history_items()})
            return
        if path == "/api/history/snapshot":
            relative = (parse_qs(url.query).get("dir") or [""])[0]
            try:
                self._json(_external_snapshot(relative))
            except (ValueError, OSError) as exc:
                self._json({"error": str(exc)}, 400)
            return
        if path == "/api/history/file":
            query = parse_qs(url.query)
            relative = (query.get("dir") or [""])[0]
            file_path = (query.get("path") or [""])[0]
            try:
                folder = (ROOT / relative).resolve()
                outputs = (ROOT / "assignment-2" / "outputs").resolve()
                if outputs not in folder.parents:
                    raise ValueError("目录越界")
                self._serve_external_file(folder / "final-project", file_path)
            except (ValueError, OSError) as exc:
                self._json({"error": str(exc)}, 400)
            return
        if path == "/api/runs":
            with RUNS_LOCK:
                items = [
                    {
                        "id": run.id,
                        "spec": run.spec.name,
                        "mode": run.mode,
                        "status": run.status,
                        "started_at": run.started_at,
                    }
                    for run in sorted(RUNS.values(), key=lambda item: item.started_at, reverse=True)
                ]
            self._json({"runs": items})
            return
        if path.startswith("/api/run/"):
            rest = path[len("/api/run/"):]
            run_id, _, tail = rest.partition("/")
            run = RUNS.get(run_id)
            if run is None:
                self._json({"error": "运行不存在"}, 404)
                return
            if tail == "file":
                relative = (parse_qs(url.query).get("path") or [""])[0]
                self._serve_file(run, relative)
                return
            if tail == "workspace-file":
                relative = (parse_qs(url.query).get("path") or [""])[0]
                self._serve_workspace_file(run, relative)
                return
            self._json(run.snapshot())
            return
        self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if url.path == "/api/plan/validate":
            data = self._body()
            spec = str(data.get("spec") or "").strip()
            spec_json = data.get("spec_json")
            spec_path = (ROOT / spec).resolve() if spec else None
            if not spec_json and (not spec_path or not spec_path.exists()):
                self._json({"ok": False, "errors": [f"规格文件不存在：{spec}"], "plan": {}}, 400)
                return
            if isinstance(spec_json, str):
                try:
                    spec_json = json.loads(spec_json)
                except json.JSONDecodeError as exc:
                    self._json({"ok": False, "errors": [f"自定义规格不是合法 JSON：{exc}"], "plan": {}}, 400)
                    return
            errors, plan = _validate_plan_payload(spec_path, data.get("tasks") or [], spec_json)
            self._json({"ok": not errors, "errors": errors, "plan": plan}, 200 if not errors else 422)
            return
        if url.path == "/api/run":
            data = self._body()
            spec = str(data.get("spec") or "").strip()
            mode = str(data.get("mode") or "auto")
            gates = str(data.get("gates") or "")
            raw_tasks = data.get("tasks")
            dry_run = bool(data.get("dry_run"))
            run_id = time.strftime("%H%M%S") + "-" + uuid.uuid4().hex[:4]
            run_dir = OUT_BASE / run_id

            custom_spec = data.get("spec_json")
            if custom_spec is not None:
                # 自定义规格：先写进本次运行目录，再走和内置规格完全相同的 --spec 路径
                if isinstance(custom_spec, str):
                    try:
                        custom_spec = json.loads(custom_spec)
                    except json.JSONDecodeError as exc:
                        self._json({"error": f"自定义规格不是合法 JSON：{exc}"}, 400)
                        return
                if not isinstance(custom_spec, dict):
                    self._json({"error": "自定义规格必须是一个 JSON 对象"}, 400)
                    return
                requirements = custom_spec.get("requirements")
                if not isinstance(requirements, list) or not requirements:
                    self._json({"error": "自定义规格至少要有一条 requirements"}, 400)
                    return
                run_dir.mkdir(parents=True, exist_ok=True)
                spec_path = run_dir / "custom-spec.json"
                spec_path.write_text(
                    json.dumps(custom_spec, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            else:
                spec_path = (ROOT / spec).resolve() if spec else None
                if not spec_path or not spec_path.exists():
                    self._json({"error": f"规格文件不存在：{spec}"}, 400)
                    return
                if ROOT not in spec_path.parents and spec_path != ROOT:
                    self._json({"error": "规格必须放在仓库目录内"}, 400)
                    return
            plan_payload = None
            if raw_tasks:
                errors, plan_payload = _validate_plan_payload(spec_path, raw_tasks)
                if errors:
                    self._json({"error": "调整后的计划没通过校验", "errors": errors}, 422)
                    return
            run = Run(run_id, spec_path, mode, gates, plan_payload=plan_payload, dry_run=dry_run)
            with RUNS_LOCK:
                RUNS[run_id] = run
            run.start()
            self._json({"id": run_id})
            return
        if url.path.startswith("/api/run/") and url.path.endswith("/gate"):
            run_id = url.path[len("/api/run/"): -len("/gate")]
            run = RUNS.get(run_id)
            if run is None:
                self._json({"error": "运行不存在"}, 404)
                return
            data = self._body()
            artifact = data.get("artifact") or {}
            if artifact and artifact.get("path"):
                saved, saved_message = run.write_workspace_file(
                    str(artifact.get("path")), str(artifact.get("content") or "")
                )
                if not saved:
                    self._json({"ok": False, "message": saved_message}, 400)
                    return
            ok, message = run.decide(str(data.get("action") or ""), str(data.get("feedback") or ""))
            self._json({"ok": ok, "message": message}, 200 if ok else 409)
            return
        if url.path.startswith("/api/run/") and url.path.endswith("/pause"):
            run_id = url.path[len("/api/run/"): -len("/pause")]
            run = RUNS.get(run_id)
            if run is None:
                self._json({"error": "运行不存在"}, 404)
                return
            run.request_pause()
            self._json({"ok": True, "message": "已请求暂停：当前任务完成后停止，不再启动后续任务"})
            return
        if url.path.startswith("/api/run/") and url.path.endswith("/resume"):
            run_id = url.path[len("/api/run/"): -len("/resume")]
            run = RUNS.get(run_id)
            if run is None:
                self._json({"error": "运行不存在"}, 404)
                return
            data = self._body()
            artifact = data.get("artifact") or {}
            if artifact and artifact.get("path"):
                saved, message = run.write_workspace_file(
                    str(artifact.get("path")), str(artifact.get("content") or "")
                )
                if not saved:
                    self._json({"ok": False, "message": message}, 400)
                    return
            run.clear_pause()
            edited_path = str(artifact.get("path")) if artifact.get("path") else ""
            affected = run.affected_downstream(edited_path) if edited_path else []
            control = {"pause": False, "rerun": affected}
            if edited_path:
                control["human_edited"] = [edited_path]
            (run.output_dir / "control.json").write_text(
                json.dumps(control, ensure_ascii=False), encoding="utf-8"
            )
            resumed = Run(
                run_id, run.spec, run.mode, run.gates,
                plan_payload=run.plan_payload, dry_run=False, resume=True,
            )
            with RUNS_LOCK:
                RUNS[run_id] = resumed
            resumed.start()
            self._json({
                "ok": True,
                "message": "已保存修改并从已完成任务继续",
                "affected": affected,
                "rerun": affected,
            })
            return
        if url.path.startswith("/api/run/") and url.path.endswith("/stop"):
            run_id = url.path[len("/api/run/"): -len("/stop")]
            run = RUNS.get(run_id)
            if run is None:
                self._json({"error": "运行不存在"}, 404)
                return
            run.stop()
            self._json({"ok": True})
            return
        self._json({"error": "not found"}, 404)

    def _serve_workspace_file(self, run: Run, relative: str) -> None:
        base = (run.output_dir / "workspace").resolve()
        target = (base / relative).resolve()
        if base not in target.parents and target != base:
            self._json({"error": "越界路径"}, 400)
            return
        if not target.is_file():
            self._json({"error": "文件不存在"}, 404)
            return
        if target.stat().st_size > 400_000:
            self._json({"error": "文件太大"}, 400)
            return
        self._json({"path": relative, "content": target.read_text(encoding="utf-8", errors="replace")})

    def _serve_external_file(self, base: Path, relative: str) -> None:
        base = base.resolve()
        target = (base / relative).resolve()
        if base not in target.parents and target != base:
            self._json({"error": "越界路径"}, 400)
            return
        if not target.is_file():
            self._json({"error": "文件不存在"}, 404)
            return
        if target.stat().st_size > 400_000:
            self._json({"error": "文件太大"}, 400)
            return
        self._json({"path": relative, "content": target.read_text(encoding="utf-8", errors="replace")})

    def _serve_file(self, run: Run, relative: str) -> None:
        base = (run.output_dir / "final-project").resolve()
        target = (base / relative).resolve()
        if base not in target.parents and target != base:
            self._json({"error": "越界路径"}, 400)
            return
        if not target.is_file():
            self._json({"error": "文件不存在"}, 404)
            return
        if target.stat().st_size > 400_000:
            self._json({"error": "文件太大，先别看"}, 400)
            return
        text = target.read_text(encoding="utf-8", errors="replace")
        self._json({"path": relative, "content": text})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="作业 2 编排工作台")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    args = parser.parse_args(argv)

    OUT_BASE.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}/"
    print("=" * 64)
    print("作业 2 编排工作台已启动")
    print(f"  地址：{url}")
    print(f"  产物：{OUT_BASE}")
    print("  流程：规格 → 评审 → 分解 → 编排 → 执行（人工门）→ 集成 → 测试 → 成果")
    print("  Ctrl+C 停止")
    print("=" * 64)
    if args.open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()
        for run in list(RUNS.values()):
            run.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
