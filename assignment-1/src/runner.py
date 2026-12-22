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
                  on_start: Optional[Callable[[Dict[str, Any]], None]] = None) -> Dict[str, Any]:
    """内存输入 → 完整跑一遍 → 返回 run-summary（额外带 out_dir 便于展示）。

    参数
      raw_input     {"title": str, "raw_requirements": [str, ...], "notes": str?}
      out_dir       不给就写 assignment-1/runs/web/<run_id>；给了就按给的写
      overrides     覆盖配置，如 {"run_mode": "offline", "consistency_threshold": 0.9}
      on_event      事件回调，每写一条 events 就同步调一次（SSE 推送用）
      quiet         True 不打 stdout，界面自己渲染
    异常
      RunnerError   输入/配置不对（界面上直接显示 message）
      LlmError      live 模式下调模型失败（key 无效、网络不通、余额不足）
    """
    overrides = dict(overrides or {})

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

    events = EventLog(target / "events.jsonl", run_id=run_id, mode=cfg["run_mode"],
                      model=getattr(planner, "model", "offline-rule-engine"),
                      fresh=True, sink=on_event)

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
                                         quiet=quiet, input_name=input_name)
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
