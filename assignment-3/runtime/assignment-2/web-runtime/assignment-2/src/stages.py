"""阶段执行器：把流水线拆成独立、可观测、可交互的阶段。

每个阶段统一做四件事：
1. 执行前写 stages/NN-key.json（status=running），运行时长与阶段产物落盘；
2. 阶段开始/结束各发一条事件，人工决策再发一条，作业 3 可逐阶段回放；
3. 阶段结束后过一道人工门（approve / reject / retry / skip）；
4. reject 直接终止流水线，retry 在 max_retry 内重跑该阶段。

交互来源有两种：
- --interactive：终端里逐阶段询问（非 tty 时自动 approve，避免卡死）；
- --decisions <json>：预置决策，形如 {"review":"approve","execute":"retry"}，
  便于在无 tty 环境演示交互与重试。
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from shared.observability import now_iso
from verification import unverified_receipt

DECISIONS = ("approve", "reject", "retry", "skip", "continue")


@dataclass
class StageState:
    index: int
    key: str
    name: str
    side: str
    status: str = "running"
    started_at: str = field(default_factory=now_iso)
    finished_at: str = ""
    duration_s: float = 0.0
    summary: str = ""
    artifacts: list[str] = field(default_factory=list)
    decision: str = "auto"
    attempts: int = 1
    mode: str = "offline"
    verification: dict[str, Any] = field(default_factory=unverified_receipt)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "key": self.key,
            "name": self.name,
            "side": self.side,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_s": self.duration_s,
            "summary": self.summary,
            "artifacts": self.artifacts,
            "decision": self.decision,
            "attempts": self.attempts,
            "mode": self.mode,
            "verification": self.verification,
        }


class StageRejected(Exception):
    """人工驳回阶段，流水线据此停止。"""

    def __init__(self, state: StageState) -> None:
        self.state = state
        super().__init__(f"阶段 {state.index:02d} {state.name} 被人工驳回")


class StageRunner:
    """统一的阶段外壳：状态落盘 + 事件留痕 + 人工门。"""

    def __init__(
        self,
        output_dir: str | Path,
        event_log: Any,
        *,
        interactive: bool = False,
        decisions: Optional[dict[str, str]] = None,
        max_retry: int = 1,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.stage_dir = self.output_dir / "stages"
        self.stage_dir.mkdir(parents=True, exist_ok=True)
        self.event_log = event_log
        self.interactive = interactive
        self.decisions = dict(decisions or {})
        self.max_retry = max(0, int(max_retry))
        self.history: list[StageState] = []

    def _save(self, state: StageState) -> None:
        target = self.stage_dir / f"{state.index:02d}-{state.key}.json"
        target.write_text(
            json.dumps(state.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _ask(self, state: StageState) -> str:
        if state.key in self.decisions:
            return self.decisions[state.key]
        if self.interactive and sys.stdin.isatty():
            print(f"\n--- 阶段 {state.index:02d} {state.name}（{state.side} 侧）---")
            if state.summary:
                print(f"  {state.summary[:160]}")
            if state.artifacts:
                print("  产物：" + ", ".join(state.artifacts[:6]))
            print("  确认(y) / 驳回(n) / 重试(r) / 跳过(s) [y]: ", end="", flush=True)
            answer = sys.stdin.readline().strip().lower() or "y"
            mapping = {
                "y": "approve", "yes": "approve", "": "approve",
                "n": "reject", "no": "reject",
                "r": "retry", "retry": "retry",
                "s": "skip", "skip": "skip",
            }
            return mapping.get(answer, "approve")
        return "approve"

    def run(
        self,
        key: str,
        name: str,
        side: str,
        fn: Callable[[], dict[str, Any]],
        *,
        mode: str = "offline",
    ) -> StageState:
        """执行一个阶段，返回最终状态；被驳回时抛 StageRejected。"""
        state = StageState(
            index=len(self.history) + 1, key=key, name=name, side=side, mode=mode
        )
        self._save(state)
        self.event_log.emit(
            "stage", f"stage-{state.index:02d}", f"开始：{name}", mode=mode
        )

        while True:
            started = time.monotonic()
            try:
                payload = fn() or {}
                status = str(payload.get("status", "done"))
                state.summary = str(payload.get("summary", ""))
                state.artifacts = [str(x) for x in payload.get("artifacts", [])]
                # 阶段必须交验证回执；没交就如实标 unverified，不默认为成功。
                receipt = payload.get("verification")
                state.verification = receipt if isinstance(receipt, dict) else unverified_receipt()
            except Exception as exc:  # 阶段失败也落盘，不吞异常细节
                status = "failed"
                state.summary = f"{type(exc).__name__}: {exc}"
                state.artifacts = []
                state.verification = unverified_receipt(
                    f"阶段执行异常：{type(exc).__name__}: {exc}"
                )
            state.duration_s = round(time.monotonic() - started, 3)

            # 把真实执行结果先写回状态，让人工门能识别「失败」并给出继续/重试选项。
            state.status = status
            # A failed planning gate cannot be bypassed by a manual skip.
            decision = "auto" if side == "A" and status == "failed" else self._ask(state)
            state.decision = decision
            if decision == "retry" and state.attempts <= self.max_retry:
                state.attempts += 1
                self.event_log.emit(
                    "gate", key, "人工要求重试阶段", state.summary, mode=mode
                )
                self._save(state)
                continue
            break

        if decision == "reject":
            state.status = "rejected"
        elif decision in ("skip", "continue"):
            # 人工选择跳过或「继续跑完」：保留本阶段原始报告，不伪造通过，
            # 但让后续阶段继续执行，至少产出可查看的结果。
            state.status = "skipped"
        else:
            state.status = status
        state.finished_at = now_iso()
        self._save(state)
        self.history.append(state)

        self.event_log.emit(
            "gate", key, f"阶段决策：{decision}", state.summary, mode=mode
        )
        self.event_log.emit(
            "stage", f"stage-{state.index:02d}", f"结束：{name}",
            f"{state.status} | {state.summary}", mode=mode,
        )
        if decision == "reject":
            raise StageRejected(state)
        return state

    def report(self) -> dict[str, Any]:
        states = [item.to_dict() for item in self.history]
        return {
            "generated_at": now_iso(),
            "stage_count": len(states),
            "passed": all(
                item["status"] in ("done", "skipped") for item in states
            ),
            "stages": states,
            "summary": (
                f"{len(states)} 个独立阶段，"
                f"{sum(1 for s in states if s['decision'] != 'approve')} 个人工干预"
            ),
        }
