# -*- coding: utf-8 -*-
"""人工门：把「这一步能不能往下走」写成可核对的记录。

参考 am-workflow 的做法（人工审批是一等公民：门挂起、驳回必须带目标与反馈），
但我们的前提是「一条命令跑通」，所以门在这里是**记录 + 可选关卡**：

- 默认全部由程序判定并写进 `gates.json`（`decided_by=program`），不打断流水线；
- 传 `--stop-at <gate_id>` 时，跑到该门即停，状态写 `open`，等人拍板后重跑；
- 判定理由一律给程序事实（分数、条数、覆盖数），不写「看起来没问题」——
  这一条和评审 blocker 的事实核对是同一个原则。

状态机与 am-workflow 一致：`open` → `approved` / `rejected`。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any, Dict, List, Optional

# 顺序即流水线顺序；after 是该门检查哪个工件之后的位置。
GATES: tuple = (
    {
        "id": "gate_proposal", "name": "方案确认", "after": "proposal",
        "artifact": "proposal", "check": "consistency",
        "description": "确认收敛方案：多轮讨论的一致性是否达到配置阈值。",
    },
    {
        "id": "gate_requirement", "name": "需求确认", "after": "requirement",
        "artifact": "requirement", "check": "requirement",
        "description": "确认需求规格：条数是否够、验收是否可判定、原始需求有没有漏。",
    },
    {
        "id": "gate_design", "name": "设计审查", "after": "design",
        "artifact": "design", "check": "design",
        "description": "审查设计能否施工：契约字段齐全、依赖无环、每条需求都有任务接。",
    },
    {
        "id": "gate_review", "name": "评审裁决", "after": "review",
        "artifact": "design", "check": "review",
        "description": "评审结论与分数是否过线；未过线需人裁决能否交给作业2。",
    },
)

GATE_IDS: tuple = tuple(g["id"] for g in GATES)
GATE_BY_AFTER: Dict[str, Dict[str, Any]] = {g["after"]: g for g in GATES}

STATUSES = ("open", "approved", "rejected")


def gate_of(after: str) -> Optional[Dict[str, Any]]:
    return GATE_BY_AFTER.get(after)


def _now() -> str:
    return _dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def _row(gate: Dict[str, Any], status: str, note: str,
         facts: Optional[Dict[str, Any]] = None,
         decided_by: str = "program") -> Dict[str, Any]:
    if status not in STATUSES:
        raise ValueError(f"未知门状态：{status}（允许 {STATUSES}）")
    return {
        "id": gate["id"],
        "name": gate["name"],
        "after": gate["after"],
        "artifact": gate["artifact"],
        "check": gate["check"],
        "status": status,
        "decided_by": decided_by,
        "decided_at": _now(),
        "note": note,
        "facts": facts or {},
    }


def decide(after: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
    """按工序位置判定对应的门。ctx 缺失的键按「没有这个信息」处理，不抛异常。"""
    gate = gate_of(after)
    if gate is None:
        raise ValueError(f"工序 {after} 之后没有定义门（已定义：{list(GATE_BY_AFTER)}）")
    check = gate["check"]

    if check == "consistency":
        c = ctx.get("convergence") or {}
        mean, thr = c.get("final_score"), c.get("threshold")
        facts = {"final_score": mean, "threshold": thr,
                 "rounds": c.get("rounds_used") or c.get("rounds"),
                 "open_disputes": c.get("open_disputes")}
        if c.get("status") == "converged":
            return _row(gate, "approved",
                        f"一致性 {mean} ≥ 阈值 {thr}，"
                        f"{facts['rounds']} 轮收敛", facts)
        # 分数没到不等于方案不行，该由人决定接受与否 -> open，不判 rejected
        return _row(gate, "open",
                    f"一致性 {mean} 未达阈值 {thr}，需人决定是否接受当前口径", facts)

    if check == "requirement":
        r = ctx.get("requirement") or {}
        facts = {"count": r.get("count"), "acceptance_count": r.get("acceptance_count"),
                 "uncovered": r.get("uncovered"), "blockers": r.get("blockers")}
        if r.get("blockers"):
            return _row(gate, "rejected",
                        f"需求规格有 {len(r['blockers'])} 条阻塞问题，未修完不能往下走", facts)
        if r.get("uncovered"):
            return _row(gate, "open",
                        f"{r['uncovered']} 条原始需求没有落地（见 requirement-spec.trace.json），"
                        f"需人确认是否接受", facts)
        return _row(gate, "approved",
                    f"{r.get('count')} 条需求 / {r.get('acceptance_count')} 条验收，"
                    f"原始需求全部落地", facts)

    if check == "design":
        d = ctx.get("design") or {}
        facts = {"tasks": d.get("tasks"), "waves": d.get("waves"),
                 "coverage": d.get("coverage"), "coverage_total": d.get("coverage_total"),
                 "orphans": d.get("orphans")}
        if d.get("orphans"):
            return _row(gate, "rejected",
                        f"{len(d['orphans'])} 个任务不在需求范围内"
                        f"（{', '.join(str(x) for x in d['orphans'][:3])}…），已打回重写", facts)
        cov, total = d.get("coverage"), d.get("coverage_total")
        if total and cov is not None and cov < total:
            return _row(gate, "open",
                        f"需求覆盖 {cov}/{total}，有需求没有任务承接", facts)
        return _row(gate, "approved",
                    f"{d.get('tasks')} 个任务 / {d.get('waves')} 个并行波次 / "
                    f"覆盖 {cov}-{total}", facts)

    if check == "review":
        rv = ctx.get("review") or {}
        verdict, score, line = rv.get("verdict"), rv.get("score"), rv.get("pass_score")
        facts = {"verdict": verdict, "score": score, "pass_score": line}
        if verdict in ("passed", "passed_with_warnings"):
            return _row(gate, "approved",
                        f"评审 {verdict}（{score} ≥ 分数线 {line}），可交作业2", facts)
        return _row(gate, "open",
                    f"评审 {verdict}（{score}），需人裁决能否交付", facts)

    raise ValueError(f"未知的检查类型：{check}")


def compose(run_id: str, rows: List[Dict[str, Any]],
            stopped_at: str = "") -> Dict[str, Any]:
    """gates.json 的完整结构。没走到的门不出现在 rows 里，不补占位。"""
    return {
        "run_id": run_id,
        "schema": "gates/v1",
        "stopped_at": stopped_at or None,
        "summary": {
            "total": len(rows),
            "approved": sum(1 for r in rows if r["status"] == "approved"),
            "open": sum(1 for r in rows if r["status"] == "open"),
            "rejected": sum(1 for r in rows if r["status"] == "rejected"),
            "by_human": sum(1 for r in rows if r["decided_by"] == "human"),
        },
        "gates": rows,
    }


def to_markdown(doc: Dict[str, Any]) -> str:
    """gates.json → Markdown，供答辩时逐门念。"""
    lines = ["# 人工门记录", ""]
    if doc.get("stopped_at"):
        lines.append(f"> 本次运行在 `{doc['stopped_at']}` 处挂起，等人确认后重跑。")
        lines.append("")
    lines += ["| 门 | 位置 | 状态 | 判定方 | 依据 |", "|---|---|---|---|---|"]
    label = {"approved": "通过", "open": "待人确认", "rejected": "驳回"}
    for g in doc.get("gates") or []:
        lines.append(f"| {g.get('name', '')} | `{g.get('after', '')}` | "
                     f"{label.get(g.get('status'), g.get('status', ''))} | "
                     f"{'人' if g.get('decided_by') == 'human' else '程序'} | "
                     f"{str(g.get('note', '')).replace('|', '／')} |")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"
