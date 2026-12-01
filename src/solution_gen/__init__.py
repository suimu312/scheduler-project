import asyncio
from .generator import solution_gen_entry
from .comparison import calc_p4_metrics
from src.scheduler.context import StageResult, RunEvent, now_iso, make_artifact


def run(ctx) -> StageResult:
    all_events = []
    run_id = ctx.run_id
    stage = ctx.stage
    actor = "solution_gen"

    problem_data = ctx.artifact_data("problem_list")
    requirement = problem_data.get("requirement", "") or problem_data.get("summary", "")
    if not requirement:
        requirement = ctx.config.get("design_spec", {}).get("description", "")

    # 取不到需求直接返回失败
    if not requirement:
        all_events.append(RunEvent(
            event_id="",
            run_id=run_id,
            ts=now_iso(),
            stage=stage,
            event_type="p4.error_missing_requirement",
            actor=actor,
            payload_ref="上游无可用需求文本",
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

    # P4开始埋点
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

    # 调用生成逻辑
    loop = asyncio.new_event_loop()
    try:
        result_data, gen_events = loop.run_until_complete(solution_gen_entry(ctx, requirement))
        all_events.extend(gen_events)
    finally:
        loop.close()

    # 计算指标
    metrics = calc_p4_metrics(result_data)

    # P4结束埋点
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

    # ========== 修正：产物套统一信封 + 去掉StageResult的extensions（解决问题3、4） ==========
    solution_comparison_artifact = make_artifact(
        data=result_data.dict(),
        run_id=run_id,
        stage=stage,
        produced_by=actor,
        extensions={"metrics": metrics}  # 指标放到产物的extensions里，不是StageResult的
    )

    solutions_artifact = make_artifact(
        data=[p.dict() for p in result_data.plans],
        run_id=run_id,
        stage=stage,
        produced_by=actor
    )

    return StageResult(
        stage=stage,
        status="ok",
        artifacts={
            "solution_comparison": solution_comparison_artifact,
            "solutions": solutions_artifact
        },
        events=all_events,
        guard_signals=[],
        budget_used=1,
        errors=[]
    )
