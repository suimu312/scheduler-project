"""成员 B · 评测后处置闭环：把「评测结论」变成「下一步该干什么」。

评测（evaluation.py）只回答"好不好"，本模块回答"不好之后怎么办"。
核心是一个确定性状态机，回答答辩里最容易被追问的问题：

    "不同评测不通过，用什么手段？人工审核还是重新跑一遍？"

答案是分诊 + 升级，而不是一刀切重跑或一刀切转人工：

  1. 分诊 triage()：按严重错误码 / 最低分维度，给本次失败配一个初始处置动作；
  2. 执行 executor：动作由调用方注入（pipeline 里是真的重跑阶段 / 人工门），
     本模块只做决策与记账，不碰产物；executor=None 时是 dry-run，只出处置计划；
  3. 复评：每轮执行后重新评测，量化判断是否改善（北极星 / 严重错误数 / 档位）；
  4. 升级：连续 N 轮无改善或预算耗尽 → 沿升级链升到更重的手段，直至 block。

五种处置动作（disposition）：
  - accept        达标放行，无需处置
  - rerun         原样重跑（测试执行 / 环境 / 交付类偶发失败）
  - regenerate    把错误原文回喂给模型/规则重生成产物（内容质量类失败）
  - human_review  转人工审核（需求 / 规格歧义，机器无权自行拍板）
  - block         预算耗尽仍不通过，终止并输出诊断包

升级链（escalation ladder）：rerun → regenerate → human_review → block。
每级预算与停滞阈值全部可配（config 入参覆盖），改口径不用改逻辑。

设计约束（与 evaluation.py 一致）：
  - 决策全由程序按确定性规则给出，模型只是被"回喂"的执行器，不参与判分；
  - 每一轮都留痕（timeline），可序列化、可复现、作业 3 可回放；
  - 空数据 / 无严重错误不会被误判成失败；缺数据不伪造结论。

用法：
    from remediation import triage, run_remediation, write_remediation_report
    decision = triage(evaluation_report)              # 只看这一轮该干什么
    rr = run_remediation(evaluation_report, executor=my_executor)
    write_remediation_report(rr, output_dir)          # remediation-report.json + .md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

try:
    from shared.observability import now_iso
except Exception:  # pragma: no cover - 独立运行时的兜底
    def now_iso() -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")


# ================================================================ 可配置口径

# 五种处置动作
ACTIONS: tuple[str, ...] = ("accept", "rerun", "regenerate", "human_review", "block")

ACTION_LABELS: dict[str, str] = {
    "accept": "放行交付",
    "rerun": "原样重跑",
    "regenerate": "回喂重生",
    "human_review": "人工审核",
    "block": "终止",
}

# 升级链：从轻到重。越靠右代价越高，只有轻手段无效才升级。
ESCALATION_LADDER: tuple[str, ...] = ("rerun", "regenerate", "human_review", "block")

# 默认预算：rerun 最多 2 次，regenerate 最多 1 次，human_review 1 次。
DEFAULT_BUDGETS: dict[str, int] = {
    "rerun": 2,
    "regenerate": 1,
    "human_review": 1,
}

# 严重错误码 → 初始处置动作。分类依据：
#   rerun       = 执行/环境/交付类，可能是偶发，先原样重跑一次最省成本
#   regenerate  = 内容/产物质量类，重跑同样产物没用，必须回喂重生成
#   human_review= 需求/规格类，机器无权判断，必须人工裁决
SEVERE_ROUTE: dict[str, str] = {
    "TEST_SUITE_FAILED": "rerun",
    "UNIT_TEST_FAILED": "rerun",
    "CLEAN_ENV_FAILED": "rerun",
    "DELIVERY_FAILED": "rerun",
    "RUN_INCOMPLETE": "rerun",
    "UNIT_TEST_CASE_FAILED": "regenerate",
    "INTERFACE_MISMATCH": "regenerate",
    "MODULE_TEST_MISMATCH": "regenerate",
    "FUNCTIONAL_INCOMPLETE": "regenerate",
    "BUSINESS_INCOMPLETE": "regenerate",
    "ARTIFACT_MISSING": "regenerate",
    "CORE_FILE_MISSING": "regenerate",
    "INTEGRATION_FAILED": "regenerate",
    "REVIEW_NO_GO": "human_review",
}

# 动作"重量"：多错误并存时取最重的动作（宁可升级，不可漏判）
_ACTION_WEIGHT = {"rerun": 1, "regenerate": 2, "human_review": 3, "block": 4}

# 档位排名：用于判定复评后是否升级档位
_GRADE_RANK: dict[str, int] = {
    "blocked": 0, "fail": 1, "unknown": 1,
    "pass-with-risks": 2, "pass": 3, "excellent": 4,
}

# 判"改善"的最小北极星提升幅度（防浮点抖动，0.02 以下不算数）
IMPROVE_EPS = 0.02
# 连续多少轮无改善就升级（写死为常量，避免"感觉不行就升级"）
STAGNATION_LIMIT = 1
# 闭环安全护栏：无论如何最多跑多少轮
MAX_CYCLES = 8


def _merged_config(config: Optional[dict[str, Any]]) -> dict[str, Any]:
    """合并用户配置与默认口径。"""
    cfg: dict[str, Any] = {
        "budgets": dict(DEFAULT_BUDGETS),
        "severe_route": dict(SEVERE_ROUTE),
        "improve_eps": IMPROVE_EPS,
        "stagnation_limit": STAGNATION_LIMIT,
        "max_cycles": MAX_CYCLES,
    }
    for key, value in (config or {}).items():
        if key == "budgets":
            cfg["budgets"].update(value or {})
        elif key == "severe_route":
            cfg["severe_route"].update(value or {})
        else:
            cfg[key] = value
    return cfg


def _grade(report: dict[str, Any]) -> str:
    return str((report.get("north_star") or {}).get("grade") or "unknown")


def _north(report: dict[str, Any]) -> Optional[float]:
    value = (report.get("north_star") or {}).get("value")
    return value if isinstance(value, (int, float)) else None


def _severe_codes(report: dict[str, Any]) -> list[str]:
    items = (report.get("severe_errors") or {}).get("items") or []
    return [str(i.get("code")) for i in items if isinstance(i, dict) and i.get("code")]


def _lowest_layer(report: dict[str, Any]) -> tuple[Optional[str], Optional[float]]:
    """返回得分最低的适用层（技术/业务/体验），用于低分档的分流。"""
    lowest_key: Optional[str] = None
    lowest_score: Optional[float] = None
    for key in ("technical", "business", "experience"):
        layer = (report.get("layers") or {}).get(key) or {}
        score = layer.get("score")
        if not isinstance(score, (int, float)):
            continue
        if lowest_score is None or score < lowest_score:
            lowest_key, lowest_score = key, float(score)
    return lowest_key, lowest_score


def triage(report: dict[str, Any], config: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """分诊：只看这一轮评测结论，给出下一步该采取的处置动作。

    规则（优先级从高到低）：
      1. 闸门通过且档位 >= pass           → accept
      2. 有严重错误码                      → 按 severe_route 取最重动作
      3. 无严重错误但低分（fail/带风险）    → 按最低维度分流：
           技术层最低 → rerun（执行/环境类先重试）
           业务/体验层最低 → human_review（值不值/好不好用是主观判断）
      4. 数据不足（unknown）              → human_review（不伪造通过）
    """
    cfg = _merged_config(config)
    ns = report.get("north_star") or {}
    grade = _grade(report)
    codes = _severe_codes(report)
    gate = bool(ns.get("gate_passed"))
    north = _north(report)

    base: dict[str, Any] = {
        "grade": grade,
        "gate_passed": gate,
        "north_star": north,
        "severe_codes": codes,
    }

    # 1. 严重错误优先：即使报告里 gate/grade 字段不一致，只要列出严重错误就不能放行。
    #    这样分诊对"评测报告被手工改过、字段自相矛盾"也稳健。
    if codes:
        route = cfg["severe_route"]
        mapped = [route.get(c, "regenerate") for c in codes]  # 未知错误保守按回喂重生
        action = max(mapped, key=lambda a: _ACTION_WEIGHT.get(a, 2))
        evidence = [f"[{c}] → {ACTION_LABELS.get(route.get(c, 'regenerate'))}" for c in codes]
        return {
            **base, "action": action, "action_label": ACTION_LABELS[action],
            "reason": (
                f"命中 {len(codes)} 项严重错误，取最重处置「{ACTION_LABELS[action]}」"
                + ("（含规格/需求类问题，机器无权自行放行）" if action == "human_review" else "")
            ),
            "evidence": evidence,
        }

    # 2. 达标放行
    if gate and grade in ("pass", "excellent"):
        return {
            **base, "action": "accept", "action_label": ACTION_LABELS["accept"],
            "reason": f"闸门通过且档位为 {grade}，无需处置，直接放行",
            "evidence": [f"北极星 {north}", f"档位 {grade}", "严重错误 0"],
        }

    # 3. 低分但无严重错误：按最低维度分流
    if grade in ("fail", "pass-with-risks"):
        key, score = _lowest_layer(report)
        if key == "technical":
            action = "rerun"
            reason = f"最低分为技术层（{key}={score}），先原样重跑排除偶发"
        else:
            action = "human_review"
            reason = (
                f"最低分为{key}层（{score}），『值不值/好不好用』属主观判断，转人工审核"
            )
        return {
            **base, "action": action, "action_label": ACTION_LABELS[action],
            "reason": reason,
            "evidence": [f"档位 {grade}", f"最低维度 {key}={score}"],
        }

    # 4. 数据不足：不伪造通过
    return {
        **base, "action": "human_review", "action_label": ACTION_LABELS["human_review"],
        "reason": "评测数据不足（档位 unknown），按『空值不当成功』处理，转人工判断",
        "evidence": [f"档位 {grade}", f"北极星 {north}"],
    }


def escalate(action: str, config: Optional[dict[str, Any]] = None) -> str:
    """沿升级链升一级；已到顶则停在 block。"""
    cfg = _merged_config(config)
    ladder = tuple(cfg.get("escalation_ladder") or ESCALATION_LADDER)
    if action not in ladder:
        return "block"
    idx = ladder.index(action)
    return ladder[min(idx + 1, len(ladder) - 1)]


def improved(before: dict[str, Any], after: dict[str, Any],
             config: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """量化判定复评后是否改善。三看：严重错误数↓ / 档位↑ / 北极星↑超阈值。"""
    cfg = _merged_config(config)
    eps = float(cfg["improve_eps"])
    b_sev = len(_severe_codes(before))
    a_sev = len(_severe_codes(after))
    b_grade = _GRADE_RANK.get(_grade(before), 1)
    a_grade = _GRADE_RANK.get(_grade(after), 1)
    b_north = _north(before)
    a_north = _north(after)

    sev_better = a_sev < b_sev
    grade_better = a_grade > b_grade
    north_delta = (
        round(a_north - b_north, 4)
        if isinstance(b_north, (int, float)) and isinstance(a_north, (int, float))
        else 0.0
    )
    north_better = north_delta >= eps

    is_better = sev_better or grade_better or north_better
    signals: list[str] = []
    if sev_better:
        signals.append(f"严重错误 {b_sev}→{a_sev}")
    if grade_better:
        signals.append(f"档位 {_grade(before)}→{_grade(after)}")
    if north_better:
        signals.append(f"北极星 +{north_delta}")
    return {
        "improved": is_better,
        "signals": signals,
        "north_delta": north_delta,
        "verdict": ("；".join(signals) if is_better else "三项指标均无改善"),
    }


def run_remediation(
    report: dict[str, Any],
    *,
    executor: Optional[Callable[[str, dict[str, Any]], dict[str, Any]]] = None,
    config: Optional[dict[str, Any]] = None,
    event: Optional[Callable[[dict[str, Any]], None]] = None,
) -> dict[str, Any]:
    """评测后处置闭环。

    Args:
        report: 一份 evaluation-report（本轮评测结论）。
        executor: 由调用方注入的动作执行器，签名 (action, state) -> {"report": new_report, "detail": str}。
                  pipeline 里 rerun 真的重跑阶段、regenerate 真的回喂模型、human_review 走人工门。
                  None 时为 dry-run：只生成处置计划，不执行、不模拟。
        config: 覆盖预算 / 停滞阈值 / 升级链 / 错误码分诊表。
        event: 事件回调，每轮决策发一条，作业 3 可回放。

    Returns:
        remediation-report（可 JSON 序列化）。
    """
    cfg = _merged_config(config)
    budgets = {str(k): int(v) for k, v in dict(cfg["budgets"]).items()}
    stagnation_limit = max(1, int(cfg["stagnation_limit"]))
    max_cycles = max(1, int(cfg["max_cycles"]))

    initial = triage(report, cfg)
    current_action = str(initial["action"])
    current = report
    attempts: Counter[str] = Counter()
    stagnation = 0
    timeline: list[dict[str, Any]] = []

    def _emit(payload: dict[str, Any]) -> None:
        if event:
            event(payload)

    _emit({
        "event": "remediation-start", "action": current_action,
        "grade": initial["grade"], "severe": len(initial["severe_codes"]),
    })

    cycles = 0
    verdict = "exhausted"  # 达到护栏仍未解决时的兜底结论
    while cycles < max_cycles:
        # 放行 / 终止是终态
        if current_action == "accept":
            verdict = "accepted"
            break
        if current_action == "block":
            verdict = "blocked"
            break

        # 预算耗尽 → 升级（可能连升多级，例如 regenerate 预算也用尽）
        while (current_action != "block"
               and attempts[current_action] >= budgets.get(current_action, 1)):
            current_action = escalate(current_action, cfg)
        if current_action == "block":
            verdict = "blocked"
            break

        attempts[current_action] += 1
        cycles += 1

        # dry-run：只记录"计划做什么"，不执行、不伪造结果
        if executor is None:
            timeline.append({
                "cycle": cycles, "action": current_action,
                "action_label": ACTION_LABELS[current_action],
                "planned": True,
                "detail": "dry-run：仅生成处置计划，未执行（接入 executor 后真实执行）",
                "improved": None,
            })
            verdict = "planned"
            _emit({"event": "remediation-plan", "cycle": cycles, "action": current_action})
            break

        state: dict[str, Any] = {
            "cycle": cycles,
            "action": current_action,
            "decision": triage(current, cfg),
            "attempts": dict(attempts),
        }
        try:
            result = executor(current_action, state) or {}
        except Exception as exc:  # 执行器异常视为本轮无改善，继续升级
            result = {"report": current, "detail": f"{type(exc).__name__}: {exc}"}

        new_report = result.get("report") if isinstance(result.get("report"), dict) else current
        imp = improved(current, new_report, cfg)
        timeline.append({
            "cycle": cycles,
            "action": current_action,
            "action_label": ACTION_LABELS[current_action],
            "planned": False,
            "detail": str(result.get("detail") or ""),
            "improved": imp["improved"],
            "improve_signals": imp["signals"],
            "after_grade": _grade(new_report),
            "after_north": _north(new_report),
            "after_severe": len(_severe_codes(new_report)),
        })
        _emit({
            "event": "remediation-cycle", "cycle": cycles, "action": current_action,
            "improved": imp["improved"], "after_grade": _grade(new_report),
        })
        current = new_report

        # 复评已达标 → 放行
        ns = current.get("north_star") or {}
        if ns.get("gate_passed") and _grade(current) in ("pass", "excellent"):
            current_action = "accept"
            verdict = "accepted"
            break

        # 改善则保持同级再试，停滞则升级
        stagnation = 0 if imp["improved"] else stagnation + 1
        if stagnation >= stagnation_limit:
            next_action = escalate(current_action, cfg)
            timeline.append({
                "cycle": cycles, "action": current_action,
                "detail": f"连续 {stagnation} 轮无改善 → 升级到「{ACTION_LABELS[next_action]}」",
                "escalated_to": next_action,
            })
            _emit({
                "event": "remediation-escalate", "from": current_action, "to": next_action,
                "reason": f"连续 {stagnation} 轮无改善",
            })
            current_action = next_action
            stagnation = 0

    final = triage(current, cfg) if verdict == "accepted" else None
    return {
        "generated_at": now_iso(),
        "mode": "dry-run" if executor is None else "live",
        "initial": initial,
        "timeline": timeline,
        "budgets": budgets,
        "config": {
            "improve_eps": cfg["improve_eps"],
            "stagnation_limit": cfg["stagnation_limit"],
            "max_cycles": cfg["max_cycles"],
        },
        "attempts": dict(attempts),
        "cycles": cycles,
        "final_action": current_action,
        "final_action_label": ACTION_LABELS.get(current_action, current_action),
        "verdict": verdict,
        "final_evaluation": {
            "grade": _grade(current),
            "north_star": _north(current),
            "gate_passed": bool((current.get("north_star") or {}).get("gate_passed")),
            "severe_errors": len(_severe_codes(current)),
        },
        "final_triage": final,
        "method": {
            "triage": "严重错误码分诊 + 最低维度分流，多错取最重动作",
            "escalation": "rerun → regenerate → human_review → block，预算耗尽/连续停滞即升级",
            "improvement": "严重错误数↓ 或 档位↑ 或 北极星提升≥阈值，三者之一即算改善",
            "human_gate": "human_review 由调用方接人工门（approve/reject/retry），本模块不自行放行",
        },
    }


# ---------------------------------------------------------------- 报告落盘
def render_remediation_md(rr: dict[str, Any]) -> str:
    """人可直接看的处置报告（投屏/答辩用）。"""
    init = rr["initial"]
    fin = rr["final_evaluation"]
    lines = [
        "# 评测后处置报告",
        "",
        f"- 模式：**{rr['mode']}**　结论：**{rr['verdict']}**",
        f"- 初始分诊：`{init['action']}`（{init['action_label']}）— {init['reason']}",
        f"- 最终处置：**{rr['final_action_label']}**　共 {rr['cycles']} 轮",
        f"- 最终评测：档位 `{fin['grade']}` / 北极星 {fin['north_star']} / "
        f"闸门 {'通过' if fin['gate_passed'] else '未过'} / 严重错误 {fin['severe_errors']}",
        "",
        "## 为什么用这个手段（分诊依据）",
        "",
    ]
    for e in init.get("evidence", []):
        lines.append(f"- {e}")
    lines += ["", "## 处置升级链", "",
              "rerun（原样重跑）→ regenerate（回喂重生）→ human_review（人工审核）→ block（终止）", "",
              f"预算：{rr['budgets']}　停滞阈值：{rr['config']['stagnation_limit']} 轮"
              f"　改善阈值：{rr['config']['improve_eps']}", "",
              "## 逐轮记录", "",
              "| 轮次 | 动作 | 是否执行 | 改善 | 之后档位 | 说明 |",
              "|---|---|---|---|---|---|"]
    for t in rr["timeline"]:
        imp = "—" if t.get("improved") is None else ("✅" if t.get("improved") else "❌")
        lines.append(
            f"| {t['cycle']} | {t.get('action_label', t['action'])} | "
            f"{'仅计划' if t.get('planned') else '已执行'} | {imp} | "
            f"{t.get('after_grade', '—')} | {str(t.get('detail') or t.get('reason') or '')[:48]} |"
        )
    lines += [
        "",
        "> 改善口径：" + rr["method"]["improvement"],
        "> 升级口径：" + rr["method"]["escalation"],
        "> 人工门：" + rr["method"]["human_gate"],
    ]
    return "\n".join(lines) + "\n"


def write_remediation_report(rr: dict[str, Any], output_dir: Path | str) -> dict[str, Path]:
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    jp = root / "remediation-report.json"
    mp = root / "remediation-report.md"
    jp.write_text(json.dumps(rr, ensure_ascii=False, indent=2), encoding="utf-8")
    mp.write_text(render_remediation_md(rr), encoding="utf-8")
    return {"json": jp, "md": mp}


# ---------------------------------------------------------------- CLI
def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(
        description="评测后处置：分诊 + 升级链 + 复评闭环（默认 dry-run 只出计划）"
    )
    p.add_argument("--report", required=True, help="evaluation-report.json 路径")
    p.add_argument("--output-dir", help="写出 remediation-report.json/.md 的目录")
    p.add_argument("--budget-rerun", type=int, help="覆盖 rerun 预算")
    p.add_argument("--budget-regenerate", type=int, help="覆盖 regenerate 预算")
    args = p.parse_args(argv)

    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    config: dict[str, Any] = {}
    budgets: dict[str, int] = {}
    if args.budget_rerun is not None:
        budgets["rerun"] = args.budget_rerun
    if args.budget_regenerate is not None:
        budgets["regenerate"] = args.budget_regenerate
    if budgets:
        config["budgets"] = budgets

    decision = triage(report, config)
    rr = run_remediation(report, config=config)  # dry-run：不执行，只出计划
    print(f"[处置] 初始分诊：{decision['action']}（{decision['action_label']}）— {decision['reason']}")
    print(f"[处置] 升级链：rerun → regenerate → human_review → block；结论 {rr['verdict']}")
    if args.output_dir:
        paths = write_remediation_report(rr, args.output_dir)
        print(f"[处置] 报告：{paths['json']} / {paths['md']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
