"""Prior verification remains inspectable without passing a new repair attempt."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
from contracts import TaskEnvelope, TaskResult  # noqa: E402
from integrator import archive_delivery, integrate  # noqa: E402
from orchestrator import build_plan  # noqa: E402
import main as a2_main  # noqa: E402


class DeliveryHistoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="flowpilot-delivery-history-")
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name)
        self.workspace = self.output / "workspace"
        self.workspace.mkdir()

    def old_delivery(self):
        (self.output / "test-report.json").write_text('{"passed": true}', encoding="utf-8")
        (self.output / "integration-report.json").write_text('{"passed": true}', encoding="utf-8")
        final = self.output / "final-project"
        final.mkdir()
        (final / "app.py").write_text("old application", encoding="utf-8")
        (final / "obsolete.py").write_text("obsolete test dependency", encoding="utf-8")

    def test_archive_preserves_old_pass_and_application_without_touching_work(self):
        self.old_delivery()
        (self.workspace / "app.py").write_text("repair candidate", encoding="utf-8")
        (self.output / "run-state.json").write_text("state retained", encoding="utf-8")
        archive = archive_delivery(self.output)
        self.assertIsNotNone(archive)
        self.assertTrue(archive.is_relative_to(self.output / "delivery-history"))
        self.assertEqual(json.loads((archive / "test-report.json").read_text())["passed"], True)
        self.assertEqual((archive / "final-project" / "app.py").read_text(), "old application")
        for name in ("test-report.json", "integration-report.json", "final-project"):
            self.assertFalse((self.output / name).exists())
        self.assertEqual((self.workspace / "app.py").read_text(), "repair candidate")
        self.assertEqual((self.output / "run-state.json").read_text(), "state retained")
        self.assertIsNone(archive_delivery(self.output))

    def test_separate_archives_do_not_overwrite_prior_delivery(self):
        self.old_delivery()
        first = archive_delivery(self.output)
        self.old_delivery()
        second = archive_delivery(self.output)
        self.assertNotEqual(first, second)
        self.assertTrue((first / "test-report.json").is_file())
        self.assertTrue((second / "test-report.json").is_file())

    def test_resolved_source_or_history_escape_is_rejected_before_any_move(self):
        self.old_delivery()
        original_resolve = Path.resolve
        outside = self.output.parent / "outside-delivery-root"
        for unsafe in (self.output / "final-project", self.output / "delivery-history"):
            with self.subTest(path=unsafe.name):
                def resolve(path, *args, **kwargs):
                    return outside if path == unsafe else original_resolve(path, *args, **kwargs)

                with patch.object(Path, "resolve", autospec=True, side_effect=resolve):
                    with self.assertRaisesRegex(ValueError, "归档路径越界"):
                        archive_delivery(self.output)
                self.assertTrue((self.output / "test-report.json").exists())
                self.assertTrue((self.output / "integration-report.json").exists())
                self.assertTrue((self.output / "final-project" / "app.py").exists())
                self.assertFalse((self.output / "delivery-history").exists())

    def test_changed_application_assembles_fresh_without_conflict_or_stale_files(self):
        self.old_delivery()
        (self.workspace / "app.py").write_text("new application", encoding="utf-8")
        report = integrate([TaskResult("T1", status="done", outputs=["app.py"])], self.workspace, self.output)
        self.assertTrue(report["passed"], report)
        self.assertEqual(report["conflicts"], [])
        final = self.output / "final-project"
        self.assertEqual((final / "app.py").read_text(), "new application")
        self.assertFalse((final / "obsolete.py").exists())
        self.assertFalse((self.output / "test-report.json").exists())
        archives = list((self.output / "delivery-history").iterdir())
        self.assertEqual(len(archives), 1)
        self.assertEqual((archives[0] / "final-project" / "app.py").read_text(), "old application")

    def test_two_task_owners_of_same_file_still_conflict_in_fresh_assembly(self):
        (self.workspace / "app.py").write_text("shared output", encoding="utf-8")
        report = integrate([
            TaskResult("T1", status="done", outputs=["app.py"]),
            TaskResult("T2", status="done", outputs=["app.py"]),
        ], self.workspace, self.output)
        self.assertFalse(report["passed"])
        self.assertEqual(report["conflicts"], ["app.py"])

    def test_cli_resume_clears_current_pass_before_failing_coding(self):
        self.old_delivery()
        plan = build_plan("REPAIR", [TaskEnvelope("T1", "dev", "App", outputs=["app.py"])])
        args = argparse.Namespace(resume=True, interactive=False, debug_task=None)

        def failed_run(*args, **kwargs):
            self.assertFalse((self.output / "test-report.json").exists())
            self.assertFalse((self.output / "integration-report.json").exists())
            self.assertFalse((self.output / "final-project").exists())
            (self.output / "run-state.json").write_text('{"status": "failed"}', encoding="utf-8")
            return [TaskResult("T1", summary="still failed")]

        with contextlib.redirect_stdout(io.StringIO()), \
                patch.object(a2_main, "run_plan", side_effect=failed_run), \
                patch.object(a2_main, "test_project") as tests:
            code = a2_main._execute_and_deliver(plan, args, self.output, Mock(), "offline")
        self.assertEqual(code, 4)
        tests.assert_not_called()
        self.assertFalse((self.output / "test-report.json").exists())
        self.assertEqual(len(list((self.output / "delivery-history").iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
