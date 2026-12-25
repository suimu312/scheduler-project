"""Read-only dashboard data from a single assignment-2 output directory."""

import hashlib
import json
import re
from pathlib import Path


CONTRACT = "可视化组-阶段命名契约.json"
REPORTS = {
    "pipeline": "pipeline-report.json",
    "verification": "verification-report.json",
    "acceptance": "acceptance-matrix.json",
    "usage": "usage-report.json",
    "intake": "input-spec.json",
    "validation": "spec-validation.json",
    "delivery": "delivery-report.json",
    "evidence": "evidence/evidence-report.json",
    "evaluation": "evaluation-report.json",
    "remediation": "remediation-report.json",
    "online": "online-eval-report.json",
    "attribution": "attribution-report.json",
    "trace": "trace-sample.json",
}
DOCUMENTS = {
    "review": "review-report.md",
    "decompose": "task-list.md",
    "orchestrate": "orchestration-plan.md",
}
BASE = {
    "review": "review-report.json", "task_list": "task-list.json",
    "plan": "orchestration-plan.json", "state": "run-state.json",
    "test": "test-report.json", "integration": "integration-report.json",
}


def regular(path: Path) -> bool:
    try:
        return path.is_file() and path.resolve() == path
    except OSError:
        return False


def read(path: Path) -> dict:
    try:
        if regular(path):
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
    except (ValueError, OSError):
        pass  # A producer can still be writing the report.
    return {}


def markdown(path: Path) -> str:
    """Only read named output documents, never follow a producer's artifact paths."""
    try:
        if regular(path):
            return path.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        pass
    return ""


def lines(path: Path) -> list:
    rows = []
    if regular(path):
        with path.open(encoding="utf-8-sig", errors="replace") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def contract(root: Path) -> dict:
    data = read(root / CONTRACT)
    stages = data.get("stages") or []
    if (len(stages) != data.get("total_stages") or len(stages) != 11
            or any(not isinstance(s, dict) or s.get("id") != f"S{i}"
                   for i, s in enumerate(stages, 1))
            or any(not re.fullmatch(r"stages/\d{2}-[a-z-]+\.json", s.get("state_file", ""))
                   for s in stages)):
        return {}
    return data


def folders(root: Path) -> dict[str, Path]:
    """Only allow identifiers enumerated from outputs, including workbench runs."""
    outputs = root / "outputs"
    result = {}
    for base in (outputs, outputs / "workbench"):
        if not base.is_dir() or base.resolve() != base:
            continue
        for p in base.iterdir():
            if p == outputs / "workbench" or p.name.startswith("."):
                continue
            if not p.is_dir() or p.resolve() != p:
                continue
            if ((p / "stages").is_dir() or any(regular(p / name) for name in (
                    "pipeline-report.json", "verification-report.json", "input-spec.json",
                    "spec-validation.json", "review-report.json", "task-list.json",
                    "orchestration-plan.json", *DOCUMENTS.values()))):
                result[p.relative_to(outputs).as_posix()] = p
    return result


def desktop_report(folder: Path) -> dict:
    """Supplemental tests apply only to the exact set of files exercised."""
    report = read(folder / "desktop-tests.json")
    hashes = report.get("hashes")
    if not isinstance(hashes, dict) or not isinstance(report.get("cases"), list):
        return {}
    if not all(isinstance(item, dict) for item in report["cases"]):
        return {}
    for name in ("index.html", "app.js", "styles.css"):
        path = folder / "deliverables" / name
        try:
            if not regular(path) or hashlib.sha256(path.read_bytes()).hexdigest() != hashes.get(name):
                return {}
        except OSError:
            return {}
    return report


def attach(payload: dict, root: Path, folder: Path) -> None:
    """Reuse the workbench's task/plan data. Never infer stages from task counts."""
    payload.update({k: read(folder / name) for k, name in REPORTS.items()})
    contract_data = read(folder / "frontend-spec.json")
    css_file = folder / "frontend-style.css"
    payload["frontend"] = None
    try:
        if contract_data and regular(css_file) and css_file.stat().st_size <= 300_000:
            css_bytes = css_file.read_bytes()
            expected = contract_data.get("asset_sha256")
            payload["frontend"] = {"spec": contract_data, "css": css_bytes.decode("utf-8"),
                                   "verified": bool(expected and hashlib.sha256(css_bytes).hexdigest() == expected)}
            active = read(folder / "run-state.json").get("status") in ("running", "paused", "starting")
            areas = ("workspace", "final-project", "deliverables") if active else ("deliverables", "final-project", "workspace")
            for area in areas:
                applied = folder / area / "styles.css"
                if regular(applied):
                    actual = hashlib.sha256(applied.read_bytes()).hexdigest()
                    payload["frontend"].update(applied_sha256=actual, applied_matches=actual == expected,
                                               applied_path=area + "/styles.css")
                    break
    except (OSError, UnicodeError):
        payload["frontend_warning"] = "本次样式资产无法读取，请核对原始文件。"
    payload["desktop_tests"] = desktop_report(folder)
    payload["documents"] = {k: markdown(folder / name) for k, name in DOCUMENTS.items()}
    payload["stage_files"] = {
        s["key"]: read(folder / s["state_file"]) for s in contract(root).get("stages", [])
    }
    payload["events"] = lines(folder / "events.jsonl")
    payload["regression_cases"] = lines(folder / "regression/cases.jsonl")
    payload["run_folder"] = folder.relative_to(root / "outputs").as_posix()
    payload["has_archive"] = regular(folder / "deliverables.zip") and bool(
        payload["delivery"].get("zip_sha256") and payload["delivery"].get("passed") is True)
    payload.pop("stages", None)  # legacy derived statuses


def archive(root: Path, folder: Path) -> dict:
    data = {k: read(folder / name) for k, name in BASE.items()}
    attach(data, root, folder)
    passed = data["pipeline"].get("passed")
    data.update(
        id=folder.name,
        output_dir=folder.relative_to(root.parent).as_posix(),
        spec_data=data["intake"],
        status=("done" if passed is True else "failed" if passed is False
                else data["state"].get("status", "unknown")),
        mode=data["state"].get("mode"),
        test_stage=data["stage_files"].get("test", {}),
        decisions=lines(folder / "review-decisions.jsonl"),
        task_results={p.stem: read(p) for p in (folder / "task-results").glob("*.json")
                      if regular(p)},
        final_files=sorted(p.name for p in (folder / "final-project").glob("*")
                           if regular(p) and not p.name.startswith(".")),
    )
    data["web_pipeline"] = (data["test"].get("protocol", {}).get("product_kind") == "web"
                            or "index.html" in data["final_files"])
    return data
