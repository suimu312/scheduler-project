from .generator import solution_gen_entry
from .comparison import calc_p4_metrics
import asyncio
from src.scheduler.context import StageResult, RunEvent, now_iso


def run(ctx) -> StageResult:
    requirement: str = ctx.requirement
    all_events = []

    # P4开始事件
    all_events.append(RunEvent(
        event_id="",
        run_id=ctx.run_id,
        ts=now_iso(),
        stage=ctx.stage,
        event_type="p4.start",
        actor="solution_gen",
        payload_ref=f"requirement_len:{len(requirement)}",
        budget_used=0
    ))

    loop = asyncio.new_event_loop()
    try:
        result_data, gen_events = loop.run_until_complete(solution_gen_entry(ctx))
        all_events.extend(gen_events)
    finally:
        loop.close()

    # 计算指标
    metrics = calc_p4_metrics(result_data)

    # P4结束事件
    all_events.append(RunEvent(
        event_id="",
        run_id=ctx.run_id,
        ts=now_iso(),
        stage=ctx.stage,
        event_type="p4.end",
        actor="solution_gen",
        payload_ref=f"total_tasks:{metrics['p4_total_task_count']},types:{metrics['p4_task_type_count']}",
        budget_used=1
    ))

    return StageResult(
        stage=ctx.stage,
        status="ok",
        artifacts={
            "solution_comparison": result_data,
            "solutions": result_data.plans
        },
        events=all_events,
        budget_used=1,
        guard_signals=[],
        extensions={"metrics": metrics}
    )
