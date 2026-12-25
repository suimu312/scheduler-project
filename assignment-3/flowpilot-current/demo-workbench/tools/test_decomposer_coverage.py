"""Regressions for preserving complete imported plans during online decomposition."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
from contracts import TaskEnvelope  # noqa: E402
from decompose_extended import decompose_extended  # noqa: E402
from decomposer import decompose, decompose_detail, spec_prompt_summary, validate_tasks, task_count_limit  # noqa: E402


class FakeClient:
    mode = "live"

    def __init__(self, result):
        self.result = result
        self.prompts = []

    def call(self, prompt, **kwargs):
        self.prompts.append(prompt)
        return type("Response", (), {"called": True, "text": self.result})()


def imported_spec():
    # The repeated review appendix previously pushed the last tasks beyond [:9000].
    appendix = "\n\n【人工确认优先规则】\n人工决定优先于旧描述，未采纳项不得新增。\n"
    appendix += "[DECISION-GLOBAL] 采用（全局）：保留原文件，测试与说明文档均需覆盖异常行为。\n" * 20
    tasks = [
        {"task_id": f"T{i}", "name": f"实现功能{i}", "description": f"R{min(i, 7)} 实现独立业务功能{i}。" + appendix,
         "depends_on": [f"T{i - 1}"] if i > 1 else []}
        for i in range(1, 9)
    ]
    tasks += [
        {"task_id": "T9", "name": "全流程测试与验收用例集", "description": "编写自动化测试，覆盖全部业务验收。" + appendix + "\n[DECISION-TEST] 采用（适用 T9）：分别注入三种写入错误。", "depends_on": ["T8"]},
        {"task_id": "T10", "name": "交付说明与运行指引", "description": "编写交付说明与启动命令。" + appendix, "depends_on": ["T9"]},
    ]
    return {"spec_id": "S", "title": "本地应用", "goal": "实现全部功能。" + appendix,
            "requirements": [f"R{i} 实现独立业务功能{i}。" for i in range(1, 8)], "tasks": tasks,
            "acceptance": [f"业务行为{i}满足约定，异常时保持原状态。" for i in range(1, 10)]}


def functional_only(spec):
    return [TaskEnvelope(f"T{i}", "dev", f"实现功能{i}", outputs=[f"module_{i}.py"], spec_ref=f"R{i}")
            for i in range(1, 8)]


class DecomposerCoverageTest(unittest.TestCase):
    def test_large_plan_and_structural_guards(self):
        spec = {'spec_id': 'LARGE', 'requirements': [f'R{i} 功能{i}' for i in range(1, 28)]}
        tasks = [TaskEnvelope(f'T{i}', 'dev', f'实现功能{i}', outputs=[f'module_{i}.py'],
                              spec_ref=f'R{i}') for i in range(1, 28)]
        self.assertEqual(task_count_limit(spec), 54)
        self.assertEqual(validate_tasks(tasks, spec), [])
        tasks[0].depends_on = ['T2']
        tasks[1].depends_on = ['T1']
        self.assertTrue(any('成环' in error for error in validate_tasks(tasks, spec)))
        tasks[0].depends_on = ['MISSING']
        self.assertTrue(any('依赖不存在' in error for error in validate_tasks(tasks, spec)))
        tasks[1].outputs = tasks[0].outputs[:]
        self.assertTrue(any('同一产出文件' in error for error in validate_tasks(tasks, spec)))

    def test_limit_uses_spec_not_generated_task_count(self):
        spec = {'requirements': ['R1 小功能']}
        self.assertEqual(task_count_limit(spec), 15)
        tasks = [TaskEnvelope(f'T{i}', 'dev', '实现', outputs=[f'm{i}.py'], spec_ref='R1')
                 for i in range(1, 28)]
        self.assertTrue(any('超出范围' in error for error in validate_tasks(tasks, spec)))
        spec['tasks'] = [{'task_id': f'T{i}'} for i in range(1, 28)]
        self.assertEqual(task_count_limit(spec), 28)

    def test_summary_keeps_last_tasks_acceptance_and_unique_decisions(self):
        spec = imported_spec()
        original = copy.deepcopy(spec)
        summary = spec_prompt_summary(spec)
        self.assertEqual(spec, original)
        self.assertEqual(len(summary["tasks"]), 10)
        self.assertEqual(summary["tasks"][-1]["name"], "交付说明与运行指引")
        self.assertEqual(summary["tasks"][-2]["depends_on"], ["T8"])
        self.assertEqual(summary["acceptance"], spec["acceptance"])
        self.assertNotIn("【人工确认优先规则】", summary["tasks"][0]["description"])
        decisions = "\n".join(summary["human_confirmation_rules"])
        self.assertIn("[DECISION-TEST]", decisions)
        self.assertEqual(decisions.count("[DECISION-GLOBAL]"), 1)
        self.assertEqual(summary, json.loads(json.dumps(summary, ensure_ascii=False)))

    def test_prompt_is_valid_complete_json_and_repair_keeps_context(self):
        spec = imported_spec()
        client = FakeClient("not json")
        decompose_detail(spec, mode="live", client=client)
        self.assertEqual(len(client.prompts), 2)
        initial = json.loads(client.prompts[0].split("设计规格：\n", 1)[1])
        self.assertEqual(len(initial["tasks"]), 10)
        self.assertEqual(initial["acceptance"], spec["acceptance"])
        self.assertIn("全流程测试与验收用例集", client.prompts[1])
        self.assertIn(spec["acceptance"][-1], client.prompts[1])
        self.assertIn("[DECISION-TEST]", client.prompts[1])

    def test_full_requirement_coverage_cannot_drop_original_test_and_delivery(self):
        spec = imported_spec()
        errors = validate_tasks(functional_only(spec), spec)
        self.assertTrue(any("T9 未被覆盖" in error for error in errors), errors)
        self.assertTrue(any("T10 未被覆盖" in error for error in errors), errors)

    def test_claimed_source_ids_cannot_turn_development_into_test_and_docs(self):
        spec = imported_spec()
        tasks = functional_only(spec)
        tasks[-1].inputs["source_task_ids"] = ["T7", "T8", "T9", "T10"]
        errors = validate_tasks(tasks, spec)
        self.assertTrue(any("T9 的 test 职责" in error for error in errors), errors)
        self.assertTrue(any("T10 的 documentation 职责" in error for error in errors), errors)

    def test_extended_live_fallback_preserves_plan_roles_and_all_acceptance(self):
        spec = imported_spec()
        response = json.dumps({"tasks": [task.to_dict() for task in functional_only(spec)]}, ensure_ascii=False)
        client = FakeClient(response)
        tasks = decompose_extended(spec, mode="live", client=client)
        by_id = {task.task_id: task for task in tasks}
        self.assertTrue(set(item["task_id"] for item in spec["tasks"]) <= set(by_id))
        self.assertEqual(by_id["T1"].role, "dev")
        self.assertEqual(by_id["T9"].role, "qa")
        self.assertEqual(by_id["T9"].acceptance, spec["acceptance"])
        self.assertEqual(by_id["T10"].role, "reviewer")
        self.assertIn("README.md", by_id["T10"].outputs)
        self.assertEqual(by_id["T10"].depends_on, ["T9"])
        self.assertEqual(validate_tasks(tasks, spec), [])
        self.assertIn("T9 未被覆盖", client.prompts[1])

    def test_imported_plan_without_refs_maps_to_existing_requirements(self):
        spec = imported_spec()
        for task in spec["tasks"]:
            task["description"] = task["description"].replace("R", "功能", 1)
        tasks = decompose(spec)
        self.assertTrue(all(task.spec_ref in {f"R{i}" for i in range(1, 8)} for task in tasks))
        self.assertEqual(validate_tasks(tasks, spec), [])

    def test_declared_output_cannot_be_discarded(self):
        spec = imported_spec()
        spec["tasks"][0]["outputs"] = ["storage.py"]
        tasks = decompose(spec)
        tasks[0].outputs = ["replacement.py"]
        self.assertTrue(any("storage.py" in error for error in validate_tasks(tasks, spec)))

    def test_requirement_test_role_requires_discoverable_test_file(self):
        spec = {"requirements": ["R1 编写自动化测试"], "tasks": []}
        task = TaskEnvelope("T1", "qa", "编写测试", outputs=["checks.py"], spec_ref="R1")
        self.assertTrue(any("test 职责" in error for error in validate_tasks([task], spec)))

    def test_inferred_readme_with_test_command_stays_documentation(self):
        spec = {"requirements": ["R1 实现 wordcount.py", "R2 编写自动化测试 test_wordcount.py",
                                  "R3 编写使用说明 README.md，包含测试命令"]}
        tasks = decompose_extended(spec)
        self.assertEqual(tasks[0].outputs, ["wordcount.py"])
        self.assertEqual(tasks[1].role, "test-engineer")
        self.assertEqual(tasks[2].role, "reviewer")
        self.assertEqual(tasks[2].outputs, ["README.md"])

    def test_explicit_plan_can_exceed_twice_the_number_of_requirements(self):
        spec = imported_spec()
        spec["requirements"] = ["R1 实现全部功能"]
        for task in spec["tasks"]:
            task["spec_ref"] = "R1"
        self.assertEqual(len(decompose_extended(spec)), 10)


if __name__ == "__main__":
    unittest.main()

