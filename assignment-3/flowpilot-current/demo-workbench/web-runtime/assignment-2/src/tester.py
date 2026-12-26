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
from runtime_env import program_env


def _run(cmd: list[str], cwd: Path, timeout: int = 120) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            cmd,
            env=program_env(),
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

    # 先读规格，决定按"网页可访问性"还是"命令行入口"验收；两种产物走同一套检查清单结构。
    spec = acceptance.load_spec(project_dir) or acceptance.load_spec(project_dir.parent)
    kind = acceptance.detect_kind(spec) if spec else "unknown"
    is_web = kind == "web" or (project_dir / "index.html").exists()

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

    # 2. 真实运行项目：网页产物起 HTTP 服务真请求首页；命令行产物跑入口脚本。
    if is_web:
        probed = acceptance._serve_and_probe(project_dir, ["index.html"])
        hit = probed["index.html"]
        checks.append({
            "name": "run-project",
            "cmd": "GET http://127.0.0.1:<port>/index.html",
            "exit_code": 0 if hit["status"] == 200 else 1,
            "status_code": hit["status"],
            "stdout": f"HTTP {hit['status']}，首页 {len(hit['body'])} 字节",
            "stderr": hit["error"],
        })
    else:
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

    if is_web and (output_dir / "browser-required").exists():
        import web_modules
        try:
            result = web_modules.verify(project_dir, output_dir)
        except Exception as exc:
            result = {"passed": False, "errors": [str(exc)[:500]]}
            (output_dir / "browser-report.json").write_text(json.dumps(result), encoding="utf-8")
        checks.append({"name": "browser-interactions", "passed": result["passed"],
                       "exit_code": 0 if result["passed"] else 1,
                       "stdout": json.dumps(result.get("checks", []), ensure_ascii=False),
                       "stderr": json.dumps(result["errors"], ensure_ascii=False)})
        if not result["passed"]:
            business.update(passed=False, status="浏览器验收未通过", exit_code=1,
                            evidence=str(result["errors"])[:500])

    passed = all(check["exit_code"] == 0 for check in checks)
    failed_names = [check["name"] for check in checks if check["exit_code"] != 0]
    report = {
        "passed": passed,
        # 标准化：固定检查顺序与产物类型，人工/自动都能按同一份清单核对。
        "protocol": {
            "schema_version": "1.0",
            "product_kind": kind,
            "steps": ["unit-test", "run-project", "business-acceptance", "clean-env-verify"],
        },
        # 人工审查：报告不宣称"已批准"，只提供可勾选清单并等待人工决策。
        "review": {
            "status": "pending-human-review",
            "decisions_supported": ["approve", "reject", "retry"],
            "checklist": [
                {
                    "name": c["name"],
                    "passed": c.get("passed", c.get("exit_code") == 0),
                    "exit_code": c.get("exit_code"),
                    "evidence": c.get("evidence", ""),
                }
                for c in checks
            ],
            "note": "流水线可用 --decisions test=approve/reject/retry 或 --interactive 逐阶段人工审查后放行",
        },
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
    if is_web:
        from release_guard import asset_hashes
        report["artifact_hashes"] = asset_hashes(project_dir)
    target = output_dir / "test-report.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
