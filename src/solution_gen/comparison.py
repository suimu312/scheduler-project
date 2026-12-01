from .models import SolutionResult


def validate_compare_table(res: SolutionResult) -> bool:
    """校验对比表维度是否齐全，原有逻辑保留"""
    required_dims = ["实现难度", "成本", "风险", "交付周期", "推荐优先级"]
    got_dims = [row.dim for row in res.compare_table]
    return set(required_dims) == set(got_dims)


def calc_p4_metrics(result: SolutionResult) -> dict:
    """计算P4核心观测指标，适配多类型任务"""
    plan_count = len(result.plans) if result.plans else 0
    dim_count = len(result.compare_table) if result.compare_table else 0

    all_tasks = []
    task_type_set = set()
    for plan in result.plans:
        tasks = getattr(plan, "tasks", None) or []
        all_tasks.extend(tasks)
        for t in tasks:
            task_type_set.add(getattr(t, "type", ""))

    total_task_count = len(all_tasks)
    total_days = sum(
        getattr(t, "estimate_days", 0) or 0
        for t in all_tasks
    )

    return {
        "p4_total_plan_count": plan_count,
        "p4_compare_dim_count": dim_count,
        "p4_total_task_count": total_task_count,
        "p4_task_type_count": len(task_type_set),
        "p4_avg_task_days": round(total_days / total_task_count, 2) if total_task_count else 0,
        "p4_llm_call_count": 1,
    }
