"""把一条运行固化进 examples/results（W1 验收口径）。

两种用法：

1) 重跑 mock 全链路 happy flow 并导出（默认行为，等价于老脚本）：
       python tools/export_results.py
       python tools/export_results.py --run-id DEMO-W6

2) 把**已有的运行目录**（例如演示机上跑出来的真模型运行）导入 examples/results，
   不重跑、不改数据，只做复制 + 绝对路径脱敏 + 补 manifest.json：
       python tools/export_results.py --from-run runs/REALD --run-id REALD
       python tools/export_results.py --from-run runs/REALD --run-id REALD --source "real ark 调用（P1→P7）"

克隆仓库后不用跑任何命令，`examples/results/<run_id>/artifacts/` 下就能数出
15 个阶段产物 JSON；events.jsonl / spans.jsonl / state.json / config.json 作为
运行元数据一并入库，供复盘与探针核对。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from src.scheduler.context import RunConfig, now_iso  # noqa: E402
from src.scheduler.statemachine import Runtime  # noqa: E402

SCHEDULER_DIR = REPO_ROOT / "src" / "scheduler"
DEFAULT_SPEC = REPO_ROOT / "examples" / "design_spec_wechat.json"
DEFAULT_RUN_ID = "DEMO-WX"
DEFAULT_STAGE_ROOT = REPO_ROOT / "runs" / "_export"
DEFAULT_EXPORT_ROOT = REPO_ROOT / "examples" / "results"

# 快照里要脱敏的路径字段：config.json 里的键 → 入库后的通用相对路径
PATH_FIELDS = {
    "flow_ref": "src/scheduler/flow.yaml",
    "gate_ref": "src/scheduler/gate_rule.yaml",
    "agent_ref": "src/agents/agent_config.yaml",
}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="export_results.py",
        description="把一条运行固化进 examples/results（默认重跑 mock happy flow）",
    )
    p.add_argument("--run-id", default=DEFAULT_RUN_ID, help=f"入库目录名，默认 {DEFAULT_RUN_ID}")
    p.add_argument(
        "--from-run",
        default=None,
        help="已有运行目录（如 runs/REALD）；给了就只导入、不重跑",
    )
    p.add_argument("--provider", default="mock", help="重跑时的 provider，默认 mock")
    p.add_argument("--design-spec", default=str(DEFAULT_SPEC), help="设计规格文件，默认 examples/design_spec_wechat.json")
    p.add_argument("--stage-root", default=str(DEFAULT_STAGE_ROOT), help="重跑时的临时运行根，默认 runs/_export")
    p.add_argument("--export-root", default=str(DEFAULT_EXPORT_ROOT), help="入库根目录，默认 examples/results")
    p.add_argument("--source", default=None, help="manifest.json 里的 source 说明或覆盖")
    return p


def rerun_mock(run_id: str, provider: str, spec_path: Path, stage_root: Path, idea_text: str | None) -> dict[str, Any]:
    """重跑一遍并把阶段冻结的结果交回；返回 result 字典。"""
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    cfg = RunConfig(
        run_id=run_id,
        idea_text=idea_text
        or f"[design_spec] {spec.get('product_name', '')} {spec.get('goal', '')}".strip(),
        author="demo",
        flow_ref=str(SCHEDULER_DIR / "flow.yaml"),
        gate_ref=str(SCHEDULER_DIR / "gate_rule.yaml"),
        agent_ref=str(REPO_ROOT / "src" / "agents" / "agent_config.yaml"),
        run_root=str(stage_root),
        provider=provider,
    )
    cfg.design_spec = spec

    # 每次导出都从干净状态重跑：不清掉 stage_root/<run_id>，
    # load_or_init 会接着旧 state 续跑，导出结果就带着上一版时间戳和重复事件。
    stage_dir = stage_root / run_id
    if stage_dir.exists():
        shutil.rmtree(stage_dir)

    rt = Runtime.boot(cfg)
    state = rt.load_or_init()
    result = rt.run(state, human_script=[{"action": "sign"}])
    if result["status"] != "frozen":
        raise SystemExit(f"happy flow 未冻结：{result['status']} / {result.get('termination_reason')}")
    return result


def import_run(run_id: str, run_dir: Path) -> dict[str, Any]:
    """从已有运行目录读回状态与终态，用于 manifest 记录。"""
    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    return {
        "status": state.get("status") or state.get("phase") or "unknown",
        "baseline_ref": state.get("baseline_ref") or state.get("baseline"),
    }


def copy_run(run_id: str, src_run: Path, export_root: Path, source_text: str) -> dict[str, Any]:
    """复制运行目录到 examples/results/<run_id>，并补齐 manifest.json / 脱敏路径。"""
    if not src_run.exists():
        raise SystemExit(f"运行目录不存在：{src_run}")
    if not (src_run / "events.jsonl").exists():
        raise SystemExit(f"运行目录里没有 events.jsonl：{src_run}")

    dst = export_root / run_id
    if dst.exists():
        shutil.rmtree(dst)
    (dst / "artifacts").mkdir(parents=True)

    for f in sorted((src_run / "artifacts").glob("*.json")):
        shutil.copy2(f, dst / "artifacts" / f.name)

    copied: list[str] = []
    missing: list[str] = []
    for name in ("events.jsonl", "state.json", "config.json", "spans.jsonl", "manifest.json"):
        p = src_run / name
        if p.exists():
            shutil.copy2(p, dst / name)
            copied.append(name)
        elif name != "manifest.json":
            missing.append(name)

    artifacts = sorted(p.stem for p in (dst / "artifacts").glob("*.json"))

    # 快照不保留本机绝对路径
    cfg_path = dst / "config.json"
    if cfg_path.exists():
        cfg_obj = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg_obj["run_root"] = "runs"
        for ref_key, rel in PATH_FIELDS.items():
            if ref_key in cfg_obj:
                cfg_obj[ref_key] = rel
        cfg_path.write_text(json.dumps(cfg_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    state_path = dst / "state.json"
    if state_path.exists():
        state_obj = json.loads(state_path.read_text(encoding="utf-8"))
        state_obj["artifacts_index"] = {name: f"artifacts/{name}.json" for name in artifacts}
        state_path.write_text(json.dumps(state_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    facts = import_run(run_id, dst)
    manifest = {
        "run_id": run_id,
        "exported_at": now_iso(),
        "source": source_text,
        "status": facts["status"],
        "baseline_ref": facts["baseline_ref"],
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
        "files": copied,
    }
    if missing:
        # 缺什么就写什么，不补、不猜——缺 spans 说明那次运行早于观测埋点
        manifest["missing_files"] = missing
    (dst / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    export_root = Path(args.export_root).resolve()
    run_id = args.run_id

    if args.from_run:
        src = Path(args.from_run)
        if not src.is_absolute():
            src = (REPO_ROOT / src).resolve()
        source_text = args.source or f"导入已有运行 {src.name}（未重跑，数据原样复制）"
        manifest = copy_run(run_id, src, export_root, source_text)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0

    stage_root = Path(args.stage_root).resolve()
    result = rerun_mock(run_id, args.provider, Path(args.design_spec).resolve(), stage_root, None)
    source_text = args.source or "mock happy flow（离线桩，未调真实模型）"
    manifest = copy_run(run_id, stage_root / run_id, export_root, source_text)
    manifest["status"] = result["status"]
    manifest["baseline_ref"] = result.get("baseline_ref")
    (export_root / run_id / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
