"""Offline regressions for planning only runtimes that delivery can execute."""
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
from decomposer import (  # noqa: E402
    decompose, decompose_detail, prepare_delivery_tasks, validate_tasks,
)
from runtime_contract import (  # noqa: E402
    contract_prompt, local_task_list, output_runtime_errors, runtime_errors,
)


class FakeClient:
    mode = "live"

    def __init__(self, response):
        self.response = response
        self.prompts = []

    def call(self, prompt, **kwargs):
        self.prompts.append(prompt)
        return type("Response", (), {"called": True, "text": self.response})()


def list_spec():
    return {
        "spec_id": "LOCAL-LIST", "title": "本地学习任务清单",
        "goal": "交付本地可执行程序或本地启动单页应用，任务清单默认仅看未完成，删除必须确认。",
        "requirements": ["R1 实现任务清单添加", "R2 实现双向状态切换", "R3 实现仅看未完成与全部筛选",
                         "R4 实现确认删除", "R5 实现全量统计", "R6 实现本地持久化", "R7 实现损坏保护"],
        "tasks": [
            {"task_id": "T1", "name": "存储层", "description": "实现 storage.py，原子写入与读取。", "spec_ref": "R6"},
            {"task_id": "T2", "name": "模型层", "description": "实现 model.py，维护任务与统计。", "spec_ref": "R5", "depends_on": ["T1"]},
            {"task_id": "T3", "name": "添加交互", "description": "实现添加任务模块。", "outputs": ["app.py"], "spec_ref": "R1", "depends_on": ["T2"]},
            {"task_id": "T4", "name": "完成状态", "description": "实现 toggle.py。", "spec_ref": "R2", "depends_on": ["T2"]},
            {"task_id": "T5", "name": "视图过滤", "description": "实现 view.py。", "spec_ref": "R3", "depends_on": ["T2"]},
            {"task_id": "T6", "name": "删除确认", "description": "实现 delete_confirm.py。", "spec_ref": "R4", "depends_on": ["T2"]},
            {"task_id": "T7", "name": "统计展示", "description": "实现 statistics.py。", "spec_ref": "R5", "depends_on": ["T2", "T5"]},
            {"task_id": "T8", "name": "启动加载", "description": "实现 startup.py，损坏文件不覆盖。", "spec_ref": "R7", "depends_on": ["T1", "T2"]},
            {"task_id": "T9", "name": "全流程测试", "description": "编写测试覆盖业务与异常。", "spec_ref": "R1", "depends_on": ["T3", "T4", "T5", "T6", "T7", "T8"]},
            {"task_id": "T10", "name": "交付说明", "description": "编写 README.md 使用说明。", "spec_ref": "R1", "depends_on": ["T9"]},
        ],
        "acceptance": ["变更持久化、删除确认、损坏保留、写失败回滚。"],
    }


class RuntimeContractTest(unittest.TestCase):
    def test_only_exact_richer_task_list_gets_cli_contract(self):
        self.assertTrue(local_task_list(list_spec()))
        self.assertFalse(local_task_list({"title": "本地任务清单", "goal": "添加与删除"}))
        self.assertFalse(local_task_list({"title": "远程任务清单", "goal": "仅看未完成与删除"}))
        for filename in ("todo-cli.json", "todo-cli-full.json", "wordcount-cli.json"):
            spec = json.loads((SRC.parent / "samples" / "design-specs" / filename).read_text(encoding="utf-8"))
            self.assertFalse(local_task_list(spec))
            tasks = decompose_extended(spec)
            self.assertEqual(validate_tasks(tasks, spec), [])
            self.assertFalse(any("app.py" in task.outputs for task in tasks))

    def test_unsupported_explicit_runtime_fails_before_any_model_call(self):
        for runtime in ("JavaScript", "TypeScript", "Node.js", "Java", "Flask", "pytest", "Ruby", "Elixir"):
            for entry in (decompose, decompose_detail, decompose_extended):
                spec = {"requirements": ["R1 实现程序"], "language": runtime}
                client = FakeClient("not called")
                with self.assertRaisesRegex(ValueError, "unsupported runtime"):
                    entry(spec, mode="live", client=client)
                self.assertEqual(client.prompts, [])

    def test_required_source_filename_and_mixed_required_stacks_are_rejected(self):
        self.assertTrue(runtime_errors({"requirements": ["R1 实现 src/app.js"]}))
        self.assertTrue(runtime_errors({"requirements": ["R1 不使用 JavaScript，必须使用 Flask"]}))
        for value in ("不使用 JavaScript 但必须使用 Flask",
                      "No JavaScript but must use Flask"):
            errors = runtime_errors({"goal": value})
            self.assertTrue(errors, value)
            self.assertIn("Flask", errors[0])
            self.assertNotIn("JavaScript", errors[0])
        self.assertTrue(output_runtime_errors(["src/app.js", "test_app.js", "index.html"]))
        self.assertEqual(output_runtime_errors(["app.py", "test_app.py", "README.md", "data.json", "schema.sql",
                                                "README", "r", "c", "docs/guide.md"]), [])

    def test_other_source_languages_cannot_fall_through_as_documents(self):
        for filename in ("src/app.rb", "app.php", "app.c", "run.ps1", "src/my app.js", "APP.RB"):
            self.assertTrue(output_runtime_errors([filename]), filename)
        for filename in ("app.rb", "app.php", "app.c", "run.ps1"):
            self.assertTrue(runtime_errors({"requirements": ["实现 " + filename]}), filename)

    def test_optional_or_explicitly_excluded_stacks_do_not_block_python(self):
        for value in ("不使用 JavaScript 或 Node.js", "无需 Flask", "可选 Python 或 JavaScript",
                      "交付本地可执行程序或本地启动单页应用"):
            self.assertEqual(runtime_errors({"goal": value}), [], value)
        self.assertEqual(runtime_errors({"language": "Python 3", "framework": "none",
                                         "tech_stack": ["Python3 标准库", "JSON", "unittest"]}), [])

    def test_js_model_candidate_is_repaired_then_rules_preserve_real_test_owner(self):
        spec = {"requirements": ["R1 实现业务", "R2 编写自动化测试", "R3 编写使用说明 README.md"]}
        candidate = {"tasks": [
            {"task_id": "T1", "role": "dev", "description": "实现业务", "outputs": ["app.js"], "spec_ref": "R1"},
            {"task_id": "T2", "role": "qa", "description": "编写测试", "outputs": ["test_app.py"], "spec_ref": "R2", "depends_on": ["T1"]},
            {"task_id": "T3", "role": "reviewer", "description": "编写说明", "outputs": ["README.md"], "spec_ref": "R3", "depends_on": ["T2"]},
        ]}
        client = FakeClient(json.dumps(candidate))
        tasks, source = decompose_detail(spec, mode="live", client=client)
        self.assertIn("rule", source)
        self.assertIn("unsupported runtime", client.prompts[1])
        self.assertIn("Python 3 标准库", client.prompts[0])
        self.assertEqual(validate_tasks(tasks, spec), [])
        self.assertTrue(any(task.role == "qa" and "test_t2.py" in task.outputs for task in tasks))
        self.assertFalse(any(name.endswith(".js") for task in tasks for name in task.outputs))

    def test_final_entry_runs_after_all_features_and_before_qa_and_readme(self):
        spec = list_spec()
        original = copy.deepcopy(spec)
        tasks = decompose_extended(spec)
        self.assertEqual(spec, original)
        self.assertEqual(validate_tasks(tasks, spec), [])
        entries = [task for task in tasks if "app.py" in task.outputs]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        by_id = {task.task_id: task for task in tasks}
        self.assertNotEqual(entry.task_id, "T3")
        self.assertEqual(entry.phase, "集成")
        self.assertEqual(set(entry.depends_on), {f"T{i}" for i in range(1, 9)})
        self.assertIn("T3", entry.inputs["source_task_ids"])
        self.assertIn(entry.task_id, by_id["T9"].depends_on)
        self.assertIn(entry.task_id, by_id["T10"].depends_on)
        self.assertIn("T9", by_id["T10"].depends_on)
        repeated = prepare_delivery_tasks(tasks, spec)
        self.assertEqual([task.to_dict() for task in repeated], [task.to_dict() for task in tasks])

    def test_declared_execution_plan_gets_the_same_runtime_ordering(self):
        spec = list_spec()
        initial = decompose(spec)
        spec["execution_plan"] = [task.to_dict() for task in initial]
        tasks = decompose_extended(spec)
        self.assertEqual(validate_tasks(tasks, spec), [])
        self.assertEqual(len(tasks), len(initial))

    def test_imported_feature_headings_do_not_create_duplicate_storage_module(self):
        spec = list_spec()
        for task in spec["tasks"]:
            task.pop("spec_ref")
        spec["requirements"][5] = "R6 程序关闭后重新打开时任务与状态完整还原。"
        spec["requirements"][6] = "R7 程序启动时存储文件缺失、内容损坏时保留原文件。"
        spec["tasks"][0]["name"] = "存储层：单文件持久化与原子替换"
        spec["tasks"][0]["description"] = "实现存储读取、缺失、内容损坏返回，保存任务供重启。"
        tasks = decompose(spec)
        storage = next(task for task in tasks if task.task_id == "T1")
        self.assertEqual(storage.spec_ref, "R6")
        self.assertEqual(len(tasks), 11)

    def test_local_prompt_publishes_the_same_testable_boundary(self):
        prompt = contract_prompt(list_spec())
        for phrase in ("app.py --data-file PATH --json", "toggle ID", "delete ID [--confirm]",
                       "list --all", '"undone": int', "100 字符", "os.replace", "正整数", "message"):
            self.assertIn(phrase, prompt)


if __name__ == "__main__":
    unittest.main()
