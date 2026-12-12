# -*- coding: utf-8 -*-
"""渲染降级：缺字段不抛异常；该有的表格还在。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401

import render


class RenderTest(unittest.TestCase):
    def test_missing_fields_do_not_raise(self):
        # 一半字段缺失，trace 直接给 None —— 页面/CLI 都不该因为展示数据失败。
        req_spec = {
            "title": "半截需求",
            "requirements": [{"title": "只有标题"}, {}],
            "constraints": ["约束"],
        }
        design_spec = {
            "title": "半截设计",
            "tasks": [{"name": "没有编号"}, {}, "不是字典"],
        }
        self.assertIsInstance(render.render_requirement(req_spec, None), str)
        self.assertIsInstance(render.render_requirement({}, [{"line": "一条需求"}]), str)
        self.assertIsInstance(render.render_design(design_spec, None), str)
        self.assertIsInstance(render.render_design(None, {"requirements": [{"id": "R1"}]}), str)

    def test_markdown_keeps_trace_and_task_tables(self):
        req_spec = {
            "title": "示例", "spec_id": "REQ-1", "status": "ready",
            "goal": "目标", "background": "来源",
            "requirements": [
                {"id": "R1", "title": "需求一", "priority": "must",
                 "ears": "WHEN 条件 THE SYSTEM SHALL 动作", "acceptance": ["GIVEN a WHEN b THEN c"],
                 "source": "原始需求"}
            ],
        }
        trace = [{"line": "能登记|借用", "landed_on": "R1", "score": 0.8, "by": "字面重叠"}]
        req_md = render.render_requirement(req_spec, trace)
        self.assertIn("## 原始需求溯源", req_md)
        self.assertIn("| 原始需求 | 落到 | 得分 | 依据 |", req_md)
        self.assertIn("| 能登记／借用 | `R1`", req_md)

        design_spec = {
            "title": "示例", "spec_id": "SPEC-1", "requirement_id": "REQ-1",
            "goal": "目标",
            "tasks": [{"task_id": "T1", "name": "实现", "depends_on": [],
                       "requirement_refs": ["R1"], "verification": "pytest",
                       "effort": "M", "description": "做法", "acceptance": ["验收"]}],
            "acceptance": ["整体验收"],
        }
        design_md = render.render_design(design_spec, req_spec)
        self.assertIn("| 任务 | 名称 | 模块 | 依赖 | 承接需求 | 验证方式 | 工作量 |", design_md)
        self.assertIn("| T1 | 实现 |", design_md)
        self.assertIn("| R1 | 需求一 |", design_md)


if __name__ == "__main__":
    unittest.main()
