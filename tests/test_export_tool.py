# -*- coding: utf-8 -*-
"""导出脚本 tools/export_results.py 的入库口径单测（E｜门1 证据入库）。

这块以前是硬编码 DEMO-WX 的一次性脚本，REAL/REALD 这类演示机上跑出来的运行
只能靠手 copy，于是 `examples/results/REAL/` 至今缺 manifest.json 与 spans.jsonl。
改成可传参 + 可导入之后，四条用例锁住三件事：

1. `--from-run` 导入已有运行：产物、events/state/config/spans 都要原样进来，
   manifest 记下 files 列表，产物数取自实际文件而不是参数；
2. 缺件如实记录：源目录没有 spans.jsonl 时写进 missing_files，**不补假文件**
   （缺 spans 说明那次运行早于观测埋点，这是事实，不是要修的错误）；
3. 快照不留本机绝对路径：config 里的 run_root 与三个 ref 字段要换成通用相对路径；
4. 不带参数时行为不变：run_id 仍默认 DEMO-WX、provider 仍默认 mock，
   不会因为加了参数而把默认导出目标改掉。

运行：python -m unittest tests.test_export_tool -v
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_SPEC = importlib.util.spec_from_file_location("export_results_under_test", ROOT / "tools" / "export_results.py")
assert _SPEC and _SPEC.loader
exporter = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(exporter)


def _make_run(root: Path, *, with_spans: bool = True) -> Path:
    """造一个最小运行目录：1 份产物 + 元数据。"""
    run = root / "RUNX"
    (run / "artifacts").mkdir(parents=True)
    (run / "artifacts" / "schedule.json").write_text(
        json.dumps({"data": {"total_days": 3.0}}, ensure_ascii=False), encoding="utf-8"
    )
    (run / "events.jsonl").write_text('{"event_id": "EVT-00001", "event_type": "stage.enter"}\n', encoding="utf-8")
    (run / "state.json").write_text(
        json.dumps({"run_id": "RUNX", "status": "frozen", "baseline_ref": "baseline:v1.0"}), encoding="utf-8"
    )
    (run / "config.json").write_text(
        json.dumps(
            {
                "run_root": str(root / "runs"),
                "flow_ref": str(root / "src" / "scheduler" / "flow.yaml"),
                "gate_ref": str(root / "src" / "scheduler" / "gate_rule.yaml"),
                "agent_ref": str(root / "src" / "agents" / "agent_config.yaml"),
            }
        ),
        encoding="utf-8",
    )
    if with_spans:
        (run / "spans.jsonl").write_text('{"span_id": "S1", "kind": "stage"}\n', encoding="utf-8")
    return run


class ImportExistingRun(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.out = self.root / "out"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_copies_whole_run_and_lists_files(self) -> None:
        src = _make_run(self.root)
        code = exporter.main(
            ["--from-run", str(src), "--run-id", "RUNX", "--export-root", str(self.out)]
        )
        self.assertEqual(code, 0)

        dst = self.out / "RUNX"
        self.assertTrue((dst / "artifacts" / "schedule.json").exists())
        for name in ("events.jsonl", "state.json", "config.json", "spans.jsonl"):
            self.assertTrue((dst / name).exists(), f"{name} 应被原样复制")

        manifest = json.loads((dst / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["run_id"], "RUNX")
        self.assertEqual(manifest["artifact_count"], 1)
        self.assertEqual(manifest["artifacts"], ["schedule"])
        self.assertEqual(manifest["status"], "frozen")
        self.assertEqual(manifest["baseline_ref"], "baseline:v1.0")
        self.assertIn("spans.jsonl", manifest["files"])
        self.assertNotIn("missing_files", manifest)

    def test_missing_spans_is_recorded_not_faked(self) -> None:
        src = _make_run(self.root, with_spans=False)
        exporter.main(["--from-run", str(src), "--run-id", "RUNX", "--export-root", str(self.out)])

        dst = self.out / "RUNX"
        self.assertFalse((dst / "spans.jsonl").exists(), "缺件不能补假文件")
        manifest = json.loads((dst / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["missing_files"], ["spans.jsonl"])

    def test_absolute_paths_are_sanitized(self) -> None:
        src = _make_run(self.root)
        exporter.main(["--from-run", str(src), "--run-id", "RUNX", "--export-root", str(self.out)])

        cfg = json.loads((self.out / "RUNX" / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["run_root"], "runs")
        self.assertEqual(cfg["flow_ref"], "src/scheduler/flow.yaml")
        self.assertEqual(cfg["gate_ref"], "src/scheduler/gate_rule.yaml")
        self.assertEqual(cfg["agent_ref"], "src/agents/agent_config.yaml")

        state = json.loads((self.out / "RUNX" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["artifacts_index"], {"schedule": "artifacts/schedule.json"})

    def test_missing_run_dir_fails_loudly(self) -> None:
        with self.assertRaises(SystemExit):
            exporter.main(
                ["--from-run", str(self.root / "NOPE"), "--run-id", "RUNX", "--export-root", str(self.out)]
            )


class DefaultsUnchanged(unittest.TestCase):
    def test_defaults_still_target_demo_wx_mock(self) -> None:
        args = exporter.build_parser().parse_args([])
        self.assertEqual(args.run_id, "DEMO-WX")
        self.assertEqual(args.provider, "mock")
        self.assertIsNone(args.from_run)
        self.assertEqual(Path(args.export_root).name, "results")


if __name__ == "__main__":
    unittest.main()
