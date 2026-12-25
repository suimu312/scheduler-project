"""Regressions for generated tests, with a fake model and real local probes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "assignment-2" / "src"))
from agents import registry  # noqa: E402
from contracts import TaskEnvelope  # noqa: E402
from shared.test_evidence import test_command  # noqa: E402


GENERATED_TEST = '''import io
import unittest
from contextlib import redirect_stdout
import helper

class GeneratedTest(unittest.TestCase):
    def test_output(self):
        output = io.StringIO()
        with redirect_stdout(output):
            helper.main()
        self.assertEqual(output.getvalue().strip(), "生成成功")
'''


class GeneratedValidationTest(unittest.TestCase):
    def test_failed_candidate_is_preserved_and_task_fails(self):
        candidate = 'import unittest\nclass BusinessTest(unittest.TestCase):\n    def test_business(self):\n        self.fail("upstream defect")\n'
        model = Mock()
        model.call.return_value = SimpleNamespace(called=True, model="fake", text=candidate)
        task = TaskEnvelope("T2", "qa", "业务测试", outputs=["test_business.py"])
        with patch.object(registry, "_execution_client", return_value=model):
            result = registry.dispatch(task, self.workspace, mode="live")
        self.assertEqual(result.status, "failed")
        self.assertIn("upstream defect", result.feedback)
        self.assertIn('self.fail("upstream defect")', (self.workspace / "test_business.py").read_text(encoding="utf-8"))
        self.assertEqual(result.file_sources["test_business.py"], "llm")

    def test_failed_repair_keeps_latest_candidate_and_retries_from_its_failure(self):
        invalid = "def syntax_error(\n"
        repaired = GENERATED_TEST.replace(
            'self.assertEqual(output.getvalue().strip(), "生成成功")',
            'self.fail("second-stage business defect")',
        )
        model = Mock()
        model.call.side_effect = [
            SimpleNamespace(called=True, model="fake", text=invalid),
            SimpleNamespace(called=True, model="fake", text=repaired),
        ]
        task = TaskEnvelope("T2", "qa", "Test helper output", outputs=["test_generated.py"])
        with patch.object(registry, "_execution_client", return_value=model):
            failed = registry.dispatch(task, self.workspace, mode="live")
        self.assertEqual(failed.status, "failed")
        self.assertEqual((self.workspace / "test_generated.py").read_text(encoding="utf-8"), repaired.strip())
        self.assertIn("second-stage business defect", failed.feedback)
        self.assertNotIn("语法错误", failed.feedback)

        retry = Mock()
        retry.call.return_value = SimpleNamespace(called=True, model="fake", text=GENERATED_TEST)
        task.inputs["feedback"] = failed.feedback
        with patch.object(registry, "_execution_client", return_value=retry):
            result = registry.dispatch(task, self.workspace, mode="live")
        prompt = retry.call.call_args.args[0]
        self.assertIn(repaired.strip(), prompt)
        self.assertIn("second-stage business defect", prompt)
        self.assertIn("AssertionError", prompt)
        self.assertEqual(result.status, "done")
        self.assertEqual(retry.call.call_count, 1)

    def test_repair_transport_failure_keeps_candidate_and_original_failure(self):
        candidate = GENERATED_TEST.replace(
            'self.assertEqual(output.getvalue().strip(), "生成成功")',
            'self.fail("actual business defect")',
        )
        model = Mock()
        model.call.side_effect = [
            SimpleNamespace(called=True, model="fake", text=candidate),
            RuntimeError("repair endpoint unavailable"),
        ]
        task = TaskEnvelope("T2", "qa", "Test helper output", outputs=["test_generated.py"])
        with patch.object(registry, "_execution_client", return_value=model):
            result = registry.dispatch(task, self.workspace, mode="live")
        self.assertEqual(result.status, "failed")
        self.assertEqual((self.workspace / "test_generated.py").read_text(encoding="utf-8"), candidate.strip())
        self.assertIn("actual business defect", result.feedback)
        self.assertIn("repair endpoint unavailable", result.feedback)

    def test_repair_receives_the_entire_previous_candidate(self):
        previous = "# full implementation\n" + "# preserved logic\n" * 400 + "# important tail logic\n"
        model = Mock()
        model.call.return_value = SimpleNamespace(called=True, model="fake", text=GENERATED_TEST)
        task = TaskEnvelope("T2", "qa", "Test helper output", outputs=["test_generated.py"])
        with patch.object(registry, "_execution_client", return_value=model):
            fixed = registry._regenerate_with_feedback(
                "test_generated.py", task, self.workspace, previous, "fix the tail"
            )
        self.assertIsNotNone(fixed)
        self.assertIn(previous, model.call.call_args.args[0])

    def test_retry_applies_literal_patch_to_the_retained_candidate_once(self):
        wrong = 'self.assertEqual(output.getvalue().strip(), "wrong expected output")'
        correct = 'self.assertEqual(output.getvalue().strip(), "生成成功")'
        previous = GENERATED_TEST.replace(correct, wrong)
        (self.workspace / "test_generated.py").write_text(previous, encoding="utf-8")
        model = Mock()
        model.call.return_value = SimpleNamespace(
            called=True, model="fake-patch-model",
            text=json.dumps({"cause": "The expected value differs from the actual helper output.",
                             "edits": [{"old": wrong, "new": correct}]}),
        )
        task = TaskEnvelope("T2", "qa", "Test helper output", outputs=["test_generated.py"],
                            inputs={"feedback": "actual output differs from expected output"})
        with patch.object(registry, "_execution_client", return_value=model):
            result = registry.dispatch(task, self.workspace, mode="live")
        self.assertEqual(result.status, "done")
        self.assertEqual(result.model, "fake-patch-model")
        self.assertEqual(model.call.call_count, 1)
        self.assertTrue(model.call.call_args.kwargs["json_mode"])
        self.assertIn("真实调用顺序", model.call.call_args.args[0])
        self.assertIn("校验与守卫必须先于真实变更", model.call.call_args.args[0])
        self.assertEqual((self.workspace / "test_generated.py").read_text(encoding="utf-8"),
                         previous.replace(wrong, correct))
        self.assertIn('print("生成成功")', model.call.call_args.args[0])

    def test_ambiguous_literal_patch_retains_code_and_original_failure(self):
        previous = GENERATED_TEST + "\n# same marker\n# same marker\n"
        model = Mock()
        model.call.return_value = SimpleNamespace(
            called=True, model="fake",
            text=json.dumps({"edits": [{"old": "# same marker", "new": "# fixed"}]}),
        )
        task = TaskEnvelope("T2", "qa", "Test helper", outputs=["test_generated.py"])
        with patch.object(registry, "_execution_client", return_value=model):
            candidate, error = registry._regenerate_with_evidence(
                "test_generated.py", task, self.workspace, previous, "original failed business scenario",
            )
        self.assertEqual(candidate, previous)
        self.assertIn("original failed business scenario", error)
        self.assertIn("恰好匹配一次", error)

    def test_overlapping_literal_edits_are_rejected_without_partial_application(self):
        with self.assertRaisesRegex(ValueError, "重叠"):
            registry._apply_literal_edits("abcdef", {"edits": [
                {"old": "abc", "new": "first"}, {"old": "bc", "new": "second"},
            ]})

    def test_malformed_json_patch_cannot_replace_the_previous_program(self):
        model = Mock()
        model.call.return_value = SimpleNamespace(called=True, model="fake", text='{"edits": [broken')
        task = TaskEnvelope("T2", "qa", "Test helper", outputs=["test_generated.py"])
        with patch.object(registry, "_execution_client", return_value=model):
            candidate, error = registry._regenerate_with_evidence(
                "test_generated.py", task, self.workspace, GENERATED_TEST, "original failure",
            )
        self.assertEqual(candidate, GENERATED_TEST)
        self.assertIn("不是合法 JSON", error)

    def test_repair_context_reads_imported_implementation_with_a_total_budget(self):
        source = ('def load_state(path):\n'
                  '    warning = "corrupted storage"\n'
                  '    startup_error = None\n'
                  '    return [], warning, startup_error\n')
        (self.workspace / "startup.py").write_text(source, encoding="utf-8")
        (self.workspace / "not_imported.py").write_text("UNRELATED_BODY = 'unused'\n", encoding="utf-8")
        candidate = "from startup import load_state\n"
        context = registry._upstream_source_context(
            self.workspace, "app.py", candidate, "corruption warning was treated as success", limit=450,
        )
        self.assertIn(source, context)
        self.assertNotIn("UNRELATED_BODY", context)
        self.assertLessEqual(len(context), 450)

    def test_entry_failure_feedback_contains_the_actual_command_and_output(self):
        candidate = '''import json
def main(argv=None):
    print(json.dumps({"ok": True, "tasks": [], "stats": {"total": 0, "undone": 0}, "message": ""}))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
'''
        with patch.object(registry, "local_task_list", return_value=True):
            error = registry._probe_content("app.py", candidate, self.workspace)
        self.assertIn('"failed_check"', error)
        self.assertIn('"cmd": "python app.py', error)
        self.assertIn('"stdout":', error)
        self.assertIn('"stderr":', error)
        self.assertIn('"exit_code":', error)

    def test_retry_reproduces_the_current_failure_before_asking_for_repair(self):
        correct = 'self.assertEqual(output.getvalue().strip(), "生成成功")'
        wrong = 'self.assertEqual(output.getvalue().strip(), "CURRENT WRONG OUTPUT")'
        previous = GENERATED_TEST.replace(correct, wrong)
        (self.workspace / "test_generated.py").write_text(previous, encoding="utf-8")
        model = Mock()
        model.call.return_value = SimpleNamespace(
            called=True, model="fake", text=json.dumps({"edits": [{"old": wrong, "new": correct}]}),
        )
        task = TaskEnvelope("T2", "qa", "Test helper", outputs=["test_generated.py"],
                            inputs={"feedback": "OBSOLETE_BACKUP_NOT_FOUND"})
        with patch.object(registry, "_execution_client", return_value=model):
            result = registry.dispatch(task, self.workspace, mode="live")
        prompt = model.call.call_args.args[0]
        self.assertEqual(result.status, "done")
        self.assertIn("AssertionError", prompt)
        self.assertIn("CURRENT WRONG OUTPUT", prompt)
        self.assertNotIn("OBSOLETE_BACKUP_NOT_FOUND", prompt)

    def test_passing_retained_model_test_is_reused_with_truthful_provenance(self):
        project = self.workspace / "retained-run" / "workspace"
        project.mkdir(parents=True)
        (project / "helper.py").write_text('def main():\n    print("生成成功")\n', encoding="utf-8")
        (project / "test_generated.py").write_text(GENERATED_TEST, encoding="utf-8")
        results = project.parent / "task-results"
        results.mkdir()
        metadata_path = results / "T2.json"
        metadata_path.write_text(json.dumps({
            "source": "llm", "file_sources": {"test_generated.py": "llm"}, "model": "original-model",
        }), encoding="utf-8")
        task = TaskEnvelope("T2", "qa", "Test helper", outputs=["test_generated.py"],
                            inputs={"feedback": "obsolete failure already fixed"})
        client = Mock()
        with patch.object(registry, "_execution_client", return_value=client):
            result = registry.dispatch(task, project, mode="live")
        client.call.assert_not_called()
        self.assertEqual(result.status, "done")
        self.assertFalse(result.model_called)
        self.assertEqual(result.model, "original-model")
        self.assertEqual(result.file_sources, {"test_generated.py": "llm"})
        self.assertEqual(result.source, "llm")
        self.assertIn("本次未调用模型", result.summary)
        self.assertNotIn("已用模板", result.summary)

    def test_auxiliary_import_success_does_not_discard_a_dependent_failure(self):
        (self.workspace / "helper.py").write_text("def calculate():\n    return 1\n", encoding="utf-8")
        model = Mock()
        model.call.return_value = SimpleNamespace(
            called=True, model="fake", text=json.dumps({"edits": [{
                "old": "return 1", "new": "return 2",
            }]}),
        )
        task = TaskEnvelope("T1", "dev", "Fix helper used by entry", outputs=["helper.py"],
                            inputs={"feedback": "DEPENDENT_BUSINESS_FAILURE"})
        with patch.object(registry, "_execution_client", return_value=model):
            result = registry.dispatch(task, self.workspace, mode="live")
        self.assertEqual(model.call.call_count, 1)
        self.assertIn("DEPENDENT_BUSINESS_FAILURE", model.call.call_args.args[0])
        self.assertTrue(result.model_called)

    def test_final_suite_repair_does_not_reuse_a_test_that_only_passes_alone(self):
        for index, validation_inputs in enumerate((
            {"feedback": "最终验收未通过：unit-test 中 test_b 的全局状态被 test_a 污染"},
            {"feedback": "unit-test failed across modules", "validation_scope": "full-suite"},
        )):
            with self.subTest(scope=validation_inputs):
                project = self.workspace / f"suite-case-{index}" / "workspace"
                project.mkdir(parents=True)
                (project / "helper.py").write_text('''items = []
def mark():
    items.append("dirty")
def snapshot():
    return list(items)
def clear():
    items.clear()
''', encoding="utf-8")
                (project / "test_a.py").write_text('''import unittest
import helper
class A(unittest.TestCase):
    def test_change_state(self):
        helper.mark()
        self.assertEqual(helper.snapshot(), ["dirty"])
''', encoding="utf-8")
                previous = '''import unittest
import helper
class B(unittest.TestCase):
    def test_clean_state(self):
        self.assertEqual(helper.snapshot(), [])
'''
                (project / "test_b.py").write_text(previous, encoding="utf-8")
                self.assertIsNone(registry._test_file_probe("test_b.py", previous, project))
                self.assertIn("AssertionError", registry._test_file_probe(
                    "test_b.py", previous, project, full_suite=True,
                ))
                results = project.parent / "task-results"
                results.mkdir()
                (results / "QB.json").write_text(json.dumps({
                    "source": "llm", "file_sources": {"test_b.py": "llm"}, "model": "original-model",
                }), encoding="utf-8")
                old = "class B(unittest.TestCase):\n"
                new = old + "    def setUp(self):\n        helper.clear()\n"
                model = Mock()
                model.call.return_value = SimpleNamespace(
                    called=True, model="repair-model",
                    text=json.dumps({"edits": [{"old": old, "new": new}]}),
                )
                task = TaskEnvelope("QB", "qa", "Isolate real module tests", outputs=["test_b.py"],
                                    inputs=validation_inputs)
                with patch.object(registry, "_execution_client", return_value=model):
                    result = registry.dispatch(task, project, mode="live")
                self.assertEqual(model.call.call_count, 1)
                self.assertTrue(result.model_called)
                self.assertEqual(result.model, "repair-model")
                self.assertEqual(result.status, "done")
                prompt = model.call.call_args.args[0]
                self.assertIn("AssertionError", prompt)
                self.assertIn('"validation_scope": "full-suite"', prompt)
                self.assertEqual((project / "test_b.py").read_text(encoding="utf-8"), previous.replace(old, new))
                suite = subprocess.run(test_command(project), capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(suite.returncode, 0, suite.stdout + suite.stderr)

    def test_dataclass_fields_are_in_upstream_context(self):
        (self.workspace / "storage.py").write_text('from dataclasses import dataclass\n@dataclass\nclass StorageResult:\n    corrupted: bool\n    error: str\n', encoding="utf-8")
        context = registry._upstream_interfaces(self.workspace, "model.py")
        self.assertIn("corrupted: bool", context)
        self.assertIn("error: str", context)

    def test_upstream_context_preserves_return_types(self):
        (self.workspace / "task_model.py").write_text(
            "class TaskModel:\n    def counts(self) -> dict[str, int]:\n        return {'total': 0, 'undone': 0}\n",
            encoding="utf-8",
        )
        context = registry._upstream_interfaces(self.workspace, "app.py")
        self.assertIn("def counts(self) -> dict[str, int]", context)

    def test_upstream_context_preserves_constants_and_result_contract(self):
        (self.workspace / "storage.py").write_text(
            'MAX_NAME_LENGTH = 100\ndef load_tasks(path):\n    """Return (tasks, corrupted, error), never a bare list."""\n    return [], False, None\n',
            encoding="utf-8",
        )
        context = registry._upstream_interfaces(self.workspace, "app.py")
        self.assertIn("MAX_NAME_LENGTH = 100", context)
        self.assertIn("(tasks, corrupted, error)", context)

    def test_offline_skeleton_is_failed(self):
        task = TaskEnvelope("T3", "dev", "自定义业务", outputs=["app.py"])
        result = registry.dispatch(task, self.workspace, mode="offline")
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.functional_status, "skeleton")
        self.assertIn("app.py", result.feedback)

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="flowpilot-validation-")
        self.addCleanup(directory.cleanup)
        self.workspace = Path(directory.name)
        (self.workspace / "helper.py").write_text(
            'def main():\n    print("生成成功")\n', encoding="utf-8"
        )

    def test_contextlib_test_stays_model_generated(self):
        model = Mock()
        model.call.return_value = SimpleNamespace(
            called=True, model="fake-model", text=GENERATED_TEST
        )
        task = TaskEnvelope("T2", "qa", "Test helper output", outputs=["test_generated.py"])
        with patch.object(registry, "_execution_client", return_value=model):
            result = registry.dispatch(task, self.workspace, mode="live")
        self.assertEqual(result.file_sources, {"test_generated.py": "llm"})
        self.assertEqual(result.source_detail, "")
        self.assertEqual(model.call.call_count, 1)
        self.assertEqual(
            (self.workspace / "test_generated.py").read_text(encoding="utf-8"), GENERATED_TEST.strip()
        )

    def test_unknown_local_module_is_still_rejected(self):
        generated = GENERATED_TEST.replace("import helper", "import missing_project_module")
        error = registry._validate_content("test_generated.py", generated, self.workspace)
        self.assertIn("missing_project_module", error)

    def test_probe_keeps_chinese_failure_output(self):
        generated = GENERATED_TEST.replace(
            'self.assertEqual(output.getvalue().strip(), "生成成功")',
            'print("中文失败信息")\n        self.fail("expected failure")',
        )
        with patch.dict(os.environ, {"PYTHONIOENCODING": "utf-8"}):
            error = registry._test_file_probe("test_generated.py", generated, self.workspace)
        self.assertIn("中文失败信息", error)

    def test_e2e_prompt_uses_actual_interfaces_instead_of_suffix(self):
        (self.workspace / "db.py").write_text(
            "class Database:\n    def connect(self, timeout=30):\n        pass\n",
            encoding="utf-8",
        )
        (self.workspace / "schema.sql").write_text("CREATE TABLE devices(id INTEGER);", encoding="utf-8")
        task = TaskEnvelope("T12", "qa", "端到端业务测试", outputs=["test_e2e.py"])
        prompt = registry._build_prompt("test_e2e.py", task, self.workspace)
        self.assertNotIn("import e2e", prompt)
        self.assertIn("def connect(self, timeout=30)", prompt)
        self.assertIn("CREATE TABLE devices", prompt)

    def test_missing_e2e_fallback_reports_missing_test(self):
        task = TaskEnvelope("T12", "qa", "端到端业务测试", outputs=["test_e2e.py"])
        fallback = registry._content_for("test_e2e.py", task, self.workspace)
        self.assertNotIn('MODULE = "e2e"', fallback)
        self.assertIn("self.fail", fallback)
        error = registry._test_file_probe("test_e2e.py", fallback, self.workspace)
        self.assertIn("端到端业务测试未生成", error)

    def test_service_import_rejects_missing_upstream_function(self):
        code = "from helper import get_connection\ndef main():\n    return 0\nif __name__ == '__main__':\n    main()\n"
        error = registry._validate_content("device_service.py", code, self.workspace)
        self.assertIn("helper 未提供接口：get_connection", error)

    def test_service_can_import_real_upstream_function(self):
        code = "from helper import main\nif __name__ == '__main__':\n    main()\n"
        task = TaskEnvelope("T1", "dev", "helper", outputs=["app.py", "service.py"])
        self.assertIsNone(registry._validate_content("service.py", code, self.workspace, task))

    def test_declared_sibling_can_be_generated_after_the_entry(self):
        code = "import storage\ndef main():\n    return 0\nif __name__ == '__main__':\n    main()\n"
        task = TaskEnvelope("T1", "dev", "storage", outputs=["app.py", "storage.py"])
        self.assertIsNone(registry._validate_content("app.py", code, self.workspace, task))

    def test_test_probe_preserves_nested_resources(self):
        (self.workspace / "templates").mkdir()
        (self.workspace / "templates" / "index.html").write_text("设备借用", encoding="utf-8")
        code = '''import unittest
from pathlib import Path
class ResourceTest(unittest.TestCase):
    def test_template(self):
        self.assertEqual(Path("templates/index.html").read_text(encoding="utf-8"), "设备借用")
'''
        self.assertIsNone(registry._test_file_probe("test_e2e.py", code, self.workspace))

    def test_zero_discovered_tests_are_rejected(self):
        error = registry._test_file_probe("test_e2e.py", "import unittest\ndef test_nothing():\n    pass\n", self.workspace)
        self.assertIn("没有执行任何测试", error)

    def test_generic_test_retry_does_not_invent_todo_contract(self):
        model = Mock()
        model.call.return_value = SimpleNamespace(called=True, model="fake-model", text=GENERATED_TEST)
        task = TaskEnvelope("T12", "qa", "实验室端到端测试", outputs=["test_e2e.py"])
        with patch.object(registry, "_execution_client", return_value=model):
            fixed = registry._regenerate_with_feedback("test_e2e.py", task, self.workspace, "old", "error")
        self.assertIsNotNone(fixed)
        prompt = model.call.call_args.args[0]
        self.assertNotIn("mark_done", prompt)
        self.assertNotIn("list_all", prompt)

    def test_live_unknown_business_is_pending_verification(self):
        (self.workspace / "input-spec.json").write_text(
            '{"title": "实验室设备系统", "requirements": ["设备借用登记"]}', encoding="utf-8"
        )
        model = Mock()
        model.call.return_value = SimpleNamespace(called=True, model="fake-model", text=GENERATED_TEST)
        task = TaskEnvelope("T12", "qa", "Test helper", outputs=["test_e2e.py"])
        with patch.object(registry, "_execution_client", return_value=model):
            result = registry.dispatch(task, self.workspace, mode="live")
        self.assertEqual(result.functional_status, "unverified")
        self.assertNotIn("离线", result.summary)


if __name__ == "__main__":
    unittest.main()
