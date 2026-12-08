"""扩展智能体角色（追加，不改 registry.py 原有 dev/qa/reviewer）。

流水线里"多个智能体分别完成对应任务"要看得见：每个角色有独立标识、
独立产物和独立事件。这里注册五个专职角色，各写各的交付文档/代码，
全部沿用 B 侧执行客户端（LLM_EXEC_*），离线时用确定性模板。

导入本模块即完成注册，编排器按 role 分发时自然找到这些 handler。
"""

from __future__ import annotations

import json
from pathlib import Path

import os
import sys

_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from contracts import TaskEnvelope, TaskResult  # noqa: E402
from agents.registry import (  # noqa: E402
    register, _execution_client, _strip_code_fence, _execute as _base_execute,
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


def _template(filename: str, env: TaskEnvelope, role: str) -> str:
    label = ROLE_LABELS.get(role, role)
    if filename.lower().endswith(".md"):
        return (
            f"# {label}任务产出：{env.task_id}\n\n"
            f"- 角色：{label}（{role}）\n"
            f"- 规格引用：{env.spec_ref}\n"
            f"- 任务描述：{env.description}\n"
            f"- 验收标准：{json.dumps(env.acceptance, ensure_ascii=False)}\n\n"
            "## 交付说明\n\n"
            "本文件由对应智能体生成，作为流水线该阶段的独立产物。\n"
        )
    return (
        f'"""由 {label} 生成的模块。"""\n\n'
        f"TASK_ID = {json.dumps(env.task_id)}\n"
        f"ROLE = {json.dumps(role)}\n"
        f"SPEC_REF = {json.dumps(env.spec_ref)}\n\n"
        "def run():\n"
        f"    return {json.dumps(env.description)}\n"
    )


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

    for filename in filenames:
        target = workspace / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        content = _template(filename, env, role)
        if mode == "live":
            try:
                response = _execution_client("live").call(
                    f"你是{label}，请完成这个任务并给出交付内容（只输出正文）：\n"
                    f"任务：{env.description}\n规格引用：{env.spec_ref}\n"
                    f"验收：{json.dumps(env.acceptance, ensure_ascii=False)}",
                    system="你是严谨的项目交付智能体，只输出交付正文。",
                )
                if response.called and response.text.strip():
                    content = _strip_code_fence(response.text)
                    called = True
                    model = response.model
            except Exception:
                pass  # 模型不可用时用模板，保证流程不断
        target.write_text(content, encoding="utf-8")
        written.append(filename)

    return TaskResult(
        task_id=env.task_id,
        status="done",
        outputs=written,
        model_called=called,
        model=model,
        mode=mode,
        summary=(
            f"{label}({role}) 完成 {len(written)} 个产物："
            + ", ".join(written)
            + (f"；模型真实生成，模型={model}" if called else "；离线模板产出")
        ),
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
