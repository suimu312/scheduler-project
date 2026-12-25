"""成员 A · 步骤 3：任务分解与任务级校验。

原则：**模型只提候选，程序做裁决。**
- live 模式让模型按规格提任务候选，输出不合法就把错误回喂给模型改一版，
  改不好就退回规则分解，绝不让一份坏计划流进编排器；
- offline 模式用确定性规则分解，保证没 key 也能跑通、结果可复现。

无论候选从哪来，都要过 `validate_tasks` 的确定性校验：
任务号唯一、依赖存在、依赖不成环（报具体环路径）、spec_ref 能追溯到需求条目、
每条需求至少被一个任务覆盖、任务带产出文件。

产出 `outputs/task-list.json`：任务清单 + 覆盖矩阵（哪条需求被哪些任务覆盖）。
"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contracts import PHASE_ORDER, ROLE_PHASE, TaskEnvelope  # noqa: E402
from shared.llm import is_fatal_llm_error  # noqa: E402
from orchestrator import find_cycle  # noqa: E402
from runtime_contract import (  # noqa: E402
    contract_prompt, ensure_supported_runtime, local_task_list,
    output_runtime_errors, runtime_errors,
)

# 角色判定：先文档、再测试、最后兜底 dev（顺序不能反，"说明里包含测试命令" 不算 qa）
ROLE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("reviewer", ("说明", "文档", "readme", "使用指南", "手册", "评审", "规范")),
    ("qa", ("测试", "用例", "test", "pytest", "unittest", "验收", "覆盖")),
    ("dev", ()),
)

ROLE_ESTIMATE = {
    "dev": 3, "qa": 2, "reviewer": 1,
    # 扩展专职角色：规格显式声明 execution_plan 时可按职责派给不同智能体
    "analyst": 2, "architect": 3, "coder": 3,
    "test-engineer": 2, "integrator": 2, "delivery": 1,
}
ROLES = tuple(ROLE_ESTIMATE)  # 原三种角色 + 扩展专职角色

# WBS 阶段：阶段顺序与角色归属统一放在 contracts.py，编排器也要用
def phase_for(role: str, text: str = "") -> str:
    """任务归阶段：先看角色，再按描述里的关键词兜底。"""
    if role in ROLE_PHASE:
        return ROLE_PHASE[role]
    lowered = (text or "").lower()
    if any(word in lowered for word in ("需求", "分析", "调研")):
        return "需求分析"
    if any(word in lowered for word in ("架构", "设计", "接口")):
        return "架构设计"
    if any(word in lowered for word in ("测试", "test", "用例")):
        return "测试"
    if any(word in lowered for word in ("说明", "文档", "readme", "评审")):
        return "评审"
    return "实现"


FILE_PATTERN = re.compile(r"[\w.\-/]+\.(?:py|md|js|ts|tsx|html|css|sql|ya?ml)\b")
REQ_PATTERN = re.compile(r"\b(?:REQ|FR|US|SR|R)[-_]?\d+\b")

MIN_TASKS, DEFAULT_MAX_TASKS = 1, 15
CONFIRMATION_MARKER = "【人工确认优先规则】"


def _text(raw: Any) -> str:
    return raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)


def _main_text(text: str) -> str:
    """人工规则是约束，不能拿重复附录里的「评审/测试」词来判定任务角色。"""
    return text.split(CONFIRMATION_MARKER, 1)[0].strip()


def _declared_tasks(spec: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("execution_plan", "tasks"):
        declared = spec.get(key)
        if isinstance(declared, list) and declared:
            return [item for item in declared if isinstance(item, dict)]
    return []


def _declared_role(raw: dict[str, Any]) -> str:
    role = str(raw.get("role") or "").strip().lower()
    if role in ROLES:
        return role
    return _role_for(_main_text(str(raw.get("name") or raw.get("description") or "")))


def spec_prompt_summary(spec: dict[str, Any]) -> dict[str, Any]:
    """保留完整结构与决定，只将到处重复的人工确认附录去重一次。"""
    rules: list[str] = []
    seen: set[str] = set()

    def compact(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: compact(item) for key, item in value.items()}
        if isinstance(value, list):
            return [compact(item) for item in value]
        if isinstance(value, str) and CONFIRMATION_MARKER in value:
            body, appendix = value.split(CONFIRMATION_MARKER, 1)
            for line in appendix.splitlines():
                line = line.strip()
                if line and line not in seen:
                    seen.add(line)
                    rules.append(line)
            return body.strip()
        return value

    summary = compact(spec)
    if rules:
        summary["human_confirmation_rules"] = rules
    return summary


def spec_ref_for(text: str, spec_id: str, index: int) -> str:
    """需求条目 → 可追溯编号。有 REQ 编号用编号，没有就按位置造一个。"""
    match = REQ_PATTERN.search(text)
    if match:
        return match.group(0)
    return f"{spec_id or 'SPEC'}-R{index + 1}"


def known_refs(spec: dict[str, Any]) -> dict[str, str]:
    """规格里所有合法 spec_ref → 需求原文。"""
    spec_id = str(spec.get("spec_id", "") or "SPEC")
    refs: dict[str, str] = {}
    for index, raw in enumerate(spec.get("requirements", []) or []):
        text = _text(raw)
        refs[spec_ref_for(text, spec_id, index)] = text
    return refs



def task_count_limit(spec: dict[str, Any]) -> int:
    """Scale the count guard with requirements and the declared plan, not generated rows."""
    declared = next((value for key in ("execution_plan", "tasks")
                     if isinstance((value := spec.get(key)), list) and value), [])
    declared_count = sum(isinstance(item, dict) for item in declared)
    # Leave room for a final integration task while retaining the small-project default.
    return max(DEFAULT_MAX_TASKS, 2 * len(known_refs(spec)),
               declared_count + 1 if declared_count else 0)


def _role_for(text: str) -> str:
    lowered = text.lower()
    for role, keywords in ROLE_RULES:
        if role == "dev":
            continue
        if any(word in lowered for word in keywords):
            return role
    return "dev"


def _files_in(text: str) -> list[str]:
    seen: list[str] = []
    for match in FILE_PATTERN.findall(text):
        name = match.strip("./")
        if name and name not in seen:
            seen.append(name)
    return seen


def _default_outputs(role: str, task_id: str) -> list[str]:
    if role == "qa":
        return [f"test_{task_id.lower()}.py"]
    if role == "reviewer":
        return ["README.md"]
    return [f"module_{task_id.lower()}.py"]


def _acceptance_for(role: str, ref: str, spec: dict[str, Any]) -> list[str]:
    """从规格验收标准里挑和角色相关的条目，挑不到就给一条通用可验证的。"""
    items = [str(item) for item in (spec.get("acceptance") or [])]
    if role in ("qa", "test-engineer") and items:
        return items
    keywords = {
        "qa": ("测试", "通过", "unittest", "pytest", "用例"),
        "test-engineer": ("测试", "通过", "unittest", "pytest", "用例"),
        "reviewer": ("说明", "文档", "readme", "用法"),
        "delivery": ("说明", "文档", "readme", "用法"),
        "dev": ("运行", "执行", "命令", "输出", "能"),
        "coder": ("运行", "执行", "命令", "输出", "能"),
        "analyst": ("需求", "规格", "分析", "覆盖"),
        "architect": ("设计", "结构", "接口", "依赖"),
        "integrator": ("集成", "合并", "冲突", "接口"),
    }.get(role, ("运行", "执行", "命令", "输出", "能"))
    matched = [item for item in items if any(word in item.lower() for word in keywords)]
    chosen = matched[:2] if matched else []
    if not chosen:
        chosen = [f"满足 {ref} 对应需求，且能被自动化检查"]
    return chosen


def _declared_ref(raw: dict[str, Any], spec: dict[str, Any], index: int) -> str:
    """无 spec_ref 的导入任务也必须映射到真实需求，不能按任务位置造出不存在的编号。"""
    explicit = str(raw.get("spec_ref") or "").strip()
    if explicit:
        return explicit
    refs = known_refs(spec)
    text = _main_text(str(raw.get("name") or "") + " " + str(raw.get("description") or ""))
    embedded = REQ_PATTERN.search(text)
    if embedded and embedded.group(0) in refs:
        return embedded.group(0)
    if not refs:
        return spec_ref_for(text, str(spec.get("spec_id", "SPEC")), index)

    if local_task_list(spec):
        # Imported UI-oriented task descriptions often mention many features.
        # Their headings identify the actual owner more reliably than counting
        # every repeated word (which mapped storage to corruption handling).
        heading = _main_text(str(raw.get("name") or raw.get("description") or ""))
        concepts = (
            (r"添加|录入", r"创建.*新任务|添加"),
            (r"勾选|完成状态", r"双向.*切换|勾选.*取消勾选"),
            (r"视图|过滤", r"视图.*过滤|切换视图|仅看未完成.*全部"),
            (r"删除", r"删除"),
            (r"统计|计数", r"任务总数.*未完成数|全量统计"),
            (r"启动|降级|损坏", r"读取失败|损坏|文件缺失"),
            (r"存储|持久化", r"关闭后|重新打开|完整还原|持久化"),
        )
        for heading_pattern, requirement_pattern in concepts:
            if re.search(heading_pattern, heading):
                match = next((ref for ref, requirement in refs.items()
                              if re.search(requirement_pattern, _main_text(requirement))), None)
                if match:
                    return match
                break

    def terms(value: str) -> set[str]:
        cleaned = re.sub(r"[^\w\u4e00-\u9fff]", "", _main_text(value).lower())
        return {cleaned[pos:pos + 2] for pos in range(len(cleaned) - 1)}

    source_terms = terms(text)
    # 标题/说明与需求的短语交集，顺序只作为同分时的稳定兜底。
    return max(refs, key=lambda ref: len(source_terms & terms(refs[ref])))


# ---------------------------------------------------------------- 规则分解

def _explicit_candidates(spec: dict[str, Any], declared: list[Any]) -> list[dict[str, Any]]:
    """显式计划优先：规格里已经写了 tasks，就先按它拆；缺的需求再自动补任务。"""
    spec_id = str(spec.get("spec_id", "") or "SPEC")
    candidates: list[dict[str, Any]] = []
    used_ids: set[str] = set()

    for index, raw in enumerate(declared):
        if not isinstance(raw, dict):
            continue
        task_id = str(raw.get("task_id") or f"T{index + 1}").strip()
        while task_id in used_ids:
            task_id = f"{task_id}_x"
        used_ids.add(task_id)
        text = str(raw.get("description") or raw.get("name") or "").strip()
        role = _declared_role(raw)
        outputs = raw.get("outputs")
        if isinstance(outputs, str):
            outputs = [outputs]
        files = [str(item) for item in (outputs or []) if str(item).strip()]
        files = files or _files_in(_main_text(text)) or _default_outputs(role, task_id)
        deps = raw.get("depends_on") or []
        if isinstance(deps, str):
            deps = [deps]
        ref = _declared_ref(raw, spec, index)
        acceptance = raw.get("acceptance") or _acceptance_for(role, ref, spec)
        if isinstance(acceptance, str):
            acceptance = [acceptance]
        try:
            estimate = max(1, min(8, int(raw.get("estimate") or ROLE_ESTIMATE.get(role, 1))))
        except (TypeError, ValueError):
            estimate = ROLE_ESTIMATE.get(role, 1)
        candidates.append(
            {
                "task_id": task_id,
                "role": role,
                "description": text or f"按规格任务 {task_id} 执行",
                "inputs": {"spec_id": spec_id, "spec_ref": ref, "source_task_ids": [task_id]},
                "outputs": files,
                "depends_on": [str(dep) for dep in deps if str(dep).strip()],
                "acceptance": acceptance,
                "spec_ref": ref,
                "estimate": estimate,
                "phase": str(raw.get("phase") or phase_for(role, text)),
                "subtasks": [str(item) for item in (raw.get("subtasks") or [])],
            }
        )

    # 显式计划没覆盖到的需求，自动补一个任务，保证覆盖矩阵仍然完整
    refs = known_refs(spec)
    covered = {candidate["spec_ref"] for candidate in candidates}
    for ref, text in refs.items():
        if ref in covered:
            continue
        index = len(candidates) + 1
        task_id = f"T{index}"
        while task_id in used_ids:
            index += 1
            task_id = f"T{index}"
        used_ids.add(task_id)
        role = _role_for(text)
        candidates.append(
            {
                "task_id": task_id,
                "role": role,
                "description": text,
                "inputs": {"spec_id": spec_id, "spec_ref": ref},
                "outputs": _files_in(text) or _default_outputs(role, task_id),
                "depends_on": [],
                "acceptance": _acceptance_for(role, ref, spec),
                "spec_ref": ref,
                "estimate": ROLE_ESTIMATE.get(role, 1),
                "phase": phase_for(role, text),
            }
        )
    return candidates


def _rule_candidates(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """offline 模式：规格给了显式 execution_plan / tasks 就先用它；否则一条需求一个任务，按角色重排依赖。"""
    declared = spec.get("execution_plan") if isinstance(spec.get("execution_plan"), list) else []
    if not declared:
        declared = spec.get("tasks") if isinstance(spec.get("tasks"), list) else []
    if declared:
        return _explicit_candidates(spec, declared)

    spec_id = str(spec.get("spec_id", "") or "SPEC")
    requirements = spec.get("requirements", []) or []
    candidates: list[dict[str, Any]] = []

    for index, raw in enumerate(requirements):
        text = _text(raw)
        task_id = f"T{index + 1}"
        ref = spec_ref_for(text, spec_id, index)
        role = _role_for(text)
        files = _files_in(text) or _default_outputs(role, task_id)
        candidates.append(
            {
                "task_id": task_id,
                "role": role,
                "description": text,
                "inputs": {"spec_id": spec_id, "spec_ref": ref},
                "outputs": files,
                "depends_on": [],
                "acceptance": _acceptance_for(role, ref, spec),
                "spec_ref": ref,
                "estimate": ROLE_ESTIMATE.get(role, 1),
                "phase": phase_for(role, text),
            }
        )

    # 规则补依赖：dev 先并行，qa / reviewer 等全部 dev 完成
    dev_ids = [c["task_id"] for c in candidates if c["role"] == "dev"]
    for candidate in candidates:
        if candidate["role"] in ("qa", "reviewer") and dev_ids:
            candidate["depends_on"] = list(dev_ids)
    return candidates


# ---------------------------------------------------------------- 模型分解

DECOMPOSE_SYSTEM = "你是软件项目的技术负责人，负责把设计规格拆成可执行任务，只输出 JSON。"

DECOMPOSE_PROMPT = """把下面的设计规格拆成可以派给单个智能体执行的任务，只输出一个 JSON 对象：

{{"tasks": [
  {{"task_id": "T1", "role": "dev", "description": "要做什么",
    "outputs": ["相对文件名"], "depends_on": [],
    "inputs": {{"source_task_ids": ["原规格任务号"]}},
    "acceptance": ["怎么算做完"], "spec_ref": "REQ-1", "estimate": 3,
    "phase": "实现", "subtasks": ["子步骤 1", "子步骤 2"]}}
]}}

硬性约束：
1. 任务号从 T1 开始连续编号，任务数 1~{max_tasks} 个（按本次规格规模计算）。优先完整保留规格显式任务的职责，不能为缩减数量丢弃任务。
2. role 只能是 dev / qa / reviewer 三者之一。
3. requirements 里每一条（REQ 编号）都至少要有一个任务覆盖，spec_ref 填那条需求的编号。
4. 同一个文件只能由一个任务产出，不要出现多个任务都写 todo.py / README.md 的情况。
5. outputs 写相对文件名（小写英文 + 下划线或连字符），dev 出源码、qa 出 test_*.py、reviewer 出 README.md。
6. phase 是 WBS 阶段，只能取：需求分析 / 架构设计 / 实现 / 集成 / 测试 / 评审 / 交付；阶段顺序必须与依赖一致。
7. subtasks 给 2~4 条，描述这个任务内部的具体步骤或检查点，方便人工审阅和流程图展开。
8. depends_on 只写**真实依赖**：没有数据依赖就不要连边；一般 qa 依赖对应 dev、reviewer 依赖 dev 即可，
   不要把任务串成一条链，能并行的要并行。
9. estimate 是工作量点数（1~8 的整数）。
10. 不要输出解释、不要输出 markdown 代码块。
11. 若规格有 tasks / execution_plan，每个原任务都必须由至少一个候选任务覆盖，
    在 inputs.source_task_ids 列出所覆盖的原任务号。必须保留测试、文档、交付职责及其产出，不能只覆盖功能需求。
12. human_confirmation_rules 为去重后的有效人工决定；保留其全部限制及适用任务，冲突时以人工决定为准。

{runtime_contract}

设计规格：
{spec}
"""

REPAIR_PROMPT = """你上一版任务清单没通过程序校验，错误如下：
{errors}

请只输出修正后的完整 JSON 对象（结构同上一版），不要解释、不要代码块。
仍须满足以下完整分解约束与设计规格：
{context}

上一版：
{previous}
"""


def _strip_fence(text: str) -> str:
    text = text.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()[1:]
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip().startswith("```"):
        lines.pop()
    return "\n".join(lines).strip()


def _parse_candidates(text: str) -> Optional[list[dict[str, Any]]]:
    try:
        data = json.loads(_strip_fence(text))
    except (json.JSONDecodeError, TypeError):
        return None
    if isinstance(data, dict):
        data = data.get("tasks", data.get("task_list", []))
    if not isinstance(data, list) or not data:
        return None
    return [item for item in data if isinstance(item, dict)]


def _normalize(candidates: list[dict[str, Any]], spec: dict[str, Any]) -> list[TaskEnvelope]:
    spec_id = str(spec.get("spec_id", "") or "SPEC")
    tasks: list[TaskEnvelope] = []
    for index, raw in enumerate(candidates):
        data = dict(raw)
        data.setdefault("task_id", f"T{index + 1}")
        data["task_id"] = str(data["task_id"]).strip() or f"T{index + 1}"
        data.setdefault("role", "dev")
        data["role"] = str(data["role"]).strip().lower() or "dev"
        description = str(data.get("description") or "").strip()
        data["description"] = description
        data.setdefault("spec_ref", spec_ref_for(description, spec_id, index))
        data.setdefault("phase", phase_for(str(data.get("role") or "dev"), description))
        data["subtasks"] = [str(item) for item in (data.get("subtasks") or [])]
        outputs = data.get("outputs")
        if isinstance(outputs, str):
            outputs = [outputs]
        cleaned: list[str] = []
        for item in outputs or []:
            name = str(item).strip().replace("\\", "/")
            while name.startswith("./"):
                name = name[2:]
            if not name:
                continue
            # 统一约定俗成的文件名大小写，避免 readme.md / README.md 在报告里看起来像两个文件
            if name.lower() == "readme.md":
                name = "README.md"
            cleaned.append(name)
        data["outputs"] = cleaned or _default_outputs(data["role"], data["task_id"])
        deps = data.get("depends_on")
        if isinstance(deps, str):
            deps = [deps]
        data["depends_on"] = [str(dep).strip() for dep in (deps or []) if str(dep).strip()]
        acceptance = data.get("acceptance")
        if isinstance(acceptance, str):
            acceptance = [acceptance]
        data["acceptance"] = [str(item) for item in (acceptance or [])]
        try:
            data["estimate"] = max(1, min(8, int(data.get("estimate") or ROLE_ESTIMATE.get(data["role"], 1))))
        except (TypeError, ValueError):
            data["estimate"] = ROLE_ESTIMATE.get(data["role"], 1)
        if "inputs" not in data or not isinstance(data.get("inputs"), dict):
            data["inputs"] = {"spec_id": spec_id, "spec_ref": data["spec_ref"]}
        tasks.append(TaskEnvelope.from_dict(data))
    return prepare_delivery_tasks(tasks, spec)


def prepare_delivery_tasks(tasks: list[TaskEnvelope], spec: dict[str, Any]) -> list[TaskEnvelope]:
    """Give the local task list one final CLI owner after its feature modules.

    This is planning only: application code remains generated by the assigned
    agents. Original task IDs, requirement mappings and module owners survive.
    """
    if not local_task_list(spec):
        return tasks
    tasks = copy.deepcopy(tasks)
    refs = known_refs(spec)
    fallback_ref = next(iter(refs), "")
    used = {task.task_id for task in tasks}

    def next_id() -> str:
        index = 1
        while f"T{index}" in used:
            index += 1
        task_id = f"T{index}"
        used.add(task_id)
        return task_id

    implementation = [task for task in tasks if task.role in ("dev", "coder", "integrator")]
    entry = next((task for task in implementation
                  if task.inputs.get("runtime_contract_integration")
                  or (task.phase == "集成" and task.outputs == ["app.py"])), None)
    if entry is None:
        entry = TaskEnvelope(
            task_id=next_id(), role="dev", phase="集成", spec_ref=fallback_ref,
            description="最终集成本地学习任务清单入口 app.py：读取全部业务模块的真实接口，"
            "统一公开 CLI、JSON 数据、异常提示与写失败回滚，交付可独立运行的完整程序。",
            inputs={"spec_id": spec.get("spec_id", ""), "source_task_ids": [],
                    "runtime_contract_integration": True},
            outputs=["app.py"], estimate=3,
            acceptance=["满足本地学习任务清单的外部 CLI 契约，所有命令可通过独立进程调用",
                        "统一已有模块接口，不能仅实现 --help 或用骨架替代业务"],
            subtasks=["读取已实现模块的函数签名与返回字段", "集成全部子命令与 JSON 输出",
                      "核对持久化、确认删除及错误回滚"],
        )
        tasks.append(entry)
    entry.inputs["runtime_contract_integration"] = True
    # app.py belongs to final integration, rather than the first add interaction.
    # Transfer declared-file provenance too, so imported output coverage stays real.
    for task in implementation:
        if task is entry:
            continue
        if "app.py" in task.outputs:
            task.outputs = [name for name in task.outputs if name != "app.py"]
            if not task.outputs:
                task.outputs = [f"module_{task.task_id.lower()}.py"]
            source_ids = task.inputs.get("source_task_ids", [task.task_id])
            if isinstance(source_ids, str):
                source_ids = [source_ids]
            declared = {str(item.get("task_id")) for item in _declared_tasks(spec)}
            inherited = [str(item) for item in source_ids if str(item) in declared]
            entry.inputs["source_task_ids"] = list(dict.fromkeys(
                list(entry.inputs.get("source_task_ids") or []) + inherited,
            ))
    entry.outputs = list(dict.fromkeys([*entry.outputs, "app.py"]))
    entry.phase = "集成"
    entry.depends_on = [task.task_id for task in implementation if task is not entry]
    if not any(task.role in ("qa", "test-engineer") for task in tasks):
        tasks.append(TaskEnvelope(
            task_id=next_id(), role="qa", phase="测试", spec_ref=fallback_ref,
            description="编写 test_*.py unittest 端到端测试，按外部 CLI 契约覆盖真实业务与失败路径。",
            outputs=["test_app.py"], inputs={"source_task_ids": []},
            acceptance=list(spec.get("acceptance") or ["CLI 业务行为与异常保护均有真实断言"]),
        ))
    qa_ids = [task.task_id for task in tasks if task.role in ("qa", "test-engineer")]
    if not any(task.role in ("reviewer", "delivery") for task in tasks):
        tasks.append(TaskEnvelope(
            task_id=next_id(), role="reviewer", phase="评审", spec_ref=fallback_ref,
            description="编写 README.md，记录 app.py 全部命令、数据路径、异常保护和复验步骤。",
            outputs=["README.md"], inputs={"source_task_ids": []},
            acceptance=["说明与实际 CLI 完全一致，列出 unittest 执行命令"],
        ))
    for task in tasks:
        if task.role in ("qa", "test-engineer"):
            task.depends_on = list(dict.fromkeys([*task.depends_on, entry.task_id]))
        elif task.role in ("reviewer", "delivery"):
            task.depends_on = list(dict.fromkeys([*task.depends_on, entry.task_id, *qa_ids]))
    return tasks


def _llm_tasks(spec: dict[str, Any], client: Any) -> tuple[Optional[list[TaskEnvelope]], str]:
    """模型提候选 + 失败回喂修正。返回 (任务列表或 None, 说明)。"""
    ensure_supported_runtime(spec)
    if client is None or getattr(client, "mode", "offline") != "live":
        return None, "未接模型"
    # 不能按字符截断 JSON：末尾往往正是测试、交付任务和全项目验收标准。
    context = DECOMPOSE_PROMPT.format(
        spec=json.dumps(spec_prompt_summary(spec), ensure_ascii=False),
        runtime_contract=contract_prompt(spec),
        max_tasks=task_count_limit(spec),
    )
    prompt = context
    last_errors: list[str] = []
    for attempt in range(1, 3):
        try:
            response = client.call(prompt, system=DECOMPOSE_SYSTEM, json_mode=True)
        except Exception as exc:
            if is_fatal_llm_error(exc):
                raise
            return None, f"模型调用失败：{exc}"
        if not getattr(response, "called", False):
            return None, "模型未返回结果"
        raw_text = response.text
        candidates = _parse_candidates(raw_text)
        if candidates is None:
            last_errors = ["上一版输出不是合法的任务 JSON 对象"]
            prompt = REPAIR_PROMPT.format(errors=last_errors[0], context=context, previous=raw_text)
            continue
        tasks = _normalize(candidates, spec)
        errors = validate_tasks(tasks, spec)
        if not errors:
            return tasks, f"模型提候选（第 {attempt} 版通过校验）"
        last_errors = errors
        prompt = REPAIR_PROMPT.format(
            errors="\n".join(f"- {error}" for error in errors), context=context, previous=raw_text,
        )
    return None, "模型连续两版未通过校验，回退规则分解：" + "；".join(last_errors)


# ---------------------------------------------------------------- 校验

def _role_kind(role: str) -> str:
    if role in ("qa", "test-engineer"):
        return "test"
    if role in ("reviewer", "delivery"):
        return "documentation"
    return "implementation" if role in ("dev", "coder") else role


def _has_responsibility(task: TaskEnvelope, kind: str) -> bool:
    if _role_kind(task.role) != kind:
        return False
    if kind == "test":
        return any(Path(name).name.lower().startswith("test_") and name.lower().endswith(".py") for name in task.outputs)
    if kind == "documentation":
        return any(name.lower().endswith((".md", ".txt", ".rst")) for name in task.outputs)
    return True


def _responsibility_errors(tasks: list[TaskEnvelope], spec: dict[str, Any]) -> list[str]:
    """需求覆盖不能替代原计划覆盖，测试和文档必须有真实责任人及相应产出。"""
    errors: list[str] = []
    declared = _declared_tasks(spec)
    originals = {
        str(raw.get("task_id") or f"T{index + 1}"): raw
        for index, raw in enumerate(declared)
    }
    coverage: dict[str, list[TaskEnvelope]] = {task_id: [] for task_id in originals}
    for task in tasks:
        source_ids = task.inputs.get("source_task_ids")
        if source_ids is None:
            source_ids = [task.task_id] if task.task_id in originals else []
        if isinstance(source_ids, str):
            source_ids = [source_ids]
        if not isinstance(source_ids, list):
            errors.append(f"{task.task_id} 的 inputs.source_task_ids 必须是数组")
            continue
        for original_id in source_ids:
            original_id = str(original_id)
            if original_id not in originals:
                errors.append(f"{task.task_id} 引用了不存在的原规格任务：{original_id}")
            else:
                coverage[original_id].append(task)

    for original_id, raw in originals.items():
        owners = coverage[original_id]
        if not owners:
            errors.append(f"原规格任务 {original_id} 未被覆盖：{raw.get('name') or _main_text(str(raw.get('description') or ''))}")
            continue
        kind = _role_kind(_declared_role(raw))
        if not any(_has_responsibility(task, kind) for task in owners):
            errors.append(f"原规格任务 {original_id} 的 {kind} 职责或对应产出未保留")
        expected_outputs = raw.get("outputs") or []
        if isinstance(expected_outputs, str):
            expected_outputs = [expected_outputs]
        actual_outputs = {name.replace("\\", "/").lower() for task in owners for name in task.outputs}
        for name in expected_outputs:
            if str(name).replace("\\", "/").lower() not in actual_outputs:
                errors.append(f"原规格任务 {original_id} 的交付文件未保留：{name}")

    # 没有显式计划时，也不允许把「测试需求已覆盖」偷换成普通开发任务。
    required_kinds = {
        _role_kind(_role_for(_main_text(_text(raw))))
        for raw in (spec.get("requirements") or [])
    }
    for kind in required_kinds & {"test", "documentation"}:
        if not any(_has_responsibility(task, kind) for task in tasks):
            errors.append(f"规格要求的 {kind} 职责缺少对应角色或产出文件")
    return errors


def validate_tasks(tasks: list[TaskEnvelope], spec: dict[str, Any]) -> list[str]:
    """确定性校验：任务号唯一、粒度合理、依赖存在、不成环、产出不冲突、可追溯、需求全覆盖。"""
    errors: list[str] = runtime_errors(spec)
    errors.extend(output_runtime_errors(name for task in tasks for name in task.outputs))
    ids = [task.task_id for task in tasks]
    refs = known_refs(spec)

    if len(ids) != len(set(ids)):
        duplicated = sorted({task_id for task_id in ids if ids.count(task_id) > 1})
        errors.append("任务号不唯一：" + ", ".join(duplicated))

    count_limit = task_count_limit(spec)
    if not MIN_TASKS <= len(tasks) <= count_limit:
        errors.append(f"任务数量 {len(tasks)} 超出范围 [{MIN_TASKS}, {count_limit}]（按规格规模计算）")

    # 粒度：一条需求最多拆两个任务（实现 + 测试/文档），拆太碎会让集成和验收失控
    added_integration = 1 if local_task_list(spec) else 0
    granularity_cap = max(4, 2 * len(refs), len(_declared_tasks(spec)) + added_integration) if refs else count_limit
    if len(tasks) > granularity_cap:
        errors.append(
            f"任务粒度过细：{len(tasks)} 个任务，超过上限 {granularity_cap}"
            f"（{len(refs)} 条需求，每条最多拆 2 个）"
        )

    # 产出文件冲突：两个任务写同一个文件，集成阶段必然互相覆盖
    owners: dict[str, str] = {}
    for task in tasks:
        for name in task.outputs:
            key = name.lower()
            if key in owners and owners[key] != task.task_id:
                errors.append(f"多个任务声明了同一产出文件：{name}（{owners[key]} 和 {task.task_id}）")
            else:
                owners[key] = task.task_id

    id_set = set(ids)
    for task in tasks:
        if not task.description.strip():
            errors.append(f"{task.task_id} 没有任务描述")
        if task.role not in ROLES:
            errors.append(f"{task.task_id} 的角色 {task.role} 不在 {list(ROLES)} 里")
        if not task.outputs:
            errors.append(f"{task.task_id} 没有声明产出文件")
        for dep in task.depends_on:
            if dep not in id_set:
                errors.append(f"{task.task_id} 依赖不存在的任务：{dep}")

    dag = {task.task_id: list(task.depends_on) for task in tasks}
    cycle = find_cycle(dag)
    if cycle:
        errors.append("任务依赖成环：" + "→".join(cycle))

    for task in tasks:
        if not task.spec_ref:
            errors.append(f"{task.task_id} 缺少 spec_ref，无法追溯到规格")
        elif task.spec_ref not in refs:
            errors.append(f"{task.task_id} 的 spec_ref={task.spec_ref} 无法追溯到规格需求条目")

    uncovered = [ref for ref in refs if ref not in {task.spec_ref for task in tasks}]
    if uncovered:
        errors.append("以下需求没有被任何任务覆盖：" + ", ".join(uncovered))

    errors.extend(_responsibility_errors(tasks, spec))

    if local_task_list(spec):
        entries = [task for task in tasks if "app.py" in task.outputs]
        if len(entries) != 1:
            errors.append("本地任务清单必须有且只有一个 app.py 最终集成任务")
        else:
            entry = entries[0]
            dev_ids = {task.task_id for task in tasks
                       if task.role in ("dev", "coder", "integrator") and task is not entry}
            if entry.phase != "集成" or not dev_ids <= set(entry.depends_on):
                errors.append("app.py 必须在最终集成阶段依赖全部业务开发任务")
            for task in tasks:
                if task.role in ("qa", "test-engineer", "reviewer", "delivery") and entry.task_id not in task.depends_on:
                    errors.append(f"{task.task_id} 必须依赖 app.py 最终集成任务")

    return errors


def coverage_matrix(tasks: list[TaskEnvelope], spec: dict[str, Any]) -> dict[str, Any]:
    """覆盖矩阵：每条需求被哪些任务覆盖，顺带算角色分布。"""
    refs = known_refs(spec)
    mapping: dict[str, list[str]] = {ref: [] for ref in refs}
    orphan: list[str] = []
    for task in tasks:
        if task.spec_ref in mapping:
            mapping[task.spec_ref].append(task.task_id)
        elif task.spec_ref:
            orphan.append(f"{task.task_id}:{task.spec_ref}")
    roles: dict[str, int] = {}
    for task in tasks:
        roles[task.role] = roles.get(task.role, 0) + 1
    return {
        "requirements": mapping,
        "uncovered": [ref for ref, owners in mapping.items() if not owners],
        "orphan_tasks": orphan,
        "role_distribution": roles,
        "coverage_ratio": round(
            sum(1 for owners in mapping.values() if owners) / len(mapping), 3
        ) if mapping else 0.0,
    }


# ---------------------------------------------------------------- 对外入口

def decompose(
    spec: dict[str, Any],
    mode: str = "offline",
    client: Any = None,
) -> list[TaskEnvelope]:
    """生成任务清单。候选来源可以是模型或规则，最终一律走确定性校验。"""
    ensure_supported_runtime(spec)
    tasks: list[TaskEnvelope] = []
    if mode == "live":
        tasks, _note = _llm_tasks(spec, client)
        tasks = tasks or []
    if not tasks:
        tasks = _normalize(_rule_candidates(spec), spec)

    errors = validate_tasks(tasks, spec)
    if errors:
        raise ValueError("任务分解校验未通过：\n- " + "\n- ".join(errors))
    return tasks


def decompose_detail(
    spec: dict[str, Any],
    mode: str = "offline",
    client: Any = None,
) -> tuple[list[TaskEnvelope], str]:
    """和 decompose 一样，但把「候选来自模型还是规则」一并返回，写进产物。"""
    ensure_supported_runtime(spec)
    tasks: list[TaskEnvelope] = []
    source = "rule"
    if mode == "live":
        tasks, note = _llm_tasks(spec, client)
        tasks = tasks or []
        source = "llm" if tasks else "rule"
        if not tasks:
            source = f"rule（{note}）"
    if not tasks:
        tasks = _normalize(_rule_candidates(spec), spec)
    errors = validate_tasks(tasks, spec)
    if errors:
        raise ValueError("任务分解校验未通过：\n- " + "\n- ".join(errors))
    return tasks, source


def write_task_list(
    tasks: list[TaskEnvelope],
    spec: dict[str, Any],
    output_dir: str | Path,
    source: str = "rule",
) -> Path:
    coverage = coverage_matrix(tasks, spec)
    payload = {
        "spec_id": spec.get("spec_id", ""),
        "source": source,
        "task_count": len(tasks),
        "tasks": [task.to_dict() for task in tasks],
        "coverage": coverage,
    }
    target = Path(output_dir) / "task-list.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target
