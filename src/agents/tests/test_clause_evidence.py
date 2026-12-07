import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.agents.core import AgentError, _check_response, _material_view, load_config, render_prompt
from src.agents.evidence import run_package, verify_package
from src.agents.examples.fixture import ScriptedModel, make_context
from src.agents.rounds_contract import build_round


class NoConflictModel(ScriptedModel):
    """离线回归：四种独立理由共同引用实际安全约束，不生成冲突。"""
    claims = {
        "A1": ("AGAINST", "交付范围须包含身份保障，推迟强制安全要求会使一期交付承诺不完整。"),
        "A2": ("AGAINST", "学生必须在受保护的身份下联系卖方，不能先暴露联系方式再补救用户风险。"),
        "A3": ("AGAINST", "统一认证是接口前置契约，延后会造成依赖倒置和重复集成，技术路径不可取。"),
        "A4": ("AGAINST", "未登录拒绝与越权拦截需要在发布前验证，否则负向测试缺口无法获得验收签署。"),
    }

    def __call__(self, request, timeout=120):
        out = super().__call__(request, timeout)
        if request["step"] == "statement":
            out.update(stance="reject", clause_refs=["design_spec:CON-001"])
            out["source_refs"].append("material_catalog:SPEC-CON-001")
        elif request["step"] == "vote":
            out["ballot"] = "AGAINST"
        return out


class ClauseEvidenceTest(unittest.TestCase):
    def test_public_clauses_preserve_text_and_private_boundaries(self):
        ctx = make_context()
        before = copy.deepcopy(ctx)
        for aid in ("A1", "A2", "A3", "A4"):
            user = json.loads(render_prompt(aid, "statement", ctx)["user"])
            materials = {m["source_ref"]: m for m in user["visible_materials"]}
            self.assertEqual(materials["material_catalog:SPEC-CON-001"]["text"],
                             ctx["artifacts"]["design_spec"]["data"]["constraints"][0]["description"])
            self.assertIn("design_spec:CON-001", user["allowed_clause_refs"])
            if aid != "A4":
                self.assertNotIn("material_catalog:MAT-005", materials)
        self.assertEqual(ctx, before)

    def test_missing_text_is_not_synthesized_and_reserved_id_cannot_shadow(self):
        ctx = make_context()
        del ctx["artifacts"]["design_spec"]["data"]["constraints"][0]["description"]
        user = json.loads(render_prompt("A1", "statement", ctx)["user"])
        self.assertNotIn("material_catalog:SPEC-CON-001", user["allowed_source_refs"])
        ctx = make_context()
        ctx["artifacts"]["material_catalog"]["data"]["items"].append({
            "source_ref": "material_catalog:SPEC-CON-001", "category": "spec",
            "text": "替换后的伪造条款", "source_refs": ["design_spec:CON-001"]})
        with self.assertRaises(AgentError):
            render_prompt("A1", "statement", ctx)

    def test_clause_must_be_backed_by_actually_cited_visible_material(self):
        ctx = make_context()
        visible, exclusive = _material_view(ctx, "A1", load_config())
        value = {"position": "AGAINST", "claim": "安全不能延后", "stance": "reject",
                 "source_refs": ["material_catalog:MAT-001"], "clause_refs": ["design_spec:CON-001"]}
        with self.assertRaises(AgentError):  # 整份 SPEC 引用不能自动展开
            _check_response(value, "A1", "statement", visible, exclusive)
        value["source_refs"].append("material_catalog:SPEC-CON-001")
        self.assertEqual(_check_response(value, "A1", "statement", visible, exclusive)["clause_refs"],
                         ["design_spec:CON-001"])
        for bad in (["design_spec:CON-999"], ["design_spec:SPEC-001"], ["design_spec:CON-001"] * 2):
            value["clause_refs"] = bad
            with self.assertRaises(AgentError):
                _check_response(value, "A1", "statement", visible, exclusive)
        value["clause_refs"] = ["design_spec:CON-001"]
        value["source_refs"] = ["material_catalog:MAT-005"]  # A4 私有材料
        with self.assertRaises(AgentError):
            _check_response(value, "A1", "statement", visible, exclusive)

    def test_selected_clauses_are_not_all_private_material_topics(self):
        sample = make_context()
        statement = {"agent_id": "A1", "position": "AGAINST",
                     "source_refs": ["material_catalog:MAT-002", "material_catalog:SPEC-CON-001"],
                     "clause_refs": ["design_spec:CON-001"]}
        minutes = {"round": 1, "statements": [statement]}
        self.assertEqual(build_round(minutes, {}, sample["artifacts"])["statements"][0]["clauses"], ["CON-001"])
        statement["clause_refs"] = []
        self.assertEqual(build_round(minutes, {}, sample["artifacts"])["statements"][0]["clauses"], [])
        statement["clause_refs"] = ["design_spec:CON-999"]
        with self.assertRaises(ValueError):
            build_round(minutes, {}, sample["artifacts"])
        del statement["clause_refs"]
        statement["source_refs"] = ["material_catalog:MAT-001"]
        self.assertEqual(build_round(minutes, {}, sample["artifacts"])["statements"][0]["clauses"], [])

    def test_three_round_no_conflict_package_passes_and_tampered_clauses_fail(self):
        with tempfile.TemporaryDirectory() as output:
            with patch("src.agents.evidence.ScriptedModel", NoConflictModel):
                acceptance = run_package(output, multiround=True)
            self.assertEqual(acceptance["status"], "passed", acceptance["errors"])
            self.assertEqual(acceptance["fixture_attempts"], 24)
            self.assertEqual(verify_package(output), [])
            p = Path(output) / "discussion_minutes.json"
            minutes = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(len(minutes["data"]["rounds"]), 3)
            self.assertEqual(minutes["data"]["convergence"]["decision"]["decision"], "converge")
            self.assertTrue(all(r["conflicts"] == [] for r in minutes["data"]["rounds"]))
            minutes["data"]["rounds"][0]["statements"][0]["clauses"].append("FEA-004")
            p.write_text(json.dumps(minutes, ensure_ascii=False), encoding="utf-8")
            self.assertTrue(any("clause_refs" in e for e in verify_package(output)))

    def test_legacy_single_round_conflict_requirement_is_preserved(self):
        with tempfile.TemporaryDirectory() as output:
            with patch("src.agents.evidence.ScriptedModel", NoConflictModel):
                acceptance = run_package(output, multiround=False)
            self.assertTrue(any("无冲突" in e for e in acceptance["errors"]))
