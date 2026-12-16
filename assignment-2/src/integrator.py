"""成员 B · 步骤 2：集成。

把各智能体在工作区的产出合并成整体项目，处理接口不一致和缺失：
- 缺失文件明确记录到 missing，不静默放过；
- 同名文件内容一致则跳过，不一致保留后者并记录冲突。
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from contracts import TaskResult


def _check_interfaces(final_project: Path) -> list[dict[str, Any]]:
    """集成层的接口一致性检查：网页引用的资源、脚本用到的 DOM id 必须真实存在。

    CLI 产物由执行器的行为探针校验，这里只处理网页三件套之间的契约，
    避免"三个文件各自生成成功、拼起来却互相找不到"被误判为集成通过。
    """
    checks: list[dict[str, Any]] = []
    index = final_project / "index.html"
    if not index.exists():
        return checks
    html = index.read_text(encoding="utf-8", errors="replace")

    assets = [
        a.split("?")[0].split("#")[0]
        for a in re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+)["\']', html)
        if a and not re.match(r"^(https?:|//|#|data:)", a)
    ]
    for asset in dict.fromkeys(assets):
        checks.append({
            "name": "resource:" + asset,
            "passed": (final_project / asset).exists(),
        })

    js_text = "".join(
        p.read_text(encoding="utf-8", errors="replace")
        for p in sorted(final_project.glob("*.js"))
    )
    # 三种常见的 DOM 取法都要认：getElementById('x')、$('#x')、querySelector('#x')，
    # 否则用 querySelector 风格写的脚本会绕过接口一致性检查。
    dom_ids = set(re.findall(r"getElementById\(['\"]([^'\"]+)", js_text))
    dom_ids |= set(re.findall(r"\$\(['\"]#([A-Za-z][\w-]*)['\"]\)", js_text))
    dom_ids |= set(re.findall(r"querySelector\(['\"]#([A-Za-z][\w-]*)['\"]\)", js_text))
    html_ids = set(re.findall(r'\bid=["\']([^"\']+)["\']', html))
    for dom_id in sorted(dom_ids):
        checks.append({
            "name": "dom-id:" + dom_id,
            "passed": dom_id in html_ids,
        })
    return checks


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

    interface_checks = _check_interfaces(final_project)
    interface_failures = [c["name"] for c in interface_checks if not c["passed"]]
    report = {
        "copied": copied,
        "missing": missing,
        "conflicts": conflicts,
        "interface_checks": interface_checks,
        "interface_failures": interface_failures,
        "passed": not missing and not conflicts and not interface_failures,
        "summary": (
            f"集成 {len(copied)} 个文件，缺失 {len(missing)}，冲突 {len(conflicts)}，"
            f"接口一致性 {len(interface_checks) - len(interface_failures)}/{len(interface_checks)}"
        ),
    }
    target = Path(output_dir) / "integration-report.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
