"""A 的 B/D 组合适配：B 不直接调用 D，状态转移仍由 Runtime 执行。"""
from __future__ import annotations

import copy

from .context import StageResult, make_artifact


def finalize_register(minutes, registered):
    """保留原始立场，按最新原始票型交 D 裁决；也用于超时票的恢复。"""
    from src.conflict_review import adjudicate
    votes = {v["agent_id"]: v for v in minutes["votes"]}
    final = []
    for conflict in registered:
        voted = copy.deepcopy(conflict)
        voted["extensions"] = {"original_stances": copy.deepcopy(conflict["stances"])}
        for stance in voted["stances"]:
            vote = votes.get(stance["agent_id"])
            stance["position"] = {"FOR": "for", "AGAINST": "against", "ABSTAIN": "neutral"}.get(vote["ballot"], "neutral") if vote else "neutral"
            stance["claim"] = vote["reason"] if vote else "缺席"
            stance["source_refs"] = vote["source_refs"] if vote else []
        voted["extensions"]["original_quotes"] = [
            {"statement_ref": stance["quote_ref"], "agent_id": stance["agent_id"],
             "position": stance["position"], "quote": stance["claim"],
             "source_refs": stance.get("source_refs", [])}
            for stance in conflict["stances"]]
        final.append({**voted, **adjudicate(voted)})
    return {"conflicts": final, "open_count": sum(c["status"] == "open" for c in final),
            "escalated_ids": [c["conflict_id"] for c in final if c["status"] in ("suspended", "escalated")]}


def _run_round(ctx, gateway=None):
    from src.agents import core
    from src.agents.providers import SchedulerGatewayModel
    from src.agents.stage import prepare_context, run as run_b, to_scheduler
    if ctx.stage == "P2":
        return run_b(ctx, gateway=gateway)
    model = None
    before = 0
    raw = {"artifacts": {}, "events": [], "usage": 0}
    try:
        from src.conflict_review import adjudicate, detect_conflicts
        low = prepare_context(ctx)
        # 构造任何网络请求前先检查材料，避免输入缺失仍扣模型额度。
        for aid in core.DELIBERATIVE:
            core.render_prompt(aid, "statement", low)
        model = SchedulerGatewayModel(gateway, "P3") if gateway else SchedulerGatewayModel.from_env("P3")
        before = model.gateway.usage()["calls"]
        registered = []
        for step in core.STEPS:
            low["config"]["protocol_step"] = step
            one = core.run_discussion(low, model=model)
            raw["artifacts"].update(one["artifacts"])
            raw["events"].extend(one["events"])
            raw["usage"] += one["usage"]
            low["budget_left"] -= one["usage"]
            low["artifacts"].update(one["artifacts"])
            minutes = one["artifacts"]["discussion_minutes"]["data"]
            if minutes.get("suspended"):
                return to_scheduler(ctx, raw, "blocked", [{"code": "E_GATE_UNSATISFIED", "message": "B 讨论挂起，请查看 guard_signals"}])
            if step == "statement":
                topic = minutes["issue"]["topic_id"]
                statements = [{**s, "topic_id": topic, "quote_ref": "discussion_minutes:" + s["id"]} for s in minutes["statements"]]
                # D 先登记，不在质询之前裁决。
                registered = detect_conflicts(statements)
                items = []
                for c in registered:
                    raw["events"].append({"type": "conflict.detected", "payload": {"id": c["conflict_id"], "agent_id": "conflict_review"}})
                    items.append({"conflict_id": c["conflict_id"], "topic_id": topic,
                                  "stances": [{"source_ref": s["quote_ref"]} for s in c["stances"]],
                                  "extensions": {"issue_id": minutes["issue"]["issue_id"]}})
                low["artifacts"]["conflict_register"] = make_artifact({"conflicts": registered, "items": items}, ctx.run_id, "P3", "conflict_review")
        minutes = raw["artifacts"]["discussion_minutes"]["data"]
        register = finalize_register(minutes, registered)
        for conflict in register["conflicts"]:
            raw["events"].append({"type": "conflict.resolved" if conflict["status"] == "resolved" else "guard.signal", "payload": {"id": conflict["conflict_id"], "agent_id": "conflict_review"}})
        output = to_scheduler(ctx, raw)
        from src.agents.agent_signals import build_signals, redact
        output.artifacts["conflict_register"] = make_artifact(redact(register), ctx.run_id, "P3", "conflict_review")
        output.artifacts["agent_signals"] = make_artifact(build_signals(minutes, register, ctx.run_id), ctx.run_id, "P3", "agents")
        return output
    except (core.AgentError, KeyError, TypeError) as exc:
        raw["usage"] = model.gateway.usage()["calls"] - before if model else 0
        return to_scheduler(ctx, raw, "blocked", [{"code": getattr(exc, "code", "E_SCHEMA_INVALID"), "message": str(exc)}])


def run(ctx, gateway=None):
    """P3 多轮宿主：保留逐轮产物，预算共用；只输出信号，由 Runtime 转移状态。"""
    if ctx.stage != "P3":
        return _run_round(ctx, gateway)
    from src.agents.core import load_config, require
    from src.agents.stage import remaining
    settings = load_config(ctx.config.get("agents", {}).get("agent_config_path"))["discussion"]
    options = ctx.config.get("agents", {})
    minimum = options.get("min_rounds", settings.get("min_rounds", 2))
    maximum = options.get("max_rounds", ctx.config.get("max_rounds", settings["max_rounds"]))
    require(type(minimum) is int and type(maximum) is int and 2 <= minimum <= maximum,
            "E_CONFIG", "多轮讨论要求 2 <= min_rounds <= max_rounds")
    history, events, guards, used, previous = [], [], [], 0, None
    available = remaining(ctx)
    for number in range(1, maximum + 1):
        current = copy.copy(ctx)
        current.round_index = number
        current.config = copy.deepcopy(ctx.config)
        current.config["max_llm_calls"] = max(0, available - used)
        current.config.setdefault("agents", {}).update(round=number, max_rounds=maximum)
        current.artifacts = {k: copy.deepcopy(v) for k, v in ctx.artifacts.items()
                             if k not in ("discussion_minutes", "guard_signals", "conflict_register", "agent_signals")}
        result = _run_round(current, gateway)
        used += result.budget_used
        events.extend(result.events)
        guards.extend(result.guard_signals)
        minutes = result.artifacts.get("discussion_minutes", {}).get("data", {})
        register = result.artifacts.get("conflict_register", {}).get("data", {})
        ballots = sorted((v["agent_id"], v["ballot"]) for v in minutes.get("votes", []))
        complete = (result.status == "ok" and len(ballots) == 4
                    and set(minutes.get("completed_steps", [])) == {"statement", "query", "vote"}
                    and not minutes.get("suspended"))
        unresolved = [c["conflict_id"] for c in register.get("conflicts", []) if c.get("status") != "resolved"]
        stable = previous is not None and ballots == previous
        converged = complete and number >= minimum and stable and not unresolved
        human = not complete or bool(register.get("escalated_ids")) or (number == maximum and not converged)
        signal = {"rounds_completed": number, "min_rounds": minimum, "max_rounds": maximum,
                  "complete": complete, "ballots_stable": stable, "unresolved_ids": unresolved,
                  "converged": converged, "requires_human": human,
                  "rule": "complete and rounds>=min_rounds and ballots_stable and no unresolved conflicts",
                  "handoff_gate": "G_P3_HUMAN" if human else None}
        history.append({"round": number, "artifacts": copy.deepcopy(result.artifacts), "signals": signal})
        result.artifacts["discussion_history"] = make_artifact({"rounds": history, "convergence": signal}, ctx.run_id, "P3", "agents")
        result.budget_used, result.events, result.guard_signals = used, events, guards
        if converged or human:
            return result
        previous = ballots
    return result
