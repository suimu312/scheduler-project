"""成员 B · P3：LLM 用量采集与汇总。

问题背景：model client 的 ``LLMResponse.usage``（token 数）散落在 decompose /
review / registry / evaluators 各处，流水线报告回答不了「这次跑调了几次模型、
花了多少 token、用了哪些模型」。本模块把用量作为一等可观测数据汇总进报告。

做法：``shared.llm.client`` 提供默认关闭的全局采集钩子，所有模型调用汇聚到
``LLMClient.call()`` 单一入口；本模块在流水线开跑前挂采集器、收尾时汇总落盘。

原则：offline 调用也记账（called=False，usage 为空），如实反映调用尝试；
token 缺失的字段记 0 并标注，不猜测；不改 CLI 机械退出码。
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from shared.llm import set_usage_collector  # noqa: E402

# 常见 usage 字段：不同服务命名略有差异，做别名归一
TOKEN_KEYS = {
    "prompt_tokens": ("prompt_tokens", "input_tokens", "promptTokens"),
    "completion_tokens": ("completion_tokens", "output_tokens", "completionTokens"),
    "total_tokens": ("total_tokens", "totalTokens", "total"),
}


def _pick(usage: dict[str, Any], canonical: str) -> int:
    for key in TOKEN_KEYS[canonical]:
        value = usage.get(key)
        if isinstance(value, (int, float)) and value >= 0:
            return int(value)
    return 0


class UsageLedger:
    """收集每次 ``LLMClient.call`` 的用量，产出结构化汇总。"""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def record(self, entry: dict[str, Any]) -> None:
        self.records.append(dict(entry))

    def summary(self) -> dict[str, Any]:
        calls = len(self.records)
        live = [r for r in self.records if r.get("called")]
        offline = calls - len(live)

        by_model: dict[str, dict[str, Any]] = {}
        totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        token_reported = 0  # 有多少次真实调用上报了 token
        for r in live:
            model = str(r.get("model") or "unknown")
            usage = r.get("usage") or {}
            toks = {k: _pick(usage, k) for k in TOKEN_KEYS}
            if any(usage.get(k) is not None for aliases in TOKEN_KEYS.values() for k in aliases):
                token_reported += 1
            for k in totals:
                totals[k] += toks[k]
            bucket = by_model.setdefault(model, {
                "calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
            })
            bucket["calls"] += 1
            for k in totals:
                bucket[k] += toks[k]

        result = {
            "calls": calls,
            "live_calls": len(live),
            "offline_calls": offline,
            "tokens": totals,
            "token_reported_calls": token_reported,
            "by_model": by_model,
            "note": (
                "token 为 0 且 token_reported_calls=0 表示模型服务未返回 usage 字段，"
                "非表示免费；offline 调用无 token。"
            ),
        }
        return result


def write_usage_report(summary: dict[str, Any], output_dir: Path) -> Path:
    target = Path(output_dir) / "usage-report.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


@contextmanager
def collect_usage(output_dir: Path) -> Iterator[UsageLedger]:
    """上下文：在窗口内采集用量，退出时自动汇总落盘 usage-report.json。

    采集器在退出时清除，避免影响后续或 A 侧调用； writer 在 finally 中执行，
    即使窗口内抛异常也保留已产生的用量记录。
    """
    ledger = UsageLedger()
    set_usage_collector(ledger.record)
    try:
        yield ledger
    finally:
        set_usage_collector(None)
        write_usage_report(ledger.summary(), output_dir)
