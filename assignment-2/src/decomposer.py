"""成员 A · 步骤 3/5：任务分解与计划校验。

模型（live 模式）只提候选任务，程序做确定性校验：
uid 唯一、依赖存在、不成环、spec_ref 可追溯到规格章节。
offline 模式用确定性规则生成候选，保证没有 key 也能跑通。
"""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contracts import TaskEnvelope  # noqa: E402

ROLE_RULES = (
    ("reviewer", ("说明", "文档", "readme", "评审", "规范")),
    ("qa", ("测试", "test", "验收", "pytest", "unittest")),
    ("dev", ()),  # 兜底
)

FILE_RULES = (
    ("todo.py", ("todo", "待办", "核心模块")),
    ("README.md", ("说明", "文档", "readme", "使用指南")),
    ("test_", ("测试", "test", "pytest", "unittest")),
    ("store.py", ("持久", "store", "保存", "数据")),
    ("cli.py", ("命令", "cli", "入口")),
)


def _text_of(raw: Any) -> str:
    return raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)


def _spec_ref(text: str, spec_id: str, index: int) -> str:
    match = re.search(r"REQ-\d+", text)
    if match:
        return match.group(0)
    match = re.search(r"S\d+", text)
    if match:
        return match.group(0)
    return f"{spec_id or 'SPEC'}-R{index + 1}"


def _role_for(text: str) -> str:
    lowered = text.lower()
    for role, keywords in ROLE_RULES:
        if any(word in lowered for word in keywords):
            return role
    return "dev"


def _output_for(text: str, task_id: str, role: str) -> list[str]:
    lowered = text.lower()
    for prefix, keywords in FILE_RULES:
        if any(word in lowered for word in keywords):
            if prefix == "test_":
                return [f"test_{task_id.lower()}.py"]
            return [prefix]
    if role == "qa":
        return [f"test_{task_id.lower()}.py"]
    if role == "reviewer":
        return ["README.md"]
    return [f"module_{task_id.lower()}.py"]


def _rule_candidates(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """offline 模式：按需求条目确定性生成任务候选。"""
    spec_id = str(spec.get("spec_id", "SPEC"))
    requirements = spec.get("requirements", [])
    raw_tasks = spec.get("tasks", [])
    candidates: list[dict[str, Any]] = []

    for index, raw in enumerate(requirements):
        text = _text_of(raw)
        task_id = f"T{index + 1}"
        ref = _spec_ref(text, spec_id, index)

        # 依赖：优先取规格里同序号任务声明的 depends_on；否则串行
        depends_on: list[str] = []
        if isinstance(raw_tasks, list) and index < len(raw_tasks):
            declared = raw_tasks[index]
            if isinstance(declared, dict):
                depends_on = [str(x) for x in declared.get("depends_on", [])]
        if not depends_on and index > 0:
            depends_on = [f"T{index}"]

        role = _role_for(text)
        candidates.append(
            {
                "task_id": task_id,
                "role": role,
                "description": text,
                "inputs": {"spec_id": spec_id, "spec_ref": ref},
                "outputs": _output_for(text, task_id, role),
                "depends_on": depends_on,
                "acceptance": [f"满足 {ref} 对应的需求条目"],
                "spec_ref": ref,
            }
        )
    return candidates


def _llm_candidates(spec: dict[str, Any], client: Any) -> Optional[list[dict[str, Any]]]:
    """live 模式：让模型提候选，程序校验。失败返回 None 走规则兜底。"""
    if client is None or not getattr(client, "mode", "offline") == "live":
        return None
    prompt = (
        "把下面的设计规格拆成可派给单个智能体的任务候选，只输出 JSON 数组，"
        "每个元素含 task_id/role/description/depends_on/acceptance/spec_ref。\n\n"
        + json.dumps(spec, ensure_ascii=False)[:6000]
    )
    try:
        response = client.call(prompt, system="你是任务分解助手，只输出 JSON。", json_mode=True)
    except Exception:
        return None
    if not response.called:
        return None
    try:
        data = json.loads(response.text)
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict):
        data = data.get("tasks", [])
    return data if isinstance(data, list) and data else None


def decompose(
    spec: dict[str, Any],
    mode: str = "offline",
    client: Any = None,
) -> list[TaskEnvelope]:
    """生成任务清单。候选来源可以是模型或规则，最终一律走确定性校验。"""
    candidates = _llm_candidates(spec, client) if mode == "live" else None
    source = "llm" if candidates else "rule"
    if not candidates:
        candidates = _rule_candidates(spec)

    tasks: list[TaskEnvelope] = []
    for index, raw in enumerate(candidates):
        if not isinstance(raw, dict):
            continue
        data = dict(raw)
        data.setdefault("task_id", f"T{index + 1}")
        data.setdefault("role", "dev")
        data.setdefault("description", "")
        data.setdefault("spec_ref", _spec_ref(str(data.get("description", "")), str(spec.get("spec_id", "")), index))
        tasks.append(TaskEnvelope.from_dict(data))

    errors = validate_tasks(tasks, spec)
    if errors:
        raise ValueError("任务分解校验未通过：\n- " + "\n- ".join(errors))
    return tasks


def validate_tasks(tasks: list[TaskEnvelope], spec: dict[str, Any]) -> list[str]:
    """确定性校验：uid 唯一、依赖存在、不成环、可追溯到规格章节。"""
    errors: list[str] = []
    ids = [task.task_id for task in tasks]

    if len(ids) != len(set(ids)):
        errors.append("任务 uid 不唯一：" + ", ".join(sorted({x for x in ids if ids.count(x) > 1})))

    id_set = set(ids)
    for task in tasks:
        for dep in task.depends_on:
            if dep not in id_set:
                errors.append(f"{task.task_id} 依赖不存在的任务：{dep}")

    # 环检测，返回具体环路径
    dag = {task.task_id: list(task.depends_on) for task in tasks}
    cycle = _find_cycle(dag)
    if cycle:
        errors.append("任务依赖成环：" + "→".join(cycle))

    known_refs = {
        _spec_ref(_text_of(raw), str(spec.get("spec_id", "")), i)
        for i, raw in enumerate(spec.get("requirements", []))
    }
    known_refs.add(str(spec.get("spec_id", "")))
    for task in tasks:
        if task.spec_ref and task.spec_ref not in known_refs:
            errors.append(f"{task.task_id} 的 spec_ref={task.spec_ref} 无法追溯到规格章节")

    return errors


def _find_cycle(dag: dict[str, list[str]]) -> list[str]:
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str]:
        state[node] = 1
        stack.append(node)
        for dep in dag.get(node, []):
            if dep not in dag:
                continue
            if state.get(dep) == 1:
                start = stack.index(dep)
                return stack[start:] + [dep]
            if state.get(dep, 0) == 0:
                found = visit(dep)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return []

    for node in dag:
        if state.get(node, 0) == 0:
            found = visit(node)
            if found:
                return found
    return []
