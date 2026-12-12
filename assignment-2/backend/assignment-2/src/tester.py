"""成员 B · 步骤 3/4：测试、业务验收、干净环境复验。

不靠模型"声明完成"，也不靠"程序能启动就算完成"：
1. 在 final-project 里跑自动化单元测试；
2. 真实执行项目 CLI；
3. 按设计规格做业务验收（已知输入 → 核对实际输出，骨架判「功能未完成」）；
4. 复制项目到临时目录再做一次干净环境复验。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import acceptance
from runtime_contract import local_task_list

_BACKEND = str(Path(__file__).resolve().parents[2])
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)
from shared.test_evidence import test_command  # noqa: E402
from shared.process_output import captured_output  # noqa: E402


_IMPORT_CHECK = '''import importlib, json, sys, traceback
failed = []
for name in json.loads(sys.argv[1]):
    try:
        importlib.import_module(name)
        print("IMPORT-OK: " + name)
    except Exception:
        failed.append(name)
        print("IMPORT-FAIL: " + name, file=sys.stderr)
        traceback.print_exc()
raise SystemExit(bool(failed))
'''


def _run(cmd: list[str], cwd: Path, timeout: int = 120) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        stdout, stderr = captured_output(proc.stdout or "", proc.stderr or "", failed=proc.returncode != 0)
        return {
            "cmd": " ".join(cmd),
            "exit_code": proc.returncode,
            "stdout": stdout,
            "stderr": stderr,
        }
    except subprocess.TimeoutExpired:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": "超时"}
    except OSError as exc:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": str(exc)}


def _unit_tests(project_dir: Path) -> dict[str, Any]:
    result = _run(test_command(project_dir), project_dir)
    if "Ran 0 tests" in result["stderr"]:
        result["exit_code"] = 1
        result["stderr"] += "\n没有执行任何测试用例，不能判定测试通过。"
    return result


def _copy_clean_project(project_dir: Path, target: Path) -> None:
    shutil.copytree(
        project_dir, target,
        ignore=shutil.ignore_patterns(
            "__pycache__", "*.pyc", ".git", ".env", "*.db", "*.sqlite",
            "*.sqlite3", "*-wal", "*-shm", "todos.json",
        ),
    )


def _entry_script(project_dir: Path, spec: dict[str, Any]) -> Path | None:
    """Select the delivered CLI before considering legacy unnamed scripts."""
    if local_task_list(spec):
        entry = project_dir / "app.py"
        return entry if entry.is_file() else None
    kind = acceptance.detect_kind(spec)
    known = {"todo": "todo.py", "wordcount": "wordcount.py"}.get(kind)
    names = ([known] if known else []) + ["app.py", "main.py", "cli.py", "wordcount.py", "todo.py"]
    for name in names:
        entry = project_dir / name
        if entry.is_file():
            return entry
    candidates = sorted(
        path for path in project_dir.glob("*.py")
        if not path.name.lower().startswith("test_") and path.name != "__init__.py"
    )
    return candidates[0] if candidates else None


def test_project(project_dir: Path, output_dir: Path) -> dict[str, Any]:
    project_dir = Path(project_dir).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    checks: list[dict[str, Any]] = []

    if not project_dir.exists():
        report = {
            "passed": False,
            "checks": [],
            "summary": "最终项目目录不存在，测试未执行",
        }
        (output_dir / "test-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return report

    spec = acceptance.load_spec(project_dir) or acceptance.load_spec(project_dir.parent)

    # 1. 自动化测试
    checks.append(
        {
            "name": "unit-test",
            **_unit_tests(project_dir),
        }
    )

    # 2. 执行规格对应的入口，不能让排序靠前的辅助模块代替集成入口。
    entry = _entry_script(project_dir, spec)
    if entry is not None:
        argv = [sys.executable, str(entry), "list"] if entry.name == "todo.py" else [sys.executable, str(entry), "--help"]
        checks.append({"name": "run-project", **_run(argv, project_dir)})
    else:
        checks.append(
            {
                "name": "run-project",
                "cmd": "python <entry>",
                "exit_code": -1,
                "stdout": "",
                "stderr": ("规格要求的入口 app.py 缺失" if local_task_list(spec)
                           else "未找到可运行的项目入口脚本"),
            }
        )

    # 3. 业务验收：按规格用已知输入核对实际结果，骨架直接判「功能未完成」
    business = acceptance.business_check(project_dir, spec)
    checks.append(business)

    # 4. 干净环境复验：复制到临时目录再跑一遍
    with tempfile.TemporaryDirectory(prefix="a2-verify-") as tmp:
        clean = Path(tmp) / "project"
        _copy_clean_project(project_dir, clean)
        # A working --help on the first entry does not prove that its dependent
        # services can import. Run every generated module in an isolated copy.
        modules = sorted(
            p.stem for p in clean.glob("*.py")
            if not p.name.startswith("test_") and p.name != "__init__.py"
        )
        if modules:
            checks.append({
                "name": "module-imports",
                **_run([sys.executable, "-c", _IMPORT_CHECK, json.dumps(modules)], clean, timeout=45),
            })
        # Import checks may create state. Verify tests from a second fresh copy.
        clean_tests = Path(tmp) / "tests"
        _copy_clean_project(project_dir, clean_tests)
        check = _unit_tests(clean_tests)
        check["name"] = "clean-env-verify"
        checks.append(check)

    passed = all(check["exit_code"] == 0 for check in checks)
    failed_names = [check["name"] for check in checks if check["exit_code"] != 0]
    report = {
        "passed": passed,
        "checks": checks,
        "functional_status": business.get("status", "未验收"),
        "business_evidence": business.get("evidence", ""),
        "summary": (
            f"{len(checks)} 项检查全部通过（业务验收：{business.get('status')}）"
            if passed
            else f"失败 {len(failed_names)} 项：{', '.join(failed_names)}"
            + (f"；{business.get('status')}：{business.get('evidence', '')}" if not business.get("passed") else "")
        ),
    }
    target = output_dir / "test-report.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
