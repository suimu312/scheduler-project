"""成员 A/B 共用的事件流入口。

在 shared.observability.EventLog 之上加三样作业 2 需要的东西：
- run_id：一次运行一个 id，作业 3 可以按 run 回放；
- seq：全局递增序号，前端可以按序渲染、断点续传；
- 结构化扩展字段：task_id / wave / attempt / duration_s / status。

写法仍然是 JSON Lines，一行一条，只追加不覆盖；
没有 run_id/seq 的旧事件也能被 read_all() 正常读出（向后兼容）。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from shared.observability import EventLog, now_iso  # noqa: E402

__all__ = ["A2EventLog", "EventLog", "now_iso", "get_event_log"]


class A2EventLog(EventLog):
    """带 run_id / seq 的事件流；父类 EventLog 的方法全部保留。"""

    def __init__(self, path: str | Path, run_id: str = "") -> None:
        super().__init__(path)
        self.run_id = run_id
        self._seq = self._max_seq()

    def _max_seq(self) -> int:
        """续写时从已有事件的 seq 接着编号，不重号。"""
        try:
            events = self.read_all()
        except (OSError, ValueError):
            return 0
        seqs = [int(item.get("seq", 0)) for item in events if isinstance(item, dict)]
        return max(seqs, default=0)

    def emit(
        self,
        stage: str,
        actor: str,
        action: str,
        result: str = "",
        model_called: bool = False,
        model: Optional[str] = None,
        mode: str = "offline",
        **extra: Any,
    ) -> dict[str, Any]:
        self._seq += 1
        event: dict[str, Any] = {
            "ts": now_iso(),
            "run_id": self.run_id,
            "seq": self._seq,
            "stage": stage,
            "actor": actor,
            "action": action,
            "result": result,
            "model_called": model_called,
            "model": model,
            "mode": mode,
        }
        for key, value in extra.items():
            if value is not None:
                event[key] = value

        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def run_events(self) -> list[dict[str, Any]]:
        """只取属于本 run 的事件（作业 3 按 run 过滤用）。"""
        if not self.run_id:
            return self.read_all()
        return [e for e in self.read_all() if e.get("run_id") == self.run_id]


def get_event_log(output_dir: str | Path, run_id: str = "") -> A2EventLog:
    """事件流固定落在 <outputs>/events.jsonl，供作业 3 展示。"""
    return A2EventLog(Path(output_dir) / "events.jsonl", run_id=run_id)
