# -*- coding: utf-8 -*-
"""提示词结构化：想法 → 结构化简报 → 讨论输入。"""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

import _support  # noqa: F401
from _support import SRC

import config as config_mod
import events as events_mod
import offline
import pipeline
import prompt_structuring

SAMPLES = SRC.parent / "samples" / "inputs"


class OfflineBriefTest(unittest.TestCase):
    def test_capabilities_cover_the_input_lines(self):
        """目录命中的能力项用标准名；没命中的走通用兜底，但都必须在简报里。"""
        raw_input = {"title": "实验室设备借用", "raw_requirements": [
            "设备借走谁借的要能登记", "想查询哪台设备现在是空闲的", "到期超期要能提醒"]}
        brief = prompt_structuring.offline_brief(raw_input)
        names = [item["name"] for item in brief["capabilities"]]
        self.assertIn("借用登记", names)
        self.assertIn("设备空闲查询", names)
        self.assertIn("超期提醒", names)
        self.assertEqual(brief["capability_count"], 3)

    def test_constraint_lines_are_not_capabilities(self):
        """「电脑太老、别搞复杂」是约束，不是能力项。"""
        raw_input = {"title": "设备借用", "raw_requirements": [
            "设备借走要能登记", "不过那台电脑太老了，别搞太复杂，能跑起来就行"]}
        brief = prompt_structuring.offline_brief(raw_input)
        names = [item["name"] for item in brief["capabilities"]]
        self.assertNotIn("不过实验室那台电脑太老了", names)
        self.assertTrue(any("太老" in item for item in brief["constraints"]))

    def test_ambiguous_lines_become_questions(self):
        raw_input = {"title": "催还", "raw_requirements": [
            "超期的能不能自动提醒一下，老是拖着不还"]}
        brief = prompt_structuring.offline_brief(raw_input)
        self.assertTrue(brief["ambiguities"])
        self.assertTrue(brief["questions"])

    def test_structured_prompt_has_fixed_shape(self):
        brief = prompt_structuring.offline_brief(
            {"title": "点单", "raw_requirements": ["顾客扫码点单"]})
        prompt = brief["structured_prompt"]
        for marker in ("【项目】", "【能力项】", "【约束】", "【口径不明】"):
            self.assertIn(marker, prompt)

    def test_brief_is_deterministic(self):
        raw_input = {"title": "点单", "raw_requirements": ["顾客扫码点单", "后厨看新订单"]}
        first = prompt_structuring.offline_brief(raw_input)
        second = prompt_structuring.offline_brief(raw_input)
        self.assertEqual(first["brief_id"], second["brief_id"])
        self.assertEqual(first["structured_prompt"], second["structured_prompt"])


class NormalizeTest(unittest.TestCase):
    def test_missing_fields_are_filled_not_crashed(self):
        brief = prompt_structuring.normalize_brief({}, {"title": "空", "raw_requirements": []})
        self.assertEqual(brief["capabilities"], [])
        self.assertEqual(brief["brief_id"].startswith("PROMPT-"), True)
        self.assertTrue(brief["structured_prompt"])

    def test_capability_ids_are_sequential(self):
        brief = prompt_structuring.normalize_brief(
            {"capabilities": [{"name": "登记"}, {"name": "查询"}]},
            {"title": "x", "raw_requirements": []})
        self.assertEqual([c["id"] for c in brief["capabilities"]], ["C1", "C2"])


class PipelineWiringTest(unittest.TestCase):
    def _run(self, out_dir):
        cfg = config_mod.load_config(None, {"run_mode": "offline"})
        events = events_mod.EventLog(out_dir / "events.jsonl", run_id="test",
                                     mode="offline", model="offline-rule-engine", fresh=True)
        planner = offline.build(cfg)
        return pipeline.run(str(SAMPLES / "lab-equipment.json"), str(out_dir), cfg,
                            planner, None, events, quiet=True)

    def test_prompt_artifacts_are_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp)
            summary = self._run(out)
            self.assertTrue((out / "prompt-spec.json").exists())
            self.assertTrue((out / "prompt-spec.md").exists())
            brief = json.loads((out / "prompt-spec.json").read_text(encoding="utf-8"))
            self.assertTrue(brief["capabilities"])
            self.assertEqual(summary["prompt"]["brief_id"], brief["brief_id"])

    def test_frontend_artifacts_are_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp)
            self._run(out)
            for name in ("frontend-spec.json", "frontend-spec.md", "frontend-style.css"):
                self.assertTrue((out / name).exists(), name)
            contract = json.loads((out / "frontend-spec.json").read_text(encoding="utf-8"))
            self.assertEqual(contract["id"], "glassmorphism-v1")

    def test_design_spec_carries_the_frontend_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp)
            self._run(out)
            trace = json.loads((out / "design-spec.trace.json").read_text(encoding="utf-8"))
            self.assertIn("frontend", trace)
            self.assertEqual(trace["frontend"]["id"], "glassmorphism-v1")
            markdown = (out / "design-spec.md").read_text(encoding="utf-8")
            self.assertIn("前端样式契约", markdown)

    def test_contract_version_keeps_six_fields(self):
        """六字段是作业2 的冻结点，前端契约只能进 trace，不能进契约版。"""
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp)
            self._run(out)
            contract = json.loads((out / "design-spec.json").read_text(encoding="utf-8"))
            self.assertEqual(set(contract), {"spec_id", "title", "goal", "requirements",
                                             "tasks", "acceptance"})

    def test_design_has_a_ui_task_bound_to_the_design_system(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp)
            self._run(out)
            trace = json.loads((out / "design-spec.trace.json").read_text(encoding="utf-8"))
            ui = [t for t in trace["tasks"] if t.get("module") == "ui"]
            self.assertEqual(len(ui), 1)
            self.assertIn("--accent", ui[0]["description"])
            self.assertTrue(ui[0]["requirement_refs"])

    def test_events_record_the_structuring_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp)
            self._run(out)
            lines = (out / "events.jsonl").read_text(encoding="utf-8").strip().splitlines()
            actions = [json.loads(line)["action"] for line in lines]
            self.assertIn("提示词结构化", actions)


if __name__ == "__main__":
    unittest.main()
