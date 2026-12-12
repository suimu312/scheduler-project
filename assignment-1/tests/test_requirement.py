# -*- coding: utf-8 -*-
"""需求规格的结构校验与溯源标注。

这两条是「作业1 第 5 步：把收敛方案固化成可评审的需求基线」的底线：
验收能判定，原始需求不悄悄丢。
"""

import unittest

import _support  # noqa: F401  - 把 src/ 放进 import 路径
import requirement


def _spec(acceptance):
    return {
        "spec_id": "REQ-001",
        "title": "实验室设备借用",
        "requirements": [{
            "id": "R1",
            "title": "借用登记",
            "ears": "WHEN 借用人提交登记, THE SYSTEM SHALL 记录借用人与设备",
            "priority": "must",
            "source": "设备能登记",
            "acceptance": acceptance,
        }],
        "constraints": [],
        "non_goals": [],
        "open_items": [],
    }


CFG = {"min_requirements": 1}


def _blockers(findings):
    return [f for f in findings if f["severity"] == "blocker"]


class AcceptanceJudgeableTest(unittest.TestCase):
    def test_three_segment_acceptance_passes(self):
        spec = _spec(["GIVEN 一张已登记的表 WHEN 提交登记并填写必填项 THEN 返回唯一编号"])
        self.assertEqual(_blockers(requirement.validate_requirement(spec, CFG)), [])

    def test_chinese_segments_pass(self):
        spec = _spec(["给定 已登记的设备 当 提交借用申请 则 返回借用编号"])
        self.assertEqual(_blockers(requirement.validate_requirement(spec, CFG)), [])

    def test_missing_then_is_blocked(self):
        spec = _spec(["GIVEN 已登记 WHEN 提交借用申请，系统应保存"])
        messages = [f["message"] for f in _blockers(requirement.validate_requirement(spec, CFG))]
        self.assertTrue(any("GIVEN/WHEN/THEN" in m for m in messages), messages)

    def test_backreference_is_blocked(self):
        for text in ("GIVEN 提交 WHEN 操作 THEN 该需求描述的行为发生",
                     "GIVEN 提交 WHEN 导出 THEN 结果符合预期"):
            spec = _spec([text])
            messages = [f["message"] for f in _blockers(requirement.validate_requirement(spec, CFG))]
            self.assertTrue(any("回指" in m for m in messages), f"{text} → {messages}")

    def test_tautology_word_is_blocked(self):
        spec = _spec(["GIVEN 功能已实现 WHEN 走主路径 THEN 功能正常"])
        self.assertGreaterEqual(len(_blockers(requirement.validate_requirement(spec, CFG))), 1)


class TraceabilityTest(unittest.TestCase):
    def test_each_line_lands_or_null(self):
        spec = _spec(["GIVEN 一张已登记的表 WHEN 提交登记 THEN 返回唯一编号"])
        spec["non_goals"] = ["导出统计报表"]
        raw = {"raw_requirements": ["设备能登记借用", "能导出统计报表", "老板觉得界面要好看"]}
        trace = requirement.trace_requirements(spec, raw)
        self.assertEqual(len(trace), 3)
        landed = {row["line"]: row["landed_on"] for row in trace}
        self.assertEqual(landed["设备能登记借用"], "R1")
        self.assertEqual(landed["能导出统计报表"], "non_goals[0]")
        self.assertIsNone(landed["老板觉得界面要好看"])

    def test_markdown_shows_uncovered(self):
        spec = _spec(["GIVEN 一张已登记的表 WHEN 提交登记 THEN 返回唯一编号"])
        raw = {"raw_requirements": ["设备能登记借用", "老板觉得界面要好看"]}
        md = requirement.to_markdown(spec, requirement.trace_requirements(spec, raw))
        self.assertIn("原始需求溯源", md)
        self.assertIn("未落地", md)

    def test_markdown_without_trace_still_works(self):
        md = requirement.to_markdown(_spec(["GIVEN x WHEN y THEN z"]))
        self.assertNotIn("原始需求溯源", md)


if __name__ == "__main__":
    unittest.main()
