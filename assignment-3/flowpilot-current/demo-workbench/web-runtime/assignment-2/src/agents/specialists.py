"""扩展智能体角色（追加，不改 registry.py 原有 dev/qa/reviewer）。

流水线里"多个智能体分别完成对应任务"要看得见：每个角色有独立标识、
独立产物和独立事件。这里注册五个专职角色，各写各的交付文档/代码，
全部沿用 B 侧执行客户端（LLM_EXEC_*），离线时用确定性模板。

导入本模块即完成注册，编排器按 role 分发时自然找到这些 handler。
"""

from __future__ import annotations

from pathlib import Path

import os
import sys

_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from contracts import TaskEnvelope, TaskResult  # noqa: E402
from agents.registry import (  # noqa: E402
    register, _execute as _base_execute, _generate_content, LiveGenerationError, generation_failure,
)

# 角色 → 显示名，写进产物和事件，作业 3 能看出是哪个智能体在干活
ROLE_LABELS: dict[str, str] = {
    "dev": "开发智能体",
    "qa": "测试智能体",
    "reviewer": "评审智能体",
    "analyst": "需求分析智能体",
    "architect": "架构设计智能体",
    "coder": "编码智能体",
    "test-engineer": "测试工程智能体",
    "integrator": "集成智能体",
    "delivery": "交付智能体",
}


def _run_specialist(
    env: TaskEnvelope, workspace: Path, mode: str, role: str
) -> TaskResult:
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)

    # 代码/测试/README 这类主产物交给原执行器，复用它的模板与契约校验，
    # 保证集成后的项目一定能跑、能测；专职角色只负责文档类产物。
    code_outputs = {
        name for name in env.outputs
        if name == "todo.py" or name == "README.md" or name.startswith("test_")
    }
    if code_outputs:
        result = _base_execute(env, workspace, mode, role)
        label = ROLE_LABELS.get(role, role)
        result.summary = f"{label}({role}) / " + result.summary
        return result

    filenames = env.outputs or [f"{role}-{env.task_id.lower()}.md"]
    label = ROLE_LABELS.get(role, role)
    written: list[str] = []
    called = False
    model = None
    reasons: list[str] = []
    file_sources: dict[str, str] = {}

    for filename in filenames:
        target = workspace / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        # 文档也走 registry 的统一生成流程：带项目背景、按角色给写法要求、
        # 校验不通过就带错误让模型改一版，仍不行才用模板兜底。
        try:
            content, called_one, model_one, error = _generate_content(filename, env, mode, workspace)
        except LiveGenerationError as error:
            return generation_failure(env, error, written)
        if called_one:
            called = True
            model = model_one or model
        if error:
            reasons.append(f"{filename}: {error}")
        # styles.css 来自作业1固定样式契约（确定性套用，非模型自由发挥，也不是回退骨架）
        file_sources[filename] = (
            "llm" if called_one and not error
            else "rule" if filename.lower() == "styles.css" and not error
            else "template"
        )
        target.write_text(content, encoding="utf-8", newline="")
        written.append(filename)

    summary = f"{label}({role}) 完成 {len(written)} 个产物：" + ", ".join(written)
    if "llm" in file_sources.values():
        summary += f"；模型真实生成，模型={model}"
        if "rule" in file_sources.values():
            summary += "；styles.css 由作业1固定样式契约确定性套用"
    elif "rule" in file_sources.values():
        summary += "；作业1固定样式契约确定性套用"
    elif mode == "live":
        summary += "；模型未生成可用内容，已回退模板"
    else:
        summary += "；离线模板产出"
    if reasons:
        summary += "；" + "；".join(reasons[:2])

    return TaskResult(
        task_id=env.task_id,
        status="done",
        outputs=written,
        model_called=called,
        model=model,
        mode=mode,
        source=(
            "llm" if "llm" in file_sources.values()
            else "rule" if "rule" in file_sources.values()
            else "template"
        ),
        source_detail="；".join(reasons),
        file_sources=file_sources,
        summary=summary,
    )


@register("analyst")
def _analyst(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
    return _run_specialist(env, workspace, mode, "analyst")


@register("architect")
def _architect(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
    return _run_specialist(env, workspace, mode, "architect")


@register("coder")
def _coder(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
    return _run_specialist(env, workspace, mode, "coder")


@register("test-engineer")
def _test_engineer(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
    return _run_specialist(env, workspace, mode, "test-engineer")


@register("integrator")
def _integrator_agent(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
    return _run_specialist(env, workspace, mode, "integrator")


@register("delivery")
def _delivery_agent(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
    return _run_specialist(env, workspace, mode, "delivery")
