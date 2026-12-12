"""成员 B · 步骤 2：集成。

把各智能体在工作区的产出合并成整体项目，处理接口不一致和缺失：
- 缺失文件明确记录到 missing，不静默放过；
- 旧轮次成果单独归档，当前成果从空目录组装；
- 不同任务声明同一路径时保留后者并记录冲突。
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from contracts import TaskResult


def archive_delivery(output_dir: Path) -> Path | None:
    """Retain prior delivery evidence without displaying it as current results."""
    output_root = Path(output_dir).resolve()
    sources = [output_root / name for name in (
        "test-report.json", "integration-report.json", "final-project",
    ) if (output_root / name).exists() or (output_root / name).is_symlink()]
    if not sources:
        return None
    history = output_root / "delivery-history"
    archive = history / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid4().hex[:8])
    moves = [(source, archive / source.name) for source in sources]
    # Validate all resolved paths before moving anything, including a history
    # directory which may have been replaced with a symlink or junction.
    for path in [history, archive, *sources, *(target for _, target in moves)]:
        resolved = path.resolve()
        if resolved == output_root or not resolved.is_relative_to(output_root):
            raise ValueError(f"交付归档路径越界：{path}")
    archive.mkdir(parents=True, exist_ok=False)
    for source, target in moves:
        source.rename(target)
    return archive


def integrate(
    results: list[TaskResult],
    workspace: Path,
    output_dir: Path,
) -> dict[str, Any]:
    workspace = Path(workspace)
    output_dir = Path(output_dir)
    archive_delivery(output_dir)
    final_project = output_dir / "final-project"
    final_project.mkdir(parents=True, exist_ok=True)

    copied: list[str] = []
    missing: list[str] = []
    conflicts: list[str] = []
    owners: dict[Path, str] = {}

    for result in results:
        for relative in result.outputs:
            source = workspace / relative
            if not source.exists():
                missing.append(f"{result.task_id}:{relative}")
                continue
            target = final_project / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            key = target.resolve()
            if key in owners and owners[key] != result.task_id:
                if relative not in conflicts:
                    conflicts.append(relative)
            owners[key] = result.task_id
            shutil.copy2(source, target)
            copied.append(relative)

    report = {
        "copied": copied,
        "missing": missing,
        "conflicts": conflicts,
        "passed": not missing and not conflicts,
        "summary": (
            f"集成 {len(copied)} 个文件，缺失 {len(missing)}，冲突 {len(conflicts)}"
        ),
    }
    target = Path(output_dir) / "integration-report.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
