"""成员 A/B 共用的事件流入口：统一从 shared.observability 取 EventLog。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from shared.observability import EventLog, now_iso  # noqa: E402

__all__ = ["EventLog", "now_iso", "get_event_log"]


def get_event_log(output_dir: str | Path) -> EventLog:
    """事件流固定落在 <outputs>/events.jsonl，供作业 3 展示。"""
    return EventLog(Path(output_dir) / "events.jsonl")
