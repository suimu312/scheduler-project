"""作业 2 内部对接契约：任务信封、执行结果、编排计划、运行事件。

规划编排侧（成员 A）与执行交付侧（成员 B）只通过这里定义的结构对接，
不直接读对方内部实现。字段改动先同步本文件与 docs/contract.md，再通知对接方。

字段定义见 assignment-2/分工文档.md 第 5 节。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


# ---- 任务信封：A 下发给 B ---------------------------------------------

@dataclass
class TaskEnvelope:
    """编排器下发给某个角色执行器的任务。"""

    task_id: str
    role: str                                  # dev / qa / reviewer，对应 registry 里的 handler
    description: str
    inputs: dict[str, Any] = field(default_factory=dict)
    outputs: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    acceptance: list[str] = field(default_factory=list)
    spec_ref: str = ""                         # 对应规格章节编号，用于可追溯校验

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "role": self.role,
            "description": self.description,
            "inputs": self.inputs,
            "outputs": self.outputs,
            "depends_on": self.depends_on,
            "acceptance": self.acceptance,
            "spec_ref": self.spec_ref,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskEnvelope":
        return cls(
            task_id=data["task_id"],
            role=data.get("role", "dev"),
            description=data.get("description", ""),
            inputs=data.get("inputs", {}),
            outputs=data.get("outputs", []),
            depends_on=data.get("depends_on", []),
            acceptance=data.get("acceptance", []),
            spec_ref=data.get("spec_ref", ""),
        )


# ---- 执行结果：B 回写给 A ---------------------------------------------

@dataclass
class TaskResult:
    """单个任务执行完后回写给编排器的结果。

    status 取值：done / failed / needs_human
    mode 取值：live（真实模型）/ offline（离线自测或 mock）
    """

    task_id: str
    status: str = "failed"
    outputs: list[str] = field(default_factory=list)
    model_called: bool = False
    model: Optional[str] = None
    mode: str = "offline"
    feedback: str = ""
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "outputs": self.outputs,
            "model_called": self.model_called,
            "model": self.model,
            "mode": self.mode,
            "feedback": self.feedback,
            "summary": self.summary,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskResult":
        return cls(
            task_id=data["task_id"],
            status=data.get("status", "failed"),
            outputs=data.get("outputs", []),
            model_called=data.get("model_called", False),
            model=data.get("model"),
            mode=data.get("mode", "offline"),
            feedback=data.get("feedback", ""),
            summary=data.get("summary", ""),
        )


# ---- 编排计划：A 交给 B 的唯一静态交接文件 -----------------------------

@dataclass
class OrchestrationPlan:
    """任务清单 + 依赖图 + 波次 + 关键路径 + 策略。"""

    spec_id: str
    tasks: list[dict[str, Any]] = field(default_factory=list)
    dag: dict[str, list[str]] = field(default_factory=dict)
    waves: list[list[str]] = field(default_factory=list)
    critical_path: list[str] = field(default_factory=list)
    policies: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "spec_id": self.spec_id,
            "tasks": self.tasks,
            "dag": self.dag,
            "waves": self.waves,
            "critical_path": self.critical_path,
            "policies": self.policies,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "OrchestrationPlan":
        return cls(
            spec_id=data.get("spec_id", ""),
            tasks=data.get("tasks", []),
            dag=data.get("dag", {}),
            waves=data.get("waves", []),
            critical_path=data.get("critical_path", []),
            policies=data.get("policies", {}),
        )


# ---- 运行事件：双方追加写 events.jsonl，供作业 3 展示 -------------------

@dataclass
class Event:
    ts: str                                    # ISO8601，如 2026-12-08T13:00:00+08:00
    stage: str                                 # review / decompose / orchestrate / execute / integrate / test
    actor: str                                 # 任务编号或角色
    action: str
    result: str = ""
    model_called: bool = False
    model: Optional[str] = None
    mode: str = "offline"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts,
            "stage": self.stage,
            "actor": self.actor,
            "action": self.action,
            "result": self.result,
            "model_called": self.model_called,
            "model": self.model,
            "mode": self.mode,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Event":
        return cls(
            ts=data.get("ts", ""),
            stage=data.get("stage", ""),
            actor=data.get("actor", ""),
            action=data.get("action", ""),
            result=data.get("result", ""),
            model_called=data.get("model_called", False),
            model=data.get("model"),
            mode=data.get("mode", "offline"),
        )


STATUS_VALUES = ("done", "failed", "needs_human")
MODE_VALUES = ("live", "offline")
