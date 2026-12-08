"""P4: 基于设计规格生成三套开发任务分解方案。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from src.scheduler.context import RunEvent, now_iso
from .models import normalize_solution, solution_summary

PRODUCER = "solution_gen"
STRATEGIES = (
    ("SOL_A", "by_module", "按模块分解"),
    ("SOL_B", "by_milestone", "按里程碑分解"),
    ("SOL_C", "by_risk", "按风险优先"),
)
RISK_SCORE = {"low": 1, "medium": 2, "high": 3}


class P4GenerationError(RuntimeError):
    """P4 生成或校验失败。"""


def _event(ctx: Any, event_type: str, payload_ref: str = "", budget_used: int = 0,
           detail: dict[str, Any] | None = None) -> RunEvent:
    return RunEvent(
        event_id="",
        run_id=str(getattr(ctx, "run_id", "R0001")),
        ts=now_iso(),
        stage=str(getattr(ctx, "stage", "P4")),
        event_type=event_type,
        actor=PRODUCER,
        payload_ref=payload_ref,
        budget_used=budget_used,
        detail=detail or {},
    )


def _artifact_data(ctx: Any, name: str) -> dict[str, Any]:
    fn = getattr(ctx, "artifact_data", None)
    if callable(fn):
        value = fn(name)
        return value if isinstance(value, dict) else {}
    artifacts = getattr(ctx, "artifacts", {}) or {}
    art = artifacts.get(name, {}) if isinstance(artifacts, dict) else {}
    if isinstance(art, dict):
        data = art.get("data", art)
        return data if isinstance(data, dict) else {}
    return {}


def _load_task_kinds() -> tuple[list[str], list[str]]:
    path = Path(__file__).with_name("task_kinds.yaml")
    if not path.exists():
        raise P4GenerationError(f"任务类型配置文件不存在：{path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise P4GenerationError("task_kinds.yaml 顶层必须是 YAML object")

    kinds = data.get("kinds") or data.get("task_kinds") or []
    if not kinds and isinstance(data.get("task_types"), dict):
        kinds = list(data["task_types"].keys())
    required = data.get("required_kinds") or [
        name for name, cfg in (data.get("task_types") or {}).items()
        if isinstance(cfg, dict) and cfg.get("required")
    ]
    kinds = [str(item).strip() for item in kinds if str(item).strip()]
    required = [str(item).strip() for item in required if str(item).strip()]
    if not kinds:
        raise P4GenerationError("task_kinds.yaml 没有配置 kinds")
    if not set(required).issubset(set(kinds)):
        raise P4GenerationError("required_kinds 中存在未声明的任务类型")
    return kinds, required


def _feature_id_from_ref(value: Any) -> str:
    match = re.search(r"FEA-\d+", str(value or ""))
    return match.group(0) if match else ""


def _extract_features(ctx: Any) -> list[dict[str, str]]:
    idea = _artifact_data(ctx, "idea_card")
    spec = idea.get("design_spec") if isinstance(idea.get("design_spec"), dict) else idea
    raw_features = spec.get("features") or []
    scope_in = spec.get("scope_in") or []
    problems = _artifact_data(ctx, "problem_list").get("problems") or []

    problem_by_feature: dict[str, dict[str, Any]] = {}
    for index, problem in enumerate(problems, start=1):
        if not isinstance(problem, dict):
            continue
        fid = _feature_id_from_ref(problem.get("source_ref"))
        if not fid and index <= len(scope_in):
            fid = str(scope_in[index - 1])
        if fid:
            problem_by_feature[fid] = problem

    features: list[dict[str, str]] = []
    for index, item in enumerate(raw_features, start=1):
        if isinstance(item, dict):
            fid = str(item.get("feature_id") or item.get("id") or "").strip()
            title = str(item.get("title") or item.get("name") or item.get("description") or "").strip()
            description = str(item.get("description") or title).strip()
        else:
            fid = str(scope_in[index - 1]) if index <= len(scope_in) else ""
            title = str(item).strip()
            description = title
        if not fid:
            fid = f"FEA-{index:03d}"
        if not title:
            title = f"功能点 {index}"
        problem = problem_by_feature.get(fid, {})
        source_ref = str(problem.get("source_ref") or f"idea_card:design_spec#{fid}")
        if not problem:
            pid = str(problem.get("problem_id") or "")
            if pid:
                source_ref = f"problem_list:{pid}"
        features.append({
            "feature_id": fid,
            "title": title,
            "description": description,
            "source_ref": source_ref,
        })

    if not features:
        for index, problem in enumerate(problems, start=1):
            if not isinstance(problem, dict):
                continue
            fid = _feature_id_from_ref(problem.get("source_ref")) or f"FEA-{index:03d}"
            title = str(problem.get("summary") or f"功能点 {index}").strip()
            features.append({
                "feature_id": fid,
                "title": title,
                "description": title,
                "source_ref": f"problem_list:{problem.get('problem_id', f'PRB-{index:03d}')}",
            })

    if not features:
        raise P4GenerationError("P4 缺少可用功能清单：idea_card.design_spec.features / problem_list.problems 均为空")
    ids = [item["feature_id"] for item in features]
    if len(ids) != len(set(ids)):
        raise P4GenerationError("设计规格中 feature_id 重复")
    return features


def _constraints(ctx: Any) -> list[str]:
    result: list[str] = []
    config = getattr(ctx, "config", {}) or {}
    if isinstance(config, dict):
        result.extend(str(x) for x in (config.get("shared_constraints") or []) if str(x).strip())
    result.extend(str(x) for x in (getattr(ctx, "constraints", []) or []) if str(x).strip())
    idea = _artifact_data(ctx, "idea_card")
    spec = idea.get("design_spec") if isinstance(idea.get("design_spec"), dict) else idea
    for item in spec.get("constraints") or []:
        if isinstance(item, dict):
            text = item.get("title") or item.get("description") or item.get("constraint_id")
        else:
            text = item
        if text and str(text).strip():
            result.append(str(text).strip())
    # 去重并保持顺序
    return list(dict.fromkeys(result))


def _conflict_context(ctx: Any) -> list[dict[str, str]]:
    conflicts = _artifact_data(ctx, "conflict_register").get("conflicts") or []
    result = []
    for item in conflicts:
        if not isinstance(item, dict):
            continue
        resolution = item.get("resolution") if isinstance(item.get("resolution"), dict) else {}
        result.append({
            "conflict_id": str(item.get("conflict_id") or ""),
            "topic_id": str(item.get("topic_id") or ""),
            "status": str(item.get("status") or ""),
            "resolution": str(resolution.get("reason") or resolution.get("proposal") or ""),
        })
    return result


def _parse_json(text: str) -> dict[str, Any]:
    if not isinstance(text, str):
        raise P4GenerationError("模型返回值不是字符串")
    cleaned = text.strip()
    if cleaned.startswith("[offline:"):
        raise P4GenerationError("当前使用的是 offline 模型桩，无法生成 JSON；请配置真实 llm_provider")
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise P4GenerationError("模型返回内容中没有完整 JSON object")
    try:
        value = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError as exc:
        raise P4GenerationError(f"模型 JSON 解析失败：{exc}") from exc
    if not isinstance(value, dict):
        raise P4GenerationError("模型 JSON 顶层必须是 object")
    return value


def _normalize_feature_options(raw: Any, feature_ids: list[str], solution_id: str) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, list):
        raise P4GenerationError(f"{solution_id}.feature_options 必须是数组")
    options: dict[str, dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        fid = str(item.get("feature_id") or "").strip()
        if not fid:
            continue
        try:
            cost = float(item.get("cost_estimate"))
        except (TypeError, ValueError):
            raise P4GenerationError(f"{solution_id}.{fid}.cost_estimate 必须是数字") from None
        if cost <= 0:
            raise P4GenerationError(f"{solution_id}.{fid}.cost_estimate 必须大于 0")
        risk = str(item.get("risk") or "").strip().lower()
        if risk not in RISK_SCORE:
            raise P4GenerationError(f"{solution_id}.{fid}.risk 只能是 low/medium/high")
        description = str(item.get("description") or "").strip()
        if not description:
            raise P4GenerationError(f"{solution_id}.{fid}.description 不能为空")
        options[fid] = {
            "description": description,
            "cost_estimate": cost,
            "risk": risk,
        }
    missing = sorted(set(feature_ids) - set(options))
    extra = sorted(set(options) - set(feature_ids))
    if missing or extra:
        raise P4GenerationError(f"{solution_id}.feature_options 覆盖不一致；缺少={missing}，多出={extra}")
    return options


def _prompt_for_strategy(
    solution_id: str,
    strategy: str,
    label: str,
    features: list[dict[str, str]],
    constraints: list[str],
    conflicts: list[dict[str, str]],
    kinds: list[str],
    required_kinds: list[str],
    retry_error: str = "",
) -> str:
    retry = f"\n上一次输出未通过校验，必须修正以下问题：{retry_error}\n" if retry_error else ""
    return f"""你是软件工程项目的任务分解架构师。现在只生成一套方案，不要生成另外两套。
方案编号：{solution_id}
分解策略：{strategy}（{label}）

输入功能清单（必须全部覆盖，feature_id 不得改写）：
{json.dumps(features, ensure_ascii=False, indent=2)}

全局约束（必须遵守）：
{json.dumps(constraints, ensure_ascii=False, indent=2)}

前序讨论/冲突记录（已解决项作为决策依据；未解决项不得擅自假定已解决）：
{json.dumps(conflicts, ensure_ascii=False, indent=2)}

允许的任务类型 kind：{json.dumps(kinds, ensure_ascii=False)}
必须至少出现一次的任务类型：{json.dumps(required_kinds, ensure_ascii=False)}

分解要求：
1. 输出可执行的开发任务卡，不生成源代码。
2. 每张任务卡必须有 task_id、title、module、owner_role、estimate_days、depends_on、acceptance、feature_refs、kind。
3. estimate_days 是大于 0 的人天数；acceptance 必须是可观察、可验证的验收标准数组。
4. feature_refs 必须引用输入中的 feature_id；每个功能至少被一张任务卡覆盖。
5. depends_on 只能引用本方案内存在的 task_id，不得自依赖、不得形成循环。
6. kind 只能从允许的任务类型中选择，且必须覆盖全部必需类型。
7. 每张任务卡可额外提供 source_refs、deliverable、milestone、risk_level。
8. 按模块方案要体现模块边界与接口依赖；按里程碑方案要体现阶段性交付和验收顺序；按风险优先方案要先处理高风险/高不确定性工作。
9. 为每个 feature_id 生成 feature_options，包含 description、cost_estimate（正数人天估算）、risk（low/medium/high）。
10. 方案必须体现当前策略的特点，不能只是更换方案名称。
{retry}
严格只输出 JSON，不要 Markdown，不要解释。JSON 结构如下：
{{
  "summary": "本方案的切分思路",
  "tasks": [
    {{
      "task_id": "{solution_id}-T001",
      "title": "任务标题",
      "module": "模块编号或模块名",
      "owner_role": "dev_backend",
      "estimate_days": 2,
      "depends_on": [],
      "acceptance": ["可验证的验收标准"],
      "feature_refs": ["{features[0]['feature_id'] if features else 'FEA-001'}"],
      "kind": "code",
      "source_refs": ["idea_card:design_spec"],
      "deliverable": "交付物"
    }}
  ],
  "feature_options": [
    {{"feature_id": "{features[0]['feature_id'] if features else 'FEA-001'}", "description": "实现取舍", "cost_estimate": 2, "risk": "low"}}
  ]
}}"""


def _generate_one(ctx: Any, item: tuple[str, str, str], features: list[dict[str, str]],
                  constraints: list[str], conflicts: list[dict[str, str]],
                  kinds: list[str], required_kinds: list[str], events: list[RunEvent]) -> tuple[dict[str, Any], dict[str, dict[str, Any]], int]:
    solution_id, strategy, label = item
    feature_ids = [feature["feature_id"] for feature in features]
    last_error = ""
    calls = 0

    for attempt in range(1, 3):  # 每套方案最多尝试两次，P4 总调用不超过 6 次
        prompt = _prompt_for_strategy(
            solution_id, strategy, label, features, constraints, conflicts,
            kinds, required_kinds, retry_error=last_error,
        )
        events.append(_event(ctx, "p4.solution.requested", solution_id, budget_used=0,
                             detail={"strategy": strategy, "attempt": attempt}))
        try:
            raw_text = ctx.ask("A3", prompt)
            calls += 1
            payload = _parse_json(raw_text)
            solution = normalize_solution(payload, solution_id=solution_id, feature_ids=feature_ids)
            options = _normalize_feature_options(payload.get("feature_options"), feature_ids, solution_id)
            actual_kinds = {str(task.get("kind") or "").strip() for task in solution["tasks"]}
            missing_kinds = sorted(set(required_kinds) - actual_kinds)
            unknown_kinds = sorted(actual_kinds - set(kinds))
            if missing_kinds or unknown_kinds:
                raise P4GenerationError(f"任务类型不符合配置；缺少必需类型={missing_kinds}，未知类型={unknown_kinds}")
            events.append(_event(ctx, "p4.solution.generated", solution_id, budget_used=1,
                                 detail={"strategy": strategy, "task_count": len(solution["tasks"]), "attempt": attempt}))
            return solution, options, calls
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            events.append(_event(ctx, "p4.solution.validation_failed", solution_id, budget_used=1 if calls else 0,
                                 detail={"strategy": strategy, "attempt": attempt, "error": last_error[:500]}))
            if attempt == 2:
                raise P4GenerationError(f"{solution_id} 连续两次生成/校验失败：{last_error}") from exc

    raise P4GenerationError(f"{solution_id} 生成失败")


def _select_baseline(solutions: list[dict[str, Any]], options_by_solution: dict[str, dict[str, dict[str, Any]]]) -> str:
    """P4 给出可复算的临时基准：总成本 70% + 风险 30%；P5 仍负责正式评审。"""
    totals = {}
    for solution in solutions:
        sid = solution["solution_id"]
        opts = options_by_solution[sid]
        cost = sum(item["cost_estimate"] for item in opts.values())
        risk = sum(RISK_SCORE[item["risk"]] for item in opts.values()) / max(1, len(opts))
        totals[sid] = (cost, risk)
    max_cost = max((v[0] for v in totals.values()), default=1.0) or 1.0
    scores = {
        sid: 0.7 * (cost / max_cost) + 0.3 * (risk / 3.0)
        for sid, (cost, risk) in totals.items()
    }
    return min(scores, key=scores.get)


async def solution_gen_entry(ctx: Any, requirement: str | None = None) -> tuple[dict[str, Any], list[RunEvent]]:
    """异步兼容入口；模型网关 ctx.ask 本身是同步接口。"""
    events: list[RunEvent] = [_event(ctx, "p4.start", "P4")]
    features = _extract_features(ctx)
    constraints = _constraints(ctx)
    conflicts = _conflict_context(ctx)
    kinds, required_kinds = _load_task_kinds()
    events.append(_event(ctx, "p4.step.load_config", "task_kinds.yaml",
                         detail={"kinds": kinds, "required_kinds": required_kinds}))

    if requirement:
        constraints = list(dict.fromkeys([*constraints, f"用户补充需求：{requirement}"]))

    solutions: list[dict[str, Any]] = []
    options_by_solution: dict[str, dict[str, dict[str, Any]]] = {}
    llm_calls = 0
    for item in STRATEGIES:
        events.append(_event(ctx, "p4.step.gen_start", item[0], detail={"strategy": item[1]}))
        solution, options, used = _generate_one(
            ctx, item, features, constraints, conflicts, kinds, required_kinds, events
        )
        llm_calls += used
        solutions.append(solution)
        options_by_solution[item[0]] = options

    feature_ids = [feature["feature_id"] for feature in features]
    baseline_id = _select_baseline(solutions, options_by_solution)
    baseline = next(solution for solution in solutions if solution["solution_id"] == baseline_id)
    baseline_score_note = "按总成本 70% + 平均风险 30% 形成 P4 临时基准；最终以 P5 评审结果为准"

    rows = []
    decisions = []
    for feature in features:
        fid = feature["feature_id"]
        options = {sid: options_by_solution[sid][fid] for sid, _, _ in STRATEGIES}
        row = {
            "feature_id": fid,
            "options": options,
            "adopted": {
                "solution_id": baseline_id,
                "implementation_from": baseline_id,
                "rationale": baseline_score_note,
            },
            "source_refs": [feature["source_ref"]],
        }
        rows.append(row)
        decisions.append({
            "feature_id": fid,
            "solution_id": baseline_id,
            "implementation_from": baseline_id,
            "rationale": baseline_score_note,
        })

    feature_items = [
        {"feature_id": f["feature_id"], "title": f["title"], "source_ref": f["source_ref"]}
        for f in features
    ]
    comparison = {
        "feature_items": feature_items,
        "solutions": [solution_summary(solution) for solution in solutions],
        "rows": rows,
        "adopted_ref": "p4_weighted_baseline",
        "shared_constraints": constraints,
        "adopted": {"feature_ids": feature_ids, "decisions": decisions},
        # P5 从 solution_comparison 读取任务卡计算可行性、风险和可测试性。
        "tasks": baseline["tasks"],
        "baseline_solution_id": baseline_id,
    }
    solutions_data = {"solutions": solutions, "strategy_count": len(solutions)}

    all_tasks = [task for solution in solutions for task in solution["tasks"]]
    task_kinds = {str(task.get("kind") or "") for task in all_tasks if task.get("kind")}
    total_days = sum(float(task.get("estimate_days") or 0) for task in all_tasks)
    metrics = {
        "p4_total_plan_count": len(solutions),
        "p4_compare_dim_count": len(rows),
        "p4_total_task_count": len(all_tasks),
        "p4_task_type_count": len(task_kinds),
        "p4_avg_task_days": round(total_days / len(all_tasks), 2) if all_tasks else 0,
        "p4_llm_call_count": llm_calls,
        "p4_baseline_solution_id": baseline_id,
    }
    events.append(_event(ctx, "p4.step.gen_done", "three_solutions",
                         detail={"solution_count": len(solutions), "task_count": len(all_tasks), "llm_calls": llm_calls}))
    events.append(_event(ctx, "p4.end", "solution_comparison", detail=metrics))

    return {
        "solution_comparison": comparison,
        "solutions": solutions_data,
        "metrics": metrics,
        "llm_calls": llm_calls,
    }, events
