"""作业 2 内部对接契约：任务信封、执行结果、编排计划、运行事件、运行状态。

规划编排侧（成员 A）与执行交付侧（成员 B）只通过这里定义的结构对接，
不直接读对方内部实现。字段改动先同步本文件与 docs/contract.md，再通知对接方。

字段定义见 assignment-2/分工文档.md 第 5 节。
本版在 v1 基础上**只做增量**（新增字段都带默认值），B 侧旧代码不用改也能跑。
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
    estimate: int = 1                           # 工作量点数，编排器用来算关键路径/并行收益
    phase: str = ""                             # WBS 所属阶段（需求分析/架构设计/实现/集成/测试/评审/交付）
    subtasks: list[str] = field(default_factory=list)  # 任务内的子步骤/检查点，用于细化流程图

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
            "estimate": self.estimate,
            "phase": self.phase,
            "subtasks": self.subtasks,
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
            estimate=int(data.get("estimate") or 1),
            phase=data.get("phase", ""),
            subtasks=[str(item) for item in (data.get("subtasks") or [])],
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
    # 编排器回填的运行时信息（B 侧不必填）
    attempts: int = 1
    duration_s: float = 0.0
    # 致命失败：重试也没用（如预算耗尽、鉴权失败），编排器不再重试
    fatal: bool = False
    # 产物真实来源：llm（大模型生成）/ rule（规则模板真实实现）/
    # template（仅骨架）/ human（人工修改）。不能只看 mode=live 就当模型生成。
    source: str = "template"
    source_detail: str = ""
    functional_status: str = "unknown"  # implemented / skeleton / unverified / unknown
    file_sources: dict[str, str] = field(default_factory=dict)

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
            "attempts": self.attempts,
            "duration_s": round(self.duration_s, 3),
            "fatal": self.fatal,
            "source": self.source,
            "source_detail": self.source_detail,
            "functional_status": self.functional_status,
            "file_sources": dict(self.file_sources),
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
            attempts=int(data.get("attempts") or 1),
            duration_s=float(data.get("duration_s") or 0.0),
            fatal=bool(data.get("fatal") or False),
            source=data.get("source", "template"),
            source_detail=data.get("source_detail", ""),
            functional_status=data.get("functional_status", "unknown"),
            file_sources=dict(data.get("file_sources") or {}),
        )


# ---- 编排计划：A 交给 B 的唯一静态交接文件 -----------------------------

# WBS 阶段顺序与角色归属（参考组 1：阶段 → 任务 → 依赖）
PHASE_ORDER: tuple[str, ...] = ("需求分析", "架构设计", "实现", "集成", "测试", "评审", "交付")

ROLE_PHASE: dict[str, str] = {
    "analyst": "需求分析",
    "architect": "架构设计",
    "dev": "实现",
    "coder": "实现",
    "integrator": "集成",
    "qa": "测试",
    "test-engineer": "测试",
    "reviewer": "评审",
    "delivery": "交付",
}


DEFAULT_POLICIES: dict[str, Any] = {
    "max_retry": 1,
    "auto_rework_rounds": 2,     # live：任务失败或最终验收失败后，定位产物并完整复验的最大返工轮数
    "retry_backoff_s": 0.0,
    "retry_backoff_max_s": 60,
    "timeout_s": 900,
    "max_parallel": 4,
    "on_failure": "continue",   # continue：失败的依赖任务的下游标记 skipped；abort：整轮中止
    "human_gates": [],          # 任务号 / "role:qa" / "all"
    "final_gate": False,        # 全部任务跑完后、集成之前的人工验收门
}


@dataclass
class OrchestrationPlan:
    """任务清单 + 依赖图 + 波次 + 关键路径 + 策略。"""

    spec_id: str
    tasks: list[dict[str, Any]] = field(default_factory=list)
    dag: dict[str, list[str]] = field(default_factory=dict)
    waves: list[list[str]] = field(default_factory=list)
    critical_path: list[str] = field(default_factory=list)
    policies: dict[str, Any] = field(default_factory=dict)
    # 增量字段：给作业 3 画图/看指标用
    edges: list[dict[str, str]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    run_id: str = ""
    plan_version: int = 0
    phases: list[dict[str, Any]] = field(default_factory=list)
    schedule: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "spec_id": self.spec_id,
            "run_id": self.run_id,
            "tasks": self.tasks,
            "dag": self.dag,
            "waves": self.waves,
            "critical_path": self.critical_path,
            "policies": self.policies,
            "edges": self.edges,
            "metrics": self.metrics,
            "plan_version": self.plan_version,
            "phases": self.phases,
            "schedule": self.schedule,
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
            edges=data.get("edges", []),
            metrics=data.get("metrics", {}),
            run_id=data.get("run_id", ""),
            plan_version=int(data.get("plan_version") or 0),
            phases=data.get("phases", []),
            schedule=data.get("schedule", {}),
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


# ---- 运行状态：编排器落盘，支持断点查看与作业 3 回放 --------------------

TASK_STATES = (
    "pending",     # 未开始
    "ready",       # 依赖已满足，等待派发
    "running",     # 执行中
    "retrying",    # 失败后重试中
    "needs_human", # 等待人工门
    "rejected",    # 人工门驳回，等待返工
    "done",
    "failed",
    "skipped",     # 上游失败，本任务被跳过
    "blocked",     # 人工门连续驳回，终止
)

FINAL_STATES = ("done", "failed", "skipped", "blocked")

STATUS_VALUES = ("done", "failed", "needs_human")
MODE_VALUES = ("live", "offline")
