
"""P4 方案生成的数据模型与结构校验。

只使用 Python 标准库，不依赖 Pydantic。
输出与 main 分支 P4 产物格式对齐：
- solution_comparison：功能清单、方案摘要、比选行、采纳结果
- solutions：三套完整方案及任务列表
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


STRATEGY_LABELS = {
    "by_module": "按模块分解",
    "by_milestone": "按里程碑分解",
    "by_risk": "按风险优先分解",
}

EXPECTED_SOLUTION_IDS = ("SOL_A", "SOL_B", "SOL_C")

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


class P4SchemaError(ValueError):
    """P4 模型输出不符合工作流数据契约。"""


def _text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise P4SchemaError(f"{field_name} 必须是非空字符串")
    return value.strip()


def _string_list(
    value: Any,
    field_name: str,
    allow_empty: bool = False,
) -> list[str]:
    if not isinstance(value, list):
        raise P4SchemaError(f"{field_name} 必须是数组")

    result = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise P4SchemaError(
                f"{field_name}[{index}] 必须是非空字符串"
            )
        result.append(item.strip())

    if not allow_empty and not result:
        raise P4SchemaError(f"{field_name} 不能为空")

    return result


@dataclass
class TaskItem:
    """与 scheduler.taskgraph 的八项必填字段保持一致。"""

    task_id: str
    title: str
    module: str
    owner_role: str
    estimate_days: float
    depends_on: list[str]
    acceptance: list[str]
    feature_refs: list[str]

    module_id: str = ""
    source_refs: list[str] = field(default_factory=list)
    deliverable: str = ""
    kind: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TaskItem":
        if not isinstance(raw, dict):
            raise P4SchemaError("task 必须是 object")

        for key in REQUIRED_TASK_FIELDS:
            if key not in raw:
                raise P4SchemaError(f"task 缺少必填字段：{key}")

        try:
            estimate_days = float(raw["estimate_days"])
        except (TypeError, ValueError):
            raise P4SchemaError(
                "task.estimate_days 必须是数字"
            ) from None

        if estimate_days <= 0:
            raise P4SchemaError(
                "task.estimate_days 必须大于 0"
            )

        depends_on = _string_list(
            raw["depends_on"],
            "task.depends_on",
            allow_empty=True,
        )

        acceptance = _string_list(
            raw["acceptance"],
            "task.acceptance",
        )

        feature_refs = _string_list(
            raw["feature_refs"],
            "task.feature_refs",
        )

        return cls(
            task_id=_text(raw["task_id"], "task.task_id"),
            title=_text(raw["title"], "task.title"),
            module=_text(raw["module"], "task.module"),
            owner_role=_text(
                raw["owner_role"],
                "task.owner_role",
            ),
            estimate_days=estimate_days,
            depends_on=depends_on,
            acceptance=acceptance,
            feature_refs=feature_refs,
            module_id=str(
                raw.get("module_id") or raw["module"]
            ).strip(),
            source_refs=_string_list(
                raw.get("source_refs", []),
                "task.source_refs",
                allow_empty=True,
            ),
            deliverable=str(
                raw.get("deliverable") or ""
            ).strip(),
            kind=str(raw.get("kind") or "").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)

        # 可选字段为空时不输出。
        for key in (
            "module_id",
            "source_refs",
            "deliverable",
            "kind",
        ):
            if not data.get(key):
                data.pop(key, None)

        return data


def _validate_task_graph(
    tasks: list[TaskItem],
    solution_id: str,
) -> None:
    """检查任务 ID、依赖存在性和依赖环。"""

    ids = [task.task_id for task in tasks]

    if len(ids) != len(set(ids)):
        raise P4SchemaError(
            f"{solution_id} 中 task_id 不能重复"
        )

    known = set(ids)

    for task in tasks:
        for dep in task.depends_on:
            if dep not in known:
                raise P4SchemaError(
                    f"{solution_id}.{task.task_id} "
                    f"依赖了不存在的任务 {dep}"
                )

            if dep == task.task_id:
                raise P4SchemaError(
                    f"{solution_id}.{task.task_id} 不能依赖自身"
                )

    # Kahn 拓扑检查，确保任务依赖无环。
    indegree = {task_id: 0 for task_id in ids}
    successors = {task_id: [] for task_id in ids}

    for task in tasks:
        for dep in task.depends_on:
            indegree[task.task_id] += 1
            successors[dep].append(task.task_id)

    queue = [
        task_id
        for task_id in ids
        if indegree[task_id] == 0
    ]

    visited = 0

    while queue:
        current = queue.pop(0)
        visited += 1

        for nxt in successors[current]:
            indegree[nxt] -= 1

            if indegree[nxt] == 0:
                queue.append(nxt)

    if visited != len(ids):
        raise P4SchemaError(
            f"{solution_id} 的任务依赖存在环"
        )


@dataclass
class Solution:
    solution_id: str
    strategy: str
    label: str
    feature_ids: list[str]
    tasks: list[TaskItem]
    summary: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Solution":
        if not isinstance(raw, dict):
            raise P4SchemaError("solution 必须是 object")

        solution_id = _text(
            raw.get("solution_id"),
            "solution.solution_id",
        )

        strategy = _text(
            raw.get("strategy"),
            "solution.strategy",
        )

        if strategy not in STRATEGY_LABELS:
            raise P4SchemaError(
                f"solution.strategy={strategy!r} 不合法"
            )

        label = _text(
            raw.get("label") or STRATEGY_LABELS[strategy],
            "solution.label",
        )

        feature_ids = _string_list(
            raw.get("feature_ids"),
            "solution.feature_ids",
        )

        raw_tasks = raw.get("tasks")

        if not isinstance(raw_tasks, list) or not raw_tasks:
            raise P4SchemaError(
                f"{solution_id}.tasks 必须是非空数组"
            )

        tasks = [
            TaskItem.from_dict(item)
            for item in raw_tasks
        ]

        _validate_task_graph(tasks, solution_id)

        return cls(
            solution_id=solution_id,
            strategy=strategy,
            label=label,
            feature_ids=feature_ids,
            tasks=tasks,
            summary=str(raw.get("summary") or "").strip(),
        )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "solution_id": self.solution_id,
            "strategy": self.strategy,
            "label": self.label,
            "feature_ids": list(self.feature_ids),
            "tasks": [
                task.to_dict()
                for task in self.tasks
            ],
        }

        if self.summary:
            result["summary"] = self.summary

        return result

    def summary_dict(self) -> dict[str, Any]:
        return {
            "solution_id": self.solution_id,
            "strategy": self.strategy,
            "label": self.label,
            "feature_ids": list(self.feature_ids),
            "task_count": len(self.tasks),
        }


@dataclass
class ComparisonRow:
    feature_id: str
    options: dict[str, dict[str, Any]]
    adopted: dict[str, Any]
    source_refs: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ComparisonRow":
        if not isinstance(raw, dict):
            raise P4SchemaError(
                "comparison row 必须是 object"
            )

        feature_id = _text(
            raw.get("feature_id"),
            "row.feature_id",
        )

        options = raw.get("options")

        if not isinstance(options, dict):
            raise P4SchemaError(
                f"{feature_id}.options 必须是 object"
            )

        adopted = raw.get("adopted")

        if not isinstance(adopted, dict):
            raise P4SchemaError(
                f"{feature_id}.adopted 必须是 object"
            )

        adopted_solution = _text(
            adopted.get("solution_id"),
            f"{feature_id}.adopted.solution_id",
        )

        implementation_from = _text(
            adopted.get("implementation_from", adopted_solution),
            f"{feature_id}.adopted.implementation_from",
        )

        rationale = _text(
            adopted.get("rationale"),
            f"{feature_id}.adopted.rationale",
        )

        normalized_options = {}

        for sid, option in options.items():
            if not isinstance(option, dict):
                raise P4SchemaError(
                    f"{feature_id}.options.{sid} 必须是 object"
                )

            description = _text(
                option.get("description"),
                f"{feature_id}.options.{sid}.description",
            )

            risk = _text(
                option.get("risk"),
                f"{feature_id}.options.{sid}.risk",
            )

            try:
                cost = float(option.get("cost_estimate"))
            except (TypeError, ValueError):
                raise P4SchemaError(
                    f"{feature_id}.options.{sid}.cost_estimate 必须是数字"
                ) from None

            if cost <= 0:
                raise P4SchemaError(
                    f"{feature_id}.options.{sid}.cost_estimate 必须大于 0"
                )

            normalized_options[str(sid)] = {
                **option,
                "description": description,
                "cost_estimate": cost,
                "risk": risk,
            }

        return cls(
            feature_id=feature_id,
            options=normalized_options,
            adopted={
                "solution_id": adopted_solution,
                "implementation_from": implementation_from,
                "rationale": rationale,
            },
            source_refs=_string_list(
                raw.get("source_refs", []),
                f"{feature_id}.source_refs",
                allow_empty=True,
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "feature_id": self.feature_id,
            "options": self.options,
            "adopted": self.adopted,
            "source_refs": list(self.source_refs),
        }


@dataclass
class SolutionResult:
    feature_items: list[dict[str, Any]]
    solutions: list[Solution]
    rows: list[ComparisonRow]
    shared_constraints: list[str]
    adopted_ref: str = "baseline_decision"

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SolutionResult":
        if not isinstance(raw, dict):
            raise P4SchemaError(
                "模型返回的 P4 结果必须是 JSON object"
            )

        # 1. 功能清单。
        raw_features = raw.get("feature_items")

        if not isinstance(raw_features, list) or not raw_features:
            raise P4SchemaError(
                "feature_items 必须是非空数组"
            )

        feature_items = []

        for item in raw_features:
            if not isinstance(item, dict):
                raise P4SchemaError(
                    "feature_items 中每项必须是 object"
                )

            fid = _text(
                item.get("feature_id") or item.get("id"),
                "feature_item.feature_id",
            )

            feature_items.append({
                "feature_id": fid,
                "source_ref": str(
                    item.get("source_ref") or ""
                ).strip(),
            })

        feature_ids = [
            item["feature_id"]
            for item in feature_items
        ]

        if len(feature_ids) != len(set(feature_ids)):
            raise P4SchemaError(
                "feature_items 中 feature_id 不能重复"
            )

        # 2. 三套方案。
        raw_solutions = raw.get("solutions")

        if not isinstance(raw_solutions, list) or len(raw_solutions) != 3:
            raise P4SchemaError(
                "solutions 必须恰好包含三套方案"
            )

        solutions = [
            Solution.from_dict(item)
            for item in raw_solutions
        ]

        actual_ids = [
            solution.solution_id
            for solution in solutions
        ]

        if tuple(actual_ids) != EXPECTED_SOLUTION_IDS:
            raise P4SchemaError(
                "三套方案必须按顺序使用 SOL_A、SOL_B、SOL_C"
            )

        strategies = {
            solution.strategy
            for solution in solutions
        }

        if strategies != set(STRATEGY_LABELS):
            raise P4SchemaError(
                "三套方案必须分别采用 "
                "by_module、by_milestone、by_risk"
            )

        for solution in solutions:
            if solution.feature_ids != feature_ids:
                raise P4SchemaError(
                    f"{solution.solution_id}.feature_ids "
                    "必须与 feature_items 完全一致"
                )

            covered = {
                ref
                for task in solution.tasks
                for ref in task.feature_refs
            }

            unknown = covered - set(feature_ids)
            missing = set(feature_ids) - covered

            if unknown:
                raise P4SchemaError(
                    f"{solution.solution_id} 引用了未知功能：{sorted(unknown)}"
                )

            if missing:
                raise P4SchemaError(
                    f"{solution.solution_id} 存在未覆盖功能：{sorted(missing)}"
                )

        # 3. 逐功能比选表。
        raw_rows = raw.get("rows")

        if not isinstance(raw_rows, list):
            raise P4SchemaError("rows 必须是数组")

        rows = [
            ComparisonRow.from_dict(item)
            for item in raw_rows
        ]

        row_ids = [
            row.feature_id
            for row in rows
        ]

        if row_ids != feature_ids:
            raise P4SchemaError(
                "rows 必须按 feature_items 顺序覆盖全部功能"
            )

        expected = set(EXPECTED_SOLUTION_IDS)

        for row in rows:
            if set(row.options) != expected:
                raise P4SchemaError(
                    f"{row.feature_id}.options "
                    "必须同时包含 SOL_A、SOL_B、SOL_C"
                )

            if row.adopted["solution_id"] not in expected:
                raise P4SchemaError(
                    f"{row.feature_id}.adopted.solution_id 无效"
                )

            if row.adopted["implementation_from"] not in expected:
                raise P4SchemaError(
                    f"{row.feature_id}.adopted.implementation_from 无效"
                )

        shared_constraints = _string_list(
            raw.get("shared_constraints", []),
            "shared_constraints",
            allow_empty=True,
        )

        return cls(
            feature_items=feature_items,
            solutions=solutions,
            rows=rows,
            shared_constraints=shared_constraints,
            adopted_ref=str(
                raw.get("adopted_ref") or "baseline_decision"
            ),
        )

    def comparison_data(self) -> dict[str, Any]:
        """生成 main 分支要求的 solution_comparison.data。"""

        decisions = [
            {
                "feature_id": row.feature_id,
                "solution_id": row.adopted["solution_id"],
                "implementation_from": row.adopted["implementation_from"],
                "rationale": row.adopted["rationale"],
            }
            for row in self.rows
        ]

        return {
            "feature_items": self.feature_items,
            "solutions": [
                solution.summary_dict()
                for solution in self.solutions
            ],
            "rows": [
                row.to_dict()
                for row in self.rows
            ],
            "adopted_ref": self.adopted_ref,
            "shared_constraints": self.shared_constraints,
            "adopted": {
                "feature_ids": [
                    item["feature_id"]
                    for item in self.feature_items
                ],
                "decisions": decisions,
            },
        }

    def solutions_data(self) -> dict[str, Any]:
        """生成 main 分支要求的 solutions.data。"""

        return {
            "solutions": [
                solution.to_dict()
                for solution in self.solutions
            ],
            "strategy_count": len(self.solutions),
        }
