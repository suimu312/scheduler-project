# -*- coding: utf-8 -*-
"""作业1 唯一入口：零散需求 → 多轮讨论收敛 → 需求规格 → 设计规格 → 评审。

一条命令独立跑通（不依赖作业2/作业3，也不读它们的任何代码）：

    # 真实模型（.env 里配 LLM_API_KEY）
    python assignment-1/src/main.py --input assignment-1/samples/inputs/lab-equipment.json

    # 不联网（规则引擎，产物标 mode=offline；不带 --out 时自动写 runs/offline-<时间>）
    python assignment-1/src/main.py --mode offline

    # 换阈值 / 换轮数，验证「达标提前收敛」和「多轮才收敛」两种路径
    python assignment-1/src/main.py --threshold 0.9
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

SRC_DIR = pathlib.Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config as config_mod  # noqa: E402
import gates as gates_mod  # noqa: E402
import offline  # noqa: E402
import pipeline  # noqa: E402
from events import STAGES, EventLog  # noqa: E402
from llm import LlmClient, LlmError  # noqa: E402

ASSIGNMENT_DIR = SRC_DIR.parent
DEFAULT_INPUT = ASSIGNMENT_DIR / "samples" / "inputs" / "lab-equipment.json"
DEFAULT_OUT = ASSIGNMENT_DIR / "outputs"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="assignment-1",
        description="作业1：零散需求 → 多轮讨论收敛 → 需求规格 → 设计规格 → 评审")
    parser.add_argument("--input", default=str(DEFAULT_INPUT),
                        help="零散需求 JSON（默认 samples/inputs/lab-equipment.json）")
    parser.add_argument("--out", default=None,
                        help="产物目录（默认 live 写 assignment-1/outputs，offline 写 assignment-1/runs/offline-<时间>）")
    parser.add_argument("--config", default=None, help="配置文件，默认 assignment-1/config.json")
    parser.add_argument("--mode", choices=("live", "offline"), default=None,
                        help="live=真实调模型，offline=规则引擎（不联网）")
    parser.add_argument("--threshold", type=float, default=None, help="一致性阈值（覆盖配置）")
    parser.add_argument("--max-rounds", type=int, default=None, help="最大讨论轮数")
    parser.add_argument("--candidates", type=int, default=None, help="每轮候选方案数")
    parser.add_argument("--review-score", type=float, default=None, help="评审通过分数线")
    parser.add_argument("--stop-at", choices=gates_mod.GATE_IDS, default=None,
                        metavar="GATE",
                        help="跑到指定人工门就挂起，等人确认后重跑（默认全自动，门只记档）")
    parser.add_argument("--keep-events", action="store_true",
                        help="保留已有 events.jsonl 追加写（默认本次运行重新开始）")
    parser.add_argument("--quiet", action="store_true", help="只输出最终摘要")
    return parser


def resolve_out_dir(raw_out: str | None, mode: str) -> tuple[pathlib.Path, str]:
    """`--out` 没给时该写哪儿：live 写 outputs/，offline 另开 runs/offline-<时间>。

    outputs/ 是入库的那一次真实 live 运行（答辩看的就是它）。以前 --out 默认就是
    outputs/，谁顺手跑一条 `--mode offline` 就把证据覆盖成 offline 产物，且不可逆。
    所以没显式指定时，offline 一律另开目录，不碰 outputs/。
    """
    if raw_out:
        return pathlib.Path(raw_out), ""
    if mode == "live":
        return DEFAULT_OUT, ""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = ASSIGNMENT_DIR / "runs" / f"offline-{stamp}"
    return out, f"offline 且未指定 --out，产物写到 {out}（不动 outputs/ 里的 live 证据）"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    overrides = {
        "consistency_threshold": args.threshold,
        "max_rounds": args.max_rounds,
        "candidate_count": args.candidates,
        "review_pass_score": args.review_score,
    }
    if args.mode:
        overrides["run_mode"] = args.mode

    try:
        cfg = config_mod.load_config(args.config, overrides)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[错误] 读取配置失败：{exc}", file=sys.stderr)
        return 2

    out_dir, out_note = resolve_out_dir(args.out, cfg["run_mode"])
    out_dir.mkdir(parents=True, exist_ok=True)

    title = ""
    try:
        title = pipeline.load_input(args.input)["title"]
    except pipeline.PipelineError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2

    run_id = pipeline.new_run_id(title)
    client = None
    try:
        if cfg["run_mode"] == "live":
            client = LlmClient(cfg)
            import llm_planner
            planner = llm_planner.build(cfg, client)
        else:
            planner = offline.build(cfg)
    except LlmError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2

    events = EventLog(out_dir / "events.jsonl", run_id=run_id,
                      mode=cfg["run_mode"],
                      model=getattr(planner, "model", "offline-rule-engine"),
                      fresh=not args.keep_events)

    if client is not None:
        def hook(info: dict) -> None:
            stage, _, actor = (info.get("tag") or "solution-gen|agent").partition("|")
            events.log(stage if stage in STAGES else "proposal",
                       actor or "agent",
                       "调用模型" if info.get("ok") else "调用模型失败",
                       info.get("detail", ""),
                       model_called=True)
        client.hook = hook

    print("=" * 72)
    print("作业1  零散需求 → 需求规格 → 设计规格")
    print(f"运行编号：{run_id}")
    print(f"参数：{config_mod.describe(cfg)}")
    if out_note:
        print(f"提示：{out_note}")
    print("=" * 72)

    try:
        summary = pipeline.run(args.input, str(out_dir), cfg, planner, client, events,
                               quiet=args.quiet, stop_at=args.stop_at or "")
    except LlmError as exc:
        events.log(events.last_stage, "pipeline", "运行中断", str(exc)[:200], model_called=True)
        print(f"\n[错误] 模型调用失败，运行已中止（已写入 events.jsonl）\n{exc}", file=sys.stderr)
        return 2
    except (pipeline.PipelineError, RuntimeError, ValueError) as exc:
        events.log(events.last_stage, "pipeline", "运行中断", str(exc)[:200], model_called=False)
        print(f"\n[错误] {exc}", file=sys.stderr)
        return 2

    print("=" * 72)
    if summary.get("status") == "waiting_human":
        where = summary.get("stopped_at")
        gate = next((g for g in gates_mod.GATES if g["id"] == where), {})
        print(f"结论：在「{gate.get('name', where)}」处挂起（--stop-at），等人确认")
        print(f"      已产出的工件与门记录在 {out_dir}，确认后重跑即可继续")
        print("=" * 72)
        return 0
    print(f"结论：收敛={summary['convergence']['status']}，"
          f"需求 {summary['requirement']['count']} 条，"
          f"设计 {summary['design']['tasks']} 个任务、覆盖 "
          f"{summary['design']['coverage']}/{summary['design']['coverage_total']}，"
          f"评审={summary['review']['verdict']}（{summary['review']['score']}）")
    if summary["review"]["verdict"] == "needs_human":
        print("注意：评审未通过，design-spec.json 已产出但需人工介入后才可交付作业2")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
