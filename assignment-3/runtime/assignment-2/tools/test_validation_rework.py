"""Final verification routes concrete failures without regenerating everything."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
from rework import build_validation_rework_request  # noqa: E402


def task(task_id, outputs, deps=(), role="dev"):
    return {"task_id": task_id, "role": role, "outputs": outputs, "depends_on": list(deps)}


def plan():
    return [task("T1", ["storage.py"]), task("T2", ["task_model.py"], ["T1"]),
            task("T6", ["delete_task.py"], ["T2"]), task("T8", ["unrelated.py"]),
            task("T9", ["app.py"], ["T2", "T6"]),
            task("T10", ["test_app.py"], ["T9"], "qa"),
            task("T11", ["README.md"], ["T9", "T10"], "reviewer")]


QA_TRACE = '''Traceback (most recent call last):
  File "C:\\probe\\test_app.py", line 42, in test_result
    self.assertEqual(result, expected)
AssertionError: wrong test expectation
'''
PRODUCTION_TRACE = '''Traceback (most recent call last):
  File "C:\\probe\\test_app.py", line 42, in test_result
    model.compute()
  File "C:\\probe\\task_model.py", line 21, in compute
    missing_field()
NameError: missing_field
'''


class ValidationReworkTest(unittest.TestCase):
    def route(self, *checks, tasks=None, **report):
        return build_validation_rework_request(tasks or plan(), {}, {}, {"checks": list(checks), **report})

    def test_no_stack_business_failure_repairs_entry_with_complete_actual_evidence(self):
        failed = {"name": "business-acceptance", "exit_code": 1, "evidence": "stats mismatch",
                  "checks": [{"name": "stats", "passed": False, "exit_code": 1,
                              "cmd": "python app.py --json stats", "stdout": "actual wrong total 2",
                              "stderr": "concrete diagnostic", "evidence": "expected total 3"}]}
        request = self.route(failed)
        self.assertEqual(request["repair_task_ids"], ["T9"])
        self.assertEqual(request["rerun"], ["T9", "T10", "T11"])
        for evidence in ("stats mismatch", "python app.py --json stats", "actual wrong total 2",
                         "concrete diagnostic", "expected total 3", "禁止删除或跳过失败用例", "弱化业务断言"):
            self.assertIn(evidence, request["feedback"]["T9"])

    def test_production_exception_outranks_test_frame_and_retains_other_branches(self):
        request = self.route({"name": "unit-test", "exit_code": 1, "stderr": PRODUCTION_TRACE})
        self.assertEqual(request["repair_task_ids"], ["T2"])
        self.assertEqual(request["rerun"], ["T2", "T6", "T9", "T10", "T11"])
        self.assertNotIn("T1", request["rerun"])
        self.assertNotIn("T8", request["rerun"])

    def test_json_wrapped_final_check_traceback_keeps_production_ownership(self):
        wrapped = json.dumps({"evidence": "module failure", "failed_check": {
            "name": "unit-test", "passed": False, "exit_code": 1,
            "stderr": json.dumps(PRODUCTION_TRACE),
        }})
        request = self.route({"name": "unit-test", "exit_code": 1,
                              "evidence": "真实入口业务探针失败：" + wrapped})
        self.assertEqual(request["repair_task_ids"], ["T2"])
        diagnostics = json.loads(request["feedback"]["T2"].split("以下为本轮实际检查的命令、输出及失败证据：\n", 1)[1])
        self.assertEqual(diagnostics[0]["evidence"], "真实入口业务探针失败：" + wrapped)

    def test_test_only_assertion_repairs_qa_without_rewriting_production(self):
        request = self.route({"name": "unit-test", "exit_code": 1, "stderr": QA_TRACE})
        self.assertEqual(request["repair_task_ids"], ["T10"])
        self.assertEqual(request["rerun"], ["T10", "T11"])
        self.assertIn("保留等效业务验证", request["feedback"]["T10"])

    def test_all_failed_check_types_are_routable_from_their_actual_evidence(self):
        for name, diagnostic, owner in (
            ("run-project", {"cmd": "python app.py --help", "stderr": "entry failed"}, "T9"),
            ("business-acceptance", {"evidence": "corruption-preservation: ok must be false"}, "T9"),
            ("unit-test", {"stderr": QA_TRACE}, "T10"),
            ("clean-env-verify", {"stderr": QA_TRACE}, "T10"),
            ("module-imports", {"stderr": 'File "C:/probe/task_model.py", line 5\nImportError: missing symbol'}, "T2"),
            ("syntax-check", {"stderr": 'File "C:/probe/storage.py", line 2\nSyntaxError: invalid syntax'}, "T1"),
        ):
            with self.subTest(name=name):
                request = self.route({"name": name, "exit_code": 1, **diagnostic})
                self.assertEqual(request["repair_task_ids"], [owner])

    def test_multiple_failed_checks_combine_only_their_affected_closures(self):
        request = self.route({"name": "unit-test", "exit_code": 1, "stderr": QA_TRACE},
                             {"name": "run-project", "exit_code": 2, "cmd": "python app.py --help", "stderr": "entry failed"})
        self.assertEqual(request["repair_task_ids"], ["T9", "T10"])
        self.assertEqual(request["rerun"], ["T9", "T10", "T11"])
        self.assertIn("entry failed", request["feedback"]["T9"])
        self.assertIn("wrong test expectation", request["feedback"]["T10"])

    def test_separate_import_tracebacks_repair_each_proven_owner(self):
        traces = ('Traceback (most recent call last):\nFile "C:/probe/task_model.py", line 4\nNameError: first\n'
                  'Traceback (most recent call last):\nFile "C:/probe/delete_task.py", line 8\nNameError: second')
        request = self.route({"name": "module-imports", "exit_code": 1, "stderr": traces})
        self.assertEqual(request["repair_task_ids"], ["T2", "T6"])
        self.assertNotIn("T8", request["rerun"])

    def test_unrelated_production_frame_does_not_retarget_outside_test_dependencies(self):
        trace = QA_TRACE.replace("AssertionError: wrong test expectation", 'File "C:/probe/unrelated.py", line 8\nNameError: unrelated')
        request = self.route({"name": "unit-test", "exit_code": 1, "stderr": trace})
        self.assertEqual(request["repair_task_ids"], ["T10"])
        self.assertNotIn("T8", request["rerun"])

    def test_missing_or_unsupported_evidence_does_not_trigger_blind_regeneration(self):
        for check in ({"name": "unit-test", "exit_code": 1},
                      {"name": "business-acceptance", "exit_code": -1, "status": "待验收", "evidence": "unknown adapter"},
                      {"name": "business-acceptance", "exit_code": -1, "reason": "unsupported-business-contract", "evidence": "unsupported"},
                      {"name": "module-imports", "exit_code": 1, "stderr": "unknown failure"},
                      {"name": "syntax-check", "exit_code": 1, "stderr": "unknown failure"},
                      {"name": "unit-test", "exit_code": 1, "stderr": 'File "C:/external.py", line 1\nunknown'},
                      {"name": "run-project", "exit_code": 0, "stdout": "success"}):
            with self.subTest(check=check):
                self.assertIsNone(self.route(check))

    def test_ambiguous_owned_filename_does_not_guess_between_tasks(self):
        tasks = [task("A", ["one/model.py"]), task("B", ["two/model.py"])]
        self.assertIsNone(self.route({"name": "unit-test", "exit_code": 1,
                                      "stderr": 'File "model.py", line 2\nNameError: ambiguous'}, tasks=tasks))

    def test_failed_test_discovery_can_repair_a_unique_qa_owner(self):
        request = self.route({"name": "unit-test", "exit_code": 1, "stderr": "Ran 0 tests; no real business tests"})
        self.assertEqual(request["repair_task_ids"], ["T10"])

    def test_explicit_failed_check_is_not_hidden_by_a_stale_passed_summary(self):
        request = self.route({"name": "unit-test", "exit_code": 1, "stderr": QA_TRACE}, passed=True)
        self.assertEqual(request["repair_task_ids"], ["T10"])

    def test_routing_does_not_modify_saved_plan_or_report(self):
        tasks = plan()
        state = {"tasks": {"T9": {"status": "done"}}}
        results = {"T9": {"status": "done"}}
        report = {"checks": [{"name": "unit-test", "exit_code": 1, "stderr": PRODUCTION_TRACE}]}
        before = copy.deepcopy((tasks, state, results, report))
        build_validation_rework_request(tasks, state, results, report)
        self.assertEqual((tasks, state, results, report), before)


if __name__ == "__main__":
    unittest.main()
