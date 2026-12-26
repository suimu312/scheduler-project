"""作业 2 完整阶段化流程入口（推荐演示入口）。

流程（每一步都是独立阶段，单独观测、单独交互）：

    S1 规格读入 → S2 规格评审 → S3 任务分解 → S4 编排计划
    → S5 多智能体执行（按波次派发给不同角色）
    → S6 测试（独立） → S7 集成（独立） → S8 输出封存（独立）
    → S9 三层评测（技术/业务/体验 + 严重错误闸门 + 阶段切换）
    → S10 评测后处置（分诊 → 升级 → 复评闭环：重跑/回喂重生/人工审核/终止）
    → S11 线上评测（trace 采集 → 分层采样 → 评估器族 → 出错归因 → bad case 沉淀回归）

与 src/main.py 的关系：main.py 是精简一键入口，保持原样不动；
本入口复用它的评审、分解、编排、执行、集成、测试模块，把流程拆成
可逐阶段确认的长流程，并补上原来缺失的"独立输出阶段"。

运行：
    python assignment-2/src/pipeline.py --mode offline
    python assignment-2/src/pipeline.py --mode live
    python assignment-2/src/pipeline.py --interactive          # 终端逐阶段确认
    python assignment-2/src/pipeline.py --decisions decision.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for candidate in (str(HERE), str(REPO_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from shared.llm import get_client, load_dotenv  # noqa: E402
from events import get_event_log  # noqa: E402
from review import load_spec, review_spec, review_checks, validate_spec_schema, write_review_report  # noqa: E402
from orchestrator import build_plan, run_plan, validate_plan, write_plan, write_plan_markdown  # noqa: E402
from decomposer import decompose_checks, write_task_list  # noqa: E402
from integrator import integrate  # noqa: E402
from tester import test_project  # noqa: E402
from delivery import deliver  # noqa: E402
from evidence import export_evidence  # noqa: E402
from evaluation import evaluate_run, write_evaluation_report  # noqa: E402
from remediation import (  # noqa: E402
    run_remediation, write_remediation_report, ACTION_LABELS,
)
from evaluators import default_pack, EvalPack, EVALUATOR_TYPES  # noqa: E402
from traces import (  # noqa: E402
    collect_traces, sample_traces, to_eval_cases, write_trace_sample,
)
from attribution import (  # noqa: E402
    attribute_all, build_regression, check_regression, write_attribution_report,
)
from stages import StageRejected, StageRunner  # noqa: E402
from verification import (  # noqa: E402
    make_receipt, finalize_receipts, build_verification_report, write_verification_report,
)
from usage_ledger import UsageLedger, write_usage_report  # noqa: E402
from shared.llm import set_usage_collector  # noqa: E402
from acceptance_matrix import build_acceptance_matrix, write_acceptance_matrix  # noqa: E402
from main import _resolve_modes  # noqa: E402
from agents import specialists  # noqa: F401,E402  导入即注册扩展角色
from agents.registry import dispatch, registered_roles  # noqa: E402
import decompose_extended as de  # noqa: E402
from decompose_extended import decompose_extended  # noqa: E402

# 默认产物是网页：不传 --spec 时应交付可在浏览器打开的静态站点，而非命令行工具。
# CLI 规格（todo-cli-full.json / wordcount-cli.json）仍保留，供显式 --spec 时验证 CLI 能力。
DEFAULT_SPEC = HERE.parent / "samples" / "design-specs" / "todo-web.json"
DEFAULT_OUTPUT = HERE.parent / "outputs" / "flow"


def _write_reports(
    output_dir: Path, runner: StageRunner, ledger: Any = None,
) -> dict[str, Any]:
    """统一收口：阶段总览 + 节点验证汇总 + 用量汇总一起落盘，任一出口都不漏。"""
    from release_guard import evidence_status
    report = runner.report()
    if len(report["stages"]) == len(STAGES):
        def read(name):
            path = output_dir / (name + "-report.json")
            return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        checks = {
            "stages": all(row["status"] == "done" for row in report["stages"]),
            "evaluation": read("evaluation").get("north_star", {}).get("gate_passed") is True,
            "remediation": read("remediation").get("verdict") == "accepted",
            "online": read("online-eval").get("regression_gate", {}).get("passed") is True,
            "delivery": read("delivery").get("passed") is True,
            "browser": not (output_dir / "browser-required").exists() or read("browser").get("passed") is True,
            "test": read("test").get("passed") is True,
            "integration": read("integration").get("passed") is True,
        }
        checks["evidence_current"] = evidence_status(output_dir)["passed"]
        report["release_checks"] = checks
        report["passed"] = report["passed"] and all(checks.values())
    else:
        report["passed"] = False
    # 收尾统一刷新回执哈希到最终态：events/evidence 会在后续阶段合法变化。
    finalize_receipts(report["stages"], output_dir)
    if ledger is not None:
        usage = ledger.summary()
        write_usage_report(usage, output_dir)
        report["usage"] = usage
    (output_dir / "pipeline-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    vreport = build_verification_report(report["stages"])
    write_verification_report(vreport, output_dir)
    return report


def _load_decisions(path: str | None) -> dict[str, str] | None:
    if not path:
        return None
    source = Path(path).resolve()
    if not source.exists():
        source = (REPO_ROOT / path).resolve()
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("决策文件顶层必须是 JSON 对象：{阶段key: approve/reject/retry/skip}")
    allowed = {"approve", "reject", "retry", "skip"}
    for key, value in data.items():
        if value not in allowed:
            raise ValueError(f"阶段 {key} 的决策非法：{value}（可用 {sorted(allowed)}）")
    return data


def _s1(ctx: dict[str, Any]) -> dict[str, Any]:
    spec = load_spec(ctx["spec_path"])
    ctx["spec"] = spec
    if ctx["exec_mode"] == "live" and (__import__("acceptance").detect_kind(spec) == "web"):
        (ctx["output_dir"] / "browser-required").touch()
    # 统一入口：把本轮规格落到产物目录，执行器/业务验收/页面/交付都读同一份。
    # 没有这一步时，流水线模式跑出来的产物会被执行器当成"无规格"而退化成骨架。
    (ctx["output_dir"] / "input-spec.json").write_text(
        json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    schema_findings = validate_spec_schema(spec)
    blockers = [item for item in schema_findings if item.get("severity") == "blocker"]
    evidence_path = ctx["output_dir"] / "spec-validation.json"
    evidence_path.write_text(json.dumps({
        "passed": not blockers,
        "schema_version": str(spec.get("schema_version") or "legacy"),
        "blockers": blockers,
        "findings": schema_findings,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = not blockers
    if passed:
        summary = f"读入规格 {spec.get('spec_id')}，需求 {len(spec.get('requirements', []))} 条；S1 模板校验通过"
    else:
        first = blockers[0].get("message", "") if blockers else ""
        summary = f"规格模板校验未通过（{len(blockers)} 个阻断项）：{first}"
    return {
        "status": "done" if passed else "failed",
        "summary": summary,
        "artifacts": ["input-spec.json", "spec-validation.json"],
        "verification": make_receipt(
            "s1.load_spec / validate_spec_schema", ctx["output_dir"],
            inputs=["input-spec.json"], outputs=["input-spec.json", "spec-validation.json"],
            passed=passed,
            evidence=["input-spec.json", "spec-validation.json"],
            detail=(f"S1 模板校验通过：{len(spec.get('requirements', []))} 条需求，"
                    f"{len(schema_findings)} 条提示" if passed else
                    f"S1 模板校验失败：{len(blockers)} 个阻断项，首个：{blockers[0].get('message', '') if blockers else ''}"),
        ),
    }


def _s2(ctx: dict[str, Any]) -> dict[str, Any]:
    report = review_spec(ctx["spec"])
    write_review_report(report, ctx["output_dir"])
    ctx["review_report"] = report
    checks = review_checks(report, ctx["spec"])
    failed_checks = [item for item in checks if not item.get("passed")]
    passed = report["conclusion"] == "go" and not failed_checks
    receipt = make_receipt(
        "s2.review_spec / _rule_review", ctx["output_dir"],
        inputs=["input-spec.json"], outputs=["review-report.json", "review-report.md"],
        passed=passed,
        evidence=["review-report.json", "review-report.md"],
        detail=(f"规则评审结论 {report['conclusion']}；结构检查 {len(checks) - len(failed_checks)}/{len(checks)} 通过"
                + (f"；未通过：{failed_checks[0]['name']}（{failed_checks[0]['detail']}）" if failed_checks else "")),
    )
    receipt["checks"] = checks
    return {
        "status": "done" if passed else "failed",
        "summary": f"{report['conclusion']}：{report['summary']}",
        "artifacts": ["review-report.json", "review-report.md"],
        "verification": receipt,
    }


def _s3(ctx: dict[str, Any]) -> dict[str, Any]:
    spec = ctx["spec"]
    client = get_client(ctx["planning_mode"]) if ctx["planning_mode"] == "live" else None
    tasks = decompose_extended(spec, mode=ctx["planning_mode"], client=client, defer_validation=True)
    ctx["tasks"] = tasks
    return record_decomposition(ctx, de.LAST_SOURCE)


def record_decomposition(ctx: dict[str, Any], source: str) -> dict[str, Any]:
    spec, tasks = ctx["spec"], ctx["tasks"]
    roles = [f"{t.task_id}:{t.role}" for t in tasks]
    # 任务清单落盘：S3 从此有真实可验的产物（evidence 包也收录它）。
    write_task_list(tasks, spec, ctx["output_dir"], source=source)
    checks = decompose_checks(tasks, spec)
    failed_checks = [item for item in checks if not item.get("passed")]
    passed = not failed_checks
    receipt = make_receipt(
        "s3.decompose_extended / validate_tasks", ctx["output_dir"],
        inputs=["input-spec.json"], outputs=["task-list.json", "task-list.md"],
        passed=passed,
        evidence=["task-list.json", "task-list.md"],
        detail=(f"{len(tasks)} 个任务；结构检查 {len(checks) - len(failed_checks)}/{len(checks)} 通过"
                + (f"；未通过：{failed_checks[0]['name']}（{failed_checks[0]['detail']}）" if failed_checks else "")),
    )
    receipt["checks"] = checks
    return {
        "status": "done" if passed else "failed",
        "summary": f"拆出 {len(tasks)} 个任务 → " + ", ".join(roles),
        "artifacts": ["task-list.json", "task-list.md"],
        "roles": roles,
        "verification": receipt,
    }


def _s4(ctx: dict[str, Any]) -> dict[str, Any]:
    spec = ctx["spec"]
    plan = build_plan(str(spec.get("spec_id", "")), ctx["tasks"])
    plan.plan_version = ctx.get("plan_version", 0)
    return record_plan(ctx, plan)


def record_plan(ctx: dict[str, Any], plan: Any) -> dict[str, Any]:
    errors = validate_plan(plan)
    if errors:
        raise ValueError("计划校验失败：" + "; ".join(errors))
    write_plan(plan, ctx["output_dir"])
    write_plan_markdown(plan, ctx["output_dir"])
    ctx["plan"] = plan
    return {
        "summary": (
            f"{len(ctx['tasks'])} 任务 / {len(plan.waves)} 波次 / "
            f"关键路径 {'→'.join(plan.critical_path)}"
        ),
        "artifacts": ["orchestration-plan.json", "orchestration-plan.md"],
        "verification": make_receipt(
            "s4.orchestrator / validate_plan", ctx["output_dir"],
            inputs=["task-list.json"], outputs=["orchestration-plan.json", "orchestration-plan.md"],
            passed=not errors,
            evidence=["orchestration-plan.json", "orchestration-plan.md"],
            detail=f"DAG 校验通过：{len(plan.waves)} 波次，关键路径 {'→'.join(plan.critical_path)}",
        ),
    }


def _s5(ctx: dict[str, Any]) -> dict[str, Any]:
    results = ctx.get("execute_plan", run_plan)(
        ctx["plan"], dispatch, ctx["workspace"], ctx["output_dir"],
        ctx["event_log"], mode=ctx["exec_mode"],
    )
    ctx["results"] = results
    agents = [f"{r.task_id}:{r.summary[:20]}" for r in results]
    model_calls = sum(1 for r in results if r.model_called)
    return {
        "status": "done" if results and all(r.status == "done" for r in results) else "failed",
        "summary": f"{len(results)} 个智能体任务执行完成：" + " | ".join(agents[:4]),
        "artifacts": ["task-results/", "workspace/"],
        "model_calls": model_calls,
        "verification": make_receipt(
            "s5.agents.registry / six-gates+behavior-probe", ctx["output_dir"],
            inputs=["orchestration-plan.json"], outputs=["task-results/"],
            passed=bool(results) and all(getattr(r, "status", "done") == "done" for r in results),
            evidence=["task-results/"],
            detail=f"{len(results)} 个任务；六道校验 + 行为探针 + 生成测试当场跑；模型调用 {model_calls} 次",
            model_calls=model_calls,
        ),
    }


def _s6(ctx: dict[str, Any]) -> dict[str, Any]:
    report = test_project(ctx["workspace"], ctx["output_dir"])
    ctx["test_report"] = report
    return {
        "status": "done" if report.get("passed") else "failed",
        "summary": report["summary"],
        "artifacts": ["test-report.json"],
        "verification": make_receipt(
            "s6.tester / test_project", ctx["output_dir"],
            inputs=["workspace/"], outputs=["test-report.json"],
            passed=bool(report.get("passed")),
            evidence=["test-report.json"],
            detail=report["summary"],
        ),
    }


def _s7(ctx: dict[str, Any]) -> dict[str, Any]:
    integration = integrate(ctx["results"], ctx["workspace"], ctx["output_dir"])
    ctx["integration"] = integration
    return {
        "status": "done" if integration.get("passed") else "failed",
        "summary": integration["summary"],
        "artifacts": ["integration-report.json", "final-project/"],
        "verification": make_receipt(
            "s7.integrator / interface_checks", ctx["output_dir"],
            inputs=["workspace/", "task-results/"], outputs=["integration-report.json"],
            passed=bool(integration.get("passed")),
            evidence=["integration-report.json"],
            detail=integration["summary"],
        ),
    }


def _s8(ctx: dict[str, Any]) -> dict[str, Any]:
    delivery = deliver(ctx["output_dir"] / "final-project", ctx["output_dir"])
    ctx["delivery"] = delivery
    # P1：封存后证据齐全，此时把每条验收标准绑定到真实 check，生成断言矩阵。
    matrix = build_acceptance_matrix(ctx["spec"], ctx["output_dir"])
    write_acceptance_matrix(matrix, ctx["output_dir"])
    ctx["acceptance_matrix"] = matrix
    evidence = export_evidence(ctx["output_dir"])  # 刷新证据包，让矩阵也进 SHA
    ctx["evidence"] = evidence
    return {
        "status": "done" if delivery.get("passed") else "failed",
        "summary": (delivery["summary"]
                    + f"；证据包：evidence/（{len(evidence['artifacts'])} 项产物 SHA）"
                    + f"；验收矩阵：{matrix['coverage']['passed']}/{matrix['coverage']['acceptance_total']} 条有真实证据"),
        "artifacts": delivery["artifacts"] + ["evidence/", "acceptance-matrix.json"],
        "verification": make_receipt(
            "s8.delivery / deliver+export_evidence+acceptance_matrix", ctx["output_dir"],
            inputs=["final-project/", "test-report.json", "integration-report.json",
                    "delivery-report.json", "task-list.json"],
            outputs=["delivery-report.json", "acceptance-matrix.json", "evidence/"],
            passed=bool(delivery.get("passed")),
            evidence=["delivery-report.json", "acceptance-matrix.json",
                      "evidence/evidence-report.json"],
            detail=(delivery["summary"]
                    + f"；证据包 {len(evidence['artifacts'])} 项 SHA；验收矩阵判定 {matrix['verdict']}"),
        ),
    }


def _s9(ctx: dict[str, Any]) -> dict[str, Any]:
    """三层评测：技术/业务/体验 + 严重错误一票否决 + 阶段切换诊断。

    这是 B 侧评测环节的收口阶段。所有数字来自前面阶段的真实产物，
    评测本身只读、不改产物；评审结论由确定性权重与闸门给出，模型不参与打分。
    """
    history = ctx.get("eval_history") or []
    report = evaluate_run(
        ctx["output_dir"],
        phase=ctx.get("eval_phase"),
        history=history,
    )
    write_evaluation_report(report, ctx["output_dir"])
    ctx["evaluation"] = report
    # 评测报告落盘后刷新证据包，让它带上三层评测结论（SHA + 档位 + 严重错误数）
    ctx["evidence"] = export_evidence(ctx["output_dir"])
    # 把本次报告追加到历史，供后续运行做「连续达标」判定（数据驱动切换）
    history_path = ctx["output_dir"] / "evaluation-history.jsonl"
    with history_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(report, ensure_ascii=False) + "\n")
    ns = report["north_star"]
    return {
        # 评测是诊断层，永远 done；闸门结论交给 S10 处置，不在本阶段阻断流程。
        "status": "done",
        "summary": (
            f"三层评测：北极星 {ns['value']}（{ns['grade']}），"
            f"技术 {report['layers']['technical']['score']} / "
            f"业务 {report['layers']['business']['score']} / "
            f"体验 {report['layers']['experience']['score']}，"
            f"严重错误 {report['severe_errors']['count']}；"
            f"阶段 {report['phase']['label']}"
            + ("" if ns["gate_passed"] else " → 已触发 S10 处置")
        ),
        "artifacts": ["evaluation-report.json", "evaluation-report.md", "evaluation-history.jsonl"],
        "verification": make_receipt(
            "s9.evaluation / evaluate_run", ctx["output_dir"],
            inputs=["test-report.json", "integration-report.json", "delivery-report.json"],
            outputs=["evaluation-report.json"],
            passed=True,  # 诊断层：回执证明「评测跑完并落盘」；闸门结论见 detail，不改机械状态
            evidence=["evaluation-report.json"],
            detail=(f"北极星 {ns['value']}（{ns['grade']}）/ 闸门 "
                    f"{'通过' if ns['gate_passed'] else '未过'} / 严重错误 {report['severe_errors']['count']}"),
        ),
    }


def _build_remediation_executor(ctx: dict[str, Any], runner: StageRunner):
    """构造真实处置执行器：rerun 真重跑检查阶段，regenerate 真重派智能体，
    human_review 走人工门。每个动作后重新评测，把新报告交回内核判定是否改善。

    这是"评测不通过之后怎么办"的落地：不是笼统重跑，而是按分诊结果执行对应手段。
    """
    def _re_evaluate() -> dict[str, Any]:
        fresh = evaluate_run(ctx["output_dir"], history=ctx.get("eval_history") or [])
        write_evaluation_report(fresh, ctx["output_dir"])
        ctx["evaluation"] = fresh
        return fresh

    def _recheck() -> None:
        """重跑机械检查链：测试 → 集成 → 交付封存（不动智能体产物）。"""
        test = test_project(ctx["workspace"], ctx["output_dir"])
        ctx["test_report"] = test
        integration = integrate(ctx.get("results", []), ctx["workspace"], ctx["output_dir"])
        ctx["integration"] = integration
        delivery = deliver(ctx["output_dir"] / "final-project", ctx["output_dir"])
        ctx["delivery"] = delivery

    def executor(action: str, state: dict[str, Any]) -> dict[str, Any]:
        detail = ""
        if action == "rerun":
            _recheck()
            fresh = _re_evaluate()
            detail = (
                f"原样重跑测试/集成/交付，复评档位 {fresh['north_star']['grade']}"
            )
        elif action == "regenerate":
            # 真重派：把编排计划里的任务重新交给各角色生成（live 走模型，offline 走模板），
            # 再把回喂后的错误原文记到事件流，供人工追溯。
            envelope = ctx.get("plan")
            if envelope is not None:
                results = run_plan(
                    envelope, dispatch, ctx["workspace"], ctx["output_dir"],
                    ctx["event_log"], mode=ctx["exec_mode"],
                )
                ctx["results"] = results
            detail = f"回喂错误原文，重新派发 {len(ctx.get('results', []))} 个智能体任务重生成"
            _recheck()
            fresh = _re_evaluate()
            detail += f"，复评档位 {fresh['north_star']['grade']}"
        elif action == "human_review":
            # 人工门：优先用预置决策 → 交互询问 → 默认放行（无 tty 避免卡死）。
            approve = True
            decisions = ctx.get("decisions") or {}
            if "remediate" in decisions:
                approve = decisions["remediate"] == "approve"
            elif ctx.get("interactive"):
                try:
                    answer = input("[处置人工门] 严重错误需人工裁决，放行(y)/终止(n) [n]: ").strip().lower()
                    approve = answer in ("y", "yes")
                except EOFError:
                    approve = False
            else:
                # 无交互、无预置决策：严重错误不擅自放行，交由 block 收口
                approve = False
            ctx["event_log"].emit(
                "remediation", "human", "人工审核门",
                "approve" if approve else "reject", mode=ctx["exec_mode"],
            )
            if approve:
                fresh = _re_evaluate()
                detail = "人工审核放行"
            else:
                fresh = ctx.get("evaluation") or _re_evaluate()
                detail = "人工审核未通过，升级到终止"
            # 人工放行时把闸门视作通过（人承担风险），其余动作不改变报告
            if approve:
                fresh = dict(fresh)
                fresh["north_star"] = dict(fresh["north_star"])
                fresh["north_star"]["gate_passed"] = True
                fresh["north_star"]["grade"] = (
                    fresh["north_star"]["grade"]
                    if fresh["north_star"]["grade"] in ("pass", "excellent")
                    else "pass-with-risks"
                )
                ctx["evaluation"] = fresh
        else:  # block / accept 不应进入 executor，兜底
            fresh = ctx.get("evaluation") or _re_evaluate()
            detail = f"{ACTION_LABELS.get(action, action)}：无额外执行"

        export_evidence(ctx["output_dir"])  # 处置后刷新证据包
        return {"report": fresh, "detail": detail}

    def event_hook(payload: dict[str, Any]) -> None:
        ctx["event_log"].emit(
            "remediation", "operator", payload.get("event", "remediation"),
            json.dumps(payload, ensure_ascii=False), mode=ctx["exec_mode"],
        )

    return executor, event_hook


def _s10(ctx: dict[str, Any]) -> dict[str, Any]:
    """S10 评测后处置：分诊 → 升级 → 复评闭环。

    这才是评测的收口：评测只说'好不好'，本阶段决定'不好之后怎么办'——
    rerun / regenerate / human_review / block，每种手段由确定性规则选择。
    """
    report = ctx.get("evaluation")
    if report is None:
        report = evaluate_run(ctx["output_dir"], history=ctx.get("eval_history") or [])
    executor, event_hook = _build_remediation_executor(ctx, ctx["runner"])
    rr = run_remediation(
        report, executor=executor,
        event=event_hook,
        config=ctx.get("remediation_config"),
    )
    write_remediation_report(rr, ctx["output_dir"])
    ctx["remediation"] = rr
    ctx["evidence"] = export_evidence(ctx["output_dir"])
    return {
        # 处置失败不阻断机械流程；结论看 verdict，作业 3 据此展示
        "status": "done",
        "summary": (
            f"处置闭环：{rr['verdict']}（{rr['cycles']} 轮），"
            f"{rr['initial']['action_label']} → {rr['final_action_label']}；"
            f"最终档位 {rr['final_evaluation']['grade']}，"
            f"严重错误 {rr['final_evaluation']['severe_errors']}"
        ),
        "artifacts": ["remediation-report.json", "remediation-report.md"],
        "verification": make_receipt(
            "s10.remediation / run_remediation", ctx["output_dir"],
            inputs=["evaluation-report.json"], outputs=["remediation-report.json"],
            passed=rr["verdict"] == "accepted",
            evidence=["remediation-report.json"],
            detail=f"处置 {rr['verdict']}，{rr['cycles']} 轮，最终档位 {rr['final_evaluation']['grade']}",
        ),
    }


def _s11(ctx: dict[str, Any]) -> dict[str, Any]:
    """S11 线上评测闭环：采集 traces → 分层采样 → 评估器族 → 归因 → 沉淀回归。

    对应 Agent 评测系列第一期的线上流程：
    1 采集 traces（从事件流还原行为轨迹 + 多轮 history）
    2 筛选 traces（小数据全量 / 大数据 5%–10% 抽样，高价值案例强制保留）
    3 组织评测任务（评估器包：规则 / LLM-as-Judge / 小模型快评）
    4 跑评估器、收集 bad case
    5 归因（工具/记忆/计划/反思/观察/内容/环境）
    6 沉淀回归数据集（内容指纹去重，供下版本回归）
    7 回归通过才上线（本阶段给出回归门禁结论）

    本阶段只读产物、不改被测项目；回归门禁结论写进报告，不阻断机械流程。
    """
    out = ctx["output_dir"]
    cfg = ctx.get("online_eval_config") or {}
    evlog = ctx["event_log"]
    mode = ctx["exec_mode"]

    def emit(action: str, result: str) -> None:
        evlog.emit("online-eval", "operator", action, result, mode=mode)

    # 1+2. 采集与采样
    traces = collect_traces(out)
    sample = sample_traces(
        traces,
        rate=float(cfg.get("sample_rate", 0.08)),
        seed=int(cfg.get("sample_seed", 42)),
    )
    write_trace_sample(sample, out)
    emit("采集 traces", f"{sample['total']} 条轨迹，采样 {sample['sampled']} 条")

    # 3+4. 评测包跑采样 case，收 bad case
    cases = to_eval_cases(sample)
    pack = default_pack(mode="live" if mode == "live" else "offline")
    results = pack.run(cases, client=ctx.get("judge_client")) if cases else []
    summary = EvalPack.summary(results)
    emit("跑评估器", f"{summary['total']} 次评估，bad {summary['bad']} 条，"
                    f"方式分布 {summary['by_kind']}")

    # 5. 归因
    attr = attribute_all(results, cases)
    write_attribution_report(attr, out)
    emit("出错归因", attr["summary"])

    # 6. 沉淀回归数据集（坏 case + 归因，内容指纹去重）
    build = build_regression(attr, cases, output_dir=out, version=str(cfg.get("regression_version", "v1")))
    emit("沉淀回归", build["summary"])

    # 7. 回归门禁：用同一评测包对回归集里的 case 复评
    #    offline 演示里把「当前结果」当作修复后结果——若仍有 bad 就是未修复，禁止上线。
    regression_file = out / "regression" / "cases.jsonl"
    gate = check_regression(regression_file, pack, results)
    if mode == "live":
        judges = [r for r in results if r["kind"] in ("llm_judge", "small_model")]
        if (not any(str(r["mode"]).startswith("live:") and r["passed"] is not None for r in judges)
                or any(r["mode"] == "offline-degraded" or r.get("passed") is None for r in judges)):
            gate.update(passed=False, summary="在线评估证据缺失或模型调用降级，禁止上线")
    if any(r.get("passed") is False for r in results):
        gate.update(passed=False, summary="在线评估存在明确失败项，禁止上线")
    from release_guard import asset_hashes
    artifact_hashes = asset_hashes(out / 'final-project')
    if (out / 'browser-required').exists():
        test = json.loads((out / 'test-report.json').read_text(encoding='utf-8')) if (out / 'test-report.json').exists() else {}
        browser = json.loads((out / 'browser-report.json').read_text(encoding='utf-8')) if (out / 'browser-report.json').exists() else {}
        if (not artifact_hashes or test.get('passed') is not True
                or test.get('artifact_hashes') != artifact_hashes
                or browser.get('passed') is not True or browser.get('hashes') != artifact_hashes):
            gate.update(passed=False, summary='验收证据缺失、失败或文件已修改，必须重新测试')
    emit("回归门禁", gate["summary"])

    report = {
        "flow": ["collect-traces", "sample-traces", "run-evaluators",
                 "collect-bad-cases", "attribute", "build-regression", "regression-gate"],
        "trace_sample": {
            k: v for k, v in sample.items() if k not in ("selected", "excluded")
        },
        "evaluator_summary": summary,
        # Keep the original evaluator scores and applicability for inspection.
        # The UI must not infer a quality score from the stage's done status.
        "evaluator_results": results,
        "evaluator_types": EVALUATOR_TYPES,
        "attribution": attr,
        "regression": build,
        "regression_gate": gate,
        "artifact_hashes": artifact_hashes,
        "verdict": "ready" if gate.get("passed") is True and not any(r.get("passed") is False for r in results) else "hold",
        "summary": (
            f"线上评测：{sample['total']} 条 trace → 采样 {sample['sampled']} → "
            f"评估 {summary['total']} 次（bad {summary['bad']}）→ "
            f"归因 {len(attr['attributed'])} 条 → 回归集 {build['total_after']} 条；"
            f"上线结论 {gate['summary']}"
        ),
    }
    (out / "online-eval-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "online-eval-report.md").write_text(_render_online_eval_md(report), encoding="utf-8")
    ctx["online_eval"] = report
    ctx["evidence"] = export_evidence(out)
    return {
        # 线上评测是诊断 + 门禁建议层，不阻断机械流程；verdict 供作业 3 展示
        "status": "done",
        "summary": report["summary"],
        "artifacts": ["trace-sample.json", "online-eval-report.json", "online-eval-report.md",
                      "attribution-report.json", "attribution-report.md", "regression/cases.jsonl"],
        "verification": make_receipt(
            "s11.attribution / check_regression", out,
            inputs=["events.jsonl", "trace-sample.json"],
            outputs=["online-eval-report.json", "attribution-report.json", "regression/cases.jsonl"],
            passed=gate.get("passed") is True,  # 回归门禁是真正的上线结论
            evidence=["online-eval-report.json", "regression/cases.jsonl"],
            detail=f"上线判定 {report['verdict']}；{gate['summary']}",
        ),
    }


def _render_online_eval_md(report: dict[str, Any]) -> str:
    lines = [
        "# 线上评测报告（Agent 评测流程 7 步）",
        "",
        report["summary"],
        "",
        "## 流程与产物",
        "",
        "1. 采集 traces → `events.jsonl`（含多轮 history）",
        "2. 筛选采样 → `trace-sample.json`（高价值强制保留）",
        "3. 评测任务 → 评估器包（规则 / LLM-as-Judge / 小模型）",
        "4. 收集 bad case → 评测结果清单",
        "5. 出错归因 → `attribution-report.json/.md`",
        "6. 沉淀回归 → `regression/cases.jsonl`（内容指纹去重）",
        "7. 回归门禁 → 通过才允许上线",
        "",
        "## 采样",
        "",
        f"- trace 总数：{report['trace_sample']['total']}，采样：{report['trace_sample']['sampled']}",
        f"- 比例：{report['trace_sample']['rate']:.0%}，seed：{report['trace_sample']['seed']}",
        f"- 高价值：{report['trace_sample']['high_value_total']} 条",
        "",
        "## 评估器",
        "",
        f"- 评估次数：{report['evaluator_summary']['total']}，"
        f"bad：{report['evaluator_summary']['bad']}，不适用：{report['evaluator_summary']['na']}",
        f"- 评估方式：{report['evaluator_summary']['by_kind']}",
        "",
        "## 归因",
        "",
        report["attribution"].get("summary", "无 bad case"),
        "",
        "## 回归门禁",
        "",
        f"- 结论：{report['regression_gate']['summary']}",
        f"- 上线判定：{'通过' if report['regression_gate'].get('passed') is True else '暂缓'}",
    ]
    return "\n".join(lines) + "\n"


STAGES: tuple[tuple[str, str, str, Any], ...] = (
    ("intake", "规格读入与校验", "A", _s1),
    ("review", "规格评审", "A", _s2),
    ("decompose", "任务分解", "A", _s3),
    ("orchestrate", "编排计划（DAG/波次/关键路径）", "A", _s4),
    ("execute", "多智能体分工执行", "B", _s5),
    ("test", "自动化测试（独立阶段）", "B", _s6),
    ("integrate", "集成各智能体产出（独立阶段）", "B", _s7),
    ("output", "成果封存与复验（独立阶段）", "B", _s8),
    ("evaluate", "三层评测（技术/业务/体验 + 严重错误闸门）", "B", _s9),
    ("remediate", "评测后处置（分诊/升级/复评闭环）", "B", _s10),
    ("online-eval", "线上评测（trace采样→评估器→归因→回归沉淀）", "B", _s11),
)


def run_pipeline(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="作业 2：完整阶段化流水线")
    parser.add_argument("--spec", default=str(DEFAULT_SPEC), help="设计规格 JSON 路径")
    parser.add_argument("--mode", choices=("auto", "live", "offline"), default="auto")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--interactive", action="store_true", help="终端逐阶段人工确认")
    parser.add_argument("--decisions", help="预置决策 JSON，用于无 tty 演示交互")
    parser.add_argument("--max-retry", type=int, default=1, help="单阶段最多重试次数")
    parser.add_argument("--eval-phase", choices=("offline-template", "model-connected", "full-verification"),
                        help="覆盖三层评测的阶段判定（默认按 mode/产物自动推断）")
    parser.add_argument("--remediation-rerun", type=int, help="处置：原样重跑的最大次数")
    parser.add_argument("--remediation-regenerate", type=int, help="处置：回喂重生的最大次数")
    parser.add_argument("--trace-rate", type=float, default=0.08,
                        help="线上评测采样比例 0~1（视频建议 5%%–10%%，小数据自动全量）")
    parser.add_argument("--trace-seed", type=int, default=42, help="线上评测采样种子（可复现）")
    args = parser.parse_args(argv)

    decisions = _load_decisions(args.decisions)
    load_dotenv()
    planning_mode, exec_mode = _resolve_modes(args.mode)

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    spec_path = Path(args.spec).resolve()
    if not spec_path.exists():
        spec_path = (REPO_ROOT / args.spec).resolve()

    # 读取历史评测报告，供 S9 做「连续达标」阶段切换判定（数据驱动，非时间驱动）
    eval_history: list[dict[str, Any]] = []
    history_path = output_dir / "evaluation-history.jsonl"
    if history_path.exists():
        for line in history_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    eval_history.append(json.loads(line))
                except ValueError:
                    pass

    # P3：在模型调用发生前挂上用量采集器；finally 里清除，避免影响后续/A 侧调用。
    ledger = UsageLedger()
    set_usage_collector(ledger.record)
    try:
        return _run_pipeline_body(
            args, decisions, planning_mode, exec_mode, output_dir,
            spec_path, eval_history, ledger,
        )
    finally:
        set_usage_collector(None)


def _run_pipeline_body(
    args: Any, decisions: Any, planning_mode: str, exec_mode: str,
    output_dir: Path, spec_path: Path, eval_history: list[dict[str, Any]],
    ledger: UsageLedger,
) -> int:
    """run_pipeline 的实体逻辑，外层已开启用量采集窗口。"""
    runner = StageRunner(
        output_dir, get_event_log(output_dir),
        interactive=args.interactive, decisions=decisions, max_retry=args.max_retry,
    )
    ctx: dict[str, Any] = {
        "output_dir": output_dir,
        "spec_path": spec_path,
        "event_log": runner.event_log,
        "workspace": output_dir / "workspace",
        "planning_mode": planning_mode,
        "exec_mode": exec_mode,
        "eval_history": eval_history,
        "eval_phase": args.eval_phase,
        "runner": runner,
        "decisions": decisions or {},
        "interactive": args.interactive,
        "remediation_config": (
            {"budgets": {"rerun": args.remediation_rerun,
                         "regenerate": args.remediation_regenerate}}
            if (args.remediation_rerun is not None or args.remediation_regenerate is not None)
            else None
        ),
        "online_eval_config": {
            "sample_rate": args.trace_rate,
            "sample_seed": args.trace_seed,
        },
    }

    runner.context = ctx
    print(
        f"[流水线] 规格={spec_path}  产物={output_dir}  "
        f"规划={planning_mode}  执行={exec_mode}  角色数={len(registered_roles())}"
    )
    print(f"[流水线] 已注册智能体：{', '.join(registered_roles())}")

    try:
        for key, name, side, fn in STAGES:
            state = runner.run(key, name, side, lambda f=fn: f(ctx), mode=(
                planning_mode if side == "A" else exec_mode
            ))
            print(
                f"  S{state.index:02d} {name:<26} {state.status:<7} "
                f"决策={state.decision:<8} {state.duration_s:.3f}s"
            )
            if key == "review" and ctx.get("review_report", {}).get("conclusion") == "no-go":
                print("[流水线] 规格评审未通过，流程停止")
                _write_reports(output_dir, runner, ledger)
                return 2
            if state.status == "failed" and state.decision != "continue":
                print(f"[流水线] 阶段 {key} 失败，停止后续阶段：{state.summary[:160]}")
                _write_reports(output_dir, runner, ledger)
                return 1
    except StageRejected as exc:
        print(f"[流水线] 阶段被人工驳回：{exc}")
        _write_reports(output_dir, runner, ledger)
        return 3

    report_final = _write_reports(output_dir, runner, ledger)

    print("\n=== 阶段总览 ===")
    for state in report_final["stages"]:
        print(
            f"  S{state['index']:02d} {state['name']:<28} {state['status']:<8} "
            f"决策={state['decision']:<8} {state['duration_s']:.3f}s  {state['summary'][:58]}"
        )
    vsum = build_verification_report(report_final["stages"])
    print(f"[完成] 阶段报告：{output_dir / 'pipeline-report.json'}")
    print(f"[完成] 验证汇总：{output_dir / 'verification-report.json'}（{vsum['summary']}）")
    print(f"[完成] 阶段状态：{output_dir / 'stages'}")
    print(f"[完成] 封存成果：{output_dir / 'deliverables'}")
    print(f"[完成] 事件流：{output_dir / 'events.jsonl'}（{ctx['event_log'].count()} 条）")
    delivery = ctx.get("delivery", {})
    passed = bool(delivery.get("passed")) and report_final["passed"]
    print(f"[结果] {'全部通过' if passed else '禁止上线，请检查阶段报告和回归门禁'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(run_pipeline())
