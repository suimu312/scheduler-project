# -*- coding: utf-8 -*-
"""流水线：一条命令把「零散需求」跑到「设计规格」。

顺序就是总规范 3.2 的六步，一步不省：
  输入零散需求 → 多方案生成 → 一致性比对（≥阈值收敛，否则方案回炉再谈）
  → 收敛出需求规格 → 转成设计规格 → 评审（可驳回重写）→ 落盘

产物（全部落在 assignment-1/outputs/，字段见 assignment-1/README.md）：
  design-spec.json        对外契约版，作业2 直接读这个
  design-spec.trace.json  完整版（含 module/verification/覆盖），供评审与作业3 解释
  design-spec.md          施工图（人看）
  requirement-spec.json   需求规格（设计图）
  requirement-spec.md     需求规格（人看）
  discussion-history.json 多轮讨论全过程：每轮方案、两两得分、分歧账本
  review-report.json      评审报告：每轮分数、问题清单、修正过程
  run-summary.json        运行摘要：模式、模型、调用次数、token、耗时、结论
  events.jsonl            运行事件流（作业3 的数据源）
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import pathlib
import time
from typing import Any, Dict, List, Optional

import artifacts as artifacts_mod
import design as design_mod
import discuss
import gates as gates_mod
import render
import prompt_structuring
import frontend_spec as frontend_mod
import requirement as requirement_mod
import review as review_mod


class PipelineError(RuntimeError):
    pass


def normalize_input(data: Dict[str, Any], source: str = "") -> Dict[str, Any]:
    """校验并补齐一份输入。文件来的和网页表单来的走同一套校验，口径不会分叉。

    唯一的硬要求：raw_requirements 是非空字符串列表。
    title / notes 可以缺，缺了给默认值，不让人因为漏个标题就跑不动。
    """
    if not isinstance(data, dict):
        raise PipelineError(f"输入必须是 JSON 对象（收到 {type(data).__name__}）{f'：{source}' if source else ''}")
    raw = data.get("raw_requirements")
    if not isinstance(raw, list) or not raw:
        raise PipelineError(
            "输入缺少 raw_requirements（零散需求条目列表，至少 1 条）"
            + (f"：{source}" if source else "")
            + "，格式参考 samples/inputs/*.json")
    cleaned: List[str] = []
    for item in raw:
        text = str(item).strip()
        if text:
            cleaned.append(text)
    if not cleaned:
        raise PipelineError("raw_requirements 里的条目全是空白，没有可用需求" + (f"：{source}" if source else ""))
    out = dict(data)
    out["raw_requirements"] = cleaned
    out["title"] = str(data.get("title") or "").strip() or "未命名项目"
    return out


def load_input(path: str | pathlib.Path) -> Dict[str, Any]:
    p = pathlib.Path(path)
    if not p.exists():
        raise PipelineError(f"输入文件不存在：{p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PipelineError(f"输入不是合法 JSON（{p}）：{exc}") from exc
    return normalize_input(data, source=str(p))


def _write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="")
    temporary.replace(path)


def _write_json(path: pathlib.Path, payload: Any) -> None:
    _write(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def run(input_path: str, out_dir: str, cfg: Dict[str, Any], planner: Any,
        client: Any, events: Any, quiet: bool = False,
        stop_at: str = "") -> Dict[str, Any]:
    """从文件入口跑一遍（CLI 用）。"""
    return _execute(load_input(input_path), pathlib.Path(input_path).name,
                    out_dir, cfg, planner, client, events, quiet, stop_at)


def run_from_dict(raw_input: Dict[str, Any], out_dir: str, cfg: Dict[str, Any],
                  planner: Any, client: Any, events: Any,
                  quiet: bool = True, input_name: str = "<内存输入>",
                  stop_at: str = "", resume: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """从内存里的输入跑一遍（Web / 作业3 用）。

    和 run() 是同一条流水线、同一套校验、同一套产物，唯一区别是不读文件。
    谁调用谁负责把 cfg / planner / client / events 建好——但一般不用这么麻烦，
    直接用 runner.run_from_dict() 那个一站式版本。
    传 resume 时跳过已完成阶段，从上次中断处继续（同一 run_id、事件追加）。
    """
    return _execute(normalize_input(raw_input, source=input_name), input_name,
                    out_dir, cfg, planner, client, events, quiet, stop_at, resume)


def _execute(raw_input: Dict[str, Any], input_name: str, out_dir: str,
             cfg: Dict[str, Any], planner: Any, client: Any, events: Any,
             quiet: bool = False, stop_at: str = "",
             resume: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    resume = resume or {}
    completed = str(resume.get("completed") or "")
    started = float(resume.get("started") or time.time())
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    say = (lambda *a: None) if quiet else (lambda msg: print(msg, flush=True))
    if not completed:
        say(f"[输入] {raw_input['title']}：{len(raw_input['raw_requirements'])} 条零散需求 ← {input_name}")
        events.log("idea", "input", "读入零散需求",
                   f"{len(raw_input['raw_requirements'])} 条", model_called=False)
    else:
        say(f"[续跑] 从 {completed} 之后继续，已完成阶段不再重复调用模型")
        history_path = out / "discussion-history.json"
        if not history_path.exists():
            raise PipelineError("续跑缺少讨论产物 discussion-history.json，无法从失败处继续")
        try:
            talk = json.loads(history_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise PipelineError(f"讨论产物损坏，无法续跑：{exc}") from exc

    req_spec: Dict[str, Any] = {}
    spec: Dict[str, Any] = {}
    if completed in ("requirement", "design"):
        req_spec = json.loads((out / "requirement-spec.json").read_text(encoding="utf-8"))
    if completed == "design":
        spec = json.loads((out / "design-spec.trace.json").read_text(encoding="utf-8"))

    store = artifacts_mod.ArtifactStore(out, events.run_id)
    gate_rows: List[Dict[str, Any]] = list(resume.get("gate_rows") or [])
    state: Dict[str, Any] = dict(resume.get("state") or {
        "prompt": None, "convergence": None, "requirement": None, "design": None, "review": None})
    refs: Dict[str, str] = dict(resume.get("refs") or {})  # 工件链：kind -> "kind.vN"

    frontend = frontend_mod.build()
    # ---- 第零步：提示词结构化。先把想法整理成结构化简报，再拿去讨论。
    brief_path = out / "prompt-spec.json"
    if resume and brief_path.is_file():
        brief = json.loads(brief_path.read_text(encoding="utf-8"))
    else:
        brief = prompt_structuring.structure(planner, raw_input, cfg, events)
    raw_input["structured"] = brief
    _write_json(out / "prompt-spec.json", brief)
    _write(out / "prompt-spec.md", prompt_structuring.to_markdown(brief))
    events.log("idea", "pipeline", "结构化提示词已保存", "prompt-spec.json / prompt-spec.md",
               model_called=False, extra={"files_ready": ["prompt-spec.json", "prompt-spec.md"],
                                          "brief_id": brief["brief_id"]})
    say(f"[结构化] {brief['capability_count']} 个能力项，"
        f"{len(brief['ambiguities'])} 处口径不明，{len(brief['questions'])} 个待确认问题")
    state["prompt"] = {
        "brief_id": brief["brief_id"],
        "capabilities": brief["capability_count"],
        "ambiguities": len(brief["ambiguities"]),
        "questions": len(brief["questions"]),
        "constraints": len(brief["constraints"]),
    }

    def pass_gate(after: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
        """判一道门、记一条事件。判定理由一律是程序事实，和评审 blocker 同一原则。"""
        row = gates_mod.decide(after, ctx)
        gate_rows.append(row)
        label = {"approved": "通过", "open": "待人确认", "rejected": "驳回"}[row["status"]]
        events.log(after, "gate", f"{row['name']}：{label}", row["note"], model_called=False)
        say(f"[门] {row['name']}：{label} —— {row['note']}")
        return row

    def wrap(status: str = "finished", stopped_at: str = "") -> Dict[str, Any]:
        """收尾：写 gates.json / gates.md / run-summary.json。正常跑完与门挂起共用。"""
        doc = gates_mod.compose(events.run_id, gate_rows, stopped_at)
        _write_json(out / "gates.json", doc)
        _write(out / "gates.md", gates_mod.to_markdown(doc))

        duration = round(time.time() - started, 2)
        ledger = client.ledger() if client is not None else {
            "mode": getattr(planner, "mode", "offline"),
            "model": getattr(planner, "model", "offline-rule-engine"),
            "calls": 0, "ok": 0, "fail": 0,
            "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
            "seconds": 0.0, "last_error": "",
        }
        before = resume.get("ledger_before") or {}
        if before:
            ledger = {
                **ledger,
                "calls": ledger.get("calls", 0) + int(before.get("calls") or 0),
                "ok": ledger.get("ok", 0) + int(before.get("ok") or 0),
                "fail": ledger.get("fail", 0) + int(before.get("fail") or 0),
            }
        summary = {
            "run_id": events.run_id,
            "resumed_from": str(resume.get("resumed_from") or "") or None,
            "attempts": int(resume.get("attempts") or 1),
            "mode": ledger.get("mode", cfg.get("run_mode")),
            "model": ledger.get("model", "offline-rule-engine"),
            "input": input_name,
            "title": raw_input["title"],
            "started": events.started_at,
            "finished": _dt.datetime.now().astimezone().replace(microsecond=0).isoformat(),
            "duration_s": duration,
            "status": status,
            "stopped_at": stopped_at or None,
            "config": {k: cfg[k] for k in (
                "consistency_threshold", "features_floor", "candidate_count", "max_rounds",
                "max_review_rounds", "review_pass_score", "min_requirements",
                "min_tasks", "max_tasks") if k in cfg} | {"facet_weights": cfg["facet_weights"]},
            "prompt": state.get("prompt"),
            "convergence": state["convergence"],
            "requirement": state["requirement"],
            "design": state["design"],
            "review": state["review"],
            "gates": doc["summary"],
            "artifact_chain": store.chain(),
            "llm": ledger,
            "artifacts": sorted(p.name for p in out.iterdir() if p.is_file()),
        }
        _write_json(out / "run-summary.json", summary)
        return summary

    def halt(row: Dict[str, Any], gate_id: str) -> Dict[str, Any]:
        """把门改成待人确认并收尾。理由保留程序判定，免得看不出「本来能过」。"""
        row["stopped"] = True
        row["status"] = "open"
        row["note"] = "按 --stop-at 挂起，等人确认（程序判定：" + row["note"] + "）"
        say(f"[门] 在{row['name']}处挂起（--stop-at {gate_id}），产物已落 {out}")
        return wrap("waiting_human", gate_id)

    if not completed:
        # ---- 第一步~第三步：多方案生成 → 一致性比对 → 多轮讨论收敛
        talk = discuss.run_discussion(planner, raw_input, cfg, events)
        # Publish each phase before starting the next model call. Readiness means a
        # readable artifact exists, rather than merely that generation has started.
        _write_json(out / "discussion-history.json", {
            "status": talk["status"], "config": talk["config"],
            "rounds": talk["rounds"], "ledger": talk["ledger"],
            "final_solution": talk["final_solution"],
        })
        events.log("discussion", "pipeline", "讨论产物已保存", "discussion-history.json",
                   model_called=False, extra={"files_ready": ["discussion-history.json"],
                                              "round": len(talk["rounds"])})
        final_consistency = talk["final_consistency"] or {}
        converged = talk["status"] == "converged"
        say(f"[讨论] {len(talk['rounds'])} 轮 → {talk['status']}，"
            f"最终一致性 {final_consistency.get('mean', 0):.2f}"
            f"（阈值 {cfg['consistency_threshold']}），选用 {talk['final_solution']['solution_id']}")
        for rnd in talk["rounds"]:
            say(f"        第 {rnd['round']} 轮：{rnd['consistency']['mean']:.2f}"
                f"（最低对 {rnd['consistency']['min']:.2f}）"
                f"，未决分歧 {len(rnd['open_disputes'])} 条 → {rnd['decision']}")

        state["convergence"] = {
            "status": talk["status"],
            "rounds_used": len(talk["rounds"]),
            "final_score": final_consistency.get("mean"),
            "threshold": final_consistency.get("threshold"),
            "open_disputes": len(talk["open_disputes"]),
        }

        written = store.write(
            "proposal",
            render.render_proposal(talk["final_solution"], {
                "title": raw_input["title"], "status": talk["status"],
                "final_score": final_consistency.get("mean"),
                "threshold": final_consistency.get("threshold")}),
            inputs=[], status="approved" if converged else "draft")
        refs["proposal"] = artifacts_mod.ref("proposal", written["version"])
        written = store.write("discussion", render.render_discussion({
            "status": talk["status"], "rounds": talk["rounds"], "ledger": talk["ledger"]}),
            inputs=[refs["proposal"]], status="approved" if converged else "draft")
        refs["discussion"] = artifacts_mod.ref("discussion", written["version"])

        row = pass_gate("proposal", {"convergence": state["convergence"]})
        if stop_at == "gate_proposal":
            return halt(row, "gate_proposal")

    if completed not in ("requirement", "design"):
        # ---- 第四步：收敛方案 → 需求规格（设计图）
        req_spec = requirement_mod.build_requirement_spec(
            planner, talk["final_solution"], raw_input, talk["ledger"],
            talk["status"], cfg, events)
        req_spec = requirement_mod.apply_frontend_requirement(req_spec, frontend)
        if talk["status"] == "unconverged":
            # 分数没到阈值就必须写清为什么交给人工，且放在未决项第一条；
            # 后面即使还有单点功能点分歧，也不能把这条结论埋掉。
            note = (
                f"未收敛：{len(talk['rounds'])} 轮后一致性 "
                f"{(talk['final_consistency'] or {}).get('mean')} 仍未达到配置阈值 "
                f"{cfg['consistency_threshold']}，需人工确认是否接受当前口径")
            req_spec["open_items"] = [note] + [
                item for item in req_spec["open_items"] if not str(item).startswith("未收敛：")]
        say(f"[需求] {len(req_spec['requirements'])} 条需求，"
            f"{sum(len(r['acceptance']) for r in req_spec['requirements'])} 条验收，"
            f"未决项 {len(req_spec['open_items'])} 条")

        # 原始需求 → 需求条目的溯源（只标注不拦截：漏一条不该让整条流水线失败）
        trace = requirement_mod.trace_requirements(req_spec, raw_input)
        uncovered = [row["line"] for row in trace if not row["landed_on"]]
        events.log("requirement", "checker", "原始需求溯源",
                   f"{len(trace)} 条原始需求，{len(uncovered)} 条未落地", model_called=False)
        for line in uncovered:
            say(f"        ⚠ 未落地：{line[:40]}")

        _write_json(out / "requirement-spec.json", req_spec)
        _write_json(out / "requirement-spec.trace.json", {
            "spec_id": req_spec["spec_id"],
            "title": req_spec["title"],
            "threshold": requirement_mod.TRACE_THRESHOLD,
            "traceability": trace,
            "uncovered": uncovered,
        })
        _write(out / "requirement-spec.md", render.render_requirement(req_spec, trace))
        events.log("requirement", "pipeline", "需求规格已保存", "需求规格已可查看",
                   model_called=False, extra={"files_ready": ["requirement-spec.json",
                       "requirement-spec.trace.json", "requirement-spec.md"]})

        state["requirement"] = {
            "spec_id": req_spec["spec_id"],
            "count": len(req_spec["requirements"]),
            "acceptance_count": sum(len(r["acceptance"]) for r in req_spec["requirements"]),
            "open_items": len(req_spec["open_items"]),
            "uncovered": len(uncovered),
        }

        row = pass_gate("requirement", {"requirement": state["requirement"]})
        written = store.write(
            "requirement", render.render_requirement(req_spec, trace),
            inputs=[refs["proposal"], refs["discussion"]],
            status="approved" if row["status"] == "approved" else "draft")
        refs["requirement"] = artifacts_mod.ref("requirement", written["version"])
        if stop_at == "gate_requirement":
            return halt(row, "gate_requirement")

    if completed != "design":
        # ---- 第五步：需求规格 → 设计规格（施工图）
        spec = design_mod.build_design_spec(planner, req_spec, cfg, events)
        waves, _ = design_mod.topological_waves(spec["tasks"])
        path, points = design_mod.critical_path(spec["tasks"])
        coverage = design_mod.coverage_matrix(spec, req_spec)
        covered = sum(1 for row in coverage if row["covered"])
        say(f"[设计] {len(spec['tasks'])} 个任务，{len(waves)} 个并行波次，"
            f"关键路径 {'→'.join(path)}（{points} 点）")
        events.log("tasks", "planner", "构建任务 DAG",
                   f"{len(spec['tasks'])} 个任务，{len(waves)} 个并行波次，"
                   f"关键路径 {'→'.join(path)}（{points} 点），覆盖 {covered}/{len(req_spec['requirements'])}",
                   model_called=False)

        state["design"] = {
            "spec_id": spec["spec_id"],
            "tasks": len(spec["tasks"]),
            "waves": len(waves),
            "critical_path": path,
            "critical_path_points": points,
            "coverage": covered,
            "coverage_total": len(req_spec["requirements"]),
        }

        # 前端样式契约单独落一份产物：下游（作业3）直接拿它对齐界面，
        # 不必从设计规格里猜「界面该长什么样」。
        _write_json(out / "frontend-spec.json", frontend)
        _write(out / "frontend-spec.md", frontend_mod.to_markdown(frontend))
        events.log("design", "pipeline", "前端样式契约已保存",
                   f"{frontend['id']}（指纹 {frontend['fingerprint']}）",
                   model_called=False, extra={"files_ready": ["frontend-spec.json",
                       "frontend-spec.md", "frontend-style.css"]})
        _write(out / "frontend-style.css", frontend_mod.css_text(frontend))

        # The initial design is a real draft while review is running. The strict
        # six-field downstream contract stays unchanged; review status is separate.
        _write_json(out / "design-spec.json", design_mod.to_contract(spec, req_spec))
        _write_json(out / "design-spec.trace.json", spec)
        _write(out / "design-spec.md", render.render_design(spec, req_spec))
        events.log("design", "pipeline", "设计草稿已保存", "设计规格已可查看，等待评审",
                   model_called=False, extra={"artifact_status": "draft", "files_ready": [
                       "design-spec.json", "design-spec.trace.json", "design-spec.md"]})
        row = pass_gate("design", {"design": state["design"]})
        if stop_at == "gate_design":
            # 设计审查前停：设计工件按草稿落盘，评审还没跑
            written = store.write("design", render.render_design(spec, req_spec),
                                  inputs=[refs["requirement"]], status="draft")
            refs["design"] = artifacts_mod.ref("design", written["version"])
            _write_json(out / "design-spec.json", design_mod.to_contract(spec, req_spec))
            _write_json(out / "design-spec.trace.json", spec)
            _write(out / "design-spec.md", render.render_design(spec, req_spec))
            return halt(row, "gate_design")

    # ---- 第六步：评审（可修正）
    result = review_mod.review_design(planner, spec, req_spec, cfg, events)
    final_spec = result["design"]
    say(f"[评审] {result['verdict']}，得分 {result['final_score']:.2f}"
        f"（分数线 {result['pass_score']}），共 {len(result['rounds'])} 轮")
    for rnd in result["rounds"]:
        say(f"        第 {rnd['round']} 轮：{rnd['score']:.2f}，"
            f"blocker {len(rnd['blockers'])} / major {len(rnd['majors'])} → "
            f"{'通过' if rnd['passed'] else '驳回'}")

    # ---- 落盘
    contract = design_mod.to_contract(final_spec, req_spec)
    # Preserve quantified constraints which may be lost in the EARS summary.
    source_rows = requirement_mod.trace_requirements(req_spec, raw_input)
    for item in contract["requirements"]:
        item["source_clauses"] = [row["line"] for row in source_rows if row["landed_on"] == item["id"]]
    _write_json(out / "design-spec.json", contract)
    _write_json(out / "design-spec.trace.json", final_spec)
    _write(out / "design-spec.md", render.render_design(final_spec, req_spec))
    _write_json(out / "discussion-history.json", {
        "status": talk["status"],
        "config": talk["config"],
        "rounds": [
            {
                "round": r["round"],
                "consistency": r["consistency"],
                "open_disputes": r["open_disputes"],
                "closed_this_round": r["closed_this_round"],
                "decision": r["decision"],
                "solutions": r["solutions"],
                "draft": r.get("draft"),
            }
            for r in talk["rounds"]
        ],
        "ledger": talk["ledger"],
        "final_solution": talk["final_solution"],
    })
    review_report = review_mod.to_report(result, req_spec, final_spec)
    _write_json(out / "review-report.json", review_report)
    events.log("review", "pipeline", "评审产物已保存", result["verdict"],
               model_called=False, extra={"files_ready": ["design-spec.json",
                   "design-spec.trace.json", "design-spec.md", "review-report.json"]})

    # 评审砍过活才留初稿：版本链要能看出「驳回之后到底改了什么」
    if len(result["rounds"]) > 1 and json.dumps(spec, sort_keys=True) != json.dumps(final_spec, sort_keys=True):
        store.write("design", render.render_design(spec, req_spec),
                    inputs=[refs["requirement"]], status="draft")
    review_ok = result["verdict"] in ("passed", "passed_with_warnings")
    written = store.write("design", render.render_design(final_spec, req_spec),
                          inputs=[refs["requirement"]],
                          status="approved" if review_ok else "draft")
    refs["design"] = artifacts_mod.ref("design", written["version"])
    written = store.write("review", render.render_review(review_report),
                          inputs=[refs["design"]], status="reviewed")
    refs["review"] = artifacts_mod.ref("review", written["version"])

    state["review"] = {
        "verdict": result["verdict"],
        "score": result["final_score"],
        "rounds": len(result["rounds"]),
    }
    pass_gate("review", {"review": {"verdict": result["verdict"],
                                    "score": result["final_score"],
                                    "pass_score": result["pass_score"]}})

    summary = wrap()

    # 契约自检：字段少一个都要当场报出来，别等作业2 读的时候才发现
    expected = {"spec_id", "title", "goal", "requirements", "tasks", "acceptance"}
    got = set(contract)
    if got != expected:
        raise PipelineError(f"design-spec.json 字段与契约不一致：多 {got - expected}，缺 {expected - got}")

    say(f"[产物] {out.resolve()}")
    say(f"        design-spec.json（{len(contract['tasks'])} 任务）· requirement-spec.json · "
        f"discussion-history.json · review-report.json · events.jsonl · gates.json")
    say(f"        工件链：{' → '.join(refs.values())}"
        f"（版本与依赖记在 artifacts/index.json）")
    say(f"[耗时] {summary['duration_s']}s　[模型] {summary['llm'].get('calls', 0)} 次调用，"
        f"{summary['llm'].get('total_tokens', 0)} tokens，mode={summary['llm'].get('mode')}")
    return summary


def new_run_id(title: str) -> str:
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    digest = hashlib.sha1(f"{title}-{stamp}".encode("utf-8")).hexdigest()[:6]
    return f"a1-{stamp}-{digest}"
