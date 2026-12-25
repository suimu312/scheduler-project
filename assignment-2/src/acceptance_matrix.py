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

# 网页类验收标准 → 可执行断言。顺序即优先级：越具体越靠前。
# 自然语言写的网页验收（如「同一页面完成旅行条件填写和图文攻略查看」）不含
# python/unittest/退出码等 CLI 信号，必须单独归类，否则 6 条 AC 会全部落
# unverifiable、把已经跑通过的网页误判成「禁止上线 hold」。
WEB_ASSERTION_TYPES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("web-trace", ("可追溯", "验收场景", "未执行项", "R1 至 R", "R1~R", "R1-R")),
    ("web-truth", ("一般参考", "估算价格", "已核实", "不编造", "天气依据", "信息性质")),
    ("web-media", ("配图", "图片", "图示", "推荐理由", "文字说明")),
    ("web-destination", ("目的地", "随机选择", "出发地", "输入窗口", "旅行条件", "偏好", "用户输入")),
    ("web-handbook", ("手册覆盖", "出游时间", "季节", "人流", "交通", "每日景点",
                      "准备物品", "穿衣", "小贴士", "拍照", "图文手册")),
    ("web-entry", ("唯一入口", "同一页面", "index.html", "单页")),
)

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
    for kind, signals in WEB_ASSERTION_TYPES + ASSERTION_TYPES:
        if any(sig in lowered for sig in signals):
            return kind
    return "unverifiable"


# ---------------------------------------------------------------- 网页用例级证据

_WEB_REQ_SIGNALS: dict[str, tuple[str, ...]] = {
    "R1": ("r1", "目的地", "城市列表", "拼音", "随机"),
    "R2": ("r2", "出发地", "天数", "人数", "预算", "偏好", "旅行条件"),
    "R3": ("r3", "出游时间", "季节", "人流", "节假日"),
    "R4": ("r4", "交通", "出行方式", "每日", "景点", "游览顺序", "行程"),
    "R5": ("r5", "住宿", "饮食", "美食", "推荐理由"),
    "R6": ("r6", "物品", "穿衣", "小贴士", "拍照建议", "天气", "气候"),
    "R7": ("r7", "同页", "同一页面", "图文手册", "整合", "页面结构"),
    "TRUTH": ("一般参考", "估算", "已核实", "不编造", "天气依据", "信息性质", "参考信息", "来源说明"),
    "MEDIA": ("配图", "图片", "image", "图示", "img"),
    "REASON": ("理由", "推荐依据", "原因", "适合"),
}

_WEB_KIND_GROUPS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "web-entry": (
        ("入口结构", ("index_html", "index.html", "skeleton", "首页", "入口")),
        ("资源引用", ("required_assets", "referenced_assets", "local_assets", "assets_exist",
                   "资源引用", "本地资源", "静态资源")),
    ),
    "web-destination": (
        ("R1 目的地列表与随机选择", _WEB_REQ_SIGNALS["R1"]),
        ("R2 旅行条件采集", _WEB_REQ_SIGNALS["R2"]),
        ("同页交互", ("script", "事件", "交互", "输入", "表单")),
    ),
    "web-handbook": (
        ("R3 出游时间与人流", _WEB_REQ_SIGNALS["R3"]),
        ("R4 交通与每日景点", _WEB_REQ_SIGNALS["R4"]),
        ("R6 行前准备与拍照建议", _WEB_REQ_SIGNALS["R6"]),
        ("R7 同页图文整合", _WEB_REQ_SIGNALS["R7"]),
    ),
    "web-media": (
        ("R4 景点配图与说明", ("r4", "景点", "配图", "图片", "image")),
        ("R5 住宿饮食配图与理由", ("r5", "住宿", "饮食", "理由")),
        ("配图实现", _WEB_REQ_SIGNALS["MEDIA"]),
        ("推荐理由", _WEB_REQ_SIGNALS["REASON"]),
    ),
    "web-truth": (
        ("信息性质与真实性边界", _WEB_REQ_SIGNALS["TRUTH"]),
    ),
    "web-trace": tuple(
        (f"R{i} 可追溯测试", _WEB_REQ_SIGNALS[f"R{i}"]) for i in range(1, 8)
    ),
}


def _iter_checks(report: Any) -> Iterable[dict[str, Any]]:
    if not isinstance(report, dict):
        return
    for check in report.get("checks", []) or []:
        if isinstance(check, dict):
            yield check
            yield from _iter_checks(check)
            # run_test_suite 的原始输出挂在嵌套的 suite 字段里，
            # 用例级证据必须递归读它，否则解析不到任何 unittest 用例。
            suite = check.get("suite")
            if isinstance(suite, dict):
                yield suite


def _parse_unittest_cases(text: str) -> list[dict[str, str]]:
    """解析 unittest -v 的用例结果（兼容带 docstring 的三行格式）。"""
    cases: list[dict[str, str]] = []
    current = ""
    doc = ""
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        start = re.match(r"^(test_[A-Za-z0-9_]+)(?:\s+\(([^)]*)\))?", line)
        if start:
            current = start.group(1)
            doc = ""
            inline = re.search(r"\.\.\.\s+(ok|FAIL|ERROR|skipped)\b", line, re.I)
            if inline:
                cases.append({"case": current, "result": inline.group(1).lower(), "doc": ""})
                current = ""
            continue
        result = re.search(r"\.\.\.\s+(ok|FAIL|ERROR|skipped)\b", line, re.I)
        if result and current:
            inline_doc = line[:result.start()].strip(" .")
            cases.append({
                "case": current, "result": result.group(1).lower(),
                "doc": (doc + " " + inline_doc).strip(),
            })
            current = ""
            continue
        if current and line and not line.startswith(("-", "=", "Ran ", "OK", "FAILED")):
            doc = (doc + " " + line).strip()
    return cases


def _collect_case_results(
    test_report: Any, delivery_report: Any
) -> list[dict[str, Any]]:
    """从已有报告里汇总真实执行的 unittest 用例，不重新跑、不伪造。"""
    cases: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for source, report in (("test-report.json", test_report),
                           ("delivery-report.json", delivery_report)):
        for check in _iter_checks(report):
            blob = "\n".join(str(check.get(k, "")) for k in ("stdout", "stderr"))
            for case in _parse_unittest_cases(blob):
                key = (case["case"], case["result"])
                if key in seen:
                    continue
                seen.add(key)
                cases.append({
                    **case,
                    "source": source,
                    "check": str(check.get("name", "unit-test")),
                    "cmd": str(check.get("cmd", "")),
                })
    return cases


def _named_checks(report: Any) -> dict[str, list[dict[str, Any]]]:
    """按 check 名称收集带 passed / status_code / exit_code 的真实检查。"""
    flat: dict[str, list[dict[str, Any]]] = {}
    for check in _iter_checks(report):
        name = str(check.get("name", ""))
        if name and _check_passed(check) is not None:
            flat.setdefault(name, []).append(check)
    return flat


def _web_evidence(
    kind: str,
    cases: list[dict[str, Any]],
    named: dict[str, list[dict[str, Any]]],
    req_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """把网页断言绑定到真实通过的用例；覆盖不全则如实标 unverifiable。"""
    def _empty(status: str, reason: str, check: str = "", source: str = "") -> dict[str, Any]:
        return {
            "status": status, "source": source or None, "check": check or None,
            "cmd": "python -m unittest discover -p test_*.py -v" if cases else "",
            "exit_code": None, "stdout": "", "evidence": reason, "reason": reason,
        }

    # web-entry 还需要入口 HTTP / 干净环境可访问证据
    if kind == "web-entry":
        for want in ("web-home-http", "clean-env-web-access", "run-project"):
            hits = [c for name, cs in named.items() if want in name for c in cs]
            if hits:
                bad = [c for c in hits if not _check_passed(c)]
                if bad:
                    return _empty("failed", f"入口访问检查失败：{want}（{bad[0].get('status', bad[0].get('exit_code'))}）", want)
                break
        else:
            groups = _WEB_KIND_GROUPS[kind]
            if not cases:
                return _empty("unverifiable", "缺少入口可访问证据（web-home-http / clean-env-web-access）")

    groups = _WEB_KIND_GROUPS.get(kind, ())
    if not groups:
        return _empty("unverifiable", "该网页断言暂无可绑定的自动化用例")
    missing: list[str] = []
    matched: list[dict[str, Any]] = []
    for label, signals in groups:
        hits = [
            c for c in cases
            if any(sig in (c["case"] + " " + c.get("doc", "")).lower() for sig in signals)
        ]
        failed = [c for c in hits if c["result"] in ("fail", "error")]
        if failed:
            first = failed[0]
            return _empty(
                "failed",
                f"「{label}」用例失败：{first['case']}（{first['result']}）",
                first["case"], first["source"],
            )
        ok = [c for c in hits if c["result"] == "ok"]
        if not ok:
            missing.append(label)
        else:
            matched.extend(ok)
    if kind == "web-trace" and req_rows and not all(r["verified"] for r in req_rows):
        missing.append("全部需求任务完成状态")
    if missing:
        return _empty("unverifiable", "缺少已执行通过的测试证据：" + "、".join(missing))
    names = list(dict.fromkeys(c["case"] for c in matched))
    return {
        "status": "passed",
        "source": "test-report.json",
        "check": ", ".join(names[:8]) + ("…" if len(names) > 8 else ""),
        "cmd": matched[0].get("cmd") or "python -m unittest discover -p test_*.py -v",
        "exit_code": 0,
        "stdout": "",
        "evidence": f"已执行并通过 {len(names)} 个对应用例：" + ", ".join(names),
        "reason": "",
    }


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
    web_cases = _collect_case_results(test_report, delivery_report)
    web_named = {**_named_checks(test_report), **_named_checks(delivery_report)}

    # 先算需求覆盖，web-trace 断言需要引用它判断 R1~R7 是否全部有完成记录
    task_list = _read_json(out / "task-list.json") or {}
    coverage = task_list.get("coverage", {}) if isinstance(task_list, dict) else {}
    req_to_tasks: dict[str, list[str]] = coverage.get("requirements", {}) if isinstance(coverage, dict) else {}
    task_status = _task_result_status(out)
    req_ids = [rid for rid in _req_ids(spec) if rid]
    req_rows: list[dict[str, Any]] = []
    for rid in req_ids:
        tasks = req_to_tasks.get(rid, [])
        task_ok = bool(tasks) and all(task_status.get(task) == "done" for task in tasks)
        req_rows.append({
            "req_ref": rid,
            "tasks": tasks,
            "task_status": {task: task_status.get(task, "unknown") for task in tasks},
            "assertions": [],
            "verified": task_ok,
        })

    acceptance = spec.get("acceptance", []) or []
    assertions: list[dict[str, Any]] = []
    browser = _read_json(out/"browser-report.json") or {}
    browser_ok = False
    if browser.get("passed") and browser.get("spec")==acceptance and test_report.get("passed") and delivery_report.get("passed"):
        from auto_web import fingerprint
        try:
            browser_ok = browser["hashes"] == fingerprint(out/"final-project")
        except (OSError,KeyError):
            pass
    for index, raw in enumerate(acceptance):
        text = str(raw).strip()
        kind = classify(text)
        checks = browser.get("evidence", [])
        if browser_ok and not browser.get("travel") and len(checks)==len(acceptance) and checks[index].startswith(f"AC-{index+1} "):
            kind = "browser"
            evidence = {"status":"passed","source":"browser-report.json","check":checks[index],
                        "cmd":"node web_probe.cjs","exit_code":0,"stdout":"","evidence":checks[index]}
        elif kind == "unverifiable":
            evidence: dict[str, Any] = {
                "status": "unverifiable", "source": None, "check": None,
                "cmd": "", "exit_code": None, "stdout": "", "evidence": "",
            }
        elif kind in _WEB_KIND_GROUPS:
            evidence = _web_evidence(kind, web_cases, web_named, req_rows)
        else:
            evidence = _find_evidence(kind, test_checks, delivery_checks)
        assertions.append({
            "id": f"AC-{index + 1}",
            "text": text,
            "req_ref": _link_req(text, spec, index),
            "kind": kind,
            "status": evidence["status"],
            "evidence": evidence,
        })
    for row in req_rows:
        row["assertions"] = [a["id"] for a in assertions if a["req_ref"] == row["req_ref"]]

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
    parser.add_argument("--spec", default="samples/design-specs/todo-web.json")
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
