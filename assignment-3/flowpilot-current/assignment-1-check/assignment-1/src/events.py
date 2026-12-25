# -*- coding: utf-8 -*-
"""运行事件流：作业3 的唯一数据源。

格式按总规范 7.2：JSON Lines，一行一条，字段固定
    ts / stage / actor / action / result / model_called / model / mode
额外多带 run_id 与 seq，便于作业3 分 run 回放、按序号排序。

stage 取值：idea | proposal | discussion | requirement | design | tasks | review

这七个取的是 am-workflow SDLC 模板（`templates/sdlc_workflow.json`）的 phase key，
只差 `execution` / `delivery` —— 那两段是作业2 的活，我们交到设计规格为止。
和总规范 7.2 的枚举对照：proposal / discussion / review 是对应项，其余四个是本作业的
内部阶段（idea 读输入、requirement 出设计图、design+tasks 出施工图），
已在 assignment-1/README.md 写明，作业3 按前缀过滤即可，不认也不影响。
"""

from __future__ import annotations

import datetime as _dt
import json
import pathlib
from typing import Any, Callable, Dict, List, Optional

STAGES = ("idea", "proposal", "discussion", "requirement", "design", "tasks", "review")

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
        # 最后一条事件停在哪个阶段：运行中断时用它标「断在哪一步」，比硬写一个阶段准
        self.last_stage = STAGES[0]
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
        self.last_stage = stage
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

    def entries(self) -> List[Dict[str, Any]]:
        """读回已落盘的事件，供断点续跑恢复状态与页面回填进度。"""
        if not self.path.exists():
            return []
        out: List[Dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(event, dict):
                    out.append(event)
        return out

    @classmethod
    def resume(cls, path: str | pathlib.Path, run_id: str, mode: str,
               model: str, sink: Optional[EventSink] = None) -> "EventLog":
        """接着已有 events.jsonl 追加写，恢复 seq / started_at / last_stage。"""
        log = cls(path, run_id=run_id, mode=mode, model=model, fresh=False, sink=sink)
        rows = log.entries()
        if rows:
            log.seq = max(int(e.get("seq") or 0) for e in rows)
            log.started_at = str(rows[0].get("ts") or log.started_at)
            last = str(rows[-1].get("stage") or "")
            if last in STAGES:
                log.last_stage = last
        return log
