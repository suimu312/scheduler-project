# -*- coding: utf-8 -*-
"""进程内一站式入口：给 Web 界面 / 作业3 用，一行调用跑完整条作业1。

CLI（main.py）和 Web 走的是同一条流水线、同一套产物、同一套校验，
区别只有两个：输入从内存 dict 来，以及可以订阅事件流做实时推送。

    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path("assignment-1/src")))
    import runner

    summary = runner.run_from_dict(
        {"title": "实验室设备借用", "raw_requirements": ["设备能登记", "能查空闲"]},
        overrides={"run_mode": "offline"},
        on_event=lambda ev: print(ev["stage"], ev["action"]),
    )
    print(summary["convergence"]["status"])   # converged / unconverged
    print(summary["review"]["verdict"])

产物落在 summary["out_dir"] 指向的目录，文件名与 CLI 完全一致。
"""

from __future__ import annotations

import datetime
import json
import pathlib
import sys
import uuid
from typing import Any, Callable, Dict, Optional

SRC_DIR = pathlib.Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config as config_mod  # noqa: E402
import offline  # noqa: E402
import pipeline  # noqa: E402
from events import EventLog, EventSink, STAGES  # noqa: E402
from llm import LlmClient, LlmError  # noqa: E402

ASSIGNMENT_DIR = SRC_DIR.parent
ARTIFACTS = (
    "raw-input.json",
    "run-state.json",
    "prompt-spec.json",
    "prompt-spec.md",
    "design-spec.json",
    "design-spec.trace.json",
    "design-spec.md",
    "requirement-spec.json",
    "requirement-spec.trace.json",
    "requirement-spec.md",
    "frontend-spec.json",
    "frontend-spec.md",
    "frontend-style.css",
    "discussion-history.json",
    "review-report.json",
    "run-summary.json",
    "gates.json",
    "gates.md",
    "events.jsonl",
    "human-decisions.json",
    "human-decisions.md",
)


class RunnerError(RuntimeError):
    """输入或配置有问题，界面上直接显示这句话就够了。"""


def default_out_dir(run_id: str) -> pathlib.Path:
    """Web 默认写 runs/web/<run_id>/，绝不碰入库的 outputs/。

    入库产物（outputs/ 下的 live 运行）是交付证据，演示不能覆盖它。
    """
    return ASSIGNMENT_DIR / "runs" / "web" / run_id


def _read_json(path: pathlib.Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def prepare_resume(target: pathlib.Path, run_id: str, events: Any) -> Dict[str, Any]:
    """从已落盘产物重建「从失败处继续」所需的状态；不可续跑时抛 RunnerError。"""
    import artifacts as artifacts_mod
    import design as design_mod
    import gates as gates_mod

    saved = _read_json(target / "run-state.json") or {}
    talk = _read_json(target / "discussion-history.json")
    if not isinstance(talk, dict) or not isinstance(talk.get("rounds"), list) or not talk["rounds"]:
        raise RunnerError("这次运行还没有产出讨论结果，无法从失败处继续，请从头运行。")
    if saved.get("status") == "finished":
        raise RunnerError("这次运行已经完成，无需续跑。")

    req_spec = _read_json(target / "requirement-spec.json")
    design_spec = _read_json(target / "design-spec.trace.json")
    if isinstance(design_spec, dict) and isinstance(req_spec, dict):
        completed = "design"
    elif isinstance(req_spec, dict):
        completed = "requirement"
    else:
        completed = "proposal"

    rounds = talk["rounds"]
    final_consistency = talk.get("final_consistency") or rounds[-1].get("consistency") or {}
    state: Dict[str, Any] = {
        "convergence": {
            "status": talk.get("status"),
            "rounds_used": len(rounds),
            "final_score": final_consistency.get("mean"),
            "threshold": final_consistency.get("threshold"),
            "open_disputes": len(talk.get("open_disputes") or rounds[-1].get("open_disputes") or []),
        },
        "requirement": None,
        "design": None,
        "review": None,
    }
    index = _read_json(target / "artifacts" / "index.json") or {}

    def _ref(kind: str) -> str:
        meta = (index.get("kinds") or {}).get(kind) or {}
        current = str(meta.get("current") or "")
        if current.endswith(".md"):
            return current[:-3]
        return artifacts_mod.ref(kind, int(meta.get("version") or 1))

    refs = {"proposal": _ref("proposal"), "discussion": _ref("discussion")}
    gate_rows = [gates_mod.decide("proposal", {"convergence": state["convergence"]})]

    if completed in ("requirement", "design"):
        req_trace = _read_json(target / "requirement-spec.trace.json") or {}
        uncovered = req_trace.get("uncovered") or []
        requirements = req_spec.get("requirements") or []
        state["requirement"] = {
            "spec_id": req_spec.get("spec_id", ""),
            "count": len(requirements),
            "acceptance_count": sum(len(r.get("acceptance") or []) for r in requirements),
            "open_items": len(req_spec.get("open_items") or []),
            "uncovered": len(uncovered),
        }
        gate_rows.append(gates_mod.decide("requirement", {"requirement": state["requirement"]}))
        refs["requirement"] = _ref("requirement")

    if completed == "design":
        tasks = design_spec.get("tasks") or []
        waves, _ = design_mod.topological_waves(tasks)
        path, points = design_mod.critical_path(tasks)
        coverage = design_mod.coverage_matrix(design_spec, req_spec)
        covered = sum(1 for row in coverage if row.get("covered"))
        state["design"] = {
            "spec_id": design_spec.get("spec_id", ""),
            "tasks": len(tasks),
            "waves": len(waves),
            "critical_path": path,
            "critical_path_points": points,
            "coverage": covered,
            "coverage_total": len(req_spec.get("requirements") or []),
        }
        gate_rows.append(gates_mod.decide("design", {"design": state["design"]}))
        refs["design"] = _ref("design")

    entries = events.entries()
    ledger_before = {
        "calls": sum(1 for e in entries if e.get("model_called")
                     and e.get("action") in ("调用模型", "调用模型失败")),
        "ok": sum(1 for e in entries if e.get("model_called")
                  and e.get("action") == "调用模型"),
        "fail": sum(1 for e in entries if e.get("model_called")
                    and e.get("action") == "调用模型失败"),
    }
    started_ts = None
    try:
        started_ts = datetime.datetime.fromisoformat(saved["started"]).timestamp()
    except (KeyError, ValueError, TypeError):
        pass
    return {
        "completed": completed,
        "state": state,
        "gate_rows": gate_rows,
        "refs": refs,
        "ledger_before": ledger_before,
        "started": started_ts,
        "resumed_from": run_id,
        "attempts": int(saved.get("attempts") or 1),
    }


def check_input(raw_input: Any) -> Dict[str, Any]:
    """预校验：页面点「开始运行」之前先调它，能当场把问题显示给用户。"""
    try:
        data = pipeline.normalize_input(raw_input)
    except pipeline.PipelineError as exc:
        raise RunnerError(str(exc)) from exc
    return {
        "title": data["title"],
        "count": len(data["raw_requirements"]),
        "raw_requirements": data["raw_requirements"],
    }


def run_from_dict(raw_input: Dict[str, Any],
                  out_dir: str | pathlib.Path | None = None,
                  overrides: Optional[Dict[str, Any]] = None,
                  config_path: str | pathlib.Path | None = None,
                  on_event: Optional[EventSink] = None,
                  quiet: bool = True,
                  input_name: str = "<界面输入>",
                  on_start: Optional[Callable[[Dict[str, Any]], None]] = None,
                  resume_run_id: Optional[str] = None) -> Dict[str, Any]:
    """内存输入 → 完整跑一遍 → 返回 run-summary（额外带 out_dir 便于展示）。

    参数
      raw_input     {"title": str, "raw_requirements": [str, ...], "notes": str?}
      out_dir       不给就写 assignment-1/runs/web/<run_id>；给了就按给的写
      overrides     覆盖配置，如 {"run_mode": "offline", "consistency_threshold": 0.9}
      on_event      事件回调，每写一条 events 就同步调一次（SSE 推送用）
      quiet         True 不打 stdout，界面自己渲染
      resume_run_id 给定时从这次失败运行的中断处继续，沿用同一 run_id 与产物目录
    异常
      RunnerError   输入/配置不对（界面上直接显示 message）
      LlmError      live 模式下调模型失败（key 无效、网络不通、余额不足）
    """
    overrides = dict(overrides or {})
    resume_ctx: Optional[Dict[str, Any]] = None

    if resume_run_id:
        target = default_out_dir(resume_run_id)
        if target.parent != default_out_dir("x").parent or not target.is_dir():
            raise RunnerError("找不到这次运行的记录，无法从失败处继续。")
        saved = _read_json(target / "run-state.json")
        saved_raw = _read_json(target / "raw-input.json")
        if not isinstance(saved, dict) or not isinstance(saved_raw, dict):
            raise RunnerError("这次运行缺少状态或输入记录，无法从失败处继续。")
        run_id = str(saved.get("run_id") or resume_run_id)
        try:
            data = pipeline.normalize_input(saved_raw, source=input_name)
        except pipeline.PipelineError as exc:
            raise RunnerError(str(exc)) from exc
        cfg_overrides = dict(overrides)
        cfg_overrides["run_mode"] = saved.get("mode") or cfg_overrides.get("run_mode", "live")
        try:
            cfg = config_mod.load_config(config_path, cfg_overrides)
        except (OSError, ValueError) as exc:
            raise RunnerError(f"配置读取失败：{exc}") from exc
        run_state = {
            **saved, "status": "running", "error": "",
            "attempts": int(saved.get("attempts") or 1) + 1,
        }
        pipeline._write_json(target / "run-state.json", run_state)
        if on_start is not None:
            on_start({**run_state, "out_dir": str(target.absolute()), "raw_input": data})
    else:
        # 先校验输入，再动配置和模型——输入不合法时不该先去连模型
        try:
            data = pipeline.normalize_input(raw_input, source=input_name)
        except pipeline.PipelineError as exc:
            raise RunnerError(str(exc)) from exc

        try:
            cfg = config_mod.load_config(config_path, overrides)
        except (OSError, ValueError) as exc:
            raise RunnerError(f"配置读取失败：{exc}") from exc

        run_id = pipeline.new_run_id(data["title"])
        target = pathlib.Path(out_dir) if out_dir else default_out_dir(run_id)
        if out_dir is None and target.exists():
            # Two quick local runs can start in the same second. Never replace a saved run.
            run_id += "-" + uuid.uuid4().hex[:6]
            target = default_out_dir(run_id)
        target.mkdir(parents=True, exist_ok=True)
        pipeline._write_json(target / "raw-input.json", data)
        run_state = {"run_id": run_id, "title": data["title"], "mode": cfg["run_mode"],
                     "status": "running", "started": datetime.datetime.now().astimezone().isoformat()}
        pipeline._write_json(target / "run-state.json", run_state)
        if on_start is not None:
            on_start({**run_state, "out_dir": str(target.absolute()), "raw_input": data})

    client = None
    try:
        if cfg["run_mode"] == "live":
            client = LlmClient(cfg)
            import llm_planner
            planner = llm_planner.build(cfg, client)
        else:
            planner = offline.build(cfg)
    except LlmError as exc:
        pipeline._write_json(target / "run-state.json", {
            **run_state, "status": "failed", "error": str(exc),
            "finished": datetime.datetime.now().astimezone().isoformat()})
        raise RunnerError(str(exc)) from exc

    model_name = getattr(planner, "model", "offline-rule-engine")
    if resume_run_id:
        events = EventLog.resume(target / "events.jsonl", run_id=run_id, mode=cfg["run_mode"],
                                 model=model_name, sink=on_event)
        try:
            resume_ctx = prepare_resume(target, run_id, events)
        except RunnerError:
            pipeline._write_json(target / "run-state.json", saved)
            raise
        if not resume_ctx["started"]:
            resume_ctx["started"] = datetime.datetime.now().astimezone().timestamp()
        events.log("idea", "pipeline", "从失败处继续",
                   f"沿用已完成的 {resume_ctx['completed']} 阶段产物，不再重复调用模型",
                   model_called=False)
    else:
        events = EventLog(target / "events.jsonl", run_id=run_id, mode=cfg["run_mode"],
                          model=model_name, fresh=True, sink=on_event)

    if client is not None:
        def hook(info: Dict[str, Any]) -> None:
            stage, _, actor = (info.get("tag") or "solution-gen|agent").partition("|")
            events.log(stage if stage in STAGES else "proposal",
                       actor or "agent",
                       "调用模型" if info.get("ok") else "调用模型失败",
                       info.get("detail", ""),
                       model_called=True)
        client.hook = hook

    try:
        summary = pipeline.run_from_dict(data, str(target), cfg, planner, client, events,
                                         quiet=quiet, input_name=input_name, resume=resume_ctx)
    except LlmError as exc:
        # 界面上要能标红，所以中断必须落一条事件（和 CLI 的行为一致）
        events.log(events.last_stage, "pipeline", "运行中断", f"模型调用失败：{str(exc)[:300]}",
                   model_called=False, extra={"error": True})
        pipeline._write_json(target / "run-state.json", {
            **run_state, "status": "failed", "error": str(exc),
            "finished": datetime.datetime.now().astimezone().isoformat()})
        raise
    except Exception as exc:  # noqa: BLE001 - 记录后原样抛给界面
        events.log(events.last_stage, "pipeline", "运行中断", str(exc)[:300],
                   model_called=False, extra={"error": True})
        pipeline._write_json(target / "run-state.json", {
            **run_state, "status": "failed", "error": str(exc),
            "finished": datetime.datetime.now().astimezone().isoformat()})
        raise
    pipeline._write_json(target / "run-state.json", {
        **run_state, "status": summary.get("status", "finished"),
        "finished": summary.get("finished")})
    summary["out_dir"] = str(target.resolve())
    return summary


def run_from_path(input_path: str | pathlib.Path,
                  **kwargs: Any) -> Dict[str, Any]:
    """文件入口的一站式版本（和 CLI 等价，产物目录策略相同）。"""
    try:
        data = pipeline.load_input(input_path)
    except pipeline.PipelineError as exc:
        raise RunnerError(str(exc)) from exc
    kwargs.setdefault("input_name", pathlib.Path(input_path).name)
    return run_from_dict(data, **kwargs)


def load_artifacts(out_dir: str | pathlib.Path) -> Dict[str, Any]:
    """把一次运行的产物读回来，界面直接拿去渲染。

    返回 {"json": {文件名: 内容}, "text": {文件名: 文本}, "files": [文件名]}
    缺的文件不出现在结果里，不抛异常——演示时少一个文件也不该整页白屏。
    """
    import json

    out = pathlib.Path(out_dir)
    json_files: Dict[str, Any] = {}
    text_files: Dict[str, str] = {}
    if not out.is_dir():
        return {"json": json_files, "text": text_files, "files": []}
    for name in ARTIFACTS:
        path = out / name
        if not path.exists():
            continue
        if name.endswith(".json"):
            try:
                json_files[name] = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
        elif name.endswith(".md"):
            text_files[name] = path.read_text(encoding="utf-8")
    return {
        "json": json_files,
        "text": text_files,
        "files": sorted(p.name for p in out.iterdir() if p.is_file()),
    }
