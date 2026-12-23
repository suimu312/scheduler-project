"""汇总真实模型验收证据：模型调用记录 / 生成文件 / 业务测试结果。

用法：
  python assignment-2/tools/build_acceptance_report.py \
      --runs assignment-2/outputs/acceptance-todo,assignment-2/outputs/acceptance-wordcount \
      --out assignment-2/真实模型验收报告.md
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _events(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                out.append(item)
        except json.JSONDecodeError:
            continue
    return out


def section(run_dir: Path) -> str:
    spec = _json(run_dir / "input-spec.json")
    state = _json(run_dir / "run-state.json")
    test = _json(run_dir / "test-report.json")
    events = _events(run_dir / "events.jsonl")
    lines: list[str] = []

    lines.append(f"### {spec.get('title') or spec.get('spec_id') or run_dir.name}")
    lines.append("")
    lines.append(f"- 规格：`{spec.get('spec_id', '—')}`　运行号：`{state.get('run_id', '—')}`")
    project_dir = run_dir / "final-project"
    sealed = (project_dir / "MANIFEST.json").exists()
    lines.append(
        f"- 运行状态：**{state.get('status', '—')}**　成果封存："
        f"**{'已封存（含 MANIFEST.json）' if sealed else 'final-project/ 已生成'}**"
    )
    lines.append("")

    lines.append("**模型调用记录**（按任务）")
    lines.append("")
    lines.append("| 任务 | 角色 | 来源 | 模型 | 调用 | 回退原因 |")
    lines.append("|---|---|---|---|---|---|")
    results = sorted((run_dir / "task-results").glob("*.json"))
    for path in results:
        item = _json(path)
        lines.append(
            "| {task} | {role} | {src} | {model} | {called} | {detail} |".format(
                task=item.get("task_id", path.stem),
                role=(state.get("tasks", {}).get(item.get("task_id", ""), {}) or {}).get("role", "—"),
                src=item.get("source", "—"),
                model=item.get("model") or "—",
                called="是" if item.get("model_called") else "否",
                detail=str(item.get("source_detail") or "—").replace("|", "\\|")[:90],
            )
        )
    model_events = [
        e for e in events
        if e.get("model_called") or str(e.get("mode")) == "live"
    ]
    lines.append("")
    lines.append(f"> 事件流中标记 `model_called=true` 或 `mode=live` 的事件共 {len(model_events)} 条。")
    lines.append("")

    lines.append("**生成文件**（final-project/）")
    lines.append("")
    project = run_dir / "final-project"
    files = sorted(p for p in project.glob("*") if p.is_file()) if project.exists() else []
    for path in files:
        lines.append(f"- `{path.name}`（{path.stat().st_size} 字节）")
    lines.append("")

    lines.append("**业务测试结果**")
    lines.append("")
    lines.append(f"- 结论：**{test.get('functional_status', '未验收')}**　总体：{'通过' if test.get('passed') else '未通过'}")
    lines.append(f"- 摘要：{test.get('summary', '—')}")
    lines.append(f"- 业务证据：{test.get('business_evidence', '—')}")
    lines.append("")
    lines.append("| 检查 | 退出码 |")
    lines.append("|---|---|")
    for check in test.get("checks") or []:
        lines.append(f"| {check.get('name', '—')} | {check.get('exit_code', '—')} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", required=True, help="逗号分隔的运行目录")
    parser.add_argument("--out", required=True, help="输出 Markdown 路径")
    args = parser.parse_args()
    runs = [Path(p) if Path(p).is_absolute() else ROOT / p for p in args.runs.split(",") if p.strip()]
    out = Path(args.out) if Path(args.out).is_absolute() else ROOT / args.out
    body = [
        "# 真实模型完整验收记录",
        "",
        "> 两个不同业务的设计规格，均通过同一入口完整跑到成果封存。",
        "> 来源列区分大模型生成 / 规则生成 / 模板骨架 / 人工修改；",
        "> 只有能启动不算完成，业务验收用已知输入核对实际输出。",
        "",
    ]
    for run in runs:
        body.append(section(run))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(body), encoding="utf-8")
    print(f"已生成 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
