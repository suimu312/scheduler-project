"""成员 B · P1：验收标准 → 可执行断言矩阵。

老师反馈的核心：把模糊的专业标准转化为可靠、自动化的验证体系。
原来验收标准只被「关键词列表」判可验收（_is_verifiable），本模块把它升级为：

    每条验收文本 → 归类为一种可执行断言 → 绑定到真实产物里的 check 证据
    → 生成 acceptance-matrix.json（REQ → 断言 → 真实运行结果）

设计原则：
1. 证据来自既有产物（test-report.json / delivery-report.json / task-list.json），
   本模块只读、不改被测项目，不伪造运行结果；
2. 找不到证据的断言标 `unverifiable`，绝不当通过；
3. 矩阵是诊断产物 + S8 回执证据，**不改机械退出码**（红线）；
4. 需求覆盖用 decomposer.coverage_matrix 的口径，避免两套算法。

运行：
    python src/acceptance_matrix.py --output-dir outputs/flow
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from shared.observability import now_iso  # noqa: E402
from verification import make_receipt  # noqa: E402

# 断言种类 → 识别信号。顺序即优先级：越具体越靠前。
# unit-test 必须排在 cli-command 之前——否则 "python -m unittest" 会被通用 python 前缀吃掉。
ASSERTION_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("unit-test", ("unittest", "pytest", "test_", "测试用例", "assert", "全部通过")),
    ("exit-code", ("退出码", "exit code", "exit_code", "返回 0", "报错", "不报错")),
    ("cli-command", ("python ", "python3 ", "todo.py", "add ", "list ", "done ", "delete ",
                     "命令行", "cli", "终端", "--json")),
    ("file-artifact", ("生成", "产出", "文件", ".json", ".md", ".py", "保存", "持久化", "目录", "复制", "干净")),
    ("output-match", ("输出", "打印", "返回", "显示", "列出", "看得到", "合法 json", "json")),
)

# 能落到真实 check 证据的检查名（test-report.json / delivery-report.json 里的 name）
EVIDENCE_CHECK_NAMES: dict[str, tuple[str, ...]] = {
    "cli-command": ("business-acceptance", "run-project", "clean-env-run-entry"),
    "unit-test": ("unit-test", "clean-env-unit-test"),
    "exit-code": ("business-acceptance", "run-project"),
    "file-artifact": ("business-acceptance", "run-project"),
    "output-match": ("business-acceptance", "run-project"),
}

REQ_PATTERN = re.compile(r"\b(?:REQ|FR|US|SR|R)[-_]?\d+\b", re.I)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def classify(text: str) -> str:
    """把一条验收文本归类为一种可执行断言；无法归类返回 unverifiable。"""
    lowered = str(text).lower()
    matched: list[str] = []
    for kind, signals in ASSERTION_TYPES:
        if any(sig in lowered for sig in signals):
            matched.append(kind)
    # 取最具体的那个（ASSERTION_TYPES 里靠前的优先）
    for kind, _ in ASSERTION_TYPES:
        if kind in matched:
            return kind
    return "unverifiable"


def _extract_checks(report: dict[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    """把 test-report / delivery-report 的 checks 摊平成 name → check 列表。

    business-acceptance 里还有嵌套子 check（真实 CLI 探针），一并收进来，
    让每条断言都能绑定到「跑过的命令 + 结果」。
    """
    flat: dict[str, list[dict[str, Any]]] = {}
    if not isinstance(report, dict):
        return flat
    for check in report.get("checks", []) or []:
        if not isinstance(check, dict):
            continue
        name = str(check.get("name", ""))
        flat.setdefault(name, []).append(check)
        for sub in check.get("checks", []) or []:
            if isinstance(sub, dict):
                sub_name = str(sub.get("name") or name)
                flat.setdefault(sub_name, []).append(sub)
    return flat


def _check_passed(check: dict[str, Any]) -> bool | None:
    """从一条 check 读出通过状态；字段缺失记 None（unverifiable），不当通过。"""
    if "passed" in check:
        return bool(check["passed"])
    if "exit_code" in check:
        return check["exit_code"] == 0
    if "status_code" in check:
        return check["status_code"] == 200
    return None


def _find_evidence(
    kind: str,
    test_checks: dict[str, list[dict[str, Any]]],
    delivery_checks: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """按断言类型找最合适的真实 check 证据。"""
    candidates = EVIDENCE_CHECK_NAMES.get(kind, ())
    pools = (("test-report.json", test_checks), ("delivery-report.json", delivery_checks))
    for source_name, pool in pools:
        for want in candidates:
            for check_name, checks in pool.items():
                if want != check_name and want not in check_name:
                    continue
                for check in checks:
                    result = _check_passed(check)
                    if result is None:
                        continue
                    return {
                        "status": "passed" if result else "failed",
                        "source": source_name,
                        "check": check_name,
                        "cmd": str(check.get("cmd", "")),
                        "exit_code": check.get("exit_code"),
                        "stdout": str(check.get("stdout", ""))[:200],
                        "evidence": str(check.get("evidence", ""))[:200],
                    }
    return {
        "status": "unverifiable",
        "source": None, "check": None, "cmd": "",
        "exit_code": None, "stdout": "", "evidence": "",
    }


def _req_ids(spec: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for raw in spec.get("requirements", []) or []:
        text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
        match = REQ_PATTERN.search(text)
        ids.append(match.group(0) if match else "")
    return ids


def _link_req(text: str, spec: dict[str, Any], index: int) -> str:
    """只认验收文本里显式写出的 REQ 编号，绝不按序号硬对齐。

    序号对齐会制造假关联（如「添加待办」对齐到 REQ-1 需求分析），
    违反「证据必须真实」的原则；没有编号就留空，如实标注。
    """
    match = REQ_PATTERN.search(str(text))
    return match.group(0) if match else ""


def _task_result_status(output_dir: Path) -> dict[str, str]:
    """从 task-results/*.json 读每个任务的真实执行状态。"""
    status: dict[str, str] = {}
    results_dir = output_dir / "task-results"
    if not results_dir.is_dir():
        return status
    for path in sorted(results_dir.glob("*.json")):
        data = _read_json(path) or {}
        if isinstance(data, dict):
            status[path.stem] = str(data.get("status", "unknown"))
    return status


def build_acceptance_matrix(spec: dict[str, Any], output_dir: str | Path) -> dict[str, Any]:
    """从规格 + 现有产物构建验收断言矩阵（只读产物，不改被测项目）。"""
    out = Path(output_dir)
    test_report = _read_json(out / "test-report.json")
    delivery_report = _read_json(out / "delivery-report.json")
    test_checks = _extract_checks(test_report)
    delivery_checks = _extract_checks(delivery_report)

    acceptance = spec.get("acceptance", []) or []
    assertions: list[dict[str, Any]] = []
    for index, raw in enumerate(acceptance):
        text = str(raw).strip()
        kind = classify(text)
        evidence = _find_evidence(kind, test_checks, delivery_checks) if kind != "unverifiable" else {
            "status": "unverifiable", "source": None, "check": None,
            "cmd": "", "exit_code": None, "stdout": "", "evidence": "",
        }
        assertions.append({
            "id": f"AC-{index + 1}",
            "text": text,
            "req_ref": _link_req(text, spec, index),
            "kind": kind,
            "status": evidence["status"],
            "evidence": evidence,
        })

    # 需求覆盖：沿用 task-list.json 的 coverage（decomposer.coverage_matrix 口径）
    # 「验证」用任务的真实执行状态判断，不用假关联的断言判断。
    task_list = _read_json(out / "task-list.json") or {}
    coverage = task_list.get("coverage", {}) if isinstance(task_list, dict) else {}
    req_to_tasks: dict[str, list[str]] = coverage.get("requirements", {}) if isinstance(coverage, dict) else {}
    task_status = _task_result_status(out)
    req_ids = [rid for rid in _req_ids(spec) if rid]
    req_rows: list[dict[str, Any]] = []
    for rid in req_ids:
        tasks = req_to_tasks.get(rid, [])
        linked = [a for a in assertions if a["req_ref"] == rid]
        task_ok = bool(tasks) and all(task_status.get(task) == "done" for task in tasks)
        req_rows.append({
            "req_ref": rid,
            "tasks": tasks,
            "task_status": {task: task_status.get(task, "unknown") for task in tasks},
            "assertions": [a["id"] for a in linked],
            "verified": task_ok,
        })

    total = len(assertions)
    passed = sum(1 for a in assertions if a["status"] == "passed")
    failed = sum(1 for a in assertions if a["status"] == "failed")
    unverifiable = total - passed - failed
    req_covered = sum(1 for r in req_rows if r["verified"])
    verdict = "hold" if (unverifiable or failed or req_covered < len(req_rows)) else "ready"

    return {
        "generated_at": now_iso(),
        "spec_id": str(spec.get("spec_id", "")),
        "verdict": verdict,
        "assertions": assertions,
        "requirements": req_rows,
        "coverage": {
            "acceptance_total": total,
            "passed": passed,
            "failed": failed,
            "unverifiable": unverifiable,
            "acceptance_ratio": round(passed / total, 3) if total else 0.0,
            "requirements_total": len(req_rows),
            "requirements_verified": req_covered,
            "requirement_ratio": round(req_covered / len(req_rows), 3) if req_rows else 0.0,
        },
        "evidence_sources": ["test-report.json", "delivery-report.json", "task-list.json"],
        "summary": (
            f"{total} 条验收标准：{passed} 有真实证据通过 / {failed} 运行失败 / "
            f"{unverifiable} 无可绑定证据；"
            f"需求验证 {req_covered}/{len(req_rows)}；判定 {verdict}"
        ),
    }


def write_acceptance_matrix(matrix: dict[str, Any], output_dir: str | Path) -> Path:
    target = Path(output_dir) / "acceptance-matrix.json"
    target.write_text(json.dumps(matrix, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def matrix_receipt(matrix: dict[str, Any], output_dir: str | Path) -> dict[str, Any]:
    """把矩阵结论做成 P0 回执，供 S8 阶段作为验证证据落盘。

    passed 表示「矩阵构建并可核对」，不是机械通过；verdict 写在 detail。
    """
    return make_receipt(
        "p1.acceptance_matrix / build", output_dir,
        inputs=["input-spec.json", "test-report.json", "delivery-report.json", "task-list.json"],
        outputs=["acceptance-matrix.json"],
        passed=matrix["coverage"]["unverifiable"] == 0 and matrix["coverage"]["failed"] == 0,
        evidence=["acceptance-matrix.json"],
        detail=matrix["summary"],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P1：验收标准 → 可执行断言矩阵")
    parser.add_argument("--spec", default="samples/design-specs/todo-cli-full.json")
    parser.add_argument("--output-dir", default="outputs/flow")
    args = parser.parse_args(argv)
    spec_path = Path(args.spec)
    if not spec_path.exists():
        spec_path = (_REPO_ROOT / args.spec).resolve()
    spec = _read_json(spec_path) or {}
    matrix = build_acceptance_matrix(spec, args.output_dir)
    write_acceptance_matrix(matrix, args.output_dir)
    print(matrix["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
