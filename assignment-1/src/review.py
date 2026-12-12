# -*- coding: utf-8 -*-
"""评审：设计规格进不了施工就驳回重写，通过才落成最终产物。

两道闸：
1. 程序闸（确定性）：design.validate_design 的结构检查，阻塞项一票否决；
2. 评审闸（模型 + 规则）：按五个维度打分（完整性/可执行性/可测试性/一致性/风险控制），
   低于 review_pass_score 或存在 blocker 就驳回，把意见原样回灌给设计方重写。

「可修正」是这一层的硬要求（作业1 第 6 步）：驳回不是结束，驳回必须带目标与修法，
重写后重新走两道闸，最多 max_review_rounds 轮。用尽仍不过就标 needs_human 交人，
不静默改成通过。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

import design as design_mod

DIMENSIONS = ("完整性", "可执行性", "可测试性", "一致性", "风险控制")

# 只有能被程序事实核对的理由够格当「一票否决」（见 _claim_holds）。
# 评审模型很爱把「细节没写全」标成 blocker，实测会拦住一份结构完全正确、
# 覆盖 5/5 的设计（它甚至会说 R3 没定义责任人，而 R3 正文写的就是借用人）。


def _normalize_judge(raw: Dict[str, Any], spec: Dict[str, Any] | None = None,
                     requirement: Dict[str, Any] | None = None) -> Dict[str, Any]:
    dims_raw = raw.get("dimensions") or {}
    dims: Dict[str, float] = {}
    for name in DIMENSIONS:
        try:
            dims[name] = float(dims_raw.get(name, raw.get("score", 0)))
        except (TypeError, ValueError):
            dims[name] = 0.0
    try:
        score = float(raw.get("score", sum(dims.values()) / len(dims)))
    except (TypeError, ValueError):
        score = 0.0
    covered = {ref for task in (spec or {}).get("tasks", [])
               for ref in task.get("requirement_refs", [])}
    tasks_by_id = {task["task_id"]: task for task in (spec or {}).get("tasks", [])}

    findings: List[Dict[str, str]] = []
    for item in raw.get("findings") or []:
        if not isinstance(item, dict):
            continue
        severity = str(item.get("severity", "minor")).lower()
        if severity not in ("blocker", "major", "minor"):
            severity = "minor"
        reason = str(item.get("blocking_reason") or "other").lower()
        target = str(item.get("target") or "-")
        message = str(item.get("message") or "")
        entry = {
            "code": "J-" + severity.upper(),
            "severity": severity,
            "target": target,
            "message": message,
            "fix": str(item.get("fix") or ""),
            "blocking_reason": reason,
        }
        if severity == "blocker" and not _claim_holds(reason, target, message, covered, tasks_by_id):
            entry["severity"] = "major"
            entry["code"] = "J-DEMOTED"
            entry["message"] = message + "（阻塞理由未经程序事实印证，已降级为建议，记入待人工确认）"
        findings.append(entry)
    return {"score": round(score, 2), "dimensions": dims,
            "findings": findings, "summary": str(raw.get("summary") or "")}


def _claim_holds(reason: str, target: str, message: str,
                 covered: set, tasks_by_id: Dict[str, Any]) -> bool:
    """核对评审给出的「阻塞理由」能不能被程序事实印证。

    实测评审模型会把「R3 没写清用短信还是邮件」标成 uncovered_requirement，
    实际 R3 已经有任务承接——理由不成立就不该一票否决。
    只认两种能被事实核对的理由：
      - uncovered_requirement：它点到的需求编号确实没有任何任务覆盖；
      - untestable_acceptance：它点到的任务确实没有验收条目。
    其它理由（细节不足、描述不清、缺场景）一律降级为建议，留档交人。
    """
    if reason == "uncovered_requirement":
        ids = set(re.findall(r"R\d+", f"{target} {message}"))
        return bool(ids) and any(rid not in covered for rid in ids)
    if reason == "untestable_acceptance":
        task = tasks_by_id.get(target)
        return bool(task) and not task.get("acceptance")
    return False


def review_design(planner: Any, spec: Dict[str, Any], requirement: Dict[str, Any],
                  cfg: Dict[str, Any], events: Any) -> Dict[str, Any]:
    pass_score = float(cfg.get("review_pass_score", 7))
    max_rounds = int(cfg.get("max_review_rounds", 2))
    rounds: List[Dict[str, Any]] = []
    current = spec
    verdict = "needs_human"

    for round_no in range(1, max_rounds + 1):
        program = design_mod.validate_design(current, requirement, cfg)
        judged = _normalize_judge(planner.judge_design(current, requirement),
                                  current, requirement)
        findings = list(program) + list(judged["findings"])
        blockers = [f for f in findings if f["severity"] == "blocker"]
        majors = [f for f in findings if f["severity"] == "major"]
        passed = not blockers and judged["score"] >= pass_score

        events.log("review", f"reviewer-{round_no}", "评审设计规格",
                   f"得分 {judged['score']:.2f}（分数线 {pass_score}），"
                   f"blocker {len(blockers)} / major {len(majors)} → "
                   f"{'通过' if passed else '驳回'}",
                   model_called=planner.is_live)
        for item in blockers + majors:
            events.log("review", f"reviewer-{round_no}",
                       "提出问题" if item in blockers else "提出建议",
                       f"[{item['severity']}] {item['target']} {item['message']}",
                       model_called=False)

        rounds.append({
            "round": round_no,
            "score": judged["score"],
            "dimensions": judged["dimensions"],
            "summary": judged["summary"],
            "blockers": blockers,
            "majors": majors,
            "minors": [f for f in findings if f["severity"] == "minor"],
            "passed": passed,
        })

        if passed:
            verdict = "passed" if not majors else "passed_with_warnings"
            break
        if round_no >= max_rounds:
            verdict = "needs_human"
            break

        # 驳回 → 带着意见重写（这一步就是「可修正」）
        events.log("review", "chair", "驳回并送修",
                   "；".join(f"{f['target']}: {f['message']}" for f in (blockers or majors)[:5]),
                   model_called=False)
        current = design_mod.build_design_spec(
            planner, requirement, cfg, events,
            findings=[f for f in findings if f["severity"] in ("blocker", "major")],
            previous=current,
        )

    return {
        "verdict": verdict,
        "rounds": rounds,
        "final_score": rounds[-1]["score"] if rounds else 0.0,
        "dimensions": rounds[-1]["dimensions"] if rounds else {},
        "design": current,
        "pass_score": pass_score,
        "max_rounds": max_rounds,
    }


def to_report(result: Dict[str, Any], requirement: Dict[str, Any],
              spec: Dict[str, Any]) -> Dict[str, Any]:
    """落盘用的评审报告（outputs/review-report.json）。"""
    status_map = {"passed": "通过", "passed_with_warnings": "通过（有建议项）",
                  "needs_human": "未通过，需人工介入"}
    return {
        "verdict": result["verdict"],
        "verdict_label": status_map.get(result["verdict"], result["verdict"]),
        "final_score": result["final_score"],
        "pass_score": result["pass_score"],
        "dimensions": result["dimensions"],
        "rounds": result["rounds"],
        "requirement_id": requirement.get("spec_id"),
        "design_spec_id": spec.get("spec_id"),
        "coverage": design_mod.coverage_matrix(spec, requirement),
        "dimension_names": list(DIMENSIONS),
        "open_for_human": [
            {"target": f["target"], "message": f["message"], "fix": f.get("fix", "")}
            for f in (result["rounds"][-1]["majors"] if result["rounds"] else [])
            if f.get("code") == "J-DEMOTED"
        ],
    }
