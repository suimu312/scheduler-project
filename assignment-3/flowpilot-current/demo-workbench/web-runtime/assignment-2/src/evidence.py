"""成员 B · P0-6：运行证据包。

把一次运行的「结论」和「依据」打包到一起，任何人拿到 evidence/ 都能复验：
- evidence-report.json：结论摘要 + 每个关键产物的 SHA256 + 任务来源分布；
- events.jsonl：真实事件流副本（含模型调用记录）；
- task-sources.json：逐任务来源标注（llm/rule/template/human + 模型名）；
- test-output.json：测试/业务验收的原始输出副本。

原则：证据包只读，不修改原始产物；缺什么就在报告里明说，绝不把空值当成功。
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any


EVIDENCE_FILES = (
    "input-spec.json",
    "review-report.json",
    "task-list.json",
    "orchestration-plan.json",
    "run-state.json",
    "integration-report.json",
    "test-report.json",
    "acceptance-matrix.json",
    "evaluation-report.json",
    "remediation-report.json",
    "trace-sample.json",
    "attribution-report.json",
    "online-eval-report.json",
    "events.jsonl",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def export_evidence(output_dir: Path) -> dict[str, Any]:
    """从一次运行的输出目录导出证据包，返回证据报告。"""
    output_dir = Path(output_dir)
    evidence_dir = output_dir / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    # 1. 关键文件 SHA256（缺文件如实记录）
    artifacts: list[dict[str, Any]] = []
    for name in EVIDENCE_FILES:
        path = output_dir / name
        if path.is_file():
            artifacts.append({
                "path": name, "bytes": path.stat().st_size, "sha256": _sha256(path),
            })
        else:
            artifacts.append({"path": name, "missing": True, "sha256": None})

    # 任务结果逐个记 SHA
    results_dir = output_dir / "task-results"
    task_hashes: list[dict[str, Any]] = []
    if results_dir.is_dir():
        for path in sorted(results_dir.glob("*.json")):
            task_hashes.append({
                "path": f"task-results/{path.name}",
                "sha256": _sha256(path),
            })

    # 2. 任务来源分布（真实来源，不看 mode）
    sources: list[dict[str, Any]] = []
    if results_dir.is_dir():
        for path in sorted(results_dir.glob("*.json")):
            data = _read_json(path) or {}
            sources.append({
                "task_id": path.stem,
                "source": data.get("source", "unknown"),
                "source_detail": str(data.get("source_detail") or "")[:200],
                "functional_status": data.get("functional_status", "unknown"),
                "model": data.get("model"),
                "model_called": data.get("model_called"),
                "status": data.get("status", "unknown"),
            })

    # 3. 复制原始文件到证据目录（只读副本）
    copied: list[str] = []
    for name in EVIDENCE_FILES:
        path = output_dir / name
        if path.is_file():
            shutil.copy2(path, evidence_dir / name)
            copied.append(name)
    if results_dir.is_dir():
        dest = evidence_dir / "task-results"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(results_dir, dest)

    # 4. 结论摘要
    run_state = _read_json(output_dir / "run-state.json") or {}
    test_report = _read_json(output_dir / "test-report.json") or {}
    integration = _read_json(output_dir / "integration-report.json") or {}
    delivery = _read_json(output_dir / "delivery-report.json") or {}
    evaluation = _read_json(output_dir / "evaluation-report.json") or {}
    source_counts: dict[str, int] = {}
    for item in sources:
        key = str(item.get("source", "unknown"))
        source_counts[key] = source_counts.get(key, 0) + 1
    llm_tasks = sum(1 for s in sources if s.get("model_called") is True)

    report = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "run_id": run_state.get("run_id", "unknown"),
        "status": run_state.get("status", "unknown"),
        "mode": run_state.get("mode", "unknown"),
        "conclusion": {
            "run_passed": bool(run_state.get("status") == "done"),
            "integration_passed": bool(integration.get("passed")),
            "test_passed": bool(test_report.get("passed")),
            "delivery_passed": bool(delivery.get("passed")) if delivery else None,
            "functional_status": test_report.get("functional_status", "unknown"),
            "evaluation_grade": evaluation.get("conclusion", {}).get("grade") if evaluation else None,
            "evaluation_north_star": (evaluation.get("north_star", {}) or {}).get("value") if evaluation else None,
            "severe_error_count": (evaluation.get("severe_errors", {}) or {}).get("count") if evaluation else None,
        },
        "source_distribution": source_counts,
        "model_called_tasks": llm_tasks,
        "artifacts": artifacts,
        "task_result_hashes": task_hashes,
        "task_sources": sources,
        "copied_files": copied,
        "evidence_files": [
            "evidence-report.json", "events.jsonl", "task-sources.json", "test-output.json",
            "evaluation-report.json",
        ],
        "note": "证据包为只读副本；SHA256 可用于核对产物是否被改动。缺文件在 artifacts 中标记 missing。",
    }

    # 5. 分文件落盘
    (evidence_dir / "evidence-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (evidence_dir / "task-sources.json").write_text(
        json.dumps({"sources": sources, "distribution": source_counts}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (evidence_dir / "test-output.json").write_text(
        json.dumps({
            "test_report": test_report,
            "integration_report": integration,
            "delivery_report": delivery,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report
