# -*- coding: utf-8 -*-
"""设计规格的结构校验：环、缺依赖、覆盖、契约字段。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401
from _support import make_solution  # noqa: F401

import config as config_mod
import design


def cfg_with(**overrides):
    return config_mod.load_config(None, dict({"run_mode": "offline"}, **overrides))


def make_requirement(n: int = 3):
    return {
        "spec_id": "REQ-T",
        "title": "测试项目",
        "goal": "做一个测试系统",
        "requirements": [
            {"id": f"R{i}", "title": f"需求{i}", "ears": f"WHEN 条件{i}, THE SYSTEM SHALL 做事{i}",
             "priority": "must", "acceptance": [f"GIVEN 前置 WHEN 动作 THEN 结果{i}"], "source": ""}
            for i in range(1, n + 1)
        ],
        "constraints": ["优先最小可用版本"],
        "non_goals": [],
    }


def make_design(tasks):
    return {"spec_id": "SPEC-T", "title": "测试项目", "goal": "做一个测试系统",
            "tasks": tasks, "acceptance": ["整体验收"]}


def task(tid, deps=(), refs=("R1",), kind="code", verification="pytest", acceptance=("验收",)):
    return {"task_id": tid, "name": f"任务{tid}", "depends_on": list(deps),
            "description": "描述", "module": kind, "kind": kind,
            "requirement_refs": list(refs), "acceptance": list(acceptance),
            "verification": verification, "effort": "M"}


class DesignValidationTest(unittest.TestCase):
    def setUp(self):
        self.cfg = cfg_with(min_tasks=2, max_tasks=8)
        self.req = make_requirement(3)

    def test_clean_design_has_no_findings(self):
        spec = make_design([
            task("T1", refs=("R1",)),
            task("T2", deps=("T1",), refs=("R2", "R3")),
            task("T3", deps=("T2",), refs=(), kind="test"),
        ])
        self.assertEqual(design.validate_design(spec, self.req, self.cfg), [])

    def test_object_requirements_need_unique_id_and_acceptance(self):
        """作业2 S1 口径：对象格式需求缺 id/验收、编号重复都要在作业1 先拦下。"""
        spec = make_design([task("T1", refs=("R1",))])
        spec["requirements"] = [
            {"id": "R1", "text": "需求一", "priority": "must", "acceptance": ["GIVEN a WHEN b THEN c"]},
            {"id": "R1", "text": "需求二", "priority": "must", "acceptance": []},
            {"id": "", "text": "需求三", "priority": "must", "acceptance": ["GIVEN a WHEN b THEN d"]},
        ]
        codes = {f["code"] for f in design.validate_design(spec, self.req, self.cfg)}
        self.assertIn("E-REQ-ID", codes)
        self.assertIn("E-REQ-NO-ID", codes)
        self.assertIn("E-REQ-NO-ACCEPT", codes)

    def test_legacy_string_requirements_still_pass(self):
        """历史字符串格式放行，不改旧记录的复核结果。"""
        spec = make_design([task("T1", refs=("R1",))])
        spec["requirements"] = ["R1 WHEN a, THE SYSTEM SHALL b"]
        codes = {f["code"] for f in design.validate_design(spec, self.req, self.cfg)}
        self.assertNotIn("E-REQ-FORMAT", codes)
        self.assertNotIn("E-REQ-NO-ID", codes)

    def test_cycle_is_blocker(self):
        spec = make_design([
            task("T1", deps=("T2",)),
            task("T2", deps=("T1",)),
            task("T3", kind="test"),
        ])
        codes = [f["code"] for f in design.validate_design(spec, self.req, self.cfg)]
        self.assertIn("E-CYCLE", codes)

    def test_missing_dependency_is_blocker(self):
        spec = make_design([task("T1", deps=("T9",)), task("T2", kind="test")])
        findings = design.validate_design(spec, self.req, self.cfg)
        self.assertIn("E-DEP-MISSING", [f["code"] for f in findings])

    def test_uncovered_requirement_is_blocker(self):
        spec = make_design([
            task("T1", refs=("R1",)),
            task("T2", deps=("T1",), refs=("R2",)),
            task("T3", deps=("T2",), refs=(), kind="test"),
        ])
        findings = [f for f in design.validate_design(spec, self.req, self.cfg)
                    if f["code"] == "E-COVERAGE"]
        self.assertTrue(findings)
        self.assertIn("R3", findings[0]["target"])

    def test_missing_verification_and_acceptance_flagged(self):
        spec = make_design([
            task("T1", verification="", acceptance=()),
            task("T2", deps=("T1",), refs=("R2", "R3"), kind="test"),
        ])
        codes = [f["code"] for f in design.validate_design(spec, self.req, self.cfg)]
        self.assertIn("E-NO-ACCEPT", codes)
        self.assertIn("E-NO-VERIFY", codes)

    def test_no_test_task_flagged(self):
        spec = make_design([task("T1", refs=("R1", "R2", "R3"))])
        codes = [f["code"] for f in design.validate_design(spec, self.req, self.cfg)]
        self.assertIn("E-NO-TEST", codes)

    def test_scope_creep_task_flagged(self):
        """范围外任务（没挂需求、又不是测试/交付、也没人依赖）要被点名。"""
        spec = make_design([
            task("T1", refs=("R1",)),
            task("T2", deps=("T1",), refs=("R2", "R3")),
            task("T3", deps=("T2",), refs=(), kind="code"),   # 安全日志之类的加戏
            task("T4", deps=("T3",), refs=(), kind="test"),
        ])
        findings = design.validate_design(spec, self.req, self.cfg)
        self.assertIn("E-TASK-ORPHAN", [f["code"] for f in findings])
        orphan = [f for f in findings if f["code"] == "E-TASK-ORPHAN"][0]
        self.assertEqual(orphan["target"], "T3")
        self.assertEqual(orphan["severity"], "major")

    def test_infrastructure_task_without_refs_is_fine(self):
        """存储层这种「没有前置、别人都依赖它」的根任务不挂需求也不算加戏。"""
        spec = make_design([
            task("T1", refs=()),
            task("T2", deps=("T1",), refs=("R1",)),
            task("T3", deps=("T2",), refs=("R2", "R3")),
            task("T4", deps=("T1", "T2", "T3"), refs=(), kind="test"),
        ])
        codes = [f["code"] for f in design.validate_design(spec, self.req, self.cfg)]
        self.assertNotIn("E-TASK-ORPHAN", codes)


class GraphTest(unittest.TestCase):
    def test_topological_waves(self):
        tasks = [
            task("T1"),
            task("T2", deps=("T1",)),
            task("T3", deps=("T1",)),
            task("T4", deps=("T2", "T3")),
        ]
        waves, order = design.topological_waves(tasks)
        self.assertEqual(waves[0], ["T1"])
        self.assertEqual(waves[1], ["T2", "T3"])
        self.assertEqual(waves[2], ["T4"])
        self.assertEqual(len(order), 4)

    def test_cycle_raises_with_path(self):
        tasks = [task("T1", deps=("T2",)), task("T2", deps=("T1",))]
        with self.assertRaises(ValueError) as ctx:
            design.topological_waves(tasks)
        self.assertIn("环", str(ctx.exception))

    def test_critical_path_prefers_heavier_chain(self):
        tasks = [task("T1"), task("T2", deps=("T1",)), task("T3", deps=("T1",))]
        tasks[1]["effort"], tasks[2]["effort"] = "L", "S"
        path, points = design.critical_path(tasks)
        self.assertEqual(path, ["T1", "T2"])
        self.assertEqual(points, 2 + 3)


class ContractTest(unittest.TestCase):
    def test_contract_keeps_only_agreed_fields(self):
        spec = make_design([task("T1", refs=("R1",)), task("T2", deps=("T1",), kind="test")])
        spec["requirements"] = ["R1 WHEN x, THE SYSTEM SHALL y"]
        requirement = {"requirements": [{
            "id": "R1", "ears": "WHEN x, THE SYSTEM SHALL y", "priority": "must",
            "acceptance": ["GIVEN x WHEN y THEN z"],
        }]}
        contract = design.to_contract(spec, requirement)
        self.assertEqual(set(contract), {"spec_id", "title", "goal", "requirements",
                                         "tasks", "acceptance"})
        for item in contract["tasks"]:
            self.assertEqual(set(item), {"task_id", "name", "depends_on", "description"})

    def test_contract_requirements_follow_a_side_template(self):
        """作业2 S1 模板：requirements 是对象数组，id/text/priority/acceptance 齐全。"""
        spec = make_design([task("T1", refs=("R1",))])
        requirement = {"requirements": [
            {"id": "R1", "ears": "WHEN 借书, THE SYSTEM SHALL 登记", "priority": "must",
             "acceptance": ["GIVEN 登录 WHEN 借书 THEN 记录"]},
            {"id": "R2", "ears": "WHEN 还书, THE SYSTEM SHALL 更新", "priority": "should",
             "acceptance": []},
        ]}
        contract = design.to_contract(spec, requirement)
        self.assertEqual(len(contract["requirements"]), 2)
        first = contract["requirements"][0]
        self.assertEqual(set(first), {"id", "text", "priority", "acceptance"})
        self.assertEqual(first["id"], "R1")
        self.assertEqual(first["text"], "WHEN 借书, THE SYSTEM SHALL 登记")
        self.assertEqual(first["acceptance"], ["GIVEN 登录 WHEN 借书 THEN 记录"])
        self.assertEqual(contract["requirements"][1]["priority"], "should")
        self.assertIsInstance(contract["acceptance"], list)

    def test_contract_requirements_survive_review_rounds(self):
        """评审改的是 tasks，需求对象数组不应被评审结果改写。"""
        spec = make_design([task("T1", refs=("R1",))])
        requirement = {"requirements": [{
            "id": "R1", "ears": "WHEN x, THE SYSTEM SHALL y", "priority": "must",
            "acceptance": ["GIVEN x WHEN y THEN z"],
        }]}
        before = design.to_contract(spec, requirement)["requirements"]
        spec["tasks"][0]["description"] = "评审后补的描述"
        after = design.to_contract(spec, requirement)["requirements"]
        self.assertEqual(before, after)

    def test_contract_rejects_duplicate_requirement_id(self):
        """编号重复会让作业2 溯源失效，作业1 这边直接拦下。"""
        spec = make_design([task("T1", refs=("R1",))])
        requirement = {"requirements": [
            {"id": "R1", "ears": "WHEN a, THE SYSTEM SHALL b", "priority": "must", "acceptance": []},
            {"id": "R1", "ears": "WHEN c, THE SYSTEM SHALL d", "priority": "must", "acceptance": []},
        ]}
        with self.assertRaises(ValueError):
            design.to_contract(spec, requirement)

    def test_contract_rejects_requirement_without_id(self):
        spec = make_design([task("T1", refs=("R1",))])
        requirement = {"requirements": [
            {"id": "", "ears": "WHEN a, THE SYSTEM SHALL b", "priority": "must", "acceptance": []},
        ]}
        with self.assertRaises(ValueError):
            design.to_contract(spec, requirement)


if __name__ == "__main__":
    unittest.main()
