"""独立阶段 · 成果输出与封存。

原来 outputs/final-project 是集成的副产物，没有独立的"输出"阶段。
本模块把它做成一步：封存交付物、生成清单、在干净环境复验，
产出 delivery-report.json 供作业 3 展示。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(cmd: list[str], cwd: Path, timeout: int = 120) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        return {
            "cmd": " ".join(cmd), "exit_code": proc.returncode,
            "stdout": proc.stdout[-1500:], "stderr": proc.stderr[-1500:],
        }
    except subprocess.TimeoutExpired:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": "超时"}
    except OSError as exc:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": str(exc)}


def detect_entry(project_dir: Path) -> str:
    """按优先级探测可运行的 CLI 入口：todo.py → wordcount.py → 第一个非测试脚本。"""
    project_dir = Path(project_dir)
    for name in ("todo.py", "wordcount.py", "main.py", "app.py", "cli.py"):
        if (project_dir / name).is_file():
            return name
    candidates = sorted(
        path.name for path in project_dir.glob("*.py")
        if not path.name.lower().startswith("test_")
    )
    return candidates[0] if candidates else "todo.py"


def deliver(
    project_dir: Path,
    output_dir: Path,
    *,
    entry: str | None = None,
) -> dict[str, Any]:
    """封存成果 → 生成清单 → 干净环境复验。

    entry=None 时自动探测项目入口，兼容 todo / wordcount 等不同规格。
    """
    project_dir = Path(project_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not project_dir.exists():
        return {
            "passed": False, "summary": "待交付项目目录不存在",
            "artifacts": [], "checks": [],
        }

    sealed = output_dir / "deliverables"
    if sealed.exists():
        shutil.rmtree(sealed)
    shutil.copytree(project_dir, sealed)
    for stale in sealed.glob("todos.json"):
        stale.unlink()

    files: list[dict[str, Any]] = []
    for path in sorted(sealed.rglob("*")):
        if path.is_file():
            files.append({
                "path": str(path.relative_to(sealed)).replace("\\", "/"),
                "bytes": path.stat().st_size,
                "sha256": _sha256(path),
            })
    manifest = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": str(project_dir),
        "file_count": len(files),
        "files": files,
    }
    (sealed / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    entry = entry or detect_entry(sealed)
    checks: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="a2-delivery-") as tmp:
        clean = Path(tmp) / "project"
        shutil.copytree(sealed, clean)
        checks.append({
            "name": "clean-env-unit-test",
            **_run([sys.executable, "-m", "unittest", "discover", "-p", "test_*.py"], clean),
        })
        entry_path = clean / entry
        if entry_path.exists():
            # todo 用 list 子命令，其他 CLI 用 --help，避免把入口差异误判成失败
            argv_tail = ["list"] if entry == "todo.py" else ["--help"]
            checks.append({
                "name": "clean-env-run-entry",
                **_run([sys.executable, str(entry_path), *argv_tail], clean),
            })
        else:
            checks.append({
                "name": "clean-env-run-entry", "cmd": entry,
                "exit_code": -1, "stdout": "", "stderr": f"未找到入口 {entry}",
            })

    # P2-3：打一个真正可转发的 ZIP 封存件，并记下它的 SHA256。
    zip_path = output_dir / "deliverables.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(sealed.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(sealed).as_posix())
    zip_sha = _sha256(zip_path)

    passed = all(check["exit_code"] == 0 for check in checks) and bool(files)
    failed = [check["name"] for check in checks if check["exit_code"] != 0]
    report = {
        "passed": passed,
        "sealed_dir": str(sealed),
        "zip_path": str(zip_path),
        "zip_sha256": zip_sha,
        "file_count": len(files),
        "checks": checks,
        # P2-3：复验全程只跑本地命令，显式记录零模型调用，和生成阶段区分开。
        "reverification": {
            "mode": "cold-start",
            "model_calls": 0,
            "description": "干净目录冷启动复验，只执行本地单测与入口，不调用任何大模型",
            "clean_dir": True,
        },
        "summary": (
            f"封存 {len(files)} 个文件（ZIP SHA {zip_sha[:12]}…），干净环境零模型调用复验通过"
            if passed else f"封存 {len(files)} 个文件，复验失败：{', '.join(failed)}"
        ),
        "artifacts": [
            "deliverables/", "deliverables/MANIFEST.json",
            "deliverables.zip", "delivery-report.json",
        ],
    }
    target = output_dir / "delivery-report.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
