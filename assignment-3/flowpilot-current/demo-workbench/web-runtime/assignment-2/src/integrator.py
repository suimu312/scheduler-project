"""成员 B · 步骤 2：集成。

把各智能体在工作区的产出合并成整体项目，处理接口不一致和缺失：
- 缺失文件明确记录到 missing，不静默放过；
- 同名文件内容不一致时记录全部候选版本（conflict_candidates），
  默认保留后者，但允许用户在界面选择要保留的版本后再复检。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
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
    runtime_ids: set[str] = set()
    probe_error = ""
    # Match observed dynamic IDs only to the exact bundle exercised by the browser.
    evidence = final_project.parent / "browser-report.json"
    if evidence.exists():
        import hashlib
        report = json.loads(evidence.read_text(encoding="utf-8"))
        if report.get("passed") and all(
            (final_project / name).is_file() and
            hashlib.sha256((final_project / name).read_bytes()).hexdigest() == report.get("hashes", {}).get(name)
            for name in ("index.html", "styles.css", "app.js")
        ):
            runtime_ids.update(report.get("ids", []))
    if dom_ids - html_ids - runtime_ids:
        node = shutil.which("node")
        if node:
            try:
                probe = subprocess.run(
                    [node, str(Path(__file__).with_name("dom_probe.cjs")), str(index.resolve())],
                    capture_output=True, text=True, encoding="utf-8", timeout=30,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if probe.returncode:
                    probe_error = "浏览器 DOM 复核不可用，缺失接口未放行"
                else:
                    data = json.loads(probe.stdout)
                    runtime_ids.update(data["ids"])
                    if data.get("errors"):
                        checks.append({"name": "browser-runtime", "passed": False,
                                       "detail": "; ".join(data["errors"])})
            except (OSError, subprocess.TimeoutExpired, ValueError, KeyError):
                probe_error = "浏览器 DOM 复核失败，缺失接口未放行"
        else:
            probe_error = "未找到 Node，无法复核动态 DOM"
    for dom_id in sorted(dom_ids):
        checks.append({
            "name": "dom-id:" + dom_id,
            "passed": dom_id in html_ids or dom_id in runtime_ids,
            "evidence": "初始 HTML" if dom_id in html_ids else
                        "浏览器加载后 DOM" if dom_id in runtime_ids else probe_error or "浏览器中不存在该元素",
        })
    return checks


def _candidate_info(task_id: str, relative: str, source: Path) -> dict[str, Any]:
    """给界面展示的最小版本信息：只留摘要，不把整段代码塞进审查卡。"""
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        text = raw.decode("utf-8", errors="replace")
    except OSError:
        text = ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = ""
    for line in lines[:20]:
        m = re.search(r"<title[^>]*>([^<]+)</title>", line, re.I)
        if m:
            title = m.group(1).strip()
            break
    summary = title or (lines[0][:80] if lines else "")
    return {
        "task_id": task_id,
        "file": relative,
        "source": str(source),
        "sha256": digest,
        "size": len(raw),
        "title": summary,
        "preview": "\n".join(lines[:6])[:400],
    }


def _finalize_report(
    final_project: Path,
    output_dir: Path,
    copied: list[str],
    missing: list[str],
    conflicts: list[str],
    conflict_candidates: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    interface_checks = _check_interfaces(final_project)
    interface_failures = [c["name"] for c in interface_checks if not c["passed"]]
    report = {
        "copied": copied,
        "missing": missing,
        "conflicts": conflicts,
        "conflict_candidates": conflict_candidates,
        "interface_checks": interface_checks,
        "interface_failures": interface_failures,
        "passed": not missing and not conflicts and not interface_failures,
        "summary": (
            f"集成 {len(copied)} 个文件，缺失 {len(missing)}，冲突 {len(conflicts)}，"
            f"接口一致性 {len(interface_checks) - len(interface_failures)}/{len(interface_checks)}"
        ),
    }
    (Path(output_dir) / "integration-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (Path(output_dir) / "conflict-candidates.json").write_text(
        json.dumps(conflict_candidates, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def integrate(
    results: list[TaskResult],
    workspace: Path,
    output_dir: Path,
) -> dict[str, Any]:
    workspace = Path(workspace)
    output_dir = Path(output_dir)
    final_project = output_dir / "final-project"
    final_project.mkdir(parents=True, exist_ok=True)

    copied: list[str] = []
    missing: list[str] = []
    conflicts: list[str] = []
    candidates: dict[str, list[dict[str, Any]]] = {}
    seen: dict[str, list[str]] = {}

    for result in results:
        for relative in result.outputs:
            source = workspace / relative
            if not source.exists():
                missing.append(f"{result.task_id}:{relative}")
                continue
            info = _candidate_info(result.task_id, relative, source)
            seen.setdefault(relative, []).append(info["sha256"])
            candidates.setdefault(relative, []).append(info)
            target = final_project / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            # A regeneration of a single owner's file replaces that owner's
            # staging output. A prior integration is not a competing producer.
            if len(set(seen[relative])) > 1 and target.exists() and target.read_bytes() != source.read_bytes():
                if relative not in conflicts:
                    conflicts.append(relative)
            shutil.copy2(source, target)
            copied.append(relative)

    conflict_candidates = {
        name: items for name, items in candidates.items() if len(set(seen[name])) > 1
    }
    return _finalize_report(
        final_project, output_dir, copied, missing, conflicts, conflict_candidates
    )


def resolve_conflicts(
    output_dir: Path,
    choices: dict[str, str],
) -> dict[str, Any]:
    """按用户选择应用指定版本的冲突文件，并重新跑接口一致性检查。"""
    output_dir = Path(output_dir)
    final_project = output_dir / "final-project"
    report = json.loads((output_dir / "integration-report.json").read_text(encoding="utf-8"))
    candidates = report.get("conflict_candidates") or {}
    if not isinstance(choices, dict):
        raise ValueError("版本选择格式不正确")
    applied: dict[str, str] = {}
    for relative, task_id in choices.items():
        items = candidates.get(relative) or []
        chosen = next((item for item in items if item.get("task_id") == task_id), None)
        source = chosen and Path(chosen.get("source", ""))
        if not source or not source.is_file():
            raise ValueError(f"找不到 {relative} 的 {task_id} 版本")
        target = final_project / relative
        if target.resolve() != target or final_project.resolve() not in target.parents:
            raise ValueError("目标文件路径不合法")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        applied[relative] = task_id
    if applied:
        (output_dir / "conflict-resolution.json").write_text(
            json.dumps(applied, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    conflicts = [name for name in (report.get("conflicts") or []) if name not in applied]
    return _finalize_report(
        final_project, output_dir,
        report.get("copied") or [], report.get("missing") or [],
        conflicts, candidates,
    )
