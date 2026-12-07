
"""P4 方案生成的数据校验模块。"""
from __future__ import annotations

from typing import Any

STRATEGIES = {
    "SOL_A": ("by_module", "按模块分解"),
    "SOL_B": ("by_milestone", "按里程碑分解"),
    "SOL_C": ("by_risk", "按风险优先分解"),
}

REQUIRED_TASK_FIELDS = (
    "task_id", "title", "module", "owner_role", "estimate_days",
    "depends_on", "acceptance", "feature_refs",
)


class P4SchemaError(ValueError):
    """模型输出不符合 P4 数据契约。"""


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise P4SchemaError(f"{field} 必须是非空字符串")
    return value.strip()


def _string_list(value: Any, field: str, allow_empty=False) -> list[str]:
    if value is None and allow_empty:
        return []
    if not isinstance(value, list):
        raise P4SchemaError(f"{field} 必须是数组")

    result = []
    for i, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise P4SchemaError(f"{field}[{i}] 必须是非空字符串")
        result.append(item.strip())

    if not allow_empty and not result:
        raise P4SchemaError(f"{field} 不能为空")
    return result


def normalize_task(
    raw: dict[str, Any],
    solution_id: str,
    index: int,
    feature_ids: list[str],
) -> dict[str, Any]:

    if not isinstance(raw, dict):
        raise P4SchemaError(f"{solution_id} 第 {index} 张任务卡必须是 object")

    task_id = _text(raw.get("task_id"), "task_id")
    title = _text(raw.get("title"), "title")
    module = _text(raw.get("module") or raw.get("module_id"), "module")
    owner_role = _text(raw.get("owner_role"), "owner_role")

    try:
        estimate_days = float(raw.get("estimate_days"))
    except (TypeError, ValueError):
        raise P4SchemaError(f"{task_id}.estimate_days 必须是数字") from None

    if estimate_days <= 0:
        raise P4SchemaError(f"{task_id}.estimate_days 必须大于 0")

    depends_on = _string_list(
        raw.get("depends_on", []),
        "depends_on",
        allow_empty=True,
    )

    acceptance = raw.get("acceptance")
    if isinstance(acceptance, str):
        acceptance = [acceptance]

    acceptance = _string_list(acceptance, "acceptance")
    feature_refs = _string_list(raw.get("feature_refs"), "feature_refs")

    unknown = sorted(set(feature_refs) - set(feature_ids))
    if unknown:
        raise P4SchemaError(f"{task_id} 引用了未知功能：{unknown}")

    result = {
        "task_id": task_id,
        "title": title,
        "module": module,
        "module_id": str(raw.get("module_id") or module),
        "owner_role": owner_role,
        "estimate_days": estimate_days,
        "depends_on": depends_on,
        "acceptance": acceptance,
        "feature_refs": feature_refs,
        "source_refs": _string_list(
            raw.get("source_refs") or [
                f"solution_comparison:{fid}" for fid in feature_refs
            ],
            "source_refs",
        ),
        "deliverable": str(raw.get("deliverable") or f"src/{module}"),
    }

    if raw.get("kind"):
        result["kind"] = _text(raw["kind"], "kind")

    return result


def validate_task_graph(tasks: list[dict], solution_id: str) -> None:

    ids = [task["task_id"] for task in tasks]

    if len(ids) != len(set(ids)):
        raise P4SchemaError(f"{solution_id} 存在重复 task_id")

    known = set(ids)
    indegree = {tid: 0 for tid in ids}
    successors = {tid: [] for tid in ids}

    for task in tasks:
        tid = task["task_id"]

        for dep in task["depends_on"]:
            if dep not in known:
                raise P4SchemaError(f"{tid} 依赖不存在的任务 {dep}")

            if dep == tid:
                raise P4SchemaError(f"{tid} 不能依赖自身")

            indegree[tid] += 1
            successors[dep].append(tid)

    queue = [tid for tid in ids if indegree[tid] == 0]
    visited = 0

    while queue:
        current = queue.pop(0)
        visited += 1

        for nxt in successors[current]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)

    if visited != len(ids):
        raise P4SchemaError(f"{solution_id} 的任务依赖存在循环")


def normalize_solution(
    raw: dict[str, Any],
    solution_id: str,
    feature_ids: list[str],
) -> dict[str, Any]:

    if not isinstance(raw, dict):
        raise P4SchemaError(f"{solution_id} 必须是 object")

    strategy, label = STRATEGIES[solution_id]

    raw_tasks = raw.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise P4SchemaError(f"{solution_id}.tasks 必须是非空数组")

    tasks = [
        normalize_task(item, solution_id, i, feature_ids)
        for i, item in enumerate(raw_tasks, start=1)
    ]

    validate_task_graph(tasks, solution_id)

    covered = {
        fid
        for task in tasks
        for fid in task["feature_refs"]
    }

    missing = sorted(set(feature_ids) - covered)
    if missing:
        raise P4SchemaError(f"{solution_id} 未覆盖功能：{missing}")

    return {
        "solution_id": solution_id,
        "strategy": strategy,
        "label": label,
        "feature_ids": list(feature_ids),
        "summary": str(
            raw.get("summary") or raw.get("description") or label
        ).strip(),
        "tasks": tasks,
    }


def solution_summary(solution: dict) -> dict:
    return {
        "solution_id": solution["solution_id"],
        "strategy": solution["strategy"],
        "label": solution["label"],
        "feature_ids": list(solution["feature_ids"]),
        "task_count": len(solution["tasks"]),
    }
