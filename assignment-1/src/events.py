# -*- coding: utf-8 -*-
"""运行事件流：作业3 的唯一数据源。

格式按总规范 7.2：JSON Lines，一行一条，字段固定
    ts / stage / actor / action / result / model_called / model / mode
额外多带 run_id 与 seq，便于作业3 分 run 回放、按序号排序。

stage 取值：solution-gen | convergence | requirement | design | review
（前三个在规范给的枚举里；requirement / design 是作业1 的内部阶段，
 已在 assignment-1/README.md 里写明，作业3 按前缀过滤即可，不认也不影响。）
"""

from __future__ import annotations

import datetime as _dt
import json
import pathlib
from typing import Any, Callable, Dict, Optional

STAGES = ("solution-gen", "convergence", "requirement", "design", "review")

# 订阅者：每写一条事件就同步回调一次，参数是刚写下的那条事件字典。
# Web / 作业3 用它做 SSE 实时推送，不必轮询文件。
EventSink = Callable[[Dict[str, Any]], None]


def now_iso() -> str:
    """本地时区带偏移的时间戳，形如 2026-12-10T15:04:05+08:00。"""
    return _dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


class EventLog:
    """追加写 JSONL。文件级只追加，不覆盖；换 run 由调用方决定是否清空。"""

    def __init__(self, path: str | pathlib.Path, run_id: str, mode: str,
                 model: str, fresh: bool = True, sink: Optional[EventSink] = None):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.mode = mode
        self.model = model
        self.seq = 0
        self.started_at = now_iso()
        self.sink = sink
        if fresh and self.path.exists():
            self.path.unlink()

    def log(self, stage: str, actor: str, action: str, result: str,
            model_called: Optional[bool] = None,
            model: Optional[str] = None,
            extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if stage not in STAGES:
            raise ValueError(f"未知 stage: {stage}（允许 {STAGES}）")
        self.seq += 1
        called = bool(model_called) if model_called is not None else (self.mode == "live")
        event: Dict[str, Any] = {
            "ts": now_iso(),
            "stage": stage,
            "actor": actor,
            "action": action,
            "result": result,
            "model_called": called,
            "mode": self.mode,
            "run_id": self.run_id,
            "seq": self.seq,
        }
        if called:
            event["model"] = model or self.model
        elif model:
            event["model"] = model
        if extra:
            for key, value in extra.items():
                if key not in event:
                    event[key] = value
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        if self.sink is not None:
            # 订阅方出错不能把流水线带崩：事件流本身是旁路
            try:
                self.sink(event)
            except Exception:  # noqa: BLE001 - 旁路回调，任何异常都吞掉
                pass
        return event

    def count(self) -> int:
        if not self.path.exists():
            return 0
        return sum(1 for _ in self.path.open("r", encoding="utf-8"))
