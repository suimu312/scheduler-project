"""Repairs preserve failure evidence and only release dependencies after success."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
from contracts import TaskEnvelope, TaskResult  # noqa: E402
from events import get_event_log  # noqa: E402
from orchestrator import build_plan, run_plan  # noqa: E402


class OrchestratorReworkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="flowpilot-rework-")
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name)
        self.workspace = self.output / "workspace"
        self.workspace.mkdir()
        self.log = get_event_log(self.output, run_id="repair-regression")

    def plan(self, max_retry=0):
        return build_plan("REPAIR", [
            TaskEnvelope("T1", "dev", "Upstream", outputs=["helper.py"]),
            TaskEnvelope("T2", "dev", "Application", outputs=["app.py"], depends_on=["T1"]),
            TaskEnvelope("T3", "qa", "Tests", outputs=["test_app.py"], depends_on=["T2"]),
            TaskEnvelope("T4", "dev", "Independent", outputs=["independent.py"]),
        ], policies={"max_retry": max_retry, "max_parallel": 1}, run_id="repair-regression")

    @staticmethod
    def success(task, workspace):
        for name in task.outputs:
            (workspace / name).write_text("# repaired\n", encoding="utf-8")
        return TaskResult(task.task_id, status="done", outputs=task.outputs)

    def state(self):
        return json.loads((self.output / "run-state.json").read_text(encoding="utf-8"))

    def test_retry_receives_full_failure_instead_of_brief_summary(self):
        attempts = []

        def execute(task, workspace, mode):
            if task.task_id == "T2":
                attempts.append(task.inputs.get("feedback", ""))
                if len(attempts) == 1:
                    return TaskResult("T2", summary="generation failed", feedback="Traceback: exact missing symbol")
            return self.success(task, workspace)

        run_plan(self.plan(max_retry=1), execute, self.workspace, self.output, self.log)
        self.assertEqual(attempts, ["", "Traceback: exact missing symbol"])
        self.assertEqual(self.state()["status"], "done")

    def test_failed_parent_skips_descendant_then_repair_releases_it(self):
        plan = self.plan()
        initial_calls = []

        def failing(task, workspace, mode):
            initial_calls.append(task.task_id)
            if task.task_id == "T2":
                return TaskResult("T2", summary="app invalid", feedback="Exact business failure: missing argument")
            return self.success(task, workspace)

        run_plan(plan, failing, self.workspace, self.output, self.log)
        previous = self.state()
        self.assertEqual(previous["tasks"]["T2"]["status"], "failed")
        self.assertEqual(previous["tasks"]["T3"]["status"], "skipped")
        self.assertNotIn("T3", initial_calls)
        self.assertEqual(previous["tasks"]["T4"]["status"], "done")
        (self.output / "control.json").write_text(json.dumps({"rerun": ["T2", "T3"]}), encoding="utf-8")
        repaired_calls = []

        def repaired(task, workspace, mode):
            repaired_calls.append(task.task_id)
            if task.task_id == "T2":
                self.assertEqual(task.inputs["feedback"], "Exact business failure: missing argument")
            if task.task_id == "T3":
                self.assertEqual((workspace / "app.py").read_text(encoding="utf-8"), "# repaired\n")
            return self.success(task, workspace)

        run_plan(plan, repaired, self.workspace, self.output, self.log, resume_state=previous)
        state = self.state()
        self.assertEqual(repaired_calls, ["T2", "T3"])
        self.assertEqual(set(state["resumed_tasks"]), {"T1", "T4"})
        self.assertEqual(state["status"], "done")
        self.assertTrue(all(info["status"] == "done" for info in state["tasks"].values()))

    def test_routed_failure_feedback_takes_priority_for_forced_completed_owner(self):
        plan = self.plan()
        run_plan(plan, lambda t, w, m: self.success(t, w), self.workspace, self.output, self.log)
        previous = self.state()
        previous["tasks"]["T1"]["feedback"] = "old approval comment"
        exact = "T2 failed because helper.save_tasks returned the wrong schema"
        (self.output / "control.json").write_text(json.dumps({
            "rerun": ["T1", "T2", "T3"], "feedback": {"T1": exact},
        }), encoding="utf-8")
        calls = []

        def repaired(task, workspace, mode):
            calls.append(task.task_id)
            if task.task_id == "T1":
                self.assertEqual(task.inputs["feedback"], exact)
            return self.success(task, workspace)

        run_plan(plan, repaired, self.workspace, self.output, self.log, resume_state=previous)
        self.assertEqual(calls, ["T1", "T2", "T3"])
        self.assertEqual(self.state()["resumed_tasks"], ["T4"])

    def test_fatal_failure_does_not_consume_automatic_retries(self):
        calls = []

        def execute(task, workspace, mode):
            calls.append(task.task_id)
            if task.task_id == "T2":
                return TaskResult("T2", summary="authentication failed", fatal=True)
            return self.success(task, workspace)

        run_plan(self.plan(max_retry=3), execute, self.workspace, self.output, self.log)
        self.assertEqual(calls.count("T2"), 1)
        self.assertNotIn("T3", calls)
        self.assertEqual(self.state()["tasks"]["T3"]["status"], "skipped")
        self.assertEqual(self.state()["tasks"]["T4"]["status"], "done")


if __name__ == "__main__":
    unittest.main()
