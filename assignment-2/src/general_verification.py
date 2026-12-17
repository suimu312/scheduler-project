"""成员 B · P2：未知业务的通用验证契约。

问题背景：``acceptance.detect_kind`` 只认 todo / wordcount / web 三类，
识别不出就一律 ``status=功能未完成``——不管产物是不是真能跑、真有内容。
这让「换个没见过的业务」时验证直接退化，产出质量又回到全靠模型自报。

本模块给未知业务一套**与业务无关的通用验证契约**，四项检查：

1. 语法可编译：所有 ``*.py`` 能通过 ``ast.parse``（不执行，零副作用）；
2. 入口能启动：能找到一个入口脚本，真跑一次（``--help`` 或空参），有非空输出；
3. 声明文件齐全：规格 ``requirements`` / ``execution_plan[].outputs`` 里声明的产物
   能在实际产物目录找到（声明认不出时该项 N/A，不误判）；
4. 输出结构自洽：入口输出能被解析/有实质内容，倡导但**不强制** JSON（未知业务
   未必输出 JSON，强制等于把 todo 的口径套到所有业务上）。

另有一票否决：显式骨架标记（``acceptance.SKELETON_NOTICE`` 的「功能未完成」头）
出现时直接判失败——通用契约放宽的是业务类型，不是放水空壳。

原则：模型只提候选，程序做裁决；每项都留机器可核对的证据；
N/A 不当失败；本模块只产出诊断报告，不改 CLI 机械退出码。
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

# 骨架头标志：来自 acceptance.SKELETON_NOTICE，出现即认定「功能未完成」
SKELETON_MARKERS = ("功能未完成：本文件仅是骨架", "本文件仅是骨架")

# 入口候选：按优先级；只从项目自身的 .py 里找，排除测试文件
ENTRY_CANDIDATES = (
    "main.py", "app.py", "cli.py", "run.py",
    "todo.py", "wordcount.py",
)


def _sub_run(cmd: list[str], cwd: Path, timeout: int = 30) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        return {"cmd": " ".join(cmd), "exit_code": proc.returncode,
                "stdout": proc.stdout[-1200:], "stderr": proc.stderr[-1200:]}
    except subprocess.TimeoutExpired:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": "入口执行超时"}
    except OSError as exc:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": str(exc)}


def _find_entry(project_dir: Path, declared: list[str]) -> Optional[Path]:
    """入口定位：优先规格声明里的 .py，再按常见名，最后取唯一非测试 .py。"""
    for name in declared:
        p = project_dir / name
        if p.suffix == ".py" and p.exists() and not p.name.startswith("test_"):
            return p
    for name in ENTRY_CANDIDATES:
        p = project_dir / name
        if p.exists():
            return p
    candidates = sorted(
        p for p in project_dir.glob("*.py")
        if not p.name.startswith("test_")
    )
    return candidates[0] if len(candidates) == 1 else None


def _declared_outputs(spec: dict[str, Any]) -> list[str]:
    """从规格里取声明的产物文件名；声明为空时返回空列表（调用方标 N/A）。"""
    declared: list[str] = []
    plan = spec.get("execution_plan") or spec.get("tasks") or []
    if isinstance(plan, list):
        for step in plan:
            if not isinstance(step, dict):
                continue
            for out in step.get("outputs") or []:
                if isinstance(out, str) and out and "/" not in out and "\\" not in out:
                    declared.append(out)
    return list(dict.fromkeys(declared))


def _check_syntax(project_dir: Path) -> dict[str, Any]:
    """检查 1：所有 .py 能 ast 解析；无 .py 标 N/A。"""
    files = sorted(project_dir.rglob("*.py"))
    files = [p for p in files if "__pycache__" not in p.parts]
    if not files:
        return {"name": "syntax-valid", "passed": None, "files": [],
                "evidence": "无 .py 文件，语法检查不适用（N/A）"}
    errors: list[dict[str, str]] = []
    checked: list[str] = []
    for p in files:
        rel = str(p.relative_to(project_dir))
        checked.append(rel)
        try:
            ast.parse(p.read_text(encoding="utf-8"), filename=rel)
        except (SyntaxError, UnicodeDecodeError) as exc:
            errors.append({"file": rel, "error": f"{type(exc).__name__}: {exc}"})
    passed = not errors
    evidence = (
        f"{len(checked)} 个 .py 全部可编译"
        if passed else f"{len(errors)}/{len(checked)} 个 .py 语法错误：" +
        "; ".join(f"{e['file']} ({e['error'][:80]})" for e in errors[:3])
    )
    return {"name": "syntax-valid", "passed": passed, "files": checked,
            "errors": errors, "evidence": evidence}


def _check_skeleton(project_dir: Path) -> dict[str, Any]:
    """一票否决：任何 .py 带显式骨架头 → 判功能未完成；无 .py 标 N/A。"""
    py_files = [p for p in sorted(project_dir.rglob("*.py"))
                if "__pycache__" not in p.parts]
    if not py_files:
        return {"name": "no-skeleton-marker", "passed": None, "skeleton_files": [],
                "evidence": "无 .py 文件，骨架检查不适用（N/A）"}
    hits: list[str] = []
    for p in py_files:
        try:
            head = p.read_text(encoding="utf-8")[:600]
        except UnicodeDecodeError:
            continue
        if any(m in head for m in SKELETON_MARKERS):
            hits.append(str(p.relative_to(project_dir)))
    passed = not hits
    evidence = (
        f"检查 {len(py_files)} 个 .py，未发现骨架标记"
        if passed else "发现未实现骨架：" + ", ".join(hits[:5])
    )
    return {"name": "no-skeleton-marker", "passed": passed,
            "skeleton_files": hits, "evidence": evidence}


def _check_entry(project_dir: Path, entry: Optional[Path]) -> dict[str, Any]:
    """检查 2：入口能启动且有非空输出；找不到入口标 N/A。"""
    if entry is None:
        return {"name": "entry-runnable", "passed": None, "entry": None,
                "evidence": "未找到唯一入口脚本，入口检查不适用（N/A）"}
    rel = entry.relative_to(project_dir).as_posix()
    probe = _sub_run([sys.executable, str(entry), "--help"], project_dir)
    if probe["exit_code"] != 0 or not (probe["stdout"] or probe["stderr"]).strip():
        probe = _sub_run([sys.executable, str(entry)], project_dir)
    out = (probe["stdout"] + probe["stderr"]).strip()
    has_output = bool(out)
    passed = probe["exit_code"] == 0 and has_output
    evidence = (
        f"入口 {rel} 启动成功（exit={probe['exit_code']}，输出 {len(out)} 字符）"
        if passed else
        f"入口 {rel} 未产出有效输出（exit={probe['exit_code']}，输出 {len(out)} 字符）"
        + (f"：{probe['stderr'][:120]}" if probe["stderr"] else "")
    )
    return {"name": "entry-runnable", "passed": passed, "entry": rel,
            "exit_code": probe["exit_code"], "output_chars": len(out),
            "evidence": evidence}


def _check_declared(project_dir: Path, declared: list[str]) -> dict[str, Any]:
    """检查 3：声明产物齐全；规格未声明任何产物 → N/A 不误判。"""
    if not declared:
        return {"name": "declared-artifacts", "passed": None, "declared": [],
                "missing": [], "evidence": "规格未声明具名产物，齐全度检查不适用（N/A）"}
    missing = [name for name in declared if not (project_dir / name).exists()]
    passed = not missing
    evidence = (
        f"声明产物 {len(declared)} 项全部存在"
        if passed else f"声明产物缺失 {len(missing)}/{len(declared)}：" + ", ".join(missing[:5])
    )
    return {"name": "declared-artifacts", "passed": passed,
            "declared": declared, "missing": missing, "evidence": evidence}


def _check_output_shape(entry: Optional[Path], project_dir: Path) -> dict[str, Any]:
    """检查 4：输出结构自洽——非空、无 traceback；倡导 JSON 但不强制。

    未知业务未必输出 JSON（可能是文本报表、HTML、CSV），
    因此只要求输出有实质内容且没有未捕获异常；若能解析成 JSON 则额外记一笔。
    """
    if entry is None:
        return {"name": "output-shape", "passed": None, "json_parseable": None,
                "evidence": "无入口，输出检查不适用（N/A）"}
    rel = entry.relative_to(project_dir).as_posix()
    probe = _sub_run([sys.executable, str(entry), "--json"], project_dir)
    if probe["exit_code"] != 0 and not probe["stdout"].strip():
        probe = _sub_run([sys.executable, str(entry)], project_dir)
    out = probe["stdout"].strip()
    err = probe["stderr"]
    no_traceback = "Traceback (most recent call last)" not in err
    substantive = len(out) >= 2 or any(
        (project_dir / name).exists() for name in ("index.html", "README.md")
    )
    json_parseable: Optional[bool] = None
    try:
        json.loads(out.splitlines()[-1])
        json_parseable = True
    except (ValueError, IndexError):
        json_parseable = False
    passed = no_traceback and substantive
    bits = [f"入口 {rel} 输出 {len(out)} 字符", f"无未捕获异常={no_traceback}"]
    if json_parseable:
        bits.append("末行可解析为 JSON")
    evidence = "；".join(bits)
    return {"name": "output-shape", "passed": passed,
            "json_parseable": json_parseable, "evidence": evidence}


def verify(project_dir: Path, spec: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """对任意产物跑通用验证契约，返回机器可核对的报告。

    判定：任一检查明确 False（含骨架标记）→ 整体失败；全部非 N/A 项为 True
    且至少有一项实际检查 → 通过；全是 N/A → 失败（没有任何可验证证据）。
    """
    project_dir = Path(project_dir)
    spec = spec or {}
    declared = _declared_outputs(spec)
    entry = _find_entry(project_dir, declared)

    checks = [
        _check_syntax(project_dir),
        _check_entry(project_dir, entry),
        _check_declared(project_dir, declared),
        _check_output_shape(entry, project_dir),
        _check_skeleton(project_dir),
    ]
    evaluated = [c for c in checks if c["passed"] is not None]
    failed = [c for c in evaluated if not c["passed"]]
    passed = bool(evaluated) and not failed
    result = {
        "name": "general-verification",
        "kind": "general-unknown",
        "contract": "general-v1",
        "passed": passed,
        "status": "通用验证通过" if passed else "通用验证未通过",
        "exit_code": 0 if passed else 1,
        "checks": checks,
        "evaluated": len(evaluated),
        "failed_checks": [c["name"] for c in failed],
        "n_a_checks": [c["name"] for c in checks if c["passed"] is None],
        "evidence": "；".join(f"{c['name']}={c['evidence']}" for c in checks),
    }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="未知业务通用验证契约")
    parser.add_argument("--project-dir", required=True, help="待验证的产物目录")
    parser.add_argument("--spec", help="设计规格 JSON（可选，用于声明产物检查）")
    parser.add_argument("--output", help="报告写入路径（可选，默认打印）")
    args = parser.parse_args(argv)
    spec: dict[str, Any] = {}
    if args.spec:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    report = verify(Path(args.project_dir), spec)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"[通用验证] {report['status']} → {out}")
    else:
        print(text)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
