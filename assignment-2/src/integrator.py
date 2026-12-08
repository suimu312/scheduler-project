"""成员 B · 步骤 2：集成。

把各智能体在工作区的产出合并成整体项目，处理接口不一致和缺失：
- 缺失文件明确记录到 missing，不静默放过；
- 同名文件内容一致则跳过，不一致保留后者并记录冲突。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from contracts import TaskResult


def integrate(
    results: list[TaskResult],
    workspace: Path,
    output_dir: Path,
) -> dict[str, Any]:
    workspace = Path(workspace)
    final_project = Path(output_dir) / "final-project"
    final_project.mkdir(parents=True, exist_ok=True)

    copied: list[str] = []
    missing: list[str] = []
    conflicts: list[str] = []

    for result in results:
        for relative in result.outputs:
            source = workspace / relative
            if not source.exists():
                missing.append(f"{result.task_id}:{relative}")
                continue
            target = final_project / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and target.read_bytes() != source.read_bytes():
                conflicts.append(relative)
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
