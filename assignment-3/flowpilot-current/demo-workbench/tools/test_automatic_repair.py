"""The live delivery loop repairs actual failures and rechecks its final output."""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
spec = importlib.util.spec_from_file_location("automatic_repair_main", SRC / "main.py")
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)
from contracts import TaskEnvelope, TaskResult
from events import get_event_log
from orchestrator import build_plan


class AutomaticRepairTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="automatic-repair-")
        self.addCleanup(temporary.cleanup)
        self.output = Path(temporary.name)
        self.workspace = self.output / "workspace"
        self.workspace.mkdir()
        self.plan = build_plan("AUTO", [
            TaskEnvelope("T1", "dev", "helper", outputs=["helper.py"]),
            TaskEnvelope("T2", "dev", "entry", outputs=["app.py"], depends_on=["T1"]),
            TaskEnvelope("T3", "qa", "tests", outputs=["test_app.py"], depends_on=["T2"]),
            TaskEnvelope("T4", "dev", "unrelated", outputs=["other.py"]),
        ], policies={"max_retry": 0, "auto_rework_rounds": 2, "max_parallel": 1})
        self.args = argparse.Namespace(resume=False, interactive=False, debug_task=None)
        self.events = get_event_log(self.output, run_id="auto-repair-test")
        self.calls = []

    def success(self, task, workspace, mode):
        self.calls.append((task.task_id, task.inputs.get("feedback", "")))
        for name in task.outputs:
            (workspace / name).write_text("# actual generated file\n", encoding="utf-8")
        return TaskResult(task.task_id, status="done", outputs=task.outputs, model_called=True,
                          source="llm", file_sources={name: "llm" for name in task.outputs})

    def execute(self, dispatch, tester):
        with contextlib.redirect_stdout(io.StringIO()), \
                patch.object(main, "dispatch", side_effect=dispatch), \
                patch.object(main, "test_project", side_effect=tester):
            return main._execute_and_deliver(self.plan, self.args, self.output, self.events, "live")

    def report(self, passed):
        report = {"passed": passed, "summary": "passed" if passed else "actual CLI returned ok=true for corrupt data",
                  "checks": [{"name": "business-acceptance", "passed": passed,
                              "exit_code": 0 if passed else 1, "kind": "local-task-list",
                              "evidence": "corruption-preservation: expected ok=False, actual ok=True",
                              "cmd": "python app.py --data-file damaged.json --json list",
                              "stdout": '{"ok":true,"warning":"corrupt"}', "stderr": ""}]}
        (self.output / "test-report.json").write_text(json.dumps(report), encoding="utf-8")
        return report

    def test_final_validation_routes_entry_and_rechecks_without_rerunning_unrelated(self):
        validations = []

        def tester(project, output):
            validations.append((project / "app.py").read_text(encoding="utf-8"))
            return self.report(len(validations) == 2)

        def dispatch(task, workspace, mode):
            result = self.success(task, workspace, mode)
            if task.task_id == "T2" and task.inputs.get("feedback"):
                self.assertIn("damaged.json", task.inputs["feedback"])
                self.assertIn(json.dumps('{"ok":true,"warning":"corrupt"}'), task.inputs["feedback"])
                self.assertFalse((self.output / "test-report.json").exists())
                (workspace / "app.py").write_text("# model fixed corrupt startup\n", encoding="utf-8")
            return result

        self.assertEqual(self.execute(dispatch, tester), 0)
        self.assertEqual([t for t, _ in self.calls], ["T1", "T4", "T2", "T3", "T2", "T3"])
        self.assertEqual(len(validations), 2)
        self.assertIn("model fixed", validations[-1])
        self.assertTrue(list((self.output / "delivery-history").glob("*/test-report.json")))
        self.assertEqual(json.loads((self.output / "automatic-repair.json").read_text())["status"], "done")

    def test_failed_task_automatically_repairs_real_upstream_owner(self):
        entry_calls = []

        def dispatch(task, workspace, mode):
            result = self.success(task, workspace, mode)
            if task.task_id == "T2":
                entry_calls.append(task)
                if len(entry_calls) == 1:
                    return TaskResult("T2", status="failed", outputs=["app.py"],
                                      feedback='Traceback:\n  File "helper.py", line 8, in save\nValueError: wrong schema')
            return result

        self.assertEqual(self.execute(dispatch, lambda p, o: self.report(True)), 0)
        self.assertEqual([t for t, _ in self.calls], ["T1", "T4", "T2", "T1", "T2", "T3"])
        self.assertIn("wrong schema", self.calls[3][1])
        self.assertEqual(len(list((self.output / "automatic-repair-history").iterdir())), 1)

    def test_repeated_failures_stop_at_budget_and_keep_failure_visible(self):
        self.plan.policies["auto_rework_rounds"] = 1
        self.assertEqual(self.execute(self.success, lambda p, o: self.report(False)), 1)
        self.assertEqual(sum(t == "T2" for t, _ in self.calls), 2)
        state = json.loads((self.output / "run-state.json").read_text())
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["tasks"]["T2"]["status"], "failed")
        self.assertIn("ok=True", state["tasks"]["T2"]["feedback"])
        self.assertFalse(json.loads((self.output / "test-report.json").read_text())["passed"])

    def test_fatal_service_error_never_starts_extra_repair(self):
        def dispatch(task, workspace, mode):
            self.calls.append((task.task_id, ""))
            return TaskResult(task.task_id, status="failed", fatal=True, feedback="AccountOverdueError")

        with patch.object(main, "test_project") as tests:
            self.assertEqual(self.execute(dispatch, tests), 4)
            tests.assert_not_called()
        self.assertEqual([task for task, _ in self.calls], ["T1", "T4"])
        self.assertFalse((self.output / "automatic-repair.json").exists())

    def test_external_pause_prevents_automatic_repair(self):
        def dispatch(task, workspace, mode):
            result = self.success(task, workspace, mode)
            if task.task_id == "T2":
                (self.output / "control.json").write_text('{"pause":true}', encoding="utf-8")
                return TaskResult("T2", status="failed", feedback="business failed")
            return result

        self.assertEqual(self.execute(dispatch, lambda p, o: self.fail("paused run must not be tested")), 5)
        self.assertEqual(sum(t == "T2" for t, _ in self.calls), 1)
        self.assertEqual(json.loads((self.output / "run-state.json").read_text())["status"], "paused")
        self.assertTrue(json.loads((self.output / "control.json").read_text())["pause"])

    def test_pause_during_final_test_takes_priority_over_delivery(self):
        def tester(project, output):
            (output / "control.json").write_text('{"pause":true}', encoding="utf-8")
            return self.report(True)

        self.assertEqual(self.execute(self.success, tester), 5)
        state = json.loads((self.output / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["status"], "paused")
        self.assertTrue(all(item["status"] == "done" for item in state["tasks"].values()))

    def test_protected_human_file_prevents_automatic_overwrite(self):
        (self.output / "control.json").write_text('{"human_edited":["app.py"]}', encoding="utf-8")
        (self.workspace / "app.py").write_text("# user implementation\n", encoding="utf-8")
        self.assertEqual(self.execute(self.success, lambda p, o: self.report(False)), 1)
        self.assertEqual(sum(t == "T2" for t, _ in self.calls), 1)
        self.assertEqual((self.workspace / "app.py").read_text(), "# user implementation\n")
        self.assertFalse((self.output / "automatic-repair.json").exists())

    def test_explicit_abort_policy_does_not_start_automatic_repair(self):
        self.plan.policies["on_failure"] = "abort"
        self.assertEqual(self.execute(self.success, lambda p, o: self.report(False)), 1)
        self.assertEqual(sum(t == "T2" for t, _ in self.calls), 1)
        self.assertFalse((self.output / "automatic-repair.json").exists())

    def test_human_blocked_branch_is_not_reopened_by_an_independent_failure(self):
        self.args.interactive = True
        self.plan.policies.update(human_gates=["T1"], max_rework=0)

        def dispatch(task, workspace, mode):
            result = self.success(task, workspace, mode)
            return TaskResult("T4", status="failed", feedback="independent coding error") if task.task_id == "T4" else result

        with patch.object(main, "_console_gate_factory", return_value=lambda t, r: {
            "action": "reject", "feedback": "keep this branch rejected",
        }):
            self.assertEqual(self.execute(dispatch, lambda p, o: self.fail("blocked run must not be delivered")), 4)
        self.assertEqual([task for task, _ in self.calls], ["T1", "T4"])
        self.assertEqual(json.loads((self.output / "run-state.json").read_text())["tasks"]["T1"]["status"], "blocked")
        self.assertFalse((self.output / "automatic-repair.json").exists())


if __name__ == "__main__":
    unittest.main()
