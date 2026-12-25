"""Read completed assignment-one design contracts for the unified workbench.

Only the two established artifact locations are considered. No client-supplied
file paths, model calls, or transformations of the design contract are involved.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any


_SPEC_FIELDS = {"spec_id", "title", "goal", "requirements", "tasks", "acceptance"}
_TASK_FIELDS = {"task_id", "name", "depends_on", "description"}
_MISSING = "未找到可导入的作业一设计规格，请刷新列表后重试。"


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _validate_spec(spec: Any) -> None:
    """Validate the shared contract without normalizing or rewriting any value."""
    if not isinstance(spec, dict) or set(spec) != _SPEC_FIELDS:
        raise ValueError("设计规格必须严格包含 spec_id、title、goal、requirements、tasks、acceptance 六个字段。")
    for key in ("spec_id", "title", "goal"):
        if not isinstance(spec[key], str) or not spec[key].strip():
            raise ValueError(f"设计规格的 {key} 必须是非空文本。")
    for key in ("requirements", "acceptance"):
        if not isinstance(spec[key], list) or not spec[key]:
            raise ValueError(f"设计规格的 {key} 必须是非空数组。")
    if not all(isinstance(item, str) and item.strip() for item in spec["acceptance"]):
        raise ValueError("设计规格的 acceptance 必须是非空文本数组。")
    # requirements 按新模板是对象数组 {id, text, priority, acceptance[]}；历史产物仍是字符串数组，
    # 两种都收，避免旧运行记录在列表里消失。
    requirement_ids: set[str] = set()
    for item in spec["requirements"]:
        if isinstance(item, str):
            if not item.strip():
                raise ValueError("设计规格的 requirements 不能包含空文本。")
            continue
        if not isinstance(item, dict):
            raise ValueError("设计规格的需求条目必须是文本或 {id, text, acceptance} 对象。")
        rid = item.get("id")
        if not isinstance(rid, str) or not rid.strip():
            raise ValueError("设计规格的需求条目缺少 id。")
        if rid in requirement_ids:
            raise ValueError(f"设计规格包含重复的需求编号：{rid}")
        requirement_ids.add(rid)
        if not isinstance(item.get("text"), str) or not item["text"].strip():
            raise ValueError(f"设计规格的需求 {rid} 缺少 text。")
        acceptance = item.get("acceptance")
        if not isinstance(acceptance, list) or not [row for row in acceptance
                                                    if isinstance(row, str) and row.strip()]:
            raise ValueError(f"设计规格的需求 {rid} 缺少可测的 acceptance。")
    tasks = spec["tasks"]
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("设计规格至少需要一个任务。")
    ids: set[str] = set()
    for task in tasks:
        if not isinstance(task, dict) or set(task) != _TASK_FIELDS:
            raise ValueError("每个任务必须包含 task_id、name、depends_on、description 四个字段。")
        for key in ("task_id", "name", "description"):
            if not isinstance(task[key], str) or not task[key].strip():
                raise ValueError(f"任务的 {key} 必须是非空文本。")
        if task["task_id"] in ids:
            raise ValueError("设计规格包含重复的任务编号。")
        ids.add(task["task_id"])
        dependencies = task["depends_on"]
        if not isinstance(dependencies, list) or not all(
                isinstance(item, str) and item.strip() for item in dependencies):
            raise ValueError("任务依赖 depends_on 必须是文本数组。")
        if len(set(dependencies)) != len(dependencies):
            raise ValueError("任务包含重复依赖。")
    graph = {task["task_id"]: set(task["depends_on"]) for task in tasks}
    if any(not dependencies <= ids for dependencies in graph.values()):
        raise ValueError("任务依赖引用了不存在的任务编号。")
    # Kahn's algorithm avoids recursion limits for larger source artifacts.
    pending = {task_id: len(deps) for task_id, deps in graph.items()}
    dependents = {task_id: [] for task_id in ids}
    for task_id, dependencies in graph.items():
        for dependency in dependencies:
            dependents[dependency].append(task_id)
    ready = [task_id for task_id, count in pending.items() if count == 0]
    visited = 0
    while ready:
        task_id = ready.pop()
        visited += 1
        for dependent in dependents[task_id]:
            pending[dependent] -= 1
            if pending[dependent] == 0:
                ready.append(dependent)
    if visited != len(tasks):
        raise ValueError("设计规格的任务依赖存在循环。")


def _safe_file(path: Path, scope: Path) -> Path:
    """Resolve Windows junctions and symlinks before checking artifact scope."""
    resolved = path.resolve(strict=True)
    if not scope.resolve(strict=True).is_relative_to(scope.parent.resolve(strict=True)):
        raise ValueError("产物目录不能跳转到作业一范围之外。")
    scope = scope.resolve(strict=True)
    if not resolved.is_relative_to(scope) or not resolved.is_file():
        raise ValueError("产物路径不在作业一允许的目录内。")
    # A file link to a different run cannot borrow that run's completion summary.
    if resolved.parent != path.parent.resolve(strict=True):
        raise ValueError("产物文件指向了其他运行目录。")
    return resolved


def _read_json(path: Path, scope: Path) -> Any:
    return json.loads(_safe_file(path, scope).read_text(encoding="utf-8-sig"))


def _read_text(path: Path, scope: Path) -> str:
    return _safe_file(path, scope).read_text(encoding="utf-8-sig")


def _timestamp(value: str, fallback: float) -> float:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)
        return result.timestamp()
    except (ValueError, OverflowError, OSError):
        return fallback


def _discover(workspace: Path) -> list[tuple[dict[str, Any], dict[str, Any], float, Path]]:
    workspace = Path(workspace).resolve()
    base = (workspace / "assignment-1-check" / "assignment-1"
            if (workspace / "assignment-1-check").is_dir() else workspace / "assignment-1")
    output_scope, web_scope = base / "outputs", base / "runs" / "web"
    candidates = [(output_scope / "design-spec.json", output_scope, False)]
    # Glob only one level: arbitrary directories and supplied paths never enter.
    try:
        candidates += [(path, web_scope, True)
                       for path in web_scope.glob("*/design-spec.json")]
    except OSError:
        pass
    result = []
    for candidate, scope, is_web in candidates:
        try:
            resolved = _safe_file(candidate, scope)
            spec = _read_json(candidate, scope)
            _validate_spec(spec)
            summary_path = candidate.parent / "run-summary.json"
            has_summary = summary_path.exists() or summary_path.is_symlink()
            if is_web and not has_summary:
                continue
            summary = _read_json(summary_path, scope) if has_summary else {}
            if not isinstance(summary, dict):
                continue
            if has_summary and summary.get("status") != "finished":
                continue
            human = summary.get("human_confirmation")
            human = human if isinstance(human, dict) else {}
            validation = summary.get("validation")
            validation = validation if isinstance(validation, dict) else {}
            if human and (human.get("status") != "confirmed" or validation.get("structural") != "passed"):
                continue
            relative_path = candidate.relative_to(workspace).as_posix()
            modified = resolved.stat().st_mtime
            finished = _text(summary.get("finished")) or datetime.fromtimestamp(
                modified, timezone.utc).isoformat(timespec="seconds")
            review = summary.get("review") if isinstance(summary.get("review"), dict) else {}
            convergence = summary.get("convergence") if isinstance(summary.get("convergence"), dict) else {}
            requirement = summary.get("requirement") if isinstance(summary.get("requirement"), dict) else {}
            llm = summary.get("llm") if isinstance(summary.get("llm"), dict) else {}
            raw_open = requirement.get("open_items", 0)
            open_items = len(raw_open) if isinstance(raw_open, list) else (
                raw_open if isinstance(raw_open, int) and not isinstance(raw_open, bool) and raw_open > 0 else 0)
            verdict = _text(review.get("verdict"))
            score = review.get("score")
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score):
                score = None
            if review.get("score_scope") == "pre_confirmation" or verdict == "needs_revalidation":
                score = None
            convergence_status = _text(convergence.get("status"))
            warnings = []
            if not has_summary:
                warnings.append("该产物没有运行摘要，请在导入后核对设计内容。")
            if open_items:
                warnings.append(f"作业一仍有 {open_items} 个待确认事项。")
            if convergence_status and convergence_status != "converged":
                warnings.append("作业一讨论尚未完全收敛。")
            if verdict and verdict != "passed":
                warnings.append("作业一评审含提示或未通过项，请核对后执行。")
            if human:
                warnings.append("此版本包含已保存的人工决定，尚未重新模型评审；以规格中的人工确认口径为准。")
            metadata = {
                "id": hashlib.sha256(relative_path.encode("utf-8")).hexdigest()[:16],
                "path": relative_path,
                "run_id": _text(summary.get("run_id")) or candidate.parent.name,
                "title": spec["title"],
                "mode": _text(summary.get("mode")) or _text(llm.get("mode")) or "unknown",
                "model": _text(summary.get("model")) or _text(llm.get("model")),
                "finished": finished,
                "requirement_count": len(spec["requirements"]),
                "task_count": len(spec["tasks"]),
                "review_verdict": verdict,
                "review_score": score,
                "convergence_status": convergence_status,
                "open_items": open_items,
                "warnings": warnings,
                "human_confirmation": human or None,
            }
            result.append((metadata, spec, _timestamp(finished, modified), resolved.parent))
        except (OSError, ValueError, TypeError, RuntimeError):
            # Unfinished writes and malformed artifacts should not break the picker.
            continue
    result.sort(key=lambda row: (row[2], row[0]["path"]), reverse=True)
    return result


def list_specs(workspace: Path, current_out_dir: str | None = None) -> list[dict[str, Any]]:
    """Return up to 30 completed contracts, with the active valid run first."""
    workspace = Path(workspace).resolve()
    rows = _discover(workspace)
    if current_out_dir:
        try:
            current = Path(current_out_dir)
            if not current.is_absolute():
                current = workspace / current
            current = current.resolve(strict=True)
            # Only a directory belonging to a discovered valid contract can win.
            rows.sort(key=lambda row: row[3] == current, reverse=True)
        except (OSError, ValueError, TypeError, RuntimeError):
            pass
    return [row[0] for row in rows[:30]]


def load_spec(workspace: Path, spec_id: str) -> dict[str, Any]:
    """Load an opaque discovered identifier and preserve its six-field contract."""
    if not isinstance(spec_id, str) or not re.fullmatch(r"[0-9a-f]{16}", spec_id):
        raise FileNotFoundError(_MISSING)
    for metadata, spec, _finished, _parent in _discover(Path(workspace)):
        if metadata["id"] == spec_id:
            result = {"spec": spec, "source": metadata}
            directory = _parent
            scope = directory.parent if directory.parent.name == "web" else directory
            try:
                frontend = _read_json(directory / "frontend-spec.json", scope)
                css_file = _safe_file(directory / "frontend-style.css", scope)
                css_bytes = css_file.read_bytes()
                if not isinstance(frontend, dict) or not frontend.get("asset_sha256"):
                    raise ValueError("前端契约未记录样式资产指纹。")
                if hashlib.sha256(css_bytes).hexdigest() != frontend["asset_sha256"]:
                    raise ValueError("本次样式资产与前端契约的指纹不一致。")
                result["frontend"] = {"spec": frontend, "css": css_bytes.decode("utf-8"),
                                      "fingerprint": frontend.get("fingerprint"),
                                      "asset_sha256": frontend["asset_sha256"], "verified": True}
            except (OSError, ValueError, TypeError) as exc:
                result["frontend"] = None
                result["frontend_warning"] = "本次运行未提供可核对的样式契约：" + str(exc)
            return result
    raise FileNotFoundError(_MISSING)


# --- 前端样式契约（作业1 的可选产物，作业3 直接引用）-----------------------

_FRONTEND_SPEC = "frontend-spec.json"
_FRONTEND_CSS = "frontend-style.css"
_FRONTEND_MISSING = "未找到前端样式契约，界面请退回默认样式。"


def _frontend_dirs(workspace: Path) -> list[tuple[Path, Path]]:
    """作业1 的产物目录：入库的 outputs/ 与每次 web 运行目录。

    返回 (产物目录, 允许访问的范围) 两种角色的目录对，两者都受 _safe_file 约束。
    """
    workspace = Path(workspace).resolve()
    base = (workspace / "assignment-1-check" / "assignment-1"
            if (workspace / "assignment-1-check").is_dir() else workspace / "assignment-1")
    output_scope, web_scope = base / "outputs", base / "runs" / "web"
    pairs = [(output_scope, output_scope)]
    try:
        pairs += [(path.parent, web_scope) for path in web_scope.glob(f"*/{_FRONTEND_SPEC}")]
    except OSError:
        pass
    return pairs


def load_frontend(workspace: Path) -> dict[str, Any]:
    """读出作业1 的前端样式契约与样式表原文。

    找不到时抛 FileNotFoundError，与 load_spec 的缺失语义一致。
    契约与样式表都原样返回，不做任何归一化或改写——作业3 照抄即可。
    """
    for directory, scope in _frontend_dirs(Path(workspace)):
        spec_path = directory / _FRONTEND_SPEC
        css_path = directory / _FRONTEND_CSS
        if not spec_path.exists() or not css_path.exists():
            continue
        try:
            spec = _read_json(spec_path, scope)
            css = _read_text(css_path, scope)
        except (OSError, ValueError, TypeError):
            continue
        if not isinstance(spec, dict):
            continue
        return {
            "spec": spec,
            "css": css,
            "fingerprint": _text(spec.get("fingerprint")),
            "asset_sha256": _text(spec.get("asset_sha256")),
            "path": spec_path.relative_to(Path(workspace).resolve()).as_posix(),
        }
    raise FileNotFoundError(_FRONTEND_MISSING)


def frontend_available(workspace: Path) -> bool:
    """前端契约是否存在——界面据此决定用统一样式还是退回默认。"""
    try:
        load_frontend(Path(workspace))
    except (FileNotFoundError, OSError, ValueError, TypeError):
        return False
    return True

