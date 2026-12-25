"""Check restoration of terminal assignment 2 runs without starting workers."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest


SITE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("flowpilot_restore_test", SITE / "server.py")
assert spec and spec.loader
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class StubRun:
    def __init__(self, run_id, spec, mode, gates, plan_payload=None):
        self.id = run_id
        self.spec = spec
        self.mode = mode
        self.gates = gates
        self.plan_payload = plan_payload


class RestoreSavedResultsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.engine = SimpleNamespace(OUT_BASE=self.base, RUNS={}, _read_json=read_json)
        self.module = SimpleNamespace(engine=self.engine, DemoRun=StubRun)

    def save_run(self, run_id, status, *, test=None, spec_name="custom-spec.json", plan=None):
        folder = self.base / run_id
        folder.mkdir()
        state = {"status": status, "mode": "live", "started_at": "2026-12-12T01:23:45.000000"}
        (folder / "run-state.json").write_text(json.dumps(state), encoding="utf-8")
        if spec_name:
            (folder / spec_name).write_text("{}", encoding="utf-8")
        if test is not None:
            (folder / "test-report.json").write_text(json.dumps(test), encoding="utf-8")
        if plan is not None:
            (folder / "edited-plan.json").write_text(json.dumps(plan), encoding="utf-8")
        return folder

    def test_task_failure_without_test_report_is_restored(self):
        plan = {"tasks": [{"task_id": "T1"}]}
        folder = self.save_run("failed-task", "failed", plan=plan)
        gateway.restore_saved_results(self.module, "assignment-2")
        run = self.engine.RUNS[folder.name]
        self.assertEqual(run.status, "failed")
        self.assertEqual(run.exit_code, 1)
        self.assertEqual(run.spec, folder / "custom-spec.json")
        self.assertEqual(run.mode, "live")
        self.assertEqual(run.plan_payload, plan)
        self.assertEqual(run.started_at, "2026-12-12 01:23:45")

    def test_finished_run_status_uses_test_result(self):
        self.save_run("passed", "done", test={"passed": True})
        self.save_run("test-failed", "done", test={"passed": False}, spec_name="input-spec.json")
        gateway.restore_saved_results(self.module, "assignment-2")
        passed = self.engine.RUNS["passed"]
        failed = self.engine.RUNS["test-failed"]
        self.assertEqual((passed.status, passed.exit_code), ("done", 0))
        self.assertEqual((failed.status, failed.exit_code), ("failed", 1))
        self.assertEqual(failed.spec.name, "input-spec.json")

    def test_failed_state_stays_failed_with_stale_passing_report(self):
        self.save_run("failed", "failed", test={"passed": True})
        gateway.restore_saved_results(self.module, "assignment-2")
        run = self.engine.RUNS["failed"]
        self.assertEqual((run.status, run.exit_code), ("failed", 1))

    def test_active_and_paused_states_are_not_restored_as_completed(self):
        for status in ("running", "starting", "paused", "pending"):
            self.save_run(status, status, test={"passed": True})
        gateway.restore_saved_results(self.module, "assignment-2")
        self.assertEqual(self.engine.RUNS, {})

    def test_incomplete_done_and_missing_spec_are_skipped(self):
        self.save_run("no-test-report", "done")
        self.save_run("no-spec", "failed", spec_name=None)
        (self.base / "unrelated-file.txt").write_text("ignored", encoding="utf-8")
        gateway.restore_saved_results(self.module, "assignment-2")
        self.assertEqual(self.engine.RUNS, {})


if __name__ == "__main__":
    unittest.main()
