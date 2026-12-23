"""成员 B · 三层评测体系：把「二值通过」升级为「立体、多维、可诊断」。

设计依据（对标一份 AI 产品评测方法论）：
- 评测不能只盯技术指标，要分**技术层（能不能）/ 业务层（值不值）/ 体验层（好不好用）**；
- **严重错误率单独加权、一票否决**：测试失败、产物缺失、主模块与测试脚本对不上这类
  高代价错误单独标记，绝不与普通小瑕疵混在一起平均分；
- **北极星指标**自上而下拆成二级、三级指标，形成可追溯的指标树；
- **动态调整、分阶段看不同指标**：切换由「数据达标 + 连续达标次数」触发，
  不是时间到了就切。每个阶段的进入条件、退出阈值全部写死成可量化标准，
  避免「动态调整」变成拍脑袋。

原则（与本项目其余验收模块一致）：
- 所有数字从既有产物（test/integration/delivery/review/run-state/task-results）真实抽取；
- 缺什么就在 notes 里明说，applicable=False 的指标不参与加权，绝不把空值当成功；
- 模型只提候选，**评测结论由程序按确定性权重和闸门说了算**；
- 权重、阶段阈值全部可配置（函数入参覆盖），改口径不必改逻辑。

用法：
    from evaluation import evaluate_run, write_evaluation_report
    report = evaluate_run(output_dir)
    write_evaluation_report(report, output_dir)   # evaluation-report.json + .md
"""

from __future__ import annotations

import json
import operator
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

try:
    from shared.observability import now_iso
except Exception:  # pragma: no cover - 独立运行时的兜底
    def now_iso() -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")


# ================================================================ 可配置口径

# 三层默认权重（business 为主：对业务值不值是核心；技术是可信底座）
DEFAULT_LAYER_WEIGHTS: dict[str, float] = {
    "technical": 0.35,
    "business": 0.40,
    "experience": 0.25,
}

# 三层内部各指标权重。
# 原有指标是「达标型」饱和二值（跑通即 1.0），另加 3 个「质量深度型」连续指标
# （验收充分度 / 规格评审质量 / 文档实质度），让同样跑通的运行之间也能分出高低。
# 深度指标权重刻意压低：完美交付仍满分，只有真实存在质量缺口时才扣分。
DEFAULT_METRIC_WEIGHTS: dict[str, dict[str, float]] = {
    "technical": {
        "unit_test_pass_rate": 0.35,
        "clean_env_verify": 0.25,
        "content_validation": 0.25,
        "interface_consistency": 0.15,
        "acceptance_coverage": 0.20,   # 深度：验收标准绑定证据的比例
    },
    "business": {
        "task_completion_rate": 0.35,
        "artifact_completeness": 0.30,
        "automation_rate": 0.20,
        "rework_inverse": 0.15,
        "spec_review_quality": 0.20,   # 深度：规格评审 overall 分
    },
    "experience": {
        "output_usability": 0.55,
        "first_pass_rate": 0.45,
        "artifact_substance": 0.35,    # 深度：交付文档实质度（字符数/2000 封顶）
    },
}

# 严重错误：每个扣 0.15 北极星分（一票否决另由闸门保证）
SEVERE_PENALTY = 0.15
# 结论档位阈值
GRADE_PASS_WITH_RISKS = 0.70
GRADE_PASS = 0.80
GRADE_EXCELLENT = 0.90

# ---------------------------------------------------------------- 阶段配置
# 每阶段的「聚焦层 / 层权重 / 进入条件 / 退出条件」全部量化。
# 退出条件用可求值的路径断言表达，consecutive 是连续达标次数（防抖，非时间驱动）。
PHASES: dict[str, dict[str, Any]] = {
    "offline-template": {
        "label": "阶段一 · 离线模板链路",
        "focus": "technical",
        "weights": {"technical": 0.60, "business": 0.30, "experience": 0.10},
        "entry": {"mode": "offline"},
        "exit": {
            "conditions": [
                {"path": "layers.technical.score", "op": ">=", "value": 0.90,
                 "label": "技术层得分 ≥ 0.90"},
                {"path": "severe_errors.count", "op": "==", "value": 0,
                 "label": "严重错误数 = 0（闸门）"},
            ],
            "consecutive": 2,
            "trigger": "连续 2 次离线运行同时达标（数据驱动，非时间驱动）",
            "next": "model-connected",
        },
    },
    "model-connected": {
        "label": "阶段二 · 接入真实模型",
        "focus": "business",
        "weights": {"technical": 0.35, "business": 0.45, "experience": 0.20},
        "entry": {"mode": "live"},
        "exit": {
            "conditions": [
                {"path": "layers.business.score", "op": ">=", "value": 0.85,
                 "label": "业务层得分 ≥ 0.85"},
                {"path": "derived.task_completion_rate", "op": ">=", "value": 1.0,
                 "label": "任务完成率 = 100%"},
                {"path": "severe_errors.count", "op": "==", "value": 0,
                 "label": "严重错误数 = 0（闸门）"},
            ],
            "consecutive": 2,
            "trigger": "连续 2 次 live 运行数据达标",
            "next": "full-verification",
        },
    },
    "full-verification": {
        "label": "阶段三 · 全流程复测",
        "focus": "experience",
        "weights": {"technical": 0.30, "business": 0.35, "experience": 0.35},
        "entry": {"pipeline_all_done": True},
        "exit": {
            "conditions": [
                {"path": "north_star.value", "op": ">=", "value": 0.90,
                 "label": "北极星（交付可信度）≥ 0.90"},
                {"path": "severe_errors.count", "op": "==", "value": 0,
                 "label": "严重错误数 = 0（闸门）"},
                {"path": "derived.rework_rate", "op": "<=", "value": 0.10,
                 "label": "返工率 ≤ 10%"},
            ],
            "consecutive": 3,
            "trigger": "连续 3 次全流程运行稳定达标，进入常态化观测",
            "next": None,
        },
    },
}

_OPS: dict[str, Callable[[Any, Any], bool]] = {
    ">=": operator.ge, "<=": operator.le,
    ">": operator.gt, "<": operator.lt,
    "==": operator.eq, "!=": operator.ne,
}

# 期望产物（按业务类型），用于产物齐全度与严重错误检测
EXPECTED_FILES: dict[str, list[str]] = {
    "todo": ["todo.py"],
    "wordcount": ["wordcount.py"],
    "web": ["index.html", "styles.css", "app.js"],
}


# ================================================================ 信号抽取

def _read_json(path: Path) -> Optional[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _detect_kind(spec: dict[str, Any]) -> str:
    """轻量业务识别；与 acceptance.detect_kind 同口径，避免强耦合。"""
    text = " ".join(
        [str(spec.get("title", "")), str(spec.get("goal", ""))]
        + [str(x) for x in (spec.get("requirements") or [])]
        + [str(x) for x in (spec.get("acceptance") or [])]
    )
    if re.search(r"网页|网站|页面|\bweb\b|浏览器|frontend|html|静态站点|响应式", text, re.I) \
            and not re.search(r"命令行|\bcli\b|终端", text, re.I):
        return "web"
    if re.search(r"count_text|count_file|行数|词数|字符数|word\s*count", text, re.I):
        return "wordcount"
    if re.search(r"待办|todo|\badd\b.*\bdone\b|任务清单", text, re.I):
        return "todo"
    return "skeleton"


def _module_test_mismatch(final_dir: Path) -> list[str]:
    """主模块与测试脚本对不上：测试 import 的本地模块在产物里找不到。

    只把「非标准库、非第三方」的顶层 import 视为本地模块候选，再核对文件是否真实存在。
    动态加载（importlib.util.spec_from_file_location）不算静态引用，不误判。
    """
    problems: list[str] = []
    if not final_dir.is_dir():
        return problems
    py_files = {p.name for p in final_dir.glob("*.py")}
    package_dirs = {p.name for p in final_dir.iterdir() if p.is_dir()}
    stdlib: set[str] = set(getattr(sys, "stdlib_module_names", ())) | {
        "__future__",
    }
    third_party = {"pytest", "requests", "numpy", "pandas"}  # 常见第三方，非本地模块
    # 分别匹配 import X / from X import Y，只取 X（import 语句里的模块名），
    # 不捕获 Y（被导入的符号，如 pathlib 的 Path、__future__ 的 annotations）。
    import_re = re.compile(r"^\s*import\s+([a-zA-Z_][\w]*(?:\.[a-zA-Z_]\w*)*)", re.M)
    from_re = re.compile(r"^\s*from\s+([a-zA-Z_][\w]*(?:\.[a-zA-Z_]\w*)*)\s+import\b", re.M)

    for test_file in final_dir.glob("test_*.py"):
        body = test_file.read_text(encoding="utf-8", errors="replace")
        names = {m.split(".")[0] for m in import_re.findall(body) + from_re.findall(body)}
        for mod in sorted(names):
            if mod in stdlib or mod in third_party or mod.startswith("test_"):
                continue
            if (mod + ".py") in py_files or mod in package_dirs:
                continue
            problems.append(f"{test_file.name} 引用本地模块 {mod}，但 {mod}.py 不存在")
    return problems


def _generic_web_shell(spec: dict[str, Any], look: Path) -> bool:
    """识别「交付了与规格业务无关的通用 TaskFlow 任务看板空壳」。

    B 侧确定性兜底模板是任务看板；当模型生成失败触发回退，而非待办业务
    （如旅行攻略、数据看板）被套上这个壳时，页面功能为零，绝不能评优秀。
    """
    profile = " ".join(str(spec.get(k) or "") for k in ("title", "goal", "requirements"))
    if any(word in profile.lower() for word in ("待办", "todo", "任务管理", "taskflow")):
        return False
    index = look / "index.html"
    if not index.is_file():
        return False
    try:
        html = index.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return "TaskFlow" in html and ("这里还没有任务" in html or "新建任务" in html)


def collect_signals(output_dir: Path) -> dict[str, Any]:
    """从一次运行的产物目录抽取归一化信号；缺文件如实记 None，不臆造。"""
    root = Path(output_dir)
    final_dir = root / "final-project"
    deliver_dir = root / "deliverables"
    look = final_dir if final_dir.is_dir() else deliver_dir

    test = _read_json(root / "test-report.json")
    integ = _read_json(root / "integration-report.json")
    delivery = _read_json(root / "delivery-report.json")
    review = _read_json(root / "review-report.json")
    state = _read_json(root / "run-state.json")
    pipeline = _read_json(root / "pipeline-report.json")
    spec = _read_json(root / "input-spec.json") or {}

    # 测试信号
    case_results: list[dict[str, str]] = []
    if test:
        for check in test.get("checks", []):
            if isinstance(check, dict) and isinstance(check.get("case_results"), list):
                case_results = check["case_results"]
                break
    if not case_results and test:
        for check in test.get("checks", []):
            if isinstance(check, dict) and check.get("name") == "unit-test":
                stdout = (check.get("stderr", "") or "") + (check.get("stdout", "") or "")
                m = re.search(r"Ran\s+(\d+)\s+test", stdout)
                n = int(m.group(1)) if m else 0
                ok = bool(check.get("exit_code") == 0)
                case_results = [{"case": f"unit-test#{i+1}", "result": "ok" if ok else "fail"}
                                for i in range(n)]
                break
    check_unit = next((c for c in (test or {}).get("checks", [])
                       if isinstance(c, dict) and c.get("name") == "unit-test"), None)
    check_clean = next((c for c in (test or {}).get("checks", [])
                        if isinstance(c, dict) and c.get("name") == "clean-env-verify"), None)
    dclean = next((c for c in (delivery or {}).get("checks", [])
                   if isinstance(c, dict) and str(c.get("name", "")).startswith("clean-env")), None)

    test_sig = {
        "exists": test is not None,
        "passed": test.get("passed") if test else None,
        "kind": test.get("protocol", {}).get("product_kind")
                if isinstance(test, dict) and isinstance(test.get("protocol"), dict) else None,
        "case_total": len(case_results),
        "case_ok": sum(1 for c in case_results if str(c.get("result", "")).lower() == "ok"),
        "case_fail": sum(1 for c in case_results
                         if str(c.get("result", "")).lower() in ("fail", "error")),
        "unit_test_pass": (check_unit.get("exit_code") == 0) if check_unit else None,
        "clean_env_pass": (check_clean.get("exit_code") == 0) if check_clean else None,
        "delivery_clean_pass": (dclean.get("exit_code") == 0) if dclean else None,
        "functional_status": test.get("functional_status") if test else None,
    }
    integ_sig = {
        "exists": integ is not None,
        "passed": integ.get("passed") if integ else None,
        "missing": list(integ.get("missing", [])) if integ else [],
        "conflicts": list(integ.get("conflicts", [])) if integ else [],
        "interface_total": len(integ.get("interface_checks", [])) if integ else 0,
        "interface_ok": sum(1 for c in integ.get("interface_checks", [])
                            if c.get("passed")) if integ else 0,
    }
    delivery_sig = {
        "exists": delivery is not None,
        "passed": delivery.get("passed") if delivery else None,
        "file_count": delivery.get("file_count") if delivery else None,
        "model_calls": (delivery.get("reverification", {}) or {}).get("model_calls") if delivery else None,
    }
    review_sig = {
        "exists": review is not None,
        "conclusion": review.get("conclusion") if review else None,
        "scores": review.get("scores") if review else None,
    }

    # 质量深度信号：这些是「跑通了也分高低」的连续量，来自既有产物，不臆造。
    # 1) 验收充分度：验收矩阵里多少条验收标准绑定到了真实证据。
    matrix = _read_json(root / "acceptance-matrix.json")
    cov = (matrix or {}).get("coverage") or {}
    acceptance_ratio = cov.get("acceptance_ratio") if isinstance(cov, dict) else None
    acceptance_sig = {
        "exists": matrix is not None,
        "ratio": float(acceptance_ratio) if isinstance(acceptance_ratio, (int, float)) else None,
        "passed": cov.get("passed") if isinstance(cov, dict) else None,
        "total": cov.get("acceptance_total") if isinstance(cov, dict) else None,
        "verdict": (matrix or {}).get("verdict"),
    }
    # 2) 规格评审质量：review.scores.overall 已在 review_sig.scores 里，这里取 overall。
    scores = (review or {}).get("scores") or {}
    overall = scores.get("overall") if isinstance(scores, dict) else None
    review_quality = float(overall) if isinstance(overall, (int, float)) else None
    # 3) 交付文档实质度：final-project/deliverables 下 .md 文档累计字符数，按 2000 字封顶。
    #    模板占位文档（百余字）与真实生成文档（数千字）由此拉开差距。
    doc_chars = 0
    doc_files = 0
    if look.is_dir():
        for doc in look.glob("*.md"):
            try:
                doc_chars += len(doc.read_text(encoding="utf-8", errors="replace"))
                doc_files += 1
            except OSError:
                continue
    substance_sig = {
        "doc_chars": doc_chars,
        "doc_files": doc_files,
        "ratio": round(min(1.0, doc_chars / 2000), 4) if doc_files else None,
    }

    # 任务信号（优先 task-results，回退 run-state.tasks）
    results_dir = root / "task-results"
    tasks: list[dict[str, Any]] = []
    if results_dir.is_dir():
        for p in sorted(results_dir.glob("*.json")):
            d = _read_json(p)
            if d:
                tasks.append(d)
    if not tasks and state:
        for t in (state.get("tasks") or {}).values():
            if isinstance(t, dict):
                tasks.append(t)
    counters = (state or {}).get("counters", {}) or {}
    done = sum(1 for t in tasks if t.get("status") == "done") or int(counters.get("done", 0))
    total = len(tasks) or (sum(int(v) for v in counters.values() if isinstance(v, int)))
    llm_count = sum(1 for t in tasks if t.get("source") == "llm" or t.get("model_called"))
    human_count = sum(1 for t in tasks if t.get("source") == "human")
    impl_count = sum(1 for t in tasks if t.get("functional_status") == "implemented")
    skel_count = sum(1 for t in tasks if t.get("functional_status") == "skeleton")
    retried = int(counters.get("retried", 0)) or sum(
        1 for t in tasks if int(t.get("attempts", 1) or 1) > 1)
    tasks_sig = {
        "total": total, "done": done, "llm": llm_count, "human": human_count,
        "implemented": impl_count, "skeleton": skel_count, "retried": retried,
    }

    kind = test_sig["kind"] or _detect_kind(spec)
    # 产物齐全度
    expected = EXPECTED_FILES.get(kind, [])
    present = [f for f in expected if (look / f).exists()] if expected else []
    has_any_test = bool(list(look.glob("test_*.py"))) if look.is_dir() else False
    artifact = {
        "kind": kind,
        "expected": expected,
        "present": present,
        "has_test": has_any_test,
        "look_dir": str(look),
    }

    # 阶段推断
    mode = (state or {}).get("mode") or ("live" if llm_count else "offline")
    pipeline_all_done = bool(pipeline and pipeline.get("passed") and
                             all(s.get("status") == "done" for s in pipeline.get("stages", [])))
    if pipeline_all_done:
        phase = "full-verification"
    elif mode == "live":
        phase = "model-connected"
    else:
        phase = "offline-template"

    return {
        "run_id": (state or {}).get("run_id"),
        "spec_id": (state or {}).get("spec_id") or spec.get("spec_id"),
        "spec_present": bool(spec),
        "mode": mode,
        "run_status": (state or {}).get("status"),
        "test": test_sig,
        "integration": integ_sig,
        "delivery": delivery_sig,
        "review": review_sig,
        "tasks": tasks_sig,
        "artifact": artifact,
        "acceptance": acceptance_sig,
        "review_quality": review_quality,
        "substance": substance_sig,
        "web_shell": _generic_web_shell(spec, look),
        "module_test_mismatch": _module_test_mismatch(look),
        "pipeline_all_done": pipeline_all_done,
        "inferred_phase": phase,
    }


# ================================================================ 严重错误

def detect_severe_errors(signals: dict[str, Any]) -> list[dict[str, str]]:
    """严重错误：高代价、单独加权、一票否决，绝不与普通小瑕疵平均。"""
    items: list[dict[str, str]] = []
    t, i, d, r = signals["test"], signals["integration"], signals["delivery"], signals["review"]
    a, task = signals["artifact"], signals["tasks"]

    def add(code: str, layer: str, detail: str) -> None:
        items.append({"code": code, "layer": layer, "detail": detail})

    if t["exists"] and t["passed"] is False:
        add("TEST_SUITE_FAILED", "technical", "测试套件整体失败（test-report.passed=false）")
    if t["case_fail"]:
        add("UNIT_TEST_CASE_FAILED", "technical", f"{t['case_fail']} 个测试用例 FAIL/ERROR")
    if t["unit_test_pass"] is False:
        add("UNIT_TEST_FAILED", "technical", "单元测试执行非 0 退出")
    if t["clean_env_pass"] is False or t["delivery_clean_pass"] is False:
        add("CLEAN_ENV_FAILED", "technical", "干净环境复验未通过")
    if i["missing"]:
        add("ARTIFACT_MISSING", "business", "集成发现产物缺失：" + ", ".join(i["missing"][:3]))
    if i["interface_total"] and i["interface_ok"] < i["interface_total"]:
        add("INTERFACE_MISMATCH", "technical",
            f"接口一致性 {i['interface_ok']}/{i['interface_total']} 未全通过")
    # 无规格运行时，task 退化成 skeleton 是「跳过业务验收」的既定行为，不算严重错误；
    # 只有在确实给了规格、却只产出骨架时，才算「功能未完成」的一票否决项。
    if task["skeleton"] and signals.get("spec_present"):
        add("FUNCTIONAL_INCOMPLETE", "business", f"{task['skeleton']} 个任务声明完成但功能仅为骨架")
    if "未完成" in str(t.get("functional_status") or ""):
        add("BUSINESS_INCOMPLETE", "business", "业务验收判定「功能未完成」")
    if signals.get("web_shell"):
        add("GENERIC_TEMPLATE_SHELL", "business",
            "交付网页是通用 TaskFlow 任务看板模板壳，与规格要求的业务功能不符（一票否决）")
    if signals["module_test_mismatch"]:
        add("MODULE_TEST_MISMATCH", "business", "；".join(signals["module_test_mismatch"][:3]))
    if a["expected"] and len(a["present"]) < len(a["expected"]):
        miss = [f for f in a["expected"] if f not in a["present"]]
        add("CORE_FILE_MISSING", "business", "核心产物缺失：" + ", ".join(miss))
    if i["exists"] and i["passed"] is False:
        add("INTEGRATION_FAILED", "business", "集成阶段未通过")
    if d["exists"] and d["passed"] is False:
        add("DELIVERY_FAILED", "business", "交付封存阶段未通过")
    if r["exists"] and str(r.get("conclusion", "")).startswith("no-go"):
        add("REVIEW_NO_GO", "technical", "规格评审判定 no-go")
    if signals["run_status"] not in (None, "done"):
        add("RUN_INCOMPLETE", "business", f"运行状态为 {signals['run_status']}，未完成")
    return items


# ================================================================ 指标计算

def _safe_ratio(num: Optional[float], den: Optional[float]) -> Optional[float]:
    if num is None or den is None or den == 0:
        return None
    return round(min(1.0, max(0.0, num / den)), 4)


def _metric(mid: str, name: str, layer: str, value: Optional[float],
            weight: float, source: str, detail: str,
            applicable: bool = True, na_reason: str = "") -> dict[str, Any]:
    return {
        "id": mid, "name": name, "layer": layer,
        "value": value, "weight": weight, "source": source,
        "detail": detail, "applicable": applicable and value is not None,
        "na_reason": "" if (applicable and value is not None) else (na_reason or "无数据"),
    }


def compute_metrics(signals: dict[str, Any],
                    metric_weights: dict[str, dict[str, float]]) -> dict[str, list[dict[str, Any]]]:
    """按三层计算指标。体验层对内部工具弱化：无问卷/NPS 时显式标注 N/A，不伪造。"""
    t, i, d, r = signals["test"], signals["integration"], signals["delivery"], signals["review"]
    a, task, w = signals["artifact"], signals["tasks"], metric_weights
    acc, qual, sub = signals["acceptance"], signals["review_quality"], signals["substance"]

    technical = [
        _metric("unit_test_pass_rate", "单元测试通过率", "technical",
                _safe_ratio(t["case_ok"], t["case_total"]) if t["case_total"] else
                (1.0 if t["unit_test_pass"] is True else (0.0 if t["unit_test_pass"] is False else None)),
                w["technical"]["unit_test_pass_rate"], "test-report.json",
                f"通过 {t['case_ok']}/{t['case_total']} 个用例" if t["case_total"] else "无可解析用例明细",
                na_reason="未找到测试报告或用例明细"),
        _metric("clean_env_verify", "干净环境复验", "technical",
                (1.0 if (t["clean_env_pass"] is True and t["delivery_clean_pass"] is not False)
                 else (0.0 if t["clean_env_pass"] is False or t["delivery_clean_pass"] is False else None)),
                w["technical"]["clean_env_verify"], "test-report.json / delivery-report.json",
                "冷启动复验通过" if t["clean_env_pass"] else "未执行或失败",
                na_reason="未找到干净环境复验记录"),
        _metric("content_validation", "生成内容校验通过率", "technical",
                _safe_ratio(task["implemented"], task["implemented"] + task["skeleton"]),
                w["technical"]["content_validation"], "task-results/*.json",
                f"implemented {task['implemented']} / skeleton {task['skeleton']}",
                na_reason="任务结果未标注 functional_status"),
        _metric("interface_consistency", "接口一致性", "technical",
                _safe_ratio(i["interface_ok"], i["interface_total"]) if i["interface_total"] else None,
                w["technical"]["interface_consistency"], "integration-report.json",
                f"{i['interface_ok']}/{i['interface_total']} 项一致" if i["interface_total"] else
                "CLI 产物无网页接口检查（N/A）",
                na_reason="非网页产物，无接口一致性检查项"),
        _metric("acceptance_coverage", "验收充分度", "technical",
                acc["ratio"], w["technical"].get("acceptance_coverage", 0.0),
                "acceptance-matrix.json",
                (f"验收标准绑定证据 {acc['passed']}/{acc['total']}，判定 {acc['verdict']}"
                 if acc["ratio"] is not None else "无验收矩阵（未跑验收断言矩阵）"),
                na_reason="未生成 acceptance-matrix.json，验收充分度无法量化"),
    ]

    automation = _safe_ratio(task["total"] - task["human"], task["total"])
    business = [
        _metric("task_completion_rate", "任务完成率", "business",
                _safe_ratio(task["done"], task["total"]),
                w["business"]["task_completion_rate"], "run-state.json / task-results",
                f"完成 {task['done']}/{task['total']}", na_reason="无任务状态数据"),
        _metric("artifact_completeness", "交付产物齐全度", "business",
                (_safe_ratio(len(a["present"]), len(a["expected"]))
                 if a["expected"] else (1.0 if (d.get("file_count") or 0) > 0 else None)),
                w["business"]["artifact_completeness"], "final-project/ / delivery-report.json",
                (f"{len(a['present'])}/{len(a['expected'])} 个核心产物" if a["expected"]
                 else f"交付 {d.get('file_count')} 个文件"),
                na_reason="无产物目录与交付清单"),
        _metric("automation_rate", "自动化率（省人工环节）", "business",
                automation, w["business"]["automation_rate"], "task-results/*.json",
                f"非人工来源 {task['total'] - task['human']}/{task['total']}；人工干预 {task['human']} 次",
                na_reason="无法判断任务来源"),
        _metric("rework_inverse", "无返工率", "business",
                (round(1 - _safe_ratio(task["retried"], task["total"]), 4)
                 if task["total"] else None),
                w["business"]["rework_inverse"], "run-state.json counters",
                f"回退/重试 {task['retried']}/{task['total']}", na_reason="无重试计数"),
        _metric("spec_review_quality", "规格评审质量", "business",
                qual, w["business"].get("spec_review_quality", 0.0),
                "review-report.json scores.overall",
                (f"规格评审 overall={qual}" if qual is not None else "评审报告无 overall 评分"),
                na_reason="review-report.json 无 scores.overall 字段"),
    ]

    rework_rate = _safe_ratio(task["retried"], task["total"])
    experience = [
        _metric("output_usability", "产出可用率", "experience",
                (1.0 if t.get("functional_status") == "功能已完成"
                 else (0.0 if "未完成" in str(t.get("functional_status")) else
                       (_safe_ratio(task["implemented"], task["implemented"] + task["skeleton"])))),
                w["experience"]["output_usability"], "test-report.json business-acceptance",
                f"业务验收：{t.get('functional_status') or '未知'}", na_reason="无业务验收结论"),
        _metric("first_pass_rate", "首轮通过率（少返工）", "experience",
                (round(1 - rework_rate, 4) if rework_rate is not None else None),
                w["experience"]["first_pass_rate"], "run-state.json counters",
                f"返工率 {rework_rate if rework_rate is not None else 'N/A'}",
                na_reason="无重试计数"),
        _metric("artifact_substance", "交付文档实质度", "experience",
                sub["ratio"], w["experience"].get("artifact_substance", 0.0),
                "final-project/*.md / deliverables/*.md",
                (f"交付文档 {sub['doc_files']} 篇 / {sub['doc_chars']} 字符 / 2000 封顶"
                 if sub["ratio"] is not None else "无交付文档可测实质度"),
                na_reason="产物目录无 .md 文档，无法量化文档实质度"),
        # 内部工具：满意度问卷 / NPS / 采纳率无真实用户数据，显式标注 N/A，不参与加权
        _metric("nps_satisfaction", "满意度 / NPS", "experience", None,
                0.0, "（无用户问卷）", "内部工具无真实用户问卷数据，按方法论「体验层可弱化」处理",
                applicable=False, na_reason="内部工具，未采集用户满意度/NPS，不伪造数据"),
    ]

    return {"technical": technical, "business": business, "experience": experience}


def _weighted_score(metrics: list[dict[str, Any]]) -> tuple[Optional[float], list[str]]:
    """仅对 applicable 指标加权；全部不适用返回 None 并说明。"""
    usable = [m for m in metrics if m["applicable"] and m["weight"] > 0]
    if not usable:
        return None, ["该层没有可用指标，未参与评分（按『空值不当成功』处理）"]
    tw = sum(m["weight"] for m in usable)
    score = round(sum(m["value"] * m["weight"] for m in usable) / tw, 4)
    notes: list[str] = []
    for m in metrics:
        if not m["applicable"]:
            notes.append(f"{m['name']} 未参与评分：{m['na_reason']}")
    return score, notes


def _get_path(obj: dict[str, Any], path: str) -> Any:
    cur: Any = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def check_condition(report: dict[str, Any], cond: dict[str, Any]) -> dict[str, Any]:
    actual = _get_path(report, cond["path"])
    op = _OPS.get(cond.get("op", ">="), operator.ge)
    try:
        met = bool(op(actual, cond["value"])) if actual is not None else False
    except TypeError:
        met = False
    return {
        "label": cond.get("label", cond["path"]), "path": cond["path"],
        "actual": actual, "op": cond.get("op"), "required": cond["value"], "met": met,
    }


def evaluate_transition(report: dict[str, Any],
                        history: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    """阶段切换判定：数据达标 + 连续达标次数，明确拒绝「时间到了就切」。"""
    phase_key = report["phase"]["current"]
    cfg = PHASES.get(phase_key, {})
    exit_cfg = cfg.get("exit", {})
    history = history or []
    results = [check_condition(report, c) for c in exit_cfg.get("conditions", [])]
    all_met = bool(results) and all(r["met"] for r in results)

    # 连续达标：把当前报告与历史（近→远）串起来数前缀达标次数
    consecutive_need = int(exit_cfg.get("consecutive", 1))
    streak = 0
    if all_met:
        streak = 1
        for prev in history:
            if prev.get("phase", {}).get("current") != phase_key:
                break
            prev_results = [check_condition(prev, c) for c in exit_cfg.get("conditions", [])]
            if prev_results and all(r["met"] for r in prev_results):
                streak += 1
            else:
                break
    can_switch = bool(exit_cfg.get("next")) and streak >= consecutive_need
    return {
        "current": phase_key,
        "next": exit_cfg.get("next"),
        "conditions": results,
        "conditions_met_now": all_met,
        "consecutive_required": consecutive_need,
        "consecutive_achieved": streak,
        "can_switch": can_switch,
        "trigger": exit_cfg.get("trigger", ""),
        "trigger_type": "数据达标 + 连续次数（非时间驱动）",
        "note": (
            f"本次达标；需连续 {consecutive_need} 次达标才切换，当前连续 {streak} 次"
            if all_met and not can_switch else
            ("条件未达标，保持当前阶段" if not all_met else
             (f"连续 {streak} 次达标，可切换到 {exit_cfg.get('next')}"
              if can_switch else "已是最后阶段，进入常态化观测"))
        ),
    }


def evaluate_run(
    output_dir: Path | str,
    *,
    phase: Optional[str] = None,
    layer_weights: Optional[dict[str, float]] = None,
    metric_weights: Optional[dict[str, dict[str, float]]] = None,
    history: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """对一次运行的产物做三层评测，返回结构化报告（可直接 JSON 序列化）。"""
    signals = collect_signals(Path(output_dir))
    lw = dict(layer_weights or DEFAULT_LAYER_WEIGHTS)
    mw = metric_weights or DEFAULT_METRIC_WEIGHTS

    severe = detect_severe_errors(signals)
    metrics = compute_metrics(signals, mw)

    layers: dict[str, Any] = {}
    notes: list[str] = []
    for layer_key in ("technical", "business", "experience"):
        score, layer_notes = _weighted_score(metrics[layer_key])
        notes.extend(layer_notes)
        layers[layer_key] = {
            "name": {"technical": "技术层 · 能不能",
                     "business": "业务层 · 值不值",
                     "experience": "体验层 · 好不好用"}[layer_key],
            "score": score,
            "weight": lw.get(layer_key, 0.0),
            "metrics": metrics[layer_key],
        }

    # 北极星：按阶段权重汇总三层；严重错误单独扣 penalty（一票否决另看闸门）
    phase_key = phase or signals["inferred_phase"]
    phase_cfg = PHASES.get(phase_key, PHASES["offline-template"])
    # 阶段切换时聚焦层不同 → 权重随阶段变；显式 layer_weights 入参优先级最高（口径可配）
    active_lw = dict(layer_weights) if layer_weights else dict(phase_cfg["weights"])
    usable_layers = [k for k in layers if layers[k]["score"] is not None]
    if usable_layers:
        wsum = sum(active_lw.get(k, 0.0) for k in usable_layers)
        raw = round(sum(layers[k]["score"] * active_lw.get(k, 0.0) for k in usable_layers) / wsum, 4) \
            if wsum else None
    else:
        raw = None
    penalty = round(len(severe) * SEVERE_PENALTY, 4)
    north = round(max(0.0, (raw or 0.0) - penalty), 4) if raw is not None else None
    gate_passed = len(severe) == 0

    if not gate_passed:
        conclusion = "blocked"
        conclusion_note = f"存在 {len(severe)} 个严重错误，一票否决（不参与平均分）"
    elif north is None:
        conclusion = "unknown"
        conclusion_note = "无足够数据评测，按『空值不当成功』处理"
    elif north >= GRADE_EXCELLENT:
        conclusion, conclusion_note = "excellent", "立体评测优秀，无严重错误"
    elif north >= GRADE_PASS:
        conclusion, conclusion_note = "pass", "通过立体评测，无严重错误"
    elif north >= GRADE_PASS_WITH_RISKS:
        conclusion, conclusion_note = "pass-with-risks", "通过但有风险项，建议关注低分指标"
    else:
        conclusion, conclusion_note = "fail", "评测分低于基线"

    # 北极星指标树：北极星 → 二级（三层）→ 三级（指标）
    tree = {
        "id": "delivery_trust", "name": "交付可信度（北极星）", "value": north,
        "children": [
            {
                "id": layer_key, "name": layers[layer_key]["name"],
                "value": layers[layer_key]["score"], "weight": active_lw.get(layer_key, 0.0),
                "children": [
                    {"id": m["id"], "name": m["name"], "value": m["value"],
                     "applicable": m["applicable"], "weight": m["weight"]}
                    for m in layers[layer_key]["metrics"]
                ],
            }
            for layer_key in ("technical", "business", "experience")
        ],
    }

    severe_block = {
        "count": len(severe),
        "rate": round(len(severe) / max(1, len(severe) + sum(
            1 for k in layers for m in layers[k]["metrics"]
            if m["applicable"] and m["value"] is not None and m["value"] < 1.0)), 4),
        "items": severe,
        "penalty": penalty,
        "gate_passed": gate_passed,
        "note": "严重错误单独加权、一票否决，不与普通小瑕疵一起平均分",
    }

    derived = {
        "task_completion_rate": next(
            (m["value"] for m in layers["business"]["metrics"]
             if m["id"] == "task_completion_rate"), None),
        "rework_rate": (round(1 - next(
            (m["value"] for m in layers["business"]["metrics"]
             if m["id"] == "rework_inverse"), 1), 4)
            if next((m["value"] for m in layers["business"]["metrics"]
                     if m["id"] == "rework_inverse"), None) is not None else None),
        "automation_rate": next(
            (m["value"] for m in layers["business"]["metrics"]
             if m["id"] == "automation_rate"), None),
    }

    report: dict[str, Any] = {
        "generated_at": now_iso(),
        "run_id": signals["run_id"],
        "spec_id": signals["spec_id"],
        "north_star": {
            "id": "delivery_trust", "name": "交付可信度", "value": north,
            "raw_value": raw, "gate_passed": gate_passed, "grade": conclusion,
        },
        "conclusion": {"grade": conclusion, "note": conclusion_note},
        "phase": {
            "current": phase_key,
            "label": phase_cfg["label"],
            "focus": phase_cfg["focus"],
            "weights": active_lw,
            "entry": phase_cfg["entry"],
        },
        "layers": layers,
        "derived": derived,
        "severe_errors": severe_block,
        "metric_tree": tree,
        "signals": signals,
        "notes": notes,
        "method": {
            "layers": ["technical", "business", "experience"],
            "severity_policy": "严重错误单独加权 + 一票否决，不并入平均分",
            "dynamic_phase": "切换 = 数据达标 + 连续达标次数，非时间驱动",
            "empty_policy": "无数据指标 applicable=false，不参与加权，不视为成功",
        },
    }
    report["transition"] = evaluate_transition(report, history)
    return report


def write_evaluation_report(report: dict[str, Any], output_dir: Path | str) -> dict[str, Path]:
    """落盘 evaluation-report.json 与人看的 evaluation-report.md。"""
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    jp = root / "evaluation-report.json"
    jp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    mp = root / "evaluation-report.md"
    mp.write_text(render_evaluation_md(report), encoding="utf-8")
    return {"json": jp, "md": mp}


def render_evaluation_md(report: dict[str, Any]) -> str:
    """生成人可直接看的评测报告（投屏/答辩用）。"""
    ns = report["north_star"]
    sev = report["severe_errors"]
    ph = report["phase"]
    tr = report["transition"]
    lines = [
        "# 三层评测报告",
        "",
        f"- 北极星（交付可信度）：**{ns['value'] if ns['value'] is not None else 'N/A'}** "
        f"　档位：`{ns['grade']}`　闸门：{'通过' if ns['gate_passed'] else '一票否决'}",
        f"- 当前阶段：**{ph['label']}**（聚焦 {ph['focus']}）",
        f"- 结论：{report['conclusion']['note']}",
        "",
        "## 三层指标",
        "",
        "| 层 | 得分 | 阶段权重 |",
        "|---|---:|---:|",
    ]
    for key in ("technical", "business", "experience"):
        layer = report["layers"][key]
        lines.append(f"| {layer['name']} | {layer['score'] if layer['score'] is not None else 'N/A'} "
                     f"| {ph['weights'].get(key, 0)} |")
    lines += ["", "### 三级指标明细", "", "| 层 | 指标 | 值 | 权重 | 依据 |", "|---|---|---:|---:|---|"]
    for key in ("technical", "business", "experience"):
        for m in report["layers"][key]["metrics"]:
            val = f"{m['value']:.2f}" if m["applicable"] and isinstance(m["value"], (int, float)) else "N/A"
            lines.append(f"| {key} | {m['name']} | {val} | {m['weight']} | {m['detail']} |")
    lines += ["", "## 严重错误（单独加权 · 一票否决）", ""]
    if sev["items"]:
        for item in sev["items"]:
            lines.append(f"- `[{item['code']}]` {item['detail']}（{item['layer']}层）")
    else:
        lines.append("- 无严重错误")
    lines += [
        "",
        f"严重错误数 {sev['count']}，扣分 {sev['penalty']}；{sev['note']}",
        "",
        "## 阶段切换（数据达标 + 连续次数，非时间驱动）",
        "",
    ]
    for c in tr["conditions"]:
        lines.append(f"- {'✅' if c['met'] else '❌'} {c['label']}：实际 {c['actual']}，要求 {c['op']} {c['required']}")
    lines += [
        "",
        f"连续达标 {tr['consecutive_achieved']}/{tr['consecutive_required']} 次 → "
        f"{'可切换到 ' + str(tr['next']) if tr['can_switch'] else '保持当前阶段'}",
        "",
        f"> {tr['note']}",
    ]
    if report["notes"]:
        lines += ["", "## 说明", ""] + [f"- {n}" for n in report["notes"]]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="三层评测：技术/业务/体验 + 严重错误 + 阶段切换")
    p.add_argument("--output-dir", required=True, help="一次运行的产物目录")
    p.add_argument("--phase", choices=list(PHASES), help="覆盖推断出的阶段")
    p.add_argument("--history", help="历史评测报告 jsonl（每行一份 evaluation-report）用于连续达标判定")
    args = p.parse_args(argv)
    history: list[dict[str, Any]] = []
    if args.history and Path(args.history).exists():
        for line in Path(args.history).read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    history.append(json.loads(line))
                except ValueError:
                    pass
    report = evaluate_run(args.output_dir, phase=args.phase, history=history)
    paths = write_evaluation_report(report, args.output_dir)
    print(f"[评测] 北极星 {report['north_star']['value']}　档位 {report['north_star']['grade']}"
          f"　严重错误 {report['severe_errors']['count']}")
    print(f"[评测] 报告：{paths['json']} / {paths['md']}")
    return 0 if report["north_star"]["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
