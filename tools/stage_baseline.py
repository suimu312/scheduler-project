"""阶段停留基线（OBS-02 的离线取样器，D 分工交付物）。

判定式在 `src/observability/signals.py:stage_dwell`，是纯函数——只读一份事件流。
基线不能由它自己从磁盘翻历史，否则同一个 run 换台机器判出两个结论。
所以取样单独放在这里：扫历史 run 算出每个阶段的 P50 / P95，人工抄进 signals.yaml，
判定式只认抄好的那份。基线是一次性事实，不是运行期计算。

用法（仓库根目录）：
    python tools/stage_baseline.py                       # 扫 runs/ + examples/results/
    python tools/stage_baseline.py --root runs           # 只扫一个根
    python tools/stage_baseline.py --json out.json       # 同时存成 JSON
    python tools/stage_baseline.py --yaml-snippet        # 打印可直接粘进 signals.yaml 的片段

输出三块：逐阶段样本表、可用性判定、YAML 片段。
可用性判定是这道工序的重点——样本不够或分位数退化成 0 时，
这条基线就不能拿来判"超时"，得如实说不算。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from observability import signals as sig  # noqa: E402

DEFAULT_ROOTS = ("runs", "examples/results")


def _read_events(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def collect(roots: list[Path]) -> tuple[dict[str, list[float]], list[str], dict[str, int]]:
    """把多个根目录下所有 run 的停留时长合到一张表里。

    返回 (逐阶段样本, 参与统计的 run 列表, 埋点缺口统计)。
    """
    durations: dict[str, list[float]] = {}
    runs: list[str] = []
    defects = {"orphan_exits": 0, "unclosed": 0}

    for root in roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("events.jsonl")):
            events = _read_events(path)
            if not events:
                continue
            stats = sig.stage_durations(events)
            if not stats["durations"]:
                continue
            runs.append(str(path.parent.relative_to(REPO_ROOT)) if path.is_relative_to(REPO_ROOT) else str(path.parent))
            for stage, samples in stats["durations"].items():
                durations.setdefault(stage, []).extend(samples)
            defects["orphan_exits"] += stats["orphan_exits"]
            defects["unclosed"] += stats["unclosed"]

    return durations, runs, defects


def summarise(durations: dict[str, list[float]]) -> dict[str, dict]:
    """逐阶段给 n / 非零样本 / P50 / P95 / 可不可用。

    `usable` 为 False 的原因写进 `reason`——答辩时被问"为什么这条没生效"，
    要能直接念出原因，而不是说"数据还不够"。
    """
    out: dict[str, dict] = {}
    for stage in sorted(durations):
        samples = durations[stage]
        nonzero = [s for s in samples if s > 0]
        p50 = sig.percentile(samples, 0.5)
        p95 = sig.percentile(samples, 0.95)
        reason = ""

        if len(samples) < sig.MIN_BASELINE_SAMPLES:
            usable = False
            reason = f"样本 {len(samples)} 个，少于门槛 {sig.MIN_BASELINE_SAMPLES}"
        elif p95 is None or p95 <= 0:
            usable = False
            reason = "p95 退化为 0：所有样本落在同一毫秒，乘系数还是 0，判不出超时"
        else:
            values = {round(v, 3) for v in samples}
            if len(values) <= 2:
                usable = False
                reason = (
                    f"样本只取到 {sorted(values)} 这几个值（历史 run 是旧秒级时间戳口径，"
                    "运行又都在同一秒内结束），分位数没有分辨力"
                )
            else:
                usable = True

        out[stage] = {
            "samples": len(samples),
            "nonzero": len(nonzero),
            "p50_ms": round(p50, 1) if p50 is not None else None,
            "p95_ms": round(p95, 1) if p95 is not None else None,
            "max_ms": round(max(samples), 1) if samples else None,
            "distinct": sorted({round(v, 1) for v in samples}),
            "usable": usable,
            "reason": reason,
        }
    return out


def yaml_snippet(table: dict[str, dict]) -> str:
    """生成能直接粘进 signals.yaml OBS-02 的 baseline 段。"""
    lines = ["    baseline:", "      source: \"runs/*/events.jsonl + examples/results/*/events.jsonl\""]
    lines.append("      factor: 2              # 超时 = dwell > 2 × p95")
    lines.append(f"      min_samples: {sig.MIN_BASELINE_SAMPLES}")
    lines.append(f"      fallback_ceiling_ms: {sig.FALLBACK_DWELL_CEILING_MS}   # 无可用基线时的兜底上限（10 分钟）")
    lines.append("      per_stage:")
    for stage, row in table.items():
        flag = "usable" if row["usable"] else "unusable"
        note = f"  # {row['reason']}" if row["reason"] else ""
        lines.append(
            f"        {stage}: {{samples: {row['samples']}, p50_ms: {row['p50_ms']}, "
            f"p95_ms: {row['p95_ms']}, status: {flag}}}{note}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="阶段停留基线取样（OBS-02）")
    parser.add_argument("--root", action="append", default=None, help="扫描根，可重复；默认 runs 与 examples/results")
    parser.add_argument("--json", default=None, help="把结果另存为 JSON")
    parser.add_argument("--yaml-snippet", action="store_true", help="打印可粘贴进 signals.yaml 的片段")
    args = parser.parse_args(argv)

    roots = [REPO_ROOT / r for r in (args.root or DEFAULT_ROOTS)]
    durations, runs, defects = collect(roots)
    if not durations:
        print("没有扫到任何成对的 stage.enter / stage.exit，先确认 --root 指向的目录有没有 events.jsonl")
        return 2

    table = summarise(durations)
    usable = sum(1 for row in table.values() if row["usable"])

    print(f"扫描根：{'、'.join(str(r.relative_to(REPO_ROOT)) for r in roots if r.exists())}")
    print(f"参与统计：{len(runs)} 个 run；埋点缺口：有 exit 无 enter {defects['orphan_exits']} 处、"
          f"有 enter 无 exit {defects['unclosed']} 处")
    print()
    print("| 阶段 | 样本 | 非零 | P50 | P95 | 最大 | 可用 |")
    print("|---|---|---|---|---|---|---|")
    for stage, row in table.items():
        print(
            f"| {stage} | {row['samples']} | {row['nonzero']} | {row['p50_ms']} | {row['p95_ms']} "
            f"| {row['max_ms']} | {'是' if row['usable'] else '否'} |"
        )
    print()
    print(f"汇总：{len(table)} 个阶段，{usable} 个基线可用，{len(table) - usable} 个不可用")

    unusable = {s: r["reason"] for s, r in table.items() if not r["usable"]}
    if unusable:
        print()
        print("不可用原因：")
        for stage, reason in unusable.items():
            print(f"  - {stage}：{reason}")
        print()
        print("结论：OBS-02 的判定式可执行，但真实基线暂时立不住——这一点必须写在汇报里，")
        print("      不能因为代码能跑，就把「按历史 P95 判」当成已兑现。")

    if args.yaml_snippet:
        print()
        print("signals.yaml 片段：")
        print(yaml_snippet(table))

    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {
                    "roots": [str(r.relative_to(REPO_ROOT)) for r in roots if r.exists()],
                    "runs": len(runs),
                    "defects": defects,
                    "stages": table,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\n存档：{out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
