"""运行事件记录：各组统一追加写 events.jsonl，供作业 3 展示。"""

from .events import EventLog, now_iso

__all__ = ["EventLog", "now_iso"]
