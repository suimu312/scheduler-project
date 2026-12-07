"""P4 方案生成模块对外入口。

A 的 scheduler 通过同步 run(ctx) 调用本模块。
模块内部复用 generator.solution_gen_entry，并把结果包装成统一 StageResult。
"""
from __future__ import annotations

import asyncio
from typing import Any

from src.scheduler.context import RunEvent, StageResult, make_artifact, now_iso

from .comparison import calc_p4_metrics, validate_solution_comparison
from .generator import P4GenerationError, solution_gen_entry

PRODUCER = "solution_gen"


def _event(ctx: Any, event_type: str, payload_ref: str = "", detail: dict[str, Any] | None = None) -> RunEvent:
    return RunEvent(
        event_id="",
        run_id=str(getattr(ctx, "run_id", "R0001")),
        ts=now_iso(),
        stage=str(getattr(ctx, "stage", "P4")),
        event_type=event_type,
        actor=PRODUCER,
        payload_ref=payload_ref,
        budget_used=0,
        detail=detail or {},
    )


def _failure(ctx: Any, code: str, message: str, *, events: list[RunEvent] | None = None) -> StageResult:
    current_events = list(events or [])
    current_events.append(_event(
        ctx,
        "p4.error_generation",
        payload_ref=code,
        detail={"error": message[:1000]},
    ))
    return StageResult(
        stage=str(getattr(ctx, "stage", "P4")),
        status="failed",
        artifacts={},
        events=current_events,
        guard_signals=[],
        budget_used=0,
        errors=[{"code": code, "message": message}],
    )


def run(ctx: Any) -> StageResult:
    """同步工作流入口：run(ctx) -> StageResult。

    StageContext.ask 是同步网关调用；generator 的 async 入口目前没有异步 I/O，
    因此在 scheduler 的同步调用链中用 asyncio.run 适配即可。
    """
    run_id = str(getattr(ctx, "run_id", "R0001"))
    stage = str(getattr(ctx, "stage", "P4"))
    if stage != "P4":
        return _failure(ctx, "E_SCHEMA_INVALID", f"solution_gen 只能处理 P4，实际 stage={stage}")

    try:
        # generator 负责 P4.start / 生成过程事件 / P4.end。
        result_data, events = asyncio.run(solution_gen_entry(ctx))

        if not isinstance(result_data, dict):
            raise P4GenerationError("solution_gen_entry 必须返回 dict")

        comparison = result_data.get("solution_comparison")
        solutions_data = result_data.get("solutions")
        if not isinstance(comparison, dict):
            raise P4GenerationError("缺少 solution_comparison object")
        if not isinstance(solutions_data, dict):
            raise P4GenerationError("缺少 solutions object")

        # 在交给 D / E 前，先按 main 分支的数据契约做一次完整校验。
        validate_solution_comparison(
            comparison,
            solutions_data,
            require_tasks=True,
        )
        metrics = calc_p4_metrics(result_data)
        llm_calls = int(result_data.get("llm_calls", metrics.get("p4_llm_call_count", 0)) or 0)

        comparison_artifact = make_artifact(
            data=comparison,
            run_id=run_id,
            stage=stage,
            produced_by=PRODUCER,
            extensions={"metrics": metrics, "llm_calls": llm_calls},
        )
        solutions_artifact = make_artifact(
            data=solutions_data,
            run_id=run_id,
            stage=stage,
            produced_by=PRODUCER,
            extensions={"metrics": {
                "solution_count": metrics.get("p4_total_plan_count", 0),
                "task_count": metrics.get("p4_total_task_count", 0),
            }},
        )

        events = list(events or [])

        return StageResult(
            stage=stage,
            status="ok",
            artifacts={
                "solution_comparison": comparison_artifact,
                "solutions": solutions_artifact,
            },
            events=events,
            guard_signals=[],
            budget_used=llm_calls,
            errors=[],
        )

    except P4GenerationError as exc:
        message = str(exc)
        code = "E_ARTIFACT_MISSING" if "缺少可用功能清单" in message else "E_SCHEMA_INVALID"
        return _failure(ctx, code, message)
    except RuntimeError as exc:
        # ctx.ask 未注入网关 / 模型不可用等运行时错误。
        return _failure(ctx, "E_AGENT_UNAVAILABLE", str(exc))
    except Exception as exc:  # 让调度器拿到统一失败信封，而不是裸异常
        return _failure(ctx, "E_SCHEMA_INVALID", f"{type(exc).__name__}: {exc}")


__all__ = ["run"]
