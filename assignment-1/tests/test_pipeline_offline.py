# -*- coding: utf-8 -*-
"""端到端（离线）：从空 outputs/ 一条命令跑到设计规格，顺带验产物结构与确定性。"""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

import _support  # noqa: F401
from _support import SRC

import config as config_mod
import offline
import pipeline
from events import STAGES, EventLog

ASSIGNMENT = SRC.parent
SAMPLES = ASSIGNMENT / "samples" / "inputs"
EVENT_KEYS = {"ts", "stage", "actor", "action", "result", "model_called", "mode"}
CONTRACT_KEYS = {"spec_id", "title", "goal", "requirements", "tasks", "acceptance"}


def run_offline(sample: str, out_dir: pathlib.Path, stop_at: str = "", **overrides):
    cfg = config_mod.load_config(None, dict({"run_mode": "offline"}, **overrides))
    out_dir.mkdir(parents=True, exist_ok=True)
    events = EventLog(out_dir / "events.jsonl", run_id="test-run",
                      mode="offline", model="offline-rule-engine", fresh=True)
    planner = offline.build(cfg)
    summary = pipeline.run(str(SAMPLES / sample), str(out_dir), cfg, planner, None,
                           events, quiet=True, stop_at=stop_at)
    return summary, out_dir


class OfflinePipelineTest(unittest.TestCase):
    def test_lab_sample_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "outputs"
            summary, out = run_offline("lab-equipment.json", out)
            for name in ("design-spec.json", "design-spec.trace.json", "design-spec.md",
                         "requirement-spec.json", "requirement-spec.md",
                         "discussion-history.json", "review-report.json",
                         "run-summary.json", "events.jsonl"):
                self.assertTrue((out / name).exists(), f"缺产物 {name}")

            contract = json.loads((out / "design-spec.json").read_text(encoding="utf-8"))
            self.assertEqual(set(contract), CONTRACT_KEYS)
            for task in contract["tasks"]:
                self.assertEqual(set(task), {"task_id", "name", "depends_on", "description"})

            self.assertEqual(summary["mode"], "offline")
            self.assertEqual(summary["convergence"]["status"], "converged")
            self.assertGreaterEqual(summary["design"]["tasks"], 4)
            self.assertEqual(summary["design"]["coverage"], summary["design"]["coverage_total"])
            self.assertIn(summary["review"]["verdict"], ("passed", "passed_with_warnings"))

    def test_second_sample_also_converges(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary, out = run_offline("club-signup.json", pathlib.Path(tmp) / "outputs")
            self.assertEqual(summary["convergence"]["status"], "converged")
            self.assertGreaterEqual(summary["requirement"]["count"], 3)
            self.assertEqual(summary["design"]["coverage"], summary["design"]["coverage_total"])

    def test_events_have_required_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            _summary, out = run_offline("lab-equipment.json", pathlib.Path(tmp) / "outputs")
            lines = (out / "events.jsonl").read_text(encoding="utf-8").strip().splitlines()
            self.assertGreater(len(lines), 5)
            stages = set()
            for line in lines:
                event = json.loads(line)
                self.assertTrue(EVENT_KEYS <= set(event), f"事件缺字段：{EVENT_KEYS - set(event)}")
                self.assertFalse(event["model_called"], "离线模式不许声称调了模型")
                self.assertEqual(event["mode"], "offline")
                stages.add(event["stage"])
            # 阶段名对齐 am-workflow 的 phase key：只差 execution / delivery（作业2 的活）
            self.assertTrue({"idea", "proposal", "discussion", "requirement",
                             "design", "tasks", "review"} <= stages)
            self.assertLessEqual(stages, set(STAGES))

    def test_same_input_gives_same_design(self):
        """确定性：离线规则引擎不随机，两次跑出的任务与需求编号应完全一致。"""
        with tempfile.TemporaryDirectory() as tmp:
            d1 = pathlib.Path(tmp) / "a"
            d2 = pathlib.Path(tmp) / "b"
            run_offline("lab-equipment.json", d1)
            run_offline("lab-equipment.json", d2)
            c1 = json.loads((d1 / "design-spec.json").read_text(encoding="utf-8"))
            c2 = json.loads((d2 / "design-spec.json").read_text(encoding="utf-8"))
            self.assertEqual(c1["spec_id"], c2["spec_id"])
            self.assertEqual([t["task_id"] for t in c1["tasks"]],
                             [t["task_id"] for t in c2["tasks"]])
            self.assertEqual(c1["requirements"], c2["requirements"])

    def test_high_threshold_forces_multi_round_or_unconverged(self):
        """把阈值抬到 0.99，规则引擎第二轮也到不了 → 必须如实标 unconverged，不许假装收敛。"""
        with tempfile.TemporaryDirectory() as tmp:
            summary, out = run_offline("lab-equipment.json", pathlib.Path(tmp) / "outputs",
                                       consistency_threshold=0.99, max_rounds=3)
            self.assertEqual(summary["convergence"]["status"], "unconverged")
            self.assertEqual(summary["convergence"]["rounds_used"], 3)
            # 分歧可能已经谈完（账本关闭）但分数不达标，这种情况要写进未决项交人
            req = json.loads((out / "requirement-spec.json").read_text(encoding="utf-8"))
            self.assertTrue(req["open_items"])
            self.assertIn("未收敛", req["open_items"][0])
            # 但只能报「阈值没到」，不能把上一轮就一致放弃的提议翻出来当未决：
            # 那种条目长这样「XXX（功能点，只有 S2 支持）」，答辩时一问就露。
            bogus = [x for x in req["open_items"] if "只有 S" in str(x)]
            self.assertEqual(bogus, [], f"报了假分歧：{bogus}")
            hist = json.loads((out / "discussion-history.json").read_text(encoding="utf-8"))
            self.assertEqual(hist["rounds"][-1]["open_disputes"], [])
            # 账本同一份文件里不能混用两套编号（D1 与 M1 并存）
            ids = [d["id"] for d in hist["ledger"]]
            self.assertEqual([i for i in ids if i.startswith("M")], [])

    def test_missing_input_reports_clearly(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(pipeline.PipelineError):
                pipeline.load_input(pathlib.Path(tmp) / "nope.json")


class GateAndArtifactTest(unittest.TestCase):
    """门记录与工件版本化：产物齐不齐、状态对不对、挂起能不能停在该停的地方。"""

    def test_full_run_produces_gates_and_artifacts(self):
        import artifacts as artifacts_mod
        with tempfile.TemporaryDirectory() as tmp:
            summary, out = run_offline("lab-equipment.json", pathlib.Path(tmp) / "o")
            for name in ("gates.json", "gates.md"):
                self.assertTrue((out / name).exists(), f"缺产物 {name}")

            doc = json.loads((out / "gates.json").read_text(encoding="utf-8"))
            self.assertEqual(doc["summary"]["total"], 4)
            self.assertEqual(doc["summary"]["approved"], 4)
            self.assertIsNone(doc["stopped_at"])
            self.assertEqual([g["id"] for g in doc["gates"]],
                             list(__import__("gates").GATE_IDS))
            # 每道门的话都必须带程序事实，不能只有一句「通过」
            for gate in doc["gates"]:
                self.assertTrue(gate["facts"], gate["id"])
                self.assertTrue(gate["note"], gate["id"])

            index = json.loads((out / "artifacts" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(set(index["kinds"]), set(artifacts_mod.KINDS))
            self.assertEqual(index["kinds"]["requirement"]["inputs"],
                             ["proposal.v1", "discussion.v1"])
            for kind in artifacts_mod.KINDS:
                body = (out / "artifacts" / f"{kind}.md").read_text(encoding="utf-8")
                meta = artifacts_mod.parse_front_matter(body)
                self.assertEqual(meta["kind"], kind)
                self.assertEqual(meta["version"], "1")
            self.assertEqual(summary["status"], "finished")
            self.assertEqual(summary["gates"]["total"], 4)
            self.assertEqual(set(summary["artifact_chain"]), set(artifacts_mod.KINDS))

    def test_stop_at_design_halts_before_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary, out = run_offline("lab-equipment.json", pathlib.Path(tmp) / "o",
                                       stop_at="gate_design")
            self.assertEqual(summary["status"], "waiting_human")
            self.assertEqual(summary["stopped_at"], "gate_design")
            # 设计产物在，评审产物不在：停的位置就是这条线
            self.assertTrue((out / "design-spec.json").exists())
            self.assertFalse((out / "review-report.json").exists())
            self.assertFalse((out / "artifacts" / "review.md").exists())

            doc = json.loads((out / "gates.json").read_text(encoding="utf-8"))
            self.assertEqual(len(doc["gates"]), 3)
            self.assertTrue(doc["gates"][-1]["stopped"])
            self.assertEqual(doc["gates"][-1]["status"], "open")
            self.assertIn("按 --stop-at 挂起", doc["gates"][-1]["note"])

    def test_rerun_same_dir_bumps_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "o"
            run_offline("lab-equipment.json", out)
            run_offline("lab-equipment.json", out)
            self.assertTrue((out / "artifacts" / "design.v1.md").exists())
            self.assertTrue((out / "artifacts" / "design.v2.md").exists())
            old = (out / "artifacts" / "design.v1.md").read_text(encoding="utf-8")
            self.assertIn("status: superseded", old)
            index = json.loads((out / "artifacts" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["kinds"]["design"]["version"], 2)


if __name__ == "__main__":
    unittest.main()
