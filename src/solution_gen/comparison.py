"""P4 方案比选与观测指标。

本模块只校验和汇总 C 生成的候选方案，不承担 P5 正式评审或最终决策。
输入结构与当前 main 分支的 solution_comparison / solutions 产物对齐。
"""
from __future__ import annotations

from typing import Any

EXPECTED_SOLUTIONS = {
    "SOL_A": "by_module",
    "SOL_B": "by_milestone",
    "SOL_C": "by_risk",
}
REQUIRED_TASK_FIELDS = (
    "task_id",
    "title",
    "module",
    "owner_role",
    "estimate_days",
    "depends_on",
    "acceptance",
    "feature_refs",
)


class P4ComparisonError(ValueError):
    """P4 方案比较数据不符合约定。"""


def _as_dict(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise P4ComparisonError(f"{field} 必须是 object")
    return value


def _as_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        raise P4ComparisonError(f"{field} 必须是数组")
    return value


def _non_empty_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise P4ComparisonError(f"{field} 必须是非空字符串")
    return value.strip()


def _unwrap_comparison(value: dict[str, Any]) -> dict[str, Any]:
    """兼容直接传 comparison 或传完整 P4 result_data 两种调用方式。"""
    if isinstance(value.get("solution_comparison"), dict):
        return value["solution_comparison"]
    return value


def validate_solution_comparison(
    comparison: dict[str, Any],
    solutions_data: dict[str, Any] | None = None,
    *,
    require_tasks: bool = True,
) -> bool:
    """校验 P4 比选表：三套方案、功能覆盖、逐功能选项及采纳依据。

    Args:
        comparison: solution_comparison.data，或包含该字段的完整 P4 结果。
        solutions_data: 可选的 solutions.data，用于校验三套完整方案。
        require_tasks: 是否要求 comparison 顶层携带供 P5/P6 使用的任务卡。
    """
    comparison = _unwrap_comparison(_as_dict(comparison, "solution_comparison"))

    feature_items = _as_list(comparison.get("feature_items"), "feature_items")
    if not feature_items:
        raise P4ComparisonError("feature_items 不能为空")

    feature_ids: list[str] = []
    for index, item in enumerate(feature_items):
        item = _as_dict(item, f"feature_items[{index}]")
        feature_ids.append(
            _non_empty_text(
                item.get("feature_id"),
                f"feature_items[{index}].feature_id",
            )
        )
    if len(feature_ids) != len(set(feature_ids)):
        raise P4ComparisonError("feature_items.feature_id 不能重复")

    summaries = _as_list(comparison.get("solutions"), "solutions")
    if len(summaries) != 3:
        raise P4ComparisonError("solution_comparison.solutions 必须恰好有三套方案")

    summary_by_id: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(summaries):
        item = _as_dict(item, f"solutions[{index}]")
        sid = _non_empty_text(item.get("solution_id"), f"solutions[{index}].solution_id")
        if sid in summary_by_id:
            raise P4ComparisonError(f"方案编号重复：{sid}")
        summary_by_id[sid] = item
    
    if set(summary_by_id) != set(EXPECTED_SOLUTIONS):
        raise P4ComparisonError(
            "三套方案必须是 SOL_A（按模块）、SOL_B（按里程碑）、SOL_C（按风险优先）"
        )
    for sid, strategy in EXPECTED_SOLUTIONS.items():
        if summary_by_id[sid].get("strategy") != strategy:
            raise P4ComparisonError(f"{sid}.strategy 必须为 {strategy}")

    rows = _as_list(comparison.get("rows"), "rows")
    row_ids: list[str] = []
    for index, raw_row in enumerate(rows):
        row = _as_dict(raw_row, f"rows[{index}]")
        fid = _non_empty_text(row.get("feature_id"), f"rows[{index}].feature_id")
        row_ids.append(fid)

        options = _as_dict(row.get("options"), f"rows[{index}].options")
        if set(options) != set(EXPECTED_SOLUTIONS):
            raise P4ComparisonError(
                f"功能 {fid} 的 options 必须同时包含 SOL_A、SOL_B、SOL_C"
            )
        for sid, option_value in options.items():
            option = _as_dict(option_value, f"rows[{index}].options.{sid}")
            _non_empty_text(option.get("description"), f"{fid}.{sid}.description")
            _non_empty_text(option.get("risk"), f"{fid}.{sid}.risk")
            try:
                cost = float(option.get("cost_estimate"))
            except (TypeError, ValueError):
                raise P4ComparisonError(
                    f"{fid}.{sid}.cost_estimate 必须是数字"
                ) from None
            if cost <= 0:
                raise P4ComparisonError(f"{fid}.{sid}.cost_estimate 必须大于 0")
        
        adopted = _as_dict(row.get("adopted"), f"rows[{index}].adopted")
        adopted_sid = _non_empty_text(
            adopted.get("solution_id"), f"{fid}.adopted.solution_id"
        )
        implementation_sid = _non_empty_text(
            adopted.get("implementation_from", adopted_sid),
            f"{fid}.adopted.implementation_from",
        )
        _non_empty_text(adopted.get("rationale"), f"{fid}.adopted.rationale")
        if adopted_sid not in EXPECTED_SOLUTIONS:
            raise P4ComparisonError(f"{fid} 采纳了未知方案：{adopted_sid}")
        if implementation_sid not in EXPECTED_SOLUTIONS:
            raise P4ComparisonError(f"{fid} 实现来源是未知方案：{implementation_sid}")

    if row_ids != feature_ids:
        raise P4ComparisonError("rows 必须按顺序覆盖 feature_items 中的全部功能")

    baseline_id = comparison.get("baseline_solution_id")
    if baseline_id is not None and baseline_id not in EXPECTED_SOLUTIONS:
        raise P4ComparisonError("baseline_solution_id 必须是 SOL_A / SOL_B / SOL_C")

    # solution_comparison.tasks 是 P5/P6 当前读取的候选任务卡入口。
    if require_tasks:
        tasks = _as_list(comparison.get("tasks"), "solution_comparison.tasks")
        if not tasks:
            raise P4ComparisonError(
                "solution_comparison.tasks 不能为空（P5/P6 需要读取任务卡）"
            )
        task_ids: set[str] = set()
        for index, raw_task in enumerate(tasks):
            task = _as_dict(raw_task, f"tasks[{index}]")
            for field in REQUIRED_TASK_FIELDS:
                if field not in task:
                    raise P4ComparisonError(f"tasks[{index}] 缺少字段 {field}")
            tid = _non_empty_text(task.get("task_id"), f"tasks[{index}].task_id")
            if tid in task_ids:
                raise P4ComparisonError(f"任务编号重复：{tid}")
            task_ids.add(tid)
            try:
                days = float(task.get("estimate_days"))
            except (TypeError, ValueError):
                raise P4ComparisonError(f"{tid}.estimate_days 必须是数字") from None
            if days <= 0:
                raise P4ComparisonError(f"{tid}.estimate_days 必须大于 0")
            if not isinstance(task.get("depends_on"), list):
                raise P4ComparisonError(f"{tid}.depends_on 必须是数组")
            if not task.get("acceptance") or not task.get("feature_refs"):
                raise P4ComparisonError(f"{tid} 必须有 acceptance 和 feature_refs")

        for task in tasks:
            tid = task["task_id"]
            for dep in task["depends_on"]:
                if dep not in task_ids:
                    raise P4ComparisonError(f"{tid} 依赖不存在的任务 {dep}")
                if dep == tid:
                    raise P4ComparisonError(f"{tid} 不能依赖自身")

    # 如果同时提供完整 solutions.data，验证三套完整任务方案均存在。
    if solutions_data is not None:
        full = _as_dict(solutions_data, "solutions_data")
        full_solutions = _as_list(full.get("solutions"), "solutions_data.solutions")
        full_ids = {
            _non_empty_text(item.get("solution_id"), "solutions_data.solution_id")
            for item in full_solutions
            if isinstance(item, dict)
        }
        if full_ids != set(EXPECTED_SOLUTIONS) or len(full_solutions) != 3:
            raise P4ComparisonError("solutions.data 必须包含三套完整方案")
        for item in full_solutions:
            if not isinstance(item, dict) or not isinstance(item.get("tasks"), list) or not item["tasks"]:
                raise P4ComparisonError("每套完整方案都必须包含非空 tasks")

    return True

def validate_compare_table(result: dict[str, Any]) -> bool:
    """兼容旧入口名称；新版实际校验 solution_comparison 结构。"""
    return validate_solution_comparison(result)


def calc_p4_metrics(result_data: dict[str, Any]) -> dict[str, Any]:
    """计算 P4 观测指标；接受 solution_gen_entry 返回的完整 result_data。"""
    if not isinstance(result_data, dict):
        raise P4ComparisonError("P4 result_data 必须是 object")

    comparison = result_data.get("solution_comparison") or result_data
    comparison = comparison if isinstance(comparison, dict) else {}

    full_data = result_data.get("solutions") or {}
    full_solutions = full_data.get("solutions", []) if isinstance(full_data, dict) else []
    if not isinstance(full_solutions, list):
        full_solutions = []

    all_tasks: list[dict[str, Any]] = []
    for solution in full_solutions:
        if isinstance(solution, dict) and isinstance(solution.get("tasks"), list):
            all_tasks.extend(task for task in solution["tasks"] if isinstance(task, dict))

    if not all_tasks:
        fallback = comparison.get("tasks", [])
        if isinstance(fallback, list):
            all_tasks = [task for task in fallback if isinstance(task, dict)]

    task_kinds = {
        str(task.get("kind") or "").strip()
        for task in all_tasks
        if str(task.get("kind") or "").strip()
    }
    total_days = sum(float(task.get("estimate_days") or 0) for task in all_tasks)
    existing = result_data.get("metrics") if isinstance(result_data.get("metrics"), dict) else {}

    return {
        "p4_total_plan_count": len(full_solutions) or len(comparison.get("solutions") or []),
        "p4_compare_dim_count": len(comparison.get("rows") or []),
        "p4_total_task_count": len(all_tasks),
        "p4_task_type_count": len(task_kinds),
        "p4_avg_task_days": round(total_days / len(all_tasks), 2) if all_tasks else 0,
        "p4_llm_call_count": int(result_data.get("llm_calls", existing.get("p4_llm_call_count", 0)) or 0),
        "p4_baseline_solution_id": comparison.get("baseline_solution_id", ""),
    }
