"""线上评测 · 第 1/2 步：采集 traces → 筛选采样（视频三·1、三·2）。

Agent 评测和普通 AI 评测的区别之一：会用大量线上真实数据。
线上 Agent 持续跑，产生行为轨迹（trace）；数据量小时全量纳入，
量大（大规模 C 端）抽 5%–10%，但筛选要小心——漏掉高价值案例会影响体验判断。

本模块：
1. collect_traces()   从 events.jsonl + 任务结果 + 评测报告组织成 trace；
                      多轮对话输入统一成 history 格式（视频二·3）。
2. sample_traces()    确定性分层采样：高价值案例强制保留 + 其余按比例 seed 抽样；
                      高价值判定覆盖严重错误/失败/闸门驳回/低分/模型调用，
                      正好对应视频「漏掉高价值案例会影响体验判断」的提醒。
3. to_eval_cases()    把 trace 转成评估器可消费的 case（见 evaluators.py）。

原则：采样可复现（seed 固定）、每一条被保留/排除都有理由、缺数据不编造。
零外部依赖，可独立单测。

用法：
    python src/traces.py --output-dir outputs/eval-demo --rate 0.1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Optional

__all__ = [
    "collect_traces", "sample_traces", "to_eval_cases", "write_trace_sample",
    "DEFAULT_SAMPLE_RATE", "HIGH_VALUE_TAGS",
]

DEFAULT_SAMPLE_RATE = 0.08  # 视频给的 5%–10% 区间中值
HIGH_VALUE_TAGS = (
    "severe-error", "test-failed", "gate-rejected", "low-score",
    "model-called", "remediation", "artifact-missing",
)


def _read_json(path: Path) -> Optional[dict[str, Any]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not path.exists():
        return items
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                items.append(item)
        except ValueError:
            continue
    return items


def _stable_rank(key: str, seed: int) -> float:
    """确定性哈希排序值：同一 trace + seed 永远得到同一采样结果，不用随机状态。"""
    digest = hashlib.sha256(f"{seed}:{key}".encode("utf-8")).hexdigest()
    return int(digest[:16], 16) / 0xFFFFFFFFFFFFFFFF


def collect_traces(output_dir: Path | str) -> list[dict[str, Any]]:
    """把一次运行的产物组织成轨迹列表。

    每条 trace = 一个业务/任务单元的事件序列：
    - trace_id：任务 id 或阶段 id（缺任务结果时按阶段聚合）
    - history：多轮对话格式 [{role, content, ts}]（视频二·3 的输入格式）
    - steps：原始事件（可回放）
    - signals：质量信号（来自评测/测试/处置报告），供高价值筛选与归因使用
    """
    out = Path(output_dir)
    events = _read_jsonl(out / "events.jsonl")
    # 执行器按 task_id 逐个落盘 task-results/<id>.json，并不存在 __index__.json。
    # 逐文件读回，才能让线上评测看到任务的最终状态而不是只凭事件日志猜测。
    task_results: dict[str, dict[str, Any]] = {}
    results_dir = out / "task-results"
    if results_dir.is_dir():
        for path in sorted(results_dir.glob("*.json")):
            if path.name.startswith("__"):
                continue
            item = _read_json(path)
            if isinstance(item, dict) and item.get("task_id"):
                task_results[str(item["task_id"])] = item
    plan = _read_json(out / "orchestration-plan.json") or {}
    tasks = {t["task_id"]: t for t in plan.get("tasks", []) if isinstance(t, dict) and "task_id" in t}
    stages = [_read_json(path) or {} for path in sorted((out/"stages").glob("*.json"))]
    eval_report = _read_json(out / "evaluation-report.json") or {}
    test_report = _read_json(out / "test-report.json") or {}
    remed = _read_json(out / "remediation-report.json") or {}

    # 按 task_id / actor 分桶；没有 task 的事件归到 "stage:<stage>" 桶
    buckets: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        tid = ev.get("task_id")
        key = f"task:{tid}" if tid else f"stage:{ev.get('stage') or 'unknown'}"
        buckets.setdefault(key, []).append(ev)

    severe_codes = [
        item.get("code") for item in (eval_report.get("severe_errors") or {}).get("items", [])
        if isinstance(item, dict) and item.get("code")
    ]
    grade = (eval_report.get("north_star") or {}).get("grade")
    north = (eval_report.get("north_star") or {}).get("value")
    gate = (eval_report.get("north_star") or {}).get("gate_passed")
    test_failed = bool(test_report) and test_report.get("passed") is False
    remediated = bool(remed) and (remed.get("cycles") or 0) > 0
    failed_checks = [c.get("name") for c in test_report.get("checks", [])
                     if isinstance(c, dict) and c.get("exit_code") not in (0, None)]

    traces: list[dict[str, Any]] = []
    for key in sorted(buckets):
        steps = sorted(buckets[key], key=lambda e: (e.get("seq") or 0))
        history = []
        for ev in steps:
            # 事件 → 多轮 history：operator/human 的处置算 user，其余按 actor 记 assistant/tool
            role = "user" if ev.get("actor") in ("human", "operator") else "assistant"
            content = f"[{ev.get('stage')}] {ev.get('action')}"
            if ev.get("result"):
                content += f" → {str(ev['result'])[:300]}"
            history.append({
                "role": role, "content": content, "ts": ev.get("ts"),
                "seq": ev.get("seq"),
            })
        task_id = key.split(":", 1)[1] if key.startswith("task:") else None
        result_hint: dict[str, Any] = {}
        if task_id and isinstance(task_results.get(task_id), dict):
            result_hint = {k: v for k, v in task_results[task_id].items()
                           if k in ("status", "source", "model", "model_called", "functional_status",
                                    "attempts", "feedback", "summary")}
        # Give judges independent evidence from the plan, actual files and stage receipts.
        task = tasks.get(task_id, {})
        files = task.get("outputs", [])
        facts = [f"测试报告通过={not test_failed}，失败项={failed_checks}" if test_failed is not None else "测试结果缺失"]
        if task_id:
            facts.extend(f"{name} 在交付目录存在={(out/'deliverables'/name).is_file()}"
                         for name in files if isinstance(name, str) and Path(name).name == name)
            if result_hint:
                facts.append("任务结果文件：" + json.dumps(result_hint, ensure_ascii=False)[:500])
        else:
            facts.extend(str(st.get("name"))+" "+str(st.get("status"))+" "+str(st.get("summary"))[:155]
                         for st in stages if st.get("index", 99) <= 10)
        signals = {
            "facts": facts,
            "question": f"根据真实执行记录，{key} 的执行进展、产出或异常是什么？只评价该阶段或任务的执行摘要。",
            "severe_codes": severe_codes,
            "grade": grade,
            "north_star": north,
            "gate_passed": gate,
            "test_failed": test_failed,
            "failed_checks": failed_checks,
            "remediated": remediated,
            "model_called": any(e.get("model_called") for e in steps) or bool(result_hint.get("model_called")),
            "actor": (steps[0].get("actor") if steps else None),
            "stage": (steps[0].get("stage") if steps else None),
            **result_hint,
        }
        traces.append({
            "trace_id": key,
            "run_id": (steps[0].get("run_id") if steps else None),
            "task_id": task_id,
            "history": history,
            "steps": steps,
            "signals": signals,
        })
    return traces


def high_value_tags(trace: dict[str, Any]) -> list[str]:
    """高价值判定：命中任一标签即强制保留，不参与比例抽样。"""
    sig = trace.get("signals") or {}
    tags: list[str] = []
    if sig.get("severe_codes"):
        tags.append("severe-error")
    if sig.get("test_failed") or sig.get("failed_checks"):
        tags.append("test-failed")
    if sig.get("gate_passed") is False:
        tags.append("gate-rejected")
    try:
        if sig.get("north_star") is not None and float(sig["north_star"]) < 0.8:
            tags.append("low-score")
    except (TypeError, ValueError):
        pass
    if sig.get("model_called"):
        tags.append("model-called")
    if sig.get("remediated"):
        tags.append("remediation")
    if "ARTIFACT_MISSING" in (sig.get("severe_codes") or []) or "CORE_FILE_MISSING" in (sig.get("severe_codes") or []):
        tags.append("artifact-missing")
    return [t for t in tags if t in HIGH_VALUE_TAGS]


def sample_traces(
    traces: list[dict[str, Any]], *,
    rate: float = DEFAULT_SAMPLE_RATE,
    seed: int = 42,
    min_high_value: int = 1,
    full_if_small: int = 20,
) -> dict[str, Any]:
    """确定性分层采样：高价值强制保留 + 其余按 rate 比例抽样。

    视频原文：数据量小就全量纳入；量大（大规模 C 端）才抽 5%–10%。
    所以 total <= full_if_small 时直接全量，避免小样本恰好抽空导致「无数据可评」。
    返回 selected / excluded 都带理由，避免「漏掉高价值案例」却无从察觉。
    min_high_value>0 时即使 rate=0 也至少保留 1 条高价值（若存在）。
    """
    rate = max(0.0, min(1.0, float(rate)))
    if len(traces) <= full_if_small:
        selected_small = [{
            "trace_id": t["trace_id"], "decision": "include",
            "reason": "full-small-dataset" if not high_value_tags(t) else "high-value",
            "tags": high_value_tags(t), "trace": t,
        } for t in traces]
        return {
            "total": len(traces), "sampled": len(selected_small), "rate": rate,
            "seed": seed, "high_value_total": sum(1 for t in traces if high_value_tags(t)),
            "high_value_kept": sum(1 for s in selected_small if s["tags"]),
            "selected": selected_small, "excluded": [],
            "summary": f"数据量 {len(traces)} 条 ≤ {full_if_small}，按视频原则全量纳入评测（不抽样）",
        }
    forced, pool = [], []
    for trace in traces:
        tags = high_value_tags(trace)
        if tags:
            forced.append((trace, tags))
        else:
            pool.append(trace)

    # 高价值取前 min_high_value 条强制保留（按 trace_id 排序保证确定性）
    forced.sort(key=lambda pair: pair[0]["trace_id"])
    keep_forced = forced[:max(0, min_high_value)] if min_high_value > 0 else []
    rest_forced = forced[len(keep_forced):]

    # 其余高价值 + 普通池一起按比例抽样（用稳定哈希而非 random，跨进程可复现）
    sampled = [pair[0] for pair in rest_forced] + pool
    sampled = [t for t in sampled if _stable_rank(t["trace_id"], seed) < rate]

    selected: list[dict[str, Any]] = []
    for trace, tags in keep_forced:
        selected.append({
            "trace_id": trace["trace_id"], "decision": "include",
            "reason": "high-value", "tags": tags, "trace": trace,
        })
    for trace in sampled:
        tags = high_value_tags(trace)
        selected.append({
            "trace_id": trace["trace_id"], "decision": "include",
            "reason": "high-value" if tags else "ratio-sample",
            "tags": tags, "trace": trace,
        })
    selected.sort(key=lambda item: item["trace_id"])

    included_ids = {item["trace_id"] for item in selected}
    excluded = [{
        "trace_id": t["trace_id"], "decision": "exclude",
        "reason": "ratio-skip", "tags": high_value_tags(t),
    } for t in traces if t["trace_id"] not in included_ids]

    return {
        "total": len(traces),
        "sampled": len(selected),
        "rate": rate,
        "seed": seed,
        "high_value_total": len(forced),
        "high_value_kept": len(keep_forced) + sum(1 for s in selected if s["tags"]),
        "selected": selected,
        "excluded": excluded,
        "summary": (
            f"采集 {len(traces)} 条 trace，采样 {len(selected)} 条"
            f"（比例 {rate:.0%}，高价值 {len(forced)} 条全保留，seed={seed}）"
        ),
    }


def to_eval_cases(sample: dict[str, Any]) -> list[dict[str, Any]]:
    """trace → 评估器 case：把 history 与质量信号摊平成评估器认识的输入。"""
    cases: list[dict[str, Any]] = []
    for item in sample.get("selected", []):
        trace = item["trace"]
        sig = trace.get("signals") or {}
        steps = trace.get("steps") or []
        tool_calls = [s.get("actor") for s in steps if s.get("stage") == "execute"]
        result_text = " ".join(str(s.get("result") or "") for s in steps)[:1200]
        cases.append({
            "case_id": trace["trace_id"],
            "trace_id": trace["trace_id"],
            "question": sig.get("question"),
            "history": trace.get("history") or [],
            "answer": result_text,
            "keywords": sig.get("keywords") or [],
            "facts": sig.get("facts") or [],
            "fabricated": sig.get("fabricated") or [],
            "tools_used": tool_calls,
            "tools_expected": sig.get("tools_expected") or [],
            "tools_forbidden": sig.get("tools_forbidden") or [],
            "test_passed": None if sig.get("test_failed") is None else not sig["test_failed"],
            "expected_files": sig.get("expected_files") or [],
            "present_files": sig.get("present_files") or [],
            "severe_codes": sig.get("severe_codes") or [],
            "final_status": sig.get("status"),
            "task_attempts": sig.get("attempts"),
            "task_feedback": str(sig.get("feedback") or "")[:300],
            "source": "online-trace",
            "tags": item.get("tags") or [],
        })
    return cases


def write_trace_sample(sample: dict[str, Any], output_dir: Path | str) -> dict[str, Path]:
    """落盘 trace-sample.json（只写摘要 + 决策，trace 全文内嵌便于作业 3 展示）。"""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "trace-sample.json"
    target.write_text(json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"json": target}


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="线上评测 · trace 采集与采样")
    parser.add_argument("--output-dir", required=True, help="运行产物目录")
    parser.add_argument("--rate", type=float, default=DEFAULT_SAMPLE_RATE, help="采样比例 0~1（视频建议 5%%–10%%）")
    parser.add_argument("--seed", type=int, default=42, help="确定性采样种子")
    args = parser.parse_args(argv)
    traces = collect_traces(Path(args.output_dir))
    sample = sample_traces(traces, rate=args.rate, seed=args.seed)
    write_trace_sample(sample, args.output_dir)
    print(sample["summary"])
    print(f"高价值标签分布：{[t for s in sample['selected'] for t in s['tags']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
