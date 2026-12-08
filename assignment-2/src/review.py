"""成员 A · 步骤 2：规格评审（Review）。

按 docs/contract.md 校验设计规格，列出缺口、歧义、不可验收点，
给出是否可进入拆解的明确结论。评审不通过就停下报错，不硬跑。
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from shared.observability import now_iso  # noqa: E402

REQUIRED_FIELDS = ("spec_id", "title", "goal", "requirements", "acceptance")


def review_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """评审设计规格，返回结构化评审记录。"""
    gaps: list[str] = []
    ambiguities: list[str] = []
    non_acceptable: list[str] = []

    for field in REQUIRED_FIELDS:
        if field not in spec or spec[field] in (None, "", [], {}):
            gaps.append(f"缺少必填字段：{field}")

    requirements = spec.get("requirements", [])
    if not isinstance(requirements, list):
        gaps.append("requirements 必须是数组")
        requirements = []

    for index, raw in enumerate(requirements):
        text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
        if not text.strip():
            gaps.append(f"requirements[{index}] 为空")
            continue
        if not re.search(r"REQ-\d+", text):
            ambiguities.append(f"requirements[{index}] 缺少 REQ 编号，无法追溯：{text[:40]}")

    acceptance = spec.get("acceptance", [])
    if not isinstance(acceptance, list):
        gaps.append("acceptance 必须是数组")
        acceptance = []
    for index, item in enumerate(acceptance):
        text = str(item)
        if len(text) < 6:
            non_acceptable.append(f"acceptance[{index}] 太短、不可验收：{text}")

    # tasks 可为空（由本组负责拆解），但格式必须是数组且元素带 task_id
    tasks = spec.get("tasks", [])
    if not isinstance(tasks, list):
        gaps.append("tasks 必须是数组")
    else:
        for index, task in enumerate(tasks):
            if isinstance(task, dict) and not task.get("task_id"):
                ambiguities.append(f"tasks[{index}] 缺少 task_id")

    conclusion = "no-go" if gaps else "go"
    return {
        "spec_id": spec.get("spec_id", ""),
        "conclusion": conclusion,
        "gaps": gaps,
        "ambiguities": ambiguities,
        "non_acceptable": non_acceptable,
        "checked_at": now_iso(),
        "summary": (
            "规格完整，可进入任务拆解"
            if conclusion == "go"
            else f"发现 {len(gaps)} 处缺口，需先补齐规格"
        ),
    }


def write_review_report(report: dict[str, Any], output_dir: str | Path) -> Path:
    target = Path(output_dir) / "review-report.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def load_spec(path: str | Path) -> dict[str, Any]:
    """读取设计规格；文件不存在或不是 JSON 对象时明确报错。"""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"设计规格不存在：{source}")
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"设计规格不是合法 JSON：{source}（{exc}）") from exc
    if not isinstance(data, dict):
        raise ValueError(f"设计规格顶层必须是 JSON 对象：{source}")
    return data
