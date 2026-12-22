"""线上评测 · 第 5/6 步：出错归因 + bad case 沉淀回归数据集。

视频三·5、三·6：评估器给出出错原因后要定位是哪一环出的问题
（工具 / 记忆 / 计划 / 反思 / 观察轨迹），再把案例沉淀进 CI 或 benchmark，
下个版本前针对归因做修复，回归数据集再跑一遍，通过后才上线。

本模块：
1. attribute()          单条 bad case → 能力维度归因（确定性打分 + 证据 + 置信度）
2. attribute_all()      批量归因 + 分布统计
3. build_regression()   把 bad case 连同归因沉淀成回归数据集（history 输入格式、内容指纹去重、版本）
4. check_regression()   回归验证：同一批 case 修复后再跑，确认 bad 归零/下降才放行上线

归因规则映射（评估器类型 / 严重错误码 → 能力维度）：
- tool           工具选择、工具调用失败、禁用工具
- memory         多轮记忆、history 矛盾
- planning       计划/分解缺步
- reflection     反思无效或缺失
- observation    观察轨迹覆盖不足
- content        忠实度/幻觉、相关性、内容校验
- environment    测试失败、干净环境、产物缺失、集成/交付失败

原则：归因给「最可疑维度 + 次因」，每条都带可追溯证据；不确定就标 unknown，
不硬凑；回归集按内容指纹去重，重复运行不产生重复 case。零外部依赖。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

__all__ = [
    "CAPABILITIES", "attribute", "attribute_all", "build_regression",
    "check_regression", "write_attribution_report",
]

CAPABILITIES: dict[str, str] = {
    "tool": "工具调用 / 工具选择",
    "memory": "多轮记忆 / 上下文延续",
    "planning": "计划 / 任务分解",
    "reflection": "反思 / 自我修正",
    "observation": "观察轨迹",
    "content": "内容质量 / 忠实度",
    "environment": "环境 / 交付 / 测试",
    "unknown": "归因不明",
}

# 评估器类型 → 归因维度（一条 bad 可能多个维度命中，取分高者）
_TYPE_TO_CAP: dict[str, str] = {
    "tool_selection": "tool",
    "multi_turn_memory": "memory",
    "planning": "planning",
    "reflection": "reflection",
    "observation": "observation",
    "faithfulness": "content",
    "response_relevance": "content",
    "test_pass": "environment",
    "artifact_completeness": "environment",
}

# 严重错误码 → 归因维度
_CODE_TO_CAP: dict[str, str] = {
    "UNIT_TEST_CASE_FAILED": "content",
    "UNIT_TEST_FAILED": "environment",
    "TEST_SUITE_FAILED": "environment",
    "CLEAN_ENV_FAILED": "environment",
    "ARTIFACT_MISSING": "environment",
    "CORE_FILE_MISSING": "environment",
    "INTEGRATION_FAILED": "environment",
    "DELIVERY_FAILED": "environment",
    "INTERFACE_MISMATCH": "tool",
    "FUNCTIONAL_INCOMPLETE": "planning",
    "BUSINESS_INCOMPLETE": "planning",
    "MODULE_TEST_MISMATCH": "planning",
    "REVIEW_NO_GO": "content",
    "RUN_INCOMPLETE": "environment",
}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _fingerprint(payload: dict[str, Any]) -> str:
    """内容指纹：同一 case + 同一归因理由重复运行不产生新回归样本。"""
    stable = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(stable.encode("utf-8")).hexdigest()[:16]


def _cap_score(cap: str, result: dict[str, Any], case: dict[str, Any]) -> float:
    """维度打分：评估器类型 0.6 + 证据信号加权，最高不超 1。"""
    score = 0.0
    etype = str(result.get("type") or "")
    if _TYPE_TO_CAP.get(etype) == cap:
        score += 0.6
    reason = str(result.get("reason") or "")
    sig = case.get("signals") or {}
    codes = [str(c) for c in (case.get("severe_codes") or sig.get("severe_codes") or [])]
    if any(_CODE_TO_CAP.get(c) == cap for c in codes):
        score += 0.35
    # 从理由里的关键词补充证据权重（轻量、可解释，不靠模型猜）
    keywords: dict[str, tuple[str, ...]] = {
        "tool": ("工具", "tool", "接口"),
        "memory": ("记忆", "跨轮", "history", "context"),
        "planning": ("计划", "缺步", "分解", "骨架", "未完成"),
        "reflection": ("反思", "修正"),
        "observation": ("观察", "轨迹", "覆盖"),
        "content": ("幻觉", "伪造", "事实", "相关性", "失败"),
        "environment": ("环境", "干净", "产物", "集成", "交付", "测试"),
    }
    low = reason.lower()
    if any(k.lower() in low for k in keywords.get(cap, ())):
        score += 0.25
    return min(1.0, round(score, 4))


def attribute(result: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """单条 bad case 归因：返回主因 + 次因 + 证据 + 置信度。"""
    scores = {cap: _cap_score(cap, result, case) for cap in CAPABILITIES if cap != "unknown"}
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    primary, primary_score = ranked[0]
    secondary = [(cap, sc) for cap, sc in ranked[1:] if sc >= 0.3][:2]
    if primary_score < 0.3:
        primary, primary_score = "unknown", 0.0
        secondary = []
    sig = case.get("signals") or {}
    evidence = {
        "evaluator": result.get("evaluator"),
        "type": result.get("type"),
        "reason": result.get("reason"),
        "severe_codes": case.get("severe_codes") or sig.get("severe_codes") or [],
        "score_detail": {cap: sc for cap, sc in ranked if sc > 0},
    }
    confidence = "high" if primary_score >= 0.85 else ("medium" if primary_score >= 0.6 else "low")
    return {
        "case_id": result.get("case_id") or case.get("case_id") or "unknown",
        "trace_id": case.get("trace_id"),
        "bad_evaluator": result.get("evaluator"),
        "primary": primary,
        "primary_label": CAPABILITIES[primary],
        "confidence": confidence,
        "secondary": [{"cap": cap, "label": CAPABILITIES[cap], "score": sc} for cap, sc in secondary],
        "evidence": evidence,
    }


def attribute_all(
    results: list[dict[str, Any]], cases: list[dict[str, Any]],
) -> dict[str, Any]:
    """批量归因：只处理 bad=True 的结果，输出归因清单 + 能力维度分布。"""
    case_map = {str(c.get("case_id") or c.get("id")): c for c in cases}
    attributed: list[dict[str, Any]] = []
    for r in results:
        if not r.get("bad"):
            continue
        case = case_map.get(str(r.get("case_id")), {})
        attributed.append(attribute(r, case))
    dist: dict[str, int] = {}
    for a in attributed:
        dist[a["primary"]] = dist.get(a["primary"], 0) + 1
    return {
        "bad_total": len([r for r in results if r.get("bad")]),
        "attributed": attributed,
        "distribution": dist,
        "summary": (
            "无 bad case，无需归因"
            if not attributed
            else f"归因 {len(attributed)} 条 bad case，主因分布："
                 + "、".join(f"{CAPABILITIES[k]} {v}" for k, v in sorted(dist.items()))
        ),
    }


def build_regression(
    attribution_report: dict[str, Any],
    cases: list[dict[str, Any]],
    *,
    output_dir: Path | str,
    version: str = "v1",
) -> dict[str, Any]:
    """把 bad case + 归因沉淀成回归数据集。

    - 每条含 history 输入（视频二·3 的多轮格式）、期望信号、归因标签、内容指纹；
    - 按指纹去重，重复运行不重复入库；
    - 追加写 regression/cases.jsonl，供下个版本回归跑。
    """
    out = Path(output_dir)
    reg_dir = out / "regression"
    reg_dir.mkdir(parents=True, exist_ok=True)
    target = reg_dir / "cases.jsonl"

    existing: list[dict[str, Any]] = []
    if target.exists():
        for line in target.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    existing.append(json.loads(line))
                except ValueError:
                    continue
    seen = {item.get("fingerprint") for item in existing}
    case_map = {str(c.get("case_id") or c.get("id")): c for c in cases}

    added: list[dict[str, Any]] = []
    for attr in attribution_report.get("attributed", []):
        cid = attr.get("case_id")
        source = case_map.get(str(cid), {})
        payload = {
            "case_id": cid,
            "version": version,
            "bad_evaluator": attr.get("bad_evaluator"),
            "primary_capability": attr.get("primary"),
            "reason": (attr.get("evidence") or {}).get("reason"),
            "history": source.get("history") or [],
            "answer": source.get("answer"),
            "signals": {
                "severe_codes": source.get("severe_codes") or [],
                "tools_used": source.get("tools_used") or [],
            },
        }
        fp = _fingerprint(payload)
        if fp in seen:
            continue
        seen.add(fp)
        record = {
            "fingerprint": fp,
            "case_id": cid,
            "version": version,
            "created_at": _now(),
            "bad_evaluator": attr.get("bad_evaluator"),
            "primary_capability": attr.get("primary"),
            "primary_label": attr.get("primary_label"),
            "confidence": attr.get("confidence"),
            "reason": payload["reason"],
            "input": {"history": payload["history"], "answer": payload["answer"]},
            "expected": {"no_bad_case": True, "severe_codes_cleared": payload["signals"]["severe_codes"]},
            "source": "online-trace-bad-case",
        }
        added.append(record)

    if added:
        with target.open("a", encoding="utf-8") as fh:
            for rec in added:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    report = {
        "version": version,
        "path": str(target),
        "total_before": len(existing),
        "added": len(added),
        "total_after": len(existing) + len(added),
        "duplicate_skipped": len(attribution_report.get("attributed", [])) - len(added),
        "summary": (
            f"回归集 {target.name}：新增 {len(added)} 条，"
            f"去重跳过 {len(attribution_report.get('attributed', [])) - len(added)} 条，"
            f"累计 {len(existing) + len(added)} 条"
        ),
    }
    (reg_dir / "regression-build.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def check_regression(
    regression_file: Path | str,
    pack: Any,
    fixed_results: list[dict[str, Any]],
) -> dict[str, Any]:
    """回归验证：把回归集里的 case 用同一评测包重跑，确认 bad 清零才允许上线。

    fixed_results 是「修复后」的评测结果；按 case_id 对齐回归集。
    若回归集为空 → 无需回归（vacuous pass），如实标注 skipped。
    """
    path = Path(regression_file)
    records: list[dict[str, Any]] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    records.append(json.loads(line))
                except ValueError:
                    continue
    if not records:
        return {"passed": True, "skipped": True, "total": 0,
                "summary": "回归集为空，无需回归验证（vacuous pass）"}

    # 按 (case_id, evaluator) 精确对齐：当初是哪个评估器判坏的，那个评估器必须转好。
    # 不能因为同一 case 有别的评估器通过就算修复（那是假阳性）。
    by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    for r in fixed_results:
        by_pair[(str(r.get("case_id")), str(r.get("evaluator")))] = r

    still_bad: list[dict[str, Any]] = []
    no_result: list[str] = []
    for rec in records:
        cid = str(rec.get("case_id"))
        ev = str(rec.get("bad_evaluator") or "")
        fixed = by_pair.get((cid, ev))
        if fixed is None:
            no_result.append(f"{cid}/{ev}")
        elif fixed.get("bad") or fixed.get("passed") is not True:
            still_bad.append({
                "case_id": cid,
                "evaluator": ev,
                "capability": rec.get("primary_capability"),
                "fixed_verdict": fixed.get("passed"),
                "fixed_reason": fixed.get("reason"),
            })
    passed = not still_bad and not no_result
    return {
        "passed": passed,
        "skipped": False,
        "total": len(records),
        "fixed": len(records) - len(still_bad) - len(no_result),
        "still_bad": still_bad,
        "no_result": no_result,
        "summary": (
            f"回归 {len(records)} 条全部通过，可以上线"
            if passed
            else f"回归未通过：仍失败 {len(still_bad)} 条，缺结果 {len(no_result)} 条，禁止上线"
        ),
    }


def write_attribution_report(report: dict[str, Any], output_dir: Path | str) -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "attribution-report.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md = out / "attribution-report.md"
    lines = [
        "# 线上评测 · 出错归因",
        "",
        report.get("summary", ""),
        "",
        "## 归因明细",
        "",
        "| case | 主因 | 置信度 | 次因 | 证据 |",
        "|---|---|---|---|---|",
    ]
    for a in report.get("attributed", []):
        ev = a.get("evidence") or {}
        sec = "、".join(s["label"] for s in a.get("secondary", [])) or "—"
        reason = str(ev.get("reason") or "")[:60].replace("|", "\\|")
        lines.append(
            f"| {a['case_id']} | {a['primary_label']} | {a['confidence']} | {sec} | {reason} |")
    if not report.get("attributed"):
        lines.append("| — | 无 bad case | — | — | — |")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": target, "md": md}


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="线上评测 · 出错归因 + 回归沉淀")
    parser.add_argument("--eval-results", required=True, help="评估器结果 JSON（list）")
    parser.add_argument("--cases", required=True, help="case JSON（list）")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--version", default="v1")
    args = parser.parse_args(argv)
    results = json.loads(Path(args.eval_results).read_text(encoding="utf-8"))
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    attr = attribute_all(results, cases)
    write_attribution_report(attr, args.output_dir)
    build = build_regression(attr, cases, output_dir=args.output_dir, version=args.version)
    print(attr["summary"])
    print(build["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
