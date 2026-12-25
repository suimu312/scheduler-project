"""统一的 JSON Lines 事件流工具。

作业 1、2 都用它追加写 events.jsonl；作业 3 只读这个文件做展示。
每条事件一行 JSON，只追加不覆盖，便于回放整个过程。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional


def now_iso() -> str:
    """带时区的 ISO8601 时间，精确到秒。"""
    return datetime.now().astimezone().isoformat(timespec="seconds")


class EventLog:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(
        self,
        stage: str,
        actor: str,
        action: str,
        result: str = "",
        model_called: bool = False,
        model: Optional[str] = None,
        mode: str = "offline",
    ) -> dict[str, Any]:
        event = {
            "ts": now_iso(),
            "stage": stage,
            "actor": actor,
            "action": action,
            "result": result,
            "model_called": model_called,
            "model": model,
            "mode": mode,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        events: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                events.append(json.loads(line))
        return events

    def __iter__(self) -> Iterator[dict[str, Any]]:
        return iter(self.read_all())

    def count(self) -> int:
        return len(self.read_all())
