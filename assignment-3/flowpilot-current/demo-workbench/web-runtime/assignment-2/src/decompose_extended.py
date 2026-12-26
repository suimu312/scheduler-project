"""扩展任务分解（不改原 decomposer.py）。

已有 execution_plan 时按计划构造任务。网页规格缺少计划时按网页文件职责分工。
其余规格使用在线分解或基于需求文本的规则推断。
所有来源最后都走原 validate_tasks 做确定性校验（uid 唯一、依赖存在、
不成环、spec_ref 可追溯），不合格就明确报错。
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from acceptance import detect_kind
from contracts import TaskEnvelope  # noqa: E402
from decomposer import known_refs, phase_for, validate_tasks, _llm_tasks  # noqa: E402

# 最近一次分解的真实来源，供页面/事件流如实标注；和 decompose_detail 的 source 语义一致
LAST_SOURCE = "rule"
LAST_REASON = ""

# 按优先级匹配唯一角色：先命中者为该文件指定角色，避免一个需求被拆成多个错位任务
ROLE_PRIORITY: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("analyst", ("需求分析", "需求规格", "梳理需求", "analysis"), "analysis.md"),
    ("architect", ("架构", "模块划分", "接口约定", "architecture"), "architecture.md"),
    ("test-engineer", ("测试", "验收", "test", "pytest", "unittest"), "test_impl.py"),
    ("reviewer", ("说明文档", "使用说明", "评审", "readme"), "README.md"),
    ("delivery", ("交付", "输出清单", "复验", "部署", "delivery"), "DELIVERY.md"),
    ("coder", ("实现", "编码", "核心", "todo"), "todo.py"),
)


def _spec_ref(text: str, spec_id: str, index: int) -> str:
    match = re.search(r"REQ-\d+", text)
    return match.group(0) if match else f"{spec_id or 'SPEC'}-R{index + 1}"


def _infer_task(raw: Any, spec_id: str, index: int) -> TaskEnvelope:
    item = raw if isinstance(raw, dict) else {}
    text = str(item.get("text") or item.get("description") or raw)
    ref = str(item.get("id") or item.get("requirement_id") or _spec_ref(text, spec_id, index)).strip()
    lowered = text.lower()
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
        inputs={"spec_id": spec_id, "spec_ref": ref},
        outputs=[output],
        depends_on=[f"T{index}"] if index > 0 else [],
        acceptance=item.get("acceptance") or [f"满足 {ref} 对应的需求条目"],
        spec_ref=ref,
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
            phase=str(item.get("phase") or ""),
            subtasks=[str(s) for s in (item.get("subtasks") or [])],
            estimate=int(item.get("estimate") or 1),
        )
        for item in spec["execution_plan"]
        if isinstance(item, dict) and item.get("task_id")
    ]
    if not tasks:
        raise ValueError("execution_plan 为空或缺少 task_id")
    return tasks


def _web_tasks(spec: dict[str, Any], live=False) -> list[TaskEnvelope]:
    """Bind the source requirements to browser artifacts without rewriting the design."""
    refs = known_refs(spec)
    remaining = list(refs)
    tasks = []

    def add(role, file, description, deps, focus):
        candidates = remaining or list(refs)
        ref = next((key for key in candidates if re.search(focus, refs[key])), candidates[0])
        if ref in remaining:
            remaining.remove(ref)
        task_id = f"A{len(tasks) + 1}"
        tasks.append(TaskEnvelope(
            task_id=task_id, role=role, description=description,
            inputs={"spec_id": spec["spec_id"], "spec_ref": ref},
            outputs=[file], depends_on=deps, acceptance=[refs[ref]], spec_ref=ref,
        ))
        return task_id

    base = []
    if len(refs) >= 4:
        analysis = add("analyst", "analysis.md", "梳理网页交互、数据边界和验收场景", [], "输入|添加")
        base = [add("architect", "architecture.md", "定义页面结构、脚本接口和浏览器本地存储方案",
                    [analysis], "存储|保存|刷新")]
    html = add("coder", "index.html", "按本轮需求实现电脑端单页界面，引用同目录 styles.css 和 app.js",
               base, "展示|显示|列表")
    if live and not base:
        tasks[-1].outputs.insert(0, "architecture.md")
    css = add("coder", "styles.css", "实现电脑端页面布局、控件样式和操作反馈", [html], "页面|界面|操作")
    js = add("coder", "app.js", "在同一页面内实现规格要求的业务操作、数据处理和状态更新", [html], "勾选|完成")
    site = [html, css, js]
    tests = [add("test-engineer", "test_web.py", "验证网页入口、资源引用及规格中的业务交互", site, "删除|刷新")]
    if len(refs) >= 3:
        docs = add("reviewer", "README.md", "编写网页启动方式、操作流程和验收说明", site, "使用|启动")
        add("delivery", "DELIVERY.md", "核对网页文件、测试和交付说明", tests + [docs], "交付|验收")
    # A browser application has one shared state and one executable bundle.
    for task in tasks:
        if live:
            task.inputs["browser_modules"] = True
        if task.role == "coder" or task.role == "test-engineer":
            task.inputs["requirement_refs"] = list(refs)
            task.acceptance = list(refs.values())
        if task.outputs == ["app.js"]:
            task.depends_on = [html, css]
    return tasks


def decompose_extended(
    spec: dict[str, Any],
    mode: str = "offline",
    client: Any = None,
    *,
    defer_validation: bool = False,
) -> list[TaskEnvelope]:
    """生成任务清单，三个入口共用同一套「模型候选 → 校验 → 回退」逻辑。

    优先使用显式计划，其次按网页产物分工。其余在线规格调用 decomposer._llm_tasks。
    """
    global LAST_SOURCE, LAST_REASON
    note = ""
    if spec.get("execution_plan"):
        tasks = _tasks_from_plan(spec)
        source = "execution_plan"
    elif spec.get("requirements") and detect_kind(spec) == "web":
        tasks = _web_tasks(spec, live=mode == "live")
        source = "web-design"
    elif mode == "live" and client is not None:
        tasks, note = _llm_tasks(spec, client)
        tasks = tasks or []
        source = "llm" if tasks else f"rule（{note}）"
        if not tasks:
            requirements = spec.get("requirements", [])
            tasks = [
                _infer_task(raw, str(spec.get("spec_id", "SPEC")), index)
                for index, raw in enumerate(requirements)
            ]
    else:
        requirements = spec.get("requirements", [])
        if not isinstance(requirements, list):
            raise ValueError("requirements 必须是数组")
        tasks = [
            _infer_task(raw, str(spec.get("spec_id", "SPEC")), index)
            for index, raw in enumerate(requirements)
        ]
        source = "inferred"

    for task in tasks:
        if not task.phase:
            task.phase = phase_for(task.role, task.description)
    LAST_SOURCE = source
    LAST_REASON = note
    # In the pipeline S3 writes the matrix and all five checks, including failures.
    if defer_validation:
        return tasks
    errors = validate_tasks(tasks, spec)
    if errors:
        raise ValueError(f"{source} 任务分解校验未通过：\n- " + "\n- ".join(errors))
    return tasks
