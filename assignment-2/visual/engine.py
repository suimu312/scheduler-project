"""作业 2 可视化执行引擎。

职责：真实驱动 src 下现有模块跑完 8 个独立阶段，同时把每一步的状态写到
state.json 供前端轮询渲染；在每个阶段结束后开人工门等待决策；执行阶段按
任务逐个更新进度；测试阶段的脚本可读取、修改并单独重跑。

与 src/pipeline.py 的关系：复用它的同一批真实函数（评审/分解/编排/派发/
集成/测试/交付），本身不重写业务逻辑；只是把「一次性跑完才落盘」改成
「每步落盘 + 可等待决策 + 可中断」，让流程真正可见、可交互。

本文件不改动 src 下任何原有代码。
"""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
REPO = SRC.parent.parent
for candidate in (str(SRC), str(REPO)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from shared.llm import load_dotenv  # noqa: E402
from shared.observability import now_iso  # noqa: E402

from events import get_event_log  # noqa: E402
from review import load_spec, review_spec, write_review_report  # noqa: E402
from orchestrator import build_plan, validate_plan, write_plan  # noqa: E402
from integrator import integrate  # noqa: E402
from tester import test_project  # noqa: E402
from delivery import deliver  # noqa: E402
from main import _resolve_modes  # noqa: E402
from contracts import TaskEnvelope  # noqa: E402
from agents import specialists  # noqa: F401,E402  导入即注册扩展角色
from agents.registry import dispatch, registered_roles  # noqa: E402
import decompose_extended  # noqa: E402  模块级 LAST_SOURCE 用于如实标注分解来源

DEFAULT_SPEC = SRC.parent / "samples" / "design-specs" / "todo-cli-full.json"
DEFAULT_OUTPUT = SRC.parent / "outputs" / "web"

STAGES_META: tuple[tuple[str, str, str], ...] = (
    ("intake", "规格读入与校验", "A"),
    ("review", "规格评审", "A"),
    ("decompose", "任务分解", "A"),
    ("orchestrate", "编排计划（DAG/波次/关键路径）", "A"),
    ("execute", "多智能体分工执行", "B"),
    ("test", "自动化测试（独立阶段）", "B"),
    ("integrate", "集成各智能体产出（独立阶段）", "B"),
    ("output", "成果封存与复验（独立阶段）", "B"),
)

DECISIONS = ("approve", "retry", "reject", "skip")


def _new_stage(index: int, key: str, name: str, side: str) -> dict[str, Any]:
    return {
        "index": index,
        "key": key,
        "name": name,
        "side": side,
        "status": "pending",
        "summary": "",
        "artifacts": [],
        "decision": "",
        "attempts": 0,
        "duration_s": 0.0,
        "started_at": "",
        "finished_at": "",
        "detail": {},
    }


class VisualEngine:
    """线程安全的流程引擎：后台跑真实阶段，前台轮询状态。"""

    def __init__(self, output_dir: str | Path | None = None) -> None:
        self.output_dir = Path(output_dir or DEFAULT_OUTPUT).resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.output_dir / "state.json"
        self.spec_path = self.output_dir / "input-spec.json"
        self._lock = threading.RLock()
        self._gate_event = threading.Event()
        self._stop_event = threading.Event()
        self._decision: Optional[str] = None
        self._worker: Optional[threading.Thread] = None
        self._event_log = get_event_log(self.output_dir)
        self._state: dict[str, Any] = self._blank_state()

    # ---- 状态骨架 ---------------------------------------------------

    def _blank_state(self) -> dict[str, Any]:
        return {
            "run_id": "",
            "status": "idle",
            "mode": "auto",
            "planning_mode": "offline",
            "exec_mode": "offline",
            "auto_approve": True,
            "pause_at_test": True,
            "max_retry": 1,
            "spec": {},
            "spec_path": str(self.spec_path),
            "output_dir": str(self.output_dir),
            "stages": [
                _new_stage(i + 1, key, name, side)
                for i, (key, name, side) in enumerate(STAGES_META)
            ],
            "current_stage": "",
            "tasks": [],
            "waves": [],
            "critical_path": [],
            "events": [],
            "gate": None,
            "test": {"scripts": [], "report": None},
            "delivery": None,
            "roles": list(registered_roles()),
            "error": "",
            "started_at": "",
            "finished_at": "",
            "log": [],
        }

    def _persist(self) -> None:
        """原子写状态文件，避免前端读到半截 JSON。"""
        tmp = self.state_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(self._state, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        last_error: Exception | None = None
        for _ in range(10):
            try:
                os.replace(tmp, self.state_path)
                return
            except PermissionError as exc:
                last_error = exc
                time.sleep(0.02)
        if last_error is not None:
            raise last_error

    def _log(self, message: str) -> None:
        with self._lock:
            self._state["log"].append(f"[{now_iso()}] {message}")
            self._state["log"] = self._state["log"][-200:]
            self._persist()

    def _emit(
        self,
        stage: str,
        actor: str,
        action: str,
        result: str = "",
        *,
        model_called: bool = False,
        model: Optional[str] = None,
        mode: str = "offline",
        source: Optional[str] = None,
        source_detail: Optional[str] = None,
    ) -> None:
        self._event_log.emit(
            stage, actor, action, result,
            model_called=model_called, model=model, mode=mode,
            source=source, source_detail=source_detail,
        )
        self._refresh_events()

    def _refresh_events(self) -> None:
        with self._lock:
            try:
                lines = self._event_log.path.read_text(encoding="utf-8").splitlines()
                self._state["events"] = [json.loads(x) for x in lines if x.strip()][-300:]
            except OSError:
                pass
            self._persist()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._state)

    # ---- 配置与生命周期 ---------------------------------------------

    def configure(
        self,
        spec: dict[str, Any] | None = None,
        *,
        mode: str = "auto",
        auto_approve: bool = True,
        pause_at_test: bool = True,
        max_retry: int = 1,
    ) -> dict[str, Any]:
        """设置本轮规格与运行参数；规格写到 input-spec.json 作为真实输入。"""
        load_dotenv()
        if spec is None:
            spec = json.loads(DEFAULT_SPEC.read_text(encoding="utf-8"))
        if not isinstance(spec, dict):
            raise ValueError("设计规格必须是 JSON 对象")
        self.spec_path.write_text(
            json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        # 新一轮从干净工作区开始，避免上一轮残留被集成阶段判为文件冲突
        for stale in ("workspace", "final-project", "task-results", "deliverables"):
            target = self.output_dir / stale
            if target.exists():
                import shutil
                shutil.rmtree(target, ignore_errors=True)
        for stale_file in (
            "review-report.json", "orchestration-plan.json", "integration-report.json",
            "test-report.json", "delivery-report.json",
        ):
            (self.output_dir / stale_file).unlink(missing_ok=True)
        (self.output_dir / "events.jsonl").write_text("", encoding="utf-8")
        planning, execution = _resolve_modes(mode)
        with self._lock:
            self._state = self._blank_state()
            self._state.update({
                "run_id": time.strftime("%Y%m%d-%H%M%S"),
                "mode": mode,
                "planning_mode": planning,
                "exec_mode": execution,
                "auto_approve": bool(auto_approve),
                "pause_at_test": bool(pause_at_test),
                "max_retry": max(0, int(max_retry)),
                "spec": spec,
                "spec_path": str(self.spec_path),
                "status": "configured",
                "roles": list(registered_roles()),
            })
            self._persist()
        return self.snapshot()

    def _context(self) -> dict[str, Any]:
        with self._lock:
            s = self._state
            return {
                "output_dir": self.output_dir,
                "spec_path": Path(s["spec_path"]),
                "workspace": self.output_dir / "workspace",
                "event_log": self._event_log,
                "planning_mode": s["planning_mode"],
                "exec_mode": s["exec_mode"],
                "spec": s["spec"],
            }

    def start(self, *, single: bool = False) -> bool:
        """启动后台线程。single=True 时只跑一个阶段后停下。"""
        with self._lock:
            if self._state["status"] in ("running", "waiting_gate"):
                return False
            if self._state["status"] == "idle":
                self.configure()
            self._stop_event.clear()
            self._gate_event.clear()
            self._decision = None
            self._worker = threading.Thread(
                target=self._run, args=(single,), daemon=True,
                name="a2-visual-engine",
            )
            self._worker.start()
            return True

    def reset(self) -> dict[str, Any]:
        self._stop_event.set()
        self._gate_event.set()  # 唤醒等待中的人工门
        worker = self._worker
        if worker and worker.is_alive() and threading.current_thread() is not worker:
            worker.join(timeout=5)
        with self._lock:
            self._state = self._blank_state()
            self._persist()
        return self.snapshot()

    def decide(self, decision: str) -> bool:
        """提交人工决策，唤醒正在等待的阶段。"""
        if decision not in DECISIONS:
            return False
        with self._lock:
            if self._state["status"] != "waiting_gate":
                return False
            self._decision = decision
            gate = self._state.get("gate") or {}
            idx = int(gate.get("index", 0)) - 1
            if 0 <= idx < len(self._state["stages"]):
                self._state["stages"][idx]["decision"] = decision
            self._persist()
        self._gate_event.set()
        return True

    # ---- 运行主循环 -------------------------------------------------

    def _run(self, single: bool) -> None:
        try:
            with self._lock:
                self._state["status"] = "running"
                if not self._state["started_at"]:
                    self._state["started_at"] = now_iso()
                self._persist()
            self._log(f"流程启动（单步={single}）模式={self._state['mode']}")

            ctx = self._context()
            stages = self._stage_functions(ctx)

            for index, (key, name, side, fn) in enumerate(stages):
                if self._stop_event.is_set():
                    return
                state_stage = self._state["stages"][index]
                if state_stage["status"] in ("done", "skipped"):
                    continue  # 单步续跑时跳过已完成阶段

                while True:
                    outcome = self._execute_stage(index, key, name, side, fn, ctx)
                    if outcome is None:  # 被停止
                        return
                    status, summary = outcome

                    # 评审 no-go 直接终止
                    if key == "review" and self._state.get("review_report", {}).get("conclusion") == "no-go":
                        self._finish("failed", "规格评审未通过，流程终止")
                        return

                    decision = self._open_gate(index, key, name, status, summary, ctx)
                    if decision is None:  # 被停止
                        return
                    if decision == "reject":
                        self._mark(index, status="rejected", decision="reject")
                        self._finish("rejected", f"阶段 {name} 被人工驳回")
                        return
                    if decision == "retry" and state_stage["attempts"] <= self._state["max_retry"]:
                        self._mark(index, status="running", decision="retry")
                        self._log(f"人工要求重试阶段：{name}")
                        continue
                    self._mark(index, status=status, decision=decision)
                    break

                if status == "failed":
                    self._finish("failed", f"阶段 {name} 失败：{summary[:160]}")
                    return

                if single:
                    with self._lock:
                        self._state["status"] = "paused"
                        self._state["current_stage"] = ""
                        self._persist()
                    self._log(f"单步完成：{name}")
                    return

            self._finish("done", "全部 8 个独立阶段执行完成")
        except Exception as exc:  # noqa: BLE001
            detail = f"{type(exc).__name__}: {exc}"
            with self._lock:
                self._state["error"] = detail
            self._log(f"引擎异常：{detail}")
            self._finish("failed", detail)

    def _finish(self, status: str, summary: str) -> None:
        with self._lock:
            self._state["status"] = status
            self._state["current_stage"] = ""
            self._state["gate"] = None
            self._state["finished_at"] = now_iso()
            self._persist()
        self._log(summary)

    def _mark(
        self,
        index: int,
        *,
        status: str,
        decision: Optional[str] = None,
        summary: Optional[str] = None,
        artifacts: Optional[list[str]] = None,
        detail: Optional[dict[str, Any]] = None,
    ) -> None:
        with self._lock:
            stage = self._state["stages"][index]
            stage["status"] = status
            if decision is not None:
                stage["decision"] = decision
            if summary is not None:
                stage["summary"] = summary
            if artifacts is not None:
                stage["artifacts"] = artifacts
            if detail is not None:
                stage["detail"] = detail
            if status in ("done", "failed", "rejected", "skipped"):
                stage["finished_at"] = now_iso()
            self._persist()

    # ---- 阶段实现：调用真实模块 -------------------------------------

    def _stage_functions(self, ctx: dict[str, Any]) -> list[tuple[str, str, str, Callable[[], dict[str, Any]]]]:
        return [
            ("intake", "规格读入与校验", "A", lambda: self._stage_intake(ctx)),
            ("review", "规格评审", "A", lambda: self._stage_review(ctx)),
            ("decompose", "任务分解", "A", lambda: self._stage_decompose(ctx)),
            ("orchestrate", "编排计划（DAG/波次/关键路径）", "A", lambda: self._stage_orchestrate(ctx)),
            ("execute", "多智能体分工执行", "B", lambda: self._stage_execute(ctx)),
            ("test", "自动化测试（独立阶段）", "B", lambda: self._stage_test(ctx)),
            ("integrate", "集成各智能体产出（独立阶段）", "B", lambda: self._stage_integrate(ctx)),
            ("output", "成果封存与复验（独立阶段）", "B", lambda: self._stage_output(ctx)),
        ]

    def _execute_stage(
        self,
        index: int,
        key: str,
        name: str,
        side: str,
        fn: Callable[[], dict[str, Any]],
        ctx: dict[str, Any],
    ) -> Optional[tuple[str, str]]:
        with self._lock:
            stage = self._state["stages"][index]
            stage["status"] = "running"
            stage["started_at"] = now_iso()
            stage["attempts"] += 1
            stage["decision"] = ""
            self._state["current_stage"] = key
            self._persist()
        self._emit("stage", f"stage-{index + 1:02d}", f"开始：{name}", mode=ctx["exec_mode"] if side == "B" else ctx["planning_mode"])
        self._log(f"开始阶段 {index + 1}/8：{name}")

        started = time.monotonic()
        try:
            payload = fn() or {}
        except Exception as exc:  # noqa: BLE001
            payload = {"status": "failed", "summary": f"{type(exc).__name__}: {exc}", "artifacts": []}
        duration = round(time.monotonic() - started, 3)

        status = str(payload.get("status", "done"))
        summary = str(payload.get("summary", ""))
        artifacts = [str(x) for x in payload.get("artifacts", [])]
        detail = payload.get("detail", {})
        with self._lock:
            stage = self._state["stages"][index]
            stage["duration_s"] = duration
        self._mark(index, status=status, summary=summary, artifacts=artifacts, detail=detail)
        self._emit(
            "stage", f"stage-{index + 1:02d}", f"结束：{name}",
            f"{status} | {summary}", mode=ctx["exec_mode"] if side == "B" else ctx["planning_mode"],
        )
        self._log(f"阶段完成 {index + 1}/8：{name}（{status}，{duration}s）")
        if self._stop_event.is_set():
            return None
        return status, summary

    def _stage_intake(self, ctx: dict[str, Any]) -> dict[str, Any]:
        spec = load_spec(ctx["spec_path"])
        with self._lock:
            self._state["spec"] = spec
        reqs = spec.get("requirements", [])
        return {
            "status": "done",
            "summary": f"读入规格 {spec.get('spec_id')}，需求 {len(reqs)} 条，执行计划 {len(spec.get('execution_plan', []))} 项",
            "artifacts": [str(ctx["spec_path"])],
            "detail": {
                "spec_id": spec.get("spec_id", ""),
                "title": spec.get("title", ""),
                "requirements": reqs,
                "execution_plan": spec.get("execution_plan", []),
            },
        }

    def _stage_review(self, ctx: dict[str, Any]) -> dict[str, Any]:
        spec = ctx["spec"] if ctx.get("spec") else load_spec(ctx["spec_path"])
        report = review_spec(spec)
        write_review_report(report, ctx["output_dir"])
        with self._lock:
            self._state["review_report"] = report
        return {
            "status": "done" if report["conclusion"] == "go" else "failed",
            "summary": f"{report['conclusion']}：{report['summary']}",
            "artifacts": ["review-report.json"],
            "detail": report,
        }

    def _stage_decompose(self, ctx: dict[str, Any]) -> dict[str, Any]:
        from shared.llm import get_client
        mode = ctx["planning_mode"]
        client = get_client(mode) if mode == "live" else None
        spec = ctx["spec"] if ctx.get("spec") else load_spec(ctx["spec_path"])
        tasks = decompose_extended.decompose_extended(spec, mode=mode, client=client)
        source = decompose_extended.LAST_SOURCE
        reason = decompose_extended.LAST_REASON
        model_called = source.startswith("llm")
        with self._lock:
            self._state["tasks"] = [
                {
                    "task_id": t.task_id,
                    "role": t.role,
                    "description": t.description,
                    "outputs": list(t.outputs),
                    "depends_on": list(t.depends_on),
                    "acceptance": list(t.acceptance),
                    "spec_ref": t.spec_ref,
                    "status": "pending",
                    "wave": 0,
                    "model_called": model_called,
                    "model": (getattr(client, "model", None) if model_called else None),
                    "source": source,
                    "source_detail": reason,
                    "summary": "",
                    "duration_s": 0.0,
                }
                for t in tasks
            ]
        roles = [f"{t.task_id}:{t.role}" for t in tasks]
        return {
            "status": "done",
            "summary": f"拆出 {len(tasks)} 个任务（来源={source}）→ " + ", ".join(roles)
                + (f"；{reason}" if reason else ""),
            "artifacts": ["task-list.json（见 state.json）"],
            "detail": {"roles": roles, "count": len(tasks), "source": source, "reason": reason},
        }

    def _stage_orchestrate(self, ctx: dict[str, Any]) -> dict[str, Any]:
        from contracts import TaskEnvelope
        tasks = [TaskEnvelope(
            task_id=t["task_id"], role=t["role"], description=t["description"],
            outputs=t["outputs"], depends_on=t["depends_on"],
            acceptance=t["acceptance"], spec_ref=t["spec_ref"],
        ) for t in self._state["tasks"]]
        spec_id = str(self._state["spec"].get("spec_id", ""))
        plan = build_plan(spec_id, tasks)
        errors = validate_plan(plan)
        if errors:
            raise ValueError("计划校验失败：" + "; ".join(errors))
        write_plan(plan, ctx["output_dir"])
        wave_of = {tid: i + 1 for i, wave in enumerate(plan.waves) for tid in wave}
        with self._lock:
            self._state["waves"] = plan.waves
            self._state["critical_path"] = plan.critical_path
            for t in self._state["tasks"]:
                t["wave"] = wave_of.get(t["task_id"], 0)
        return {
            "status": "done",
            "summary": (
                f"{len(tasks)} 任务 / {len(plan.waves)} 波次 / "
                f"关键路径 {'→'.join(plan.critical_path)}"
            ),
            "artifacts": ["orchestration-plan.json"],
            "detail": {
                "waves": plan.waves,
                "critical_path": plan.critical_path,
                "policies": plan.policies,
                "dag": plan.dag,
            },
        }

    def _stage_execute(self, ctx: dict[str, Any]) -> dict[str, Any]:
        from contracts import TaskEnvelope, TaskResult
        results_dir = ctx["output_dir"] / "task-results"
        results_dir.mkdir(parents=True, exist_ok=True)
        workspace = ctx["workspace"]
        mode = ctx["exec_mode"]

        envelope_by_id = {
            t["task_id"]: TaskEnvelope(
                task_id=t["task_id"], role=t["role"], description=t["description"],
                outputs=t["outputs"], depends_on=t["depends_on"],
                acceptance=t["acceptance"], spec_ref=t["spec_ref"],
            )
            for t in self._state["tasks"]
        }
        collected: list[TaskResult] = []
        for wave_index, wave in enumerate(self._state["waves"], start=1):
            if self._stop_event.is_set():
                break
            self._emit(
                "orchestrate", f"wave-{wave_index}", "开始波次",
                " / ".join(wave), mode=mode,
            )
            for task_id in wave:
                if self._stop_event.is_set():
                    break
                env = envelope_by_id[task_id]
                self._set_task(task_id, status="running")
                self._emit(
                    "execute", task_id, "任务开始",
                    f"{env.role} · {env.description[:70]}", mode=mode,
                )
                started = time.monotonic()
                result = dispatch(env, workspace, mode)
                duration = round(time.monotonic() - started, 3)
                (results_dir / f"{task_id}.json").write_text(
                    json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
                )
                source = getattr(result, "source", "template")
                source_detail = getattr(result, "source_detail", "")
                self._set_task(
                    task_id, status=result.status, model_called=result.model_called,
                    model=result.model, summary=result.summary, duration_s=duration,
                    source=source, source_detail=source_detail,
                )
                self._emit(
                    "execute", task_id, f"{env.role} 执行任务",
                    f"{result.status}：{result.summary}",
                    model_called=result.model_called, model=result.model, mode=result.mode,
                    source=source, source_detail=source_detail,
                )
                collected.append(result)

        self._emit(
            "orchestrate", "orchestrator", "全部波次结束",
            f"关键路径 {'→'.join(self._state['critical_path'])}；共 {len(collected)} 个任务",
            mode=mode,
        )
        self._sync_test_scripts(workspace)
        calls = sum(1 for r in collected if r.model_called)
        return {
            "status": "done" if collected else "failed",
            "summary": f"{len(collected)} 个智能体任务执行完成，真实模型调用 {calls} 次",
            "artifacts": ["task-results/", "workspace/"],
            "detail": {
                "model_calls": calls,
                "results": [r.to_dict() for r in collected],
            },
        }

    def _stage_test(self, ctx: dict[str, Any]) -> dict[str, Any]:
        report = test_project(ctx["workspace"], ctx["output_dir"])
        with self._lock:
            self._state["test"]["report"] = report
        return {
            "status": "done" if report.get("passed") else "failed",
            "summary": report["summary"],
            "artifacts": ["test-report.json"],
            "detail": report,
        }

    def _stage_integrate(self, ctx: dict[str, Any]) -> dict[str, Any]:
        from contracts import TaskResult
        results = []
        for t in self._state["tasks"]:
            path = ctx["output_dir"] / "task-results" / f"{t['task_id']}.json"
            if path.exists():
                results.append(TaskResult.from_dict(json.loads(path.read_text(encoding="utf-8"))))
        report = integrate(results, ctx["workspace"], ctx["output_dir"])
        return {
            "status": "done" if report.get("passed") else "failed",
            "summary": report["summary"],
            "artifacts": ["integration-report.json", "final-project/"],
            "detail": report,
        }

    def _stage_output(self, ctx: dict[str, Any]) -> dict[str, Any]:
        report = deliver(ctx["output_dir"] / "final-project", ctx["output_dir"])
        with self._lock:
            self._state["delivery"] = report
        return {
            "status": "done" if report.get("passed") else "failed",
            "summary": report["summary"],
            "artifacts": report["artifacts"],
            "detail": report,
        }

    # ---- 任务与测试脚本 ---------------------------------------------

    def _set_task(
        self,
        task_id: str,
        *,
        status: str,
        model_called: Optional[bool] = None,
        model: Optional[str] = None,
        summary: Optional[str] = None,
        duration_s: Optional[float] = None,
        source: Optional[str] = None,
        source_detail: Optional[str] = None,
    ) -> None:
        with self._lock:
            for task in self._state["tasks"]:
                if task["task_id"] == task_id:
                    task["status"] = status
                    if model_called is not None:
                        task["model_called"] = model_called
                    if model is not None:
                        task["model"] = model
                    if summary is not None:
                        task["summary"] = summary
                    if duration_s is not None:
                        task["duration_s"] = duration_s
                    if source is not None:
                        task["source"] = source
                    if source_detail is not None:
                        task["source_detail"] = source_detail
                    break
            self._persist()

    def _sync_test_scripts(self, workspace: Path) -> None:
        scripts = []
        for path in sorted(Path(workspace).glob("test_*.py")):
            scripts.append({
                "name": path.name,
                "path": str(path),
                "content": path.read_text(encoding="utf-8"),
            })
        with self._lock:
            self._state["test"]["scripts"] = scripts
            self._persist()

    def list_test_scripts(self) -> list[dict[str, str]]:
        workspace = self.output_dir / "workspace"
        self._sync_test_scripts(workspace)
        with self._lock:
            return copy.deepcopy(self._state["test"]["scripts"])

    def save_test_script(self, name: str, content: str) -> bool:
        """修改测试脚本：只允许用户改 test_*.py，防止写到别处。"""
        if not name.startswith("test_") or not name.endswith(".py"):
            return False
        target = self.output_dir / "workspace" / name
        if not target.exists():
            return False
        try:
            compile(content, name, "exec")
        except SyntaxError:
            return False
        target.write_text(content, encoding="utf-8")
        self._sync_test_scripts(self.output_dir / "workspace")
        self._emit("test", "human", f"修改测试脚本 {name}", f"保存 {len(content)} 字符", mode="human")
        self._log(f"人工修改测试脚本：{name}")
        return True

    def run_tests(self) -> dict[str, Any]:
        """单独重跑测试阶段（用当前可能被修改过的脚本）。"""
        workspace = self.output_dir / "workspace"
        report = test_project(workspace, self.output_dir)
        with self._lock:
            self._state["test"]["report"] = report
            for stage in self._state["stages"]:
                if stage["key"] == "test":
                    stage["status"] = "done" if report.get("passed") else "failed"
                    stage["summary"] = report["summary"] + "（人工重跑）"
                    stage["detail"] = report
                    stage["finished_at"] = now_iso()
            self._persist()
        self._emit(
            "test", "human", "人工重跑测试",
            report["summary"], mode="human",
        )
        self._log(f"人工重跑测试：{report['summary']}")
        return report

    # ---- 人工门 -----------------------------------------------------

    def _open_gate(
        self,
        index: int,
        key: str,
        name: str,
        status: str,
        summary: str,
        ctx: dict[str, Any],
    ) -> Optional[str]:
        with self._lock:
            auto = self._state["auto_approve"]
            if key == "test" and self._state["pause_at_test"]:
                auto = False
        if auto:
            self._emit("gate", key, "自动批准阶段", summary, mode="auto")
            return "approve"

        with self._lock:
            self._state["status"] = "waiting_gate"
            self._state["gate"] = {
                "stage": key,
                "stage_name": name,
                "index": index + 1,
                "status": status,
                "summary": summary,
                "artifacts": list(self._state["stages"][index]["artifacts"]),
                "options": list(DECISIONS),
            }
            self._persist()
        self._emit("gate", key, "人工门等待决策", summary, mode="gate")
        self._log(f"人工门等待：{name}")

        self._gate_event.clear()
        self._gate_event.wait()
        if self._stop_event.is_set():
            return None
        with self._lock:
            decision = self._decision or "approve"
            self._decision = None
            self._state["gate"] = None
            self._state["status"] = "running"
            self._persist()
        self._emit("gate", key, f"人工决策：{decision}", summary, mode="human")
        self._log(f"人工决策：{name} → {decision}")
        return decision
