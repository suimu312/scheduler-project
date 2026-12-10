"""成员 B · 步骤 3/4：测试、业务验收、干净环境复验。

不靠模型"声明完成"，也不靠"程序能启动就算完成"：
1. 在 final-project 里跑自动化单元测试；
2. 真实执行项目 CLI；
3. 按设计规格做业务验收（已知输入 → 核对实际输出，骨架判「功能未完成」）；
4. 复制项目到临时目录再做一次干净环境复验。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import acceptance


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
        )
        return {
            "cmd": " ".join(cmd),
            "exit_code": proc.returncode,
            "stdout": proc.stdout[-2000:],
            "stderr": proc.stderr[-2000:],
        }
    except subprocess.TimeoutExpired:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": "超时"}
    except OSError as exc:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": str(exc)}


def test_project(project_dir: Path, output_dir: Path) -> dict[str, Any]:
    project_dir = Path(project_dir)
    output_dir = Path(output_dir)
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

    # 1. 自动化测试
    checks.append(
        {
            "name": "unit-test",
            **_run([sys.executable, "-m", "unittest", "discover", "-p", "test_*.py"], project_dir),
        }
    )

    # 2. 真实执行项目：优先 todo.py（待办示例），否则找第一个非测试的入口脚本
    entry = project_dir / "todo.py"
    if not entry.exists():
        candidates = sorted(
            path
            for path in project_dir.glob("*.py")
            if not path.name.lower().startswith("test_")
        )
        entry = candidates[0] if candidates else None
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
                "stderr": "未找到可运行的项目入口脚本",
            }
        )

    # 3. 业务验收：按规格用已知输入核对实际结果，骨架直接判「功能未完成」
    spec = acceptance.load_spec(project_dir) or acceptance.load_spec(project_dir.parent)
    business = acceptance.business_check(project_dir, spec)
    checks.append(business)

    # 4. 干净环境复验：复制到临时目录再跑一遍
    with tempfile.TemporaryDirectory(prefix="a2-verify-") as tmp:
        clean = Path(tmp) / "project"
        shutil.copytree(project_dir, clean)
        # 去掉运行可能产生的本地数据，确保是干净环境
        for data_file in clean.glob("todos.json"):
            data_file.unlink()
        check = _run([sys.executable, "-m", "unittest", "discover", "-p", "test_*.py"], clean)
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
