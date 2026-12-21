"""Plan one explicit task rework from saved failure evidence and the task DAG.

The caller decides when to execute the returned tasks. This module performs no
file I/O, model calls, or retries; it only identifies owned traceback files and
the tasks invalidated by their repair.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
import re
from typing import Any


_PYTHON_FRAME = re.compile(r'\bFile\s+"([^"\r\n]+\.py)",\s+line\s+\d+')
_DIAGNOSTIC_FIELDS = ("feedback", "summary", "message", "error", "evidence",
                      "cmd", "stdout", "stderr", "checks", "failed_check")


def _diagnostic_views(text: str) -> list[str]:
    """Decode known JSON diagnostics without interpreting raw path escapes.

    Probe failures embed JSON inside human-readable feedback, and that feedback
    may itself be serialized again. Only a valid JSON decoder may unescape such
    strings; applying unicode_escape to a traceback would corrupt Windows paths.
    Unknown payload fields (for example tasks/name) are business data, not stack
    evidence, and are deliberately not traversed.
    """
    views: list[str] = []
    seen: set[str] = set()
    decoder = json.JSONDecoder()

    def visit(value: Any, depth: int = 0) -> None:
        if depth > 12:
            return
        if isinstance(value, Mapping):
            for field in _DIAGNOSTIC_FIELDS:
                if field not in value:
                    continue
                nested = value[field]
                if field == "checks" and isinstance(nested, list):
                    nested = [check for check in nested if isinstance(check, Mapping)
                              and (check.get("passed") is False or
                                   isinstance(check.get("exit_code"), int) and check["exit_code"] != 0)]
                visit(nested, depth + 1)
        elif isinstance(value, list):
            for nested in value:
                visit(nested, depth + 1)
        elif isinstance(value, str) and value not in seen:
            seen.add(value)
            views.append(value)
            try:
                decoded = json.loads(value)
            except (json.JSONDecodeError, TypeError):
                pass
            else:
                visit(decoded, depth + 1)
                return
            # A generation summary can surround an otherwise valid JSON object
            # with a filename prefix, a failure label and a human-readable suffix.
            cursor = 0
            while match := re.search(r"[\[{]", value[cursor:]):
                start = cursor + match.start()
                try:
                    decoded, end = decoder.raw_decode(value, start)
                except json.JSONDecodeError:
                    cursor = start + 1
                    continue
                if isinstance(decoded, (Mapping, list)):
                    visit(decoded, depth + 1)
                cursor = end

    visit(text)
    return views


def _path(value: str) -> str:
    return value.replace("\\", "/").removeprefix("./").casefold()


def _failure(info: Mapping[str, Any], result: Mapping[str, Any]) -> str:
    # A task-result feedback contains more detail than a generic state summary.
    for field in ("feedback", "summary"):
        for source in (info, result):
            value = source.get(field)
            if isinstance(value, str) and value.strip():
                return value
    return ""


def _closure(roots: set[str], edges: Mapping[str, set[str]]) -> set[str]:
    reached = set(roots)
    pending = list(roots)
    while pending:
        current = pending.pop()
        for neighbour in edges.get(current, ()):
            if neighbour not in reached:
                reached.add(neighbour)
                pending.append(neighbour)
    return reached


def _deepest_owner(
    evidence: str, outputs: Mapping[str, set[str]],
) -> tuple[str, str] | None:
    decoded = "\n".join(_diagnostic_views(evidence))
    for filename in reversed(_PYTHON_FRAME.findall(decoded)):
        normalized = _path(filename)
        matches = {
            output: owners
            for output, owners in outputs.items()
            if normalized == output or normalized.endswith("/" + output)
        }
        if not matches and "/" not in normalized:
            # A shortened traceback may contain only a filename. Such evidence
            # is usable only when that filename has exactly one owner.
            matches = {
                output: owners
                for output, owners in outputs.items()
                if output.rsplit("/", 1)[-1] == normalized
            }
        if not matches:
            continue
        owners = set().union(*matches.values())
        if len(owners) != 1:
            # Do not guess between identically named outputs, even if one of
            # their owners happens to be an ancestor of the failed task.
            return None
        return next(iter(owners)), filename
    return None


def build_rework_request(
    tasks: Sequence[Mapping[str, Any]],
    state: Mapping[str, Any],
    task_results: Mapping[str, Any],
    selected_task_id: str,
) -> dict[str, Any]:
    """Return repair owners, affected tasks, and feedback for an explicit rerun.

    The selected task always reruns together with all of its descendants.
    Only a failed task's actual Python traceback may add an upstream repair
    owner, and that owner must be a proven transitive dependency. Returned
    lists retain the input task order. The feedback mapping is intended for
    ``control.json["feedback"]`` so the executor can seed each repair task's
    next attempt with the original failure.
    """
    task_map = {
        str(task["task_id"]): task
        for task in tasks
        if isinstance(task, Mapping) and task.get("task_id")
    }
    selected = str(selected_task_id)
    if selected not in task_map:
        raise ValueError(f"任务不存在：{selected}")

    ancestors: dict[str, set[str]] = {}
    descendants: dict[str, set[str]] = {}
    outputs: dict[str, set[str]] = {}
    for task_id, task in task_map.items():
        dependencies = {
            str(dependency) for dependency in task.get("depends_on", ())
            if str(dependency) in task_map
        }
        ancestors[task_id] = dependencies
        for dependency in dependencies:
            descendants.setdefault(dependency, set()).add(task_id)
        for filename in task.get("outputs", ()):
            if isinstance(filename, str) and filename.lower().endswith(".py"):
                outputs.setdefault(_path(filename), set()).add(task_id)

    states = state.get("tasks", {})
    info = states.get(selected, {}) if isinstance(states, Mapping) else {}
    info = info if isinstance(info, Mapping) else {}
    result = task_results.get(selected, {})
    result = result if isinstance(result, Mapping) else {}
    evidence = _failure(info, result)
    repair_roots = {selected}
    feedback = {selected: evidence}
    if (info.get("status") or result.get("status")) == "failed":
        located = _deepest_owner(evidence, outputs)
        if located:
            owner, filename = located
            if owner != selected and owner in _closure({selected}, ancestors):
                repair_roots.add(owner)
                feedback[owner] = (
                    f"依赖任务 {selected} 执行失败，Python 调用栈最深处定位到本任务产物 {filename}。"
                    "请修复该产物与现有依赖接口的不兼容，保留原有业务要求。\n"
                    f"原始失败证据：\n{evidence}"
                )

    rerun = _closure(repair_roots, descendants)
    return {
        "selected_task_id": selected,
        "repair_task_ids": [task_id for task_id in task_map if task_id in repair_roots],
        "rerun": [task_id for task_id in task_map if task_id in rerun],
        "feedback": {task_id: feedback[task_id] for task_id in task_map if task_id in feedback},
    }


def build_validation_rework_request(
    tasks: Sequence[Mapping[str, Any]],
    state: Mapping[str, Any],
    task_results: Mapping[str, Any],
    report: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Route actual final-check failures to proven owners and their descendants.

    Task completion alone cannot identify a failed final test. Tracebacks prove
    ownership of a production exception or a test assertion; entry commands and
    known check types cover failures which do not raise a Python exception.
    Unsupported acceptance contracts and diagnostics without a unique owner do
    not justify regenerating the whole project.
    """
    task_map = {str(task["task_id"]): task for task in tasks
                if isinstance(task, Mapping) and task.get("task_id")}
    if not task_map or not isinstance(report, Mapping):
        return None
    ancestors: dict[str, set[str]] = {}
    descendants: dict[str, set[str]] = {}
    outputs: dict[str, set[str]] = {}
    test_owners: set[str] = set()
    for task_id, task in task_map.items():
        ancestors[task_id] = {str(dep) for dep in task.get("depends_on", ()) if str(dep) in task_map}
        for dependency in ancestors[task_id]:
            descendants.setdefault(dependency, set()).add(task_id)
        for filename in task.get("outputs", ()):
            if isinstance(filename, str) and filename.lower().endswith(".py"):
                outputs.setdefault(_path(filename), set()).add(task_id)
                if filename.replace("\\", "/").rsplit("/", 1)[-1].lower().startswith("test_"):
                    test_owners.add(task_id)
        if task.get("role") in {"qa", "test-engineer"}:
            test_owners.add(task_id)

    def failed(check: Mapping[str, Any]) -> bool:
        code = check.get("exit_code")
        return check.get("passed") is False or isinstance(code, int) and code != 0

    def text_evidence(check: Mapping[str, Any]) -> str:
        parts = [str(check[key]) for key in ("cmd", "stdout", "stderr", "evidence", "message", "error")
                 if check.get(key)]
        for child in check.get("checks", ()) or ():
            if isinstance(child, Mapping) and failed(child):
                parts.append(text_evidence(child))
        return "\n".join(parts)

    def frame_owners(evidence: str) -> list[tuple[str, str]]:
        located: list[tuple[str, str]] = []
        for filename in _PYTHON_FRAME.findall(evidence):
            owner = _deepest_owner(f'File "{filename}", line 1', outputs)
            if owner:
                located.append(owner)
        return located

    def command_entry(check: Mapping[str, Any], *, allow_default: bool) -> str | None:
        commands = [str(check.get("cmd") or "")]
        for child in check.get("checks", ()) or ():
            if isinstance(child, Mapping) and failed(child):
                commands.append(str(child.get("cmd") or ""))
        mentioned = set()
        for command in commands:
            normalized = _path(command)
            for output, owners in outputs.items():
                if re.search(r"(?<![\w.-])" + re.escape(output) + r"(?![\w.-])", normalized):
                    mentioned.update(owners)
        if len(mentioned) == 1:
            return next(iter(mentioned))
        if mentioned:
            return None
        if not allow_default:
            return None
        for filename in ("app.py", "main.py", "cli.py", "todo.py", "wordcount.py"):
            owners = outputs.get(filename, set())
            if len(owners) == 1:
                return next(iter(owners))
            if owners:
                return None
        return None

    routed: dict[str, list[Mapping[str, Any]]] = {}
    for check in report.get("checks", ()) or ():
        if not isinstance(check, Mapping) or not failed(check):
            continue
        if check.get("reason") == "unsupported-business-contract" or check.get("status") == "待验收":
            continue
        evidence = text_evidence(check)
        if not evidence.strip():
            continue
        evidence = "\n".join(_diagnostic_views(evidence))
        owners: set[str] = set()
        for trace in re.split(r"(?=Traceback \(most recent call last\):)", evidence):
            frames = frame_owners(trace)
            tests = {owner for owner, _ in frames if owner in test_owners}
            # Test frames alone identify an assertion/API-use problem in QA. A
            # production frame must belong to a declared dependency of that test.
            production = [(owner, filename) for owner, filename in frames if owner not in test_owners
                          and (not tests or any(owner in _closure({qa}, ancestors) for qa in tests))]
            owners.update({production[-1][0]} if production else tests)
        if not owners and not _PYTHON_FRAME.search(evidence):
            if check.get("name") in {"run-project", "business-acceptance", "module-imports", "syntax-check"}:
                entry = command_entry(check, allow_default=check.get("name") in {"run-project", "business-acceptance"})
                if entry:
                    owners = {entry}
            elif check.get("name") in {"unit-test", "clean-env-verify"} and len(test_owners) == 1:
                owners = set(test_owners)
        for owner in owners:
            routed.setdefault(owner, []).append(check)
    if not routed:
        return None
    roots = set(routed)
    rerun = _closure(roots, descendants)
    feedback = {
        task_id: (
            "最终验收未通过，请依据原始规格与真实业务代码修复本任务。"
            "禁止删除或跳过失败用例、弱化业务断言、放宽名称/删除/持久化/回滚要求，"
            "也不得用测试内替身替代生产实现。若断言与原规格冲突，只能修正错误假设并保留等效业务验证。\n"
            "以下为本轮实际检查的命令、输出及失败证据：\n"
            + json.dumps(checks, ensure_ascii=False, indent=2)
        ) for task_id, checks in routed.items()
    }
    ordered_roots = [task_id for task_id in task_map if task_id in roots]
    return {"source": "validation", "selected_task_id": ordered_roots[0],
            "repair_task_ids": ordered_roots,
            "rerun": [task_id for task_id in task_map if task_id in rerun],
            "feedback": {task_id: feedback[task_id] for task_id in ordered_roots}}
