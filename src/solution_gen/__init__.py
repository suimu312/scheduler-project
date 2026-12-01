import asyncio
from .generator import solution_gen_entry
from .comparison import calc_p4_metrics
from src.scheduler.context import StageResult, RunEvent, now_iso


def run(ctx) -> StageResult:
    all_events = []
    run_id = ctx.run_id
    stage = ctx.stage
    actor = "solution_gen"

    # ========== 1. 从上游产物取需求（适配main分支接口） ==========
    discussion_data = ctx.artifact_data("discussion_minutes")
    requirement = discussion_data.get("requirement", "") or discussion_data.get("summary", "")

    # 取不到需求直接返回失败，不往下走
    if not requirement:
        all_events.append(RunEvent(
            event_id="",
            run_id=run_id,
            ts=now_iso(),
            stage=stage,
            event_type="p4.error_missing_requirement",
            actor=actor,
            payload_ref="上游discussion_minutes无需求文本",
            budget_used=0
        ))
        return StageResult(
            stage=stage,
            status="failed",
            artifacts={},
            events=all_events,
            guard_signals=[],
            budget_used=0,
            errors=[{"code": "E_ARTIFACT_MISSING", "msg": "缺少上游需求文本"}]
        )

    # ========== 2. P4开始埋点 ==========
    all_events.append(RunEvent(
        event_id="",
        run_id=run_id,
        ts=now_iso(),
        stage=stage,
        event_type="p4.start",
        actor=actor,
        payload_ref=f"requirement_len:{len(requirement)}",
        budget_used=0
    ))

    # ========== 3. 调用生成逻辑（原有异步逻辑保留） ==========
    loop = asyncio.new_event_loop()
    try:
        result_data, gen_events = loop.run_until_complete(solution_gen_entry(ctx, requirement))
        all_events.extend(gen_events)
    finally:
        loop.close()

    # ========== 4. 计算指标 ==========
    metrics = calc_p4_metrics(result_data)

    # ========== 5. P4结束埋点 ==========
    all_events.append(RunEvent(
        event_id="",
        run_id=run_id,
        ts=now_iso(),
        stage=stage,
        event_type="p4.end",
        actor=actor,
        payload_ref=f"plans:{len(result_data.plans)},tasks:{metrics['p4_total_task_count']}",
        budget_used=1
    ))

    # ========== 6. 标准返回（对齐main分支StageResult） ==========
    return StageResult(
        stage=stage,
        status="ok",
        artifacts={
            "solution_comparison": result_data,
            "solutions": result_data.plans
        },
        events=all_events,
        guard_signals=[],
        budget_used=1,
        errors=[],
        extensions={"metrics": metrics}
    )
