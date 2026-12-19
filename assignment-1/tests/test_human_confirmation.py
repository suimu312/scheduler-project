"""Human decisions change effective specs without faking model/test results."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import unittest

import _support  # noqa: F401
from human_confirmation import ConfirmationError, apply, catalog


def fixture(count: int = 10):
    return {"json": {
        "requirement-spec.json": {
            "spec_id": "REQ-1", "title": "学习清单", "goal": "本地清单",
            "requirements": [{"id": "R1", "ears": "WHEN 添加任务 THE SYSTEM SHALL 保存任务", "acceptance": ["GIVEN 空列表 WHEN 添加任务 THEN 可以读取该任务"]}],
            "constraints": [f"第{i}项采用确定约定" for i in range(count)], "non_goals": [],
            "open_items": [f"D{i} [约束] 第{i}项采用确定约定；支持方 S1；缺失于 S2（第 1 轮提出）" for i in range(count)],
        },
        "design-spec.json": {
            "spec_id": "SPEC-1", "title": "清单设计", "goal": "实现本地清单",
            "requirements": ["R1 WHEN 添加 THEN 保存"],
            "tasks": [{"task_id": "T1", "name": "存储", "depends_on": [], "description": "实现存储"},
                      {"task_id": "T2", "name": "测试", "depends_on": ["T1"], "description": "测试存储"}],
            "acceptance": ["保存后可读取"],
        },
        "design-spec.trace.json": {
            "goal": "实现本地清单", "requirements": ["R1 WHEN 添加 THEN 保存"],
            "tasks": [{"task_id": "T1", "description": "实现存储", "module": "store", "depends_on": [], "requirement_refs": ["R1"]},
                      {"task_id": "T2", "description": "测试存储", "module": "test", "depends_on": ["T1"], "requirement_refs": ["R1"]}],
        },
        "review-report.json": {
            "verdict": "passed_with_warnings", "final_score": 7,
            "rounds": [{"score": 7, "majors": [{"target": "T1", "message": "缺少保存失败提示", "fix": "保存失败应返回明确错误"}], "minors": []}],
            "open_for_human": [{"target": "T1", "message": "缺少保存失败提示", "fix": "保存失败应返回明确错误"}],
        },
        "run-summary.json": {
            "run_id": "base-run", "status": "finished", "mode": "live", "model": "example-model",
            "requirement": {"count": 1, "open_items": count},
            "review": {"verdict": "passed_with_warnings", "score": 7},
            "llm": {"calls": 11, "total_tokens": 120},
        },
        "gates.json": {"gates": [{"id": "gate_review", "status": "approved", "decided_by": "program"}]},
    }, "text": {"original.txt": "untouched"}, "files": ["original.txt"]}


def save(source, decisions, **kw):
    return apply(source, decisions, catalog(source)["version"], revision_id=kw.pop("revision_id", "revision-1"),
                 parent_run_id=kw.pop("parent_run_id", "base-run"), decided_at="2026-12-11T15:00:00+08:00", **kw)


class HumanConfirmationTests(unittest.TestCase):
    def test_catalog_cleans_proposals_and_deduplicates_review(self):
        result = catalog(fixture())
        self.assertEqual(result["counts"]["required"], 10)
        self.assertEqual(result["counts"]["advisory"], 1)
        self.assertEqual(result["items"][0]["proposal"], "第0项采用确定约定")
        self.assertEqual(result["items"][-1]["proposal"], "保存失败应返回明确错误")
        self.assertEqual(result["status"], "draft")

    def test_all_ten_required_resolved_propagates_and_preserves_contract(self):
        source = fixture()
        original = deepcopy(source)
        decisions = [{"id": row["id"], "action": "accept"} for row in catalog(source)["items"] if row["required"]]
        result = save(source, decisions)
        output, state = result["artifacts"]["json"], result["confirmation"]
        self.assertEqual(source, original)
        self.assertEqual(state["status"], "confirmed")
        self.assertEqual(state["counts"]["pending"], 0)
        self.assertEqual(state["counts"]["advisory_pending"], 1)
        self.assertEqual(output["requirement-spec.json"]["open_items"], [])
        contract = output["design-spec.json"]
        self.assertEqual(set(contract), {"spec_id", "title", "goal", "requirements", "tasks", "acceptance"})
        self.assertEqual(len(contract["requirements"]), 1)
        self.assertEqual([r["task_id"] for r in contract["tasks"]], ["T1", "T2"])
        self.assertEqual(contract["tasks"][1]["depends_on"], ["T1"])
        self.assertTrue(all(set(task) == {"task_id", "name", "depends_on", "description"} for task in contract["tasks"]))
        self.assertIn("第9项采用确定约定", contract["goal"])
        self.assertIn("第9项采用确定约定", contract["tasks"][0]["description"])
        self.assertIn("第9项采用确定约定", output["design-spec.trace.json"]["tasks"][0]["description"])
        self.assertEqual(output["run-summary.json"]["status"], "finished")

    def test_partial_save_stays_draft_ids_and_decisions_stable(self):
        source = fixture()
        before = catalog(source)
        result = save(source, [{"id": before["items"][0]["id"], "action": "accept"}])
        output, state = result["artifacts"], result["confirmation"]
        self.assertEqual(state["counts"]["pending"], 9)
        self.assertEqual(state["status"], "draft")
        self.assertEqual(output["json"]["run-summary.json"]["status"], "draft")
        self.assertEqual([r["id"] for r in state["items"]], [r["id"] for r in before["items"]])
        self.assertEqual(len(output["json"]["requirement-spec.json"]["open_items"]), 9)
        next_result = save(output, [{"id": before["items"][1]["id"], "action": "accept"}],
                           revision_id="revision-2", parent_run_id="revision-1")
        self.assertEqual(next_result["confirmation"]["counts"]["pending"], 8)
        self.assertEqual(len(next_result["artifacts"]["json"]["human-decisions.json"]["history"]), 2)

    def test_reject_removes_existing_constraint_and_propagates_not_adopted(self):
        source = fixture(1)
        iid = catalog(source)["items"][0]["id"]
        result = save(source, [{"id": iid, "action": "reject", "note": "本期无需额外约定"}])
        output = result["artifacts"]["json"]
        self.assertNotIn("第0项采用确定约定", output["requirement-spec.json"]["constraints"])
        self.assertIn("不采纳", output["design-spec.json"]["goal"])
        self.assertIn("不据此自动采用相反方案", output["design-spec.json"]["tasks"][0]["description"])

    def test_modify_changes_effective_rule_and_edit_removes_previous_decision(self):
        source = fixture(1)
        iid = catalog(source)["items"][0]["id"]
        first = save(source, [{"id": iid, "action": "modify", "text": "使用原生确认框"}])["artifacts"]
        second = save(first, [{"id": iid, "action": "modify", "text": "使用行内确认按钮"}],
                      revision_id="revision-2", parent_run_id="revision-1")["artifacts"]["json"]
        self.assertIn("使用行内确认按钮", second["design-spec.json"]["goal"])
        self.assertNotIn("使用原生确认框", second["design-spec.json"]["goal"])
        self.assertNotIn("第0项采用确定约定", second["requirement-spec.json"]["constraints"])
        audit = second["human-decisions.json"]
        self.assertEqual(audit["history"][1]["changes"][0]["previous"]["text"], "使用原生确认框")
        self.assertEqual(audit["root_run_id"], "base-run")

    def test_review_accept_adopts_fix_not_diagnostic_and_targets_task(self):
        source = fixture(0)
        item = catalog(source)["items"][0]
        result = save(source, [{"id": item["id"], "action": "accept"}])["artifacts"]["json"]
        self.assertIn("保存失败应返回明确错误", result["design-spec.json"]["tasks"][0]["description"])
        self.assertNotIn("缺少保存失败提示", result["design-spec.json"]["goal"])
        self.assertNotIn("保存失败应返回明确错误", result["design-spec.json"]["tasks"][1]["description"])
        self.assertEqual(result["review-report.json"]["verdict"], "needs_revalidation")

    def test_historical_model_score_is_not_a_new_pass(self):
        source = fixture(1)
        result = save(source, [{"id": catalog(source)["items"][0]["id"], "action": "accept"}])["artifacts"]["json"]
        summary = result["run-summary.json"]
        self.assertEqual(summary["mode"], "manual")
        self.assertEqual(summary["llm"]["calls"], 0)
        self.assertEqual(summary["pre_confirmation"]["llm"]["calls"], 11)
        self.assertEqual(summary["review"]["score_scope"], "pre_confirmation")
        self.assertEqual(summary["review"]["verdict"], "needs_revalidation")
        self.assertEqual(result["review-report.json"]["rounds"][0]["scope"], "pre_confirmation")
        self.assertEqual(result["gates.json"]["gates"][0]["decided_by"], "program")
        self.assertEqual(result["gates.json"]["gates"][-1]["decided_by"], "human")
        self.assertEqual(result["gates.json"]["pre_confirmation"]["gates"][0]["id"], "gate_review")
        self.assertNotIn("gate_review", [row["id"] for row in result["gates.json"]["gates"]])
        self.assertEqual(result["gates.json"]["summary"]["total"], 2)
        self.assertFalse(summary["validation"]["model_review_rerun"])
        self.assertFalse(summary["validation"]["code_tests_rerun"])

    def test_direct_question_cannot_be_silently_accepted_or_rejected(self):
        source = fixture(1)
        source["json"]["requirement-spec.json"]["open_items"] = ["借用时长按实际归还时间还是预计归还时间计算？"]
        item = catalog(source)["items"][0]
        self.assertTrue(item["requires_text"])
        self.assertEqual(item["proposal"], "")
        for row in ({"action": "accept"}, {"action": "reject", "note": "不想选"},
                    {"action": "modify", "text": "按实际还是预计？"}):
            with self.assertRaises(ConfirmationError):
                save(source, [{"id": item["id"], **row}])
        result = save(source, [{"id": item["id"], "action": "modify", "text": "按实际归还时间计算"}])
        self.assertEqual(result["confirmation"]["counts"]["pending"], 0)

    def test_mutually_accepted_constraint_and_non_goal_remain_draft(self):
        source = fixture(2)
        source["json"]["requirement-spec.json"]["open_items"] = [
            "D22 [约束] 数据存储位置固定且对用户可见（说明具体文件路径或存储键名），便于备份；支持方 S3",
            "D41 [非目标] 数据存储位置对用户可见（说明文件路径）：原始需求未提出，用户无需感知；支持方 S1",
        ]
        decisions = [{"id": r["id"], "action": "accept"} for r in catalog(source)["items"] if r["required"]]
        result = save(source, decisions)
        self.assertEqual(result["confirmation"]["counts"]["pending"], 0)
        self.assertEqual(result["confirmation"]["status"], "draft")
        self.assertTrue(result["confirmation"]["conflicts"])
        self.assertEqual(result["artifacts"]["json"]["run-summary.json"]["status"], "draft")

    def test_decorated_question_requires_explicit_answer(self):
        source = fixture(1)
        source["json"]["requirement-spec.json"]["open_items"] = ["D1 [约束] 是否使用浏览器原生确认框？；支持方 S1"]
        item = catalog(source)["items"][0]
        self.assertTrue(item["requires_text"])
        self.assertEqual(item["proposal"], "")
        with self.assertRaises(ConfirmationError):
            save(source, [{"id": item["id"], "action": "accept"}])

    def test_compatible_negative_constraint_and_non_goal_do_not_conflict(self):
        source = fixture(2)
        source["json"]["requirement-spec.json"]["open_items"] = [
            "D1 [约束] 不做短信微信邮件推送功能以简化部署；支持方 S1",
            "D2 [非目标] 不做短信微信邮件推送功能以简化部署；支持方 S2",
        ]
        result = save(source, [{"id": r["id"], "action": "accept"} for r in catalog(source)["items"] if r["required"]])
        self.assertEqual(result["confirmation"]["conflicts"], [])
        self.assertEqual(result["confirmation"]["status"], "confirmed")

    def test_existing_requirement_and_coverage_blockers_prevent_completion(self):
        for broken in ("duplicate", "bad_acceptance", "uncovered"):
            source = fixture(1)
            if broken == "duplicate":
                source["json"]["requirement-spec.json"]["requirements"] *= 2
            elif broken == "bad_acceptance":
                source["json"]["requirement-spec.json"]["requirements"][0]["acceptance"] = ["保存后可读取"]
            else:
                for task in source["json"]["design-spec.trace.json"]["tasks"]:
                    task["requirement_refs"] = []
            result = save(source, [{"id": catalog(source)["items"][0]["id"], "action": "accept"}])
            self.assertEqual(result["confirmation"]["status"], "draft", broken)
            self.assertTrue(result["confirmation"]["blockers"], broken)
            self.assertEqual(result["validation"]["structural"], "failed", broken)
            self.assertEqual(result["artifacts"]["json"]["run-summary.json"]["status"], "draft", broken)

    def test_stale_empty_unknown_duplicate_invalid_noop_rejected(self):
        source = fixture(1)
        cat = catalog(source)
        iid = cat["items"][0]["id"]
        for rows in ([], [{"id": "fake", "action": "accept"}],
                     [{"id": iid, "action": "accept"}, {"id": iid, "action": "reject", "note": "重复"}],
                     [{"id": iid, "action": "modify", "text": " "}],
                     [{"id": iid, "action": "reject"}], [{"id": iid, "action": "auto"}]):
            with self.assertRaises(ConfirmationError):
                save(source, rows)
        with self.assertRaises(ConfirmationError):
            apply(source, [{"id": iid, "action": "accept"}], "stale", revision_id="x", parent_run_id="base")
        first = save(source, [{"id": iid, "action": "accept"}])["artifacts"]
        with self.assertRaises(ConfirmationError):
            save(first, [{"id": iid, "action": "accept"}], revision_id="revision-2")

    def test_invalid_contract_and_dependency_cycle_rejected(self):
        for change in (lambda d: d.update(extra=True),
                       lambda d: d["tasks"][0]["depends_on"].append("T2"),
                       lambda d: d["tasks"][0]["depends_on"].append("T99")):
            source = fixture(1)
            change(source["json"]["design-spec.json"])
            with self.assertRaises(ConfirmationError):
                save(source, [{"id": catalog(source)["items"][0]["id"], "action": "accept"}])

    def test_manual_revision_tampering_changes_version_but_summary_metadata_does_not(self):
        source = fixture(2)
        first = save(source, [{"id": catalog(source)["items"][0]["id"], "action": "accept"}])["artifacts"]
        current = catalog(first)
        first["json"]["run-summary.json"]["started"] = "service-formatted-time"
        first["json"]["run-summary.json"]["source_digest"] = "service-managed-field"
        self.assertEqual(catalog(first)["version"], current["version"])
        first["json"]["design-spec.json"]["goal"] += "外部编辑"
        self.assertNotEqual(catalog(first)["version"], current["version"])
        with self.assertRaises(ConfirmationError):
            apply(first, [{"id": current["items"][1]["id"], "action": "accept"}], current["version"],
                  revision_id="revision-2", parent_run_id="revision-1")

    def test_plain_filename_mapping_supported(self):
        source = fixture(1)["json"]
        result = save(source, [{"id": catalog(source)["items"][0]["id"], "action": "accept"}])
        self.assertIn("human-decisions.json", result["artifacts"])

    def test_real_saved_todo_roundtrip_is_immutable(self):
        run = Path(__file__).resolve().parents[1] / "runs/web/a1-20261211-142411-f992a1"
        if not run.is_dir():
            self.skipTest("real saved example unavailable")
        source = {"json": {p.name: json.loads(p.read_text(encoding="utf-8")) for p in run.glob("*.json")}}
        before = deepcopy(source)
        cat = catalog(source)
        result = save(source, [{"id": r["id"], "action": "accept"} for r in cat["items"] if r["required"]])
        self.assertEqual(source, before)
        self.assertEqual(result["confirmation"]["counts"]["required"], 10)
        self.assertTrue(result["confirmation"]["conflicts"])
        self.assertEqual(result["confirmation"]["status"], "draft")
        self.assertEqual(len(result["artifacts"]["json"]["design-spec.json"]["requirements"]), 6)

    def test_real_saved_todo_can_resolve_visibility_conflict_explicitly(self):
        run = Path(__file__).resolve().parents[1] / "runs/web/a1-20261211-142411-f992a1"
        if not run.is_dir():
            self.skipTest("real saved example unavailable")
        source = {"json": {p.name: json.loads(p.read_text(encoding="utf-8")) for p in run.glob("*.json")}}
        decisions = []
        for item in catalog(source)["items"]:
            if not item["required"]:
                continue
            if item["text"].startswith(("D41 ", "D43 ")):
                decisions.append({"id": item["id"], "action": "reject", "note": "采用D22的约定，在说明中列出存储键名，不承诺浏览器文件路径"})
            else:
                decisions.append({"id": item["id"], "action": "accept"})
        result = save(source, decisions)
        self.assertEqual(result["confirmation"]["status"], "confirmed")
        self.assertEqual(result["confirmation"]["counts"]["pending"], 0)
        self.assertEqual(result["confirmation"]["conflicts"], [])
        self.assertEqual(result["artifacts"]["json"]["run-summary.json"]["status"], "finished")


if __name__ == "__main__":
    unittest.main()
