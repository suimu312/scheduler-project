"""扩展任务分解（不改原 decomposer.py）。

原 decomposer 按需求关键词只能分出 dev/qa/reviewer 三种角色，任务粒度也粗。
这里做两件事：

1. 规格里带 execution_plan 时，按它精确构造任务（演示多智能体并行波次用）；
2. 没有 execution_plan 时，按需求文本推断唯一角色，生成一条可跑的兜底链。

两种来源最后都走原 validate_tasks 做确定性校验（uid 唯一、依赖存在、
不成环、spec_ref 可追溯），不合格就明确报错。
"""

from __future__ import annotations

import os
import sys
from typing import Any

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contracts import TaskEnvelope  # noqa: E402
from decomposer import (  # noqa: E402
    decompose, prepare_delivery_tasks, spec_ref_for, validate_tasks,
    _files_in, _llm_tasks, _main_text,
)
from runtime_contract import ensure_supported_runtime  # noqa: E402

# 最近一次分解的真实来源，供页面/事件流如实标注；和 decompose_detail 的 source 语义一致
LAST_SOURCE = "rule"
LAST_REASON = ""

# 按优先级匹配唯一角色：先命中者为该文件指定角色，避免一个需求被拆成多个错位任务
ROLE_PRIORITY: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("analyst", ("需求分析", "需求规格", "梳理需求", "analysis"), "analysis.md"),
    ("architect", ("架构", "模块划分", "接口约定", "architecture"), "architecture.md"),
    ("reviewer", ("说明文档", "使用说明", "评审", "readme"), "README.md"),
    ("delivery", ("交付", "输出清单", "复验", "部署", "delivery"), "DELIVERY.md"),
    ("test-engineer", ("测试", "验收", "test", "pytest", "unittest"), "test_impl.py"),
    ("coder", ("实现", "编码", "核心", "todo"), "todo.py"),
)


def _spec_ref(text: str, spec_id: str, index: int) -> str:
    return spec_ref_for(_main_text(text), spec_id, index)


def _infer_task(raw: Any, spec_id: str, index: int) -> TaskEnvelope:
    text = raw if isinstance(raw, str) else str(raw)
    lowered = _main_text(text).lower()
    role, output = "coder", "todo.py"
    for candidate, keywords, filename in ROLE_PRIORITY:
        if any(word in lowered for word in keywords):
            role, output = candidate, filename
            break
    task_id = f"T{index + 1}"
    if output == "test_impl.py":
        output = f"test_{task_id.lower()}.py"
    return TaskEnvelope(
        task_id=task_id,
        role=role,
        description=text,
        inputs={"spec_id": spec_id, "spec_ref": _spec_ref(text, spec_id, index)},
        outputs=_files_in(_main_text(text)) or [output],
        depends_on=[f"T{index}"] if index > 0 else [],
        acceptance=[f"满足 {_spec_ref(text, spec_id, index)} 对应的需求条目"],
        spec_ref=_spec_ref(text, spec_id, index),
    )


def _tasks_from_plan(spec: dict[str, Any]) -> list[TaskEnvelope]:
    spec_id = str(spec.get("spec_id", "SPEC"))
    tasks = [
        TaskEnvelope(
            task_id=str(item["task_id"]),
            role=str(item.get("role", "coder")),
            description=str(item.get("description", "")),
            inputs=dict(item.get("inputs", {"spec_id": spec_id})),
            outputs=[str(x) for x in item.get("outputs", [])],
            depends_on=[str(x) for x in item.get("depends_on", [])],
            acceptance=[str(x) for x in item.get("acceptance", [])],
            spec_ref=str(item.get("spec_ref", "")),
        )
        for item in spec["execution_plan"]
        if isinstance(item, dict) and item.get("task_id")
    ]
    if not tasks:
        raise ValueError("execution_plan 为空或缺少 task_id")
    for task in tasks:
        # A saved generated plan can itself become the next authoritative plan.
        # It must cover its own tasks as well as any preserved source mappings.
        task.inputs = dict(task.inputs)
        source_ids = task.inputs.get("source_task_ids") or []
        if isinstance(source_ids, str):
            source_ids = [source_ids]
        if isinstance(source_ids, list):
            task.inputs["source_task_ids"] = list(dict.fromkeys([*source_ids, task.task_id]))
    return tasks


def decompose_extended(
    spec: dict[str, Any],
    mode: str = "offline",
    client: Any = None,
) -> list[TaskEnvelope]:
    """生成任务清单，三个入口共用同一套「模型候选 → 校验 → 回退」逻辑。

    显式 execution_plan 优先（多角色演示用）；否则 live 模式走和命令行相同的
    decomposer._llm_tasks 真实模型调用，失败才落规则推断。
    """
    global LAST_SOURCE, LAST_REASON
    ensure_supported_runtime(spec)
    note = ""
    if spec.get("execution_plan"):
        tasks = _tasks_from_plan(spec)
        source = "execution_plan"
    elif mode == "live" and client is not None:
        tasks, note = _llm_tasks(spec, client)
        tasks = tasks or []
        source = "llm" if tasks else f"rule（{note}）"
        if not tasks:
            # 导入规格中的 tasks 也是有效计划，不能回退成仅按 requirements 推断而丢掉测试/交付。
            if spec.get("tasks"):
                tasks = decompose(spec)
            else:
                requirements = spec.get("requirements", [])
                tasks = [
                    _infer_task(raw, str(spec.get("spec_id", "SPEC")), index)
                    for index, raw in enumerate(requirements)
                ]
    elif spec.get("tasks"):
        tasks = decompose(spec)
        source = "declared_tasks"
    else:
        requirements = spec.get("requirements", [])
        if not isinstance(requirements, list):
            raise ValueError("requirements 必须是数组")
        tasks = [
            _infer_task(raw, str(spec.get("spec_id", "SPEC")), index)
            for index, raw in enumerate(requirements)
        ]
        source = "inferred"

    tasks = prepare_delivery_tasks(tasks, spec)
    errors = validate_tasks(tasks, spec)
    LAST_SOURCE = source
    LAST_REASON = note
    if errors:
        raise ValueError(f"{source} 任务分解校验未通过：\n- " + "\n- ".join(errors))
    return tasks
