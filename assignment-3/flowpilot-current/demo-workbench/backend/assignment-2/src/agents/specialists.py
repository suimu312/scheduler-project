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
from agents.registry import register, _execute as _base_execute  # noqa: E402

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
    # All roles share failure handling and evidence. A rejected model request
    # must not become a completed document or overwrite the previous artifact.
    if not env.outputs:
        env = TaskEnvelope.from_dict({**env.to_dict(), "outputs": [f"{role}-{env.task_id.lower()}.md"]})
    result = _base_execute(env, workspace, mode, role)
    label = ROLE_LABELS.get(role, role)
    result.summary = f"{label}({role}) / " + result.summary
    return result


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
