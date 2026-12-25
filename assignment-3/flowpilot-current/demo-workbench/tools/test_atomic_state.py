"""Exercise transient Windows replacement failures without truncating state."""
from __future__ import annotations

import errno
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import call, patch

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
import orchestrator  # noqa: E402


def windows_error(code: int) -> PermissionError:
    error = PermissionError(errno.EACCES, "temporary Windows destination lock")
    error.winerror = code
    return error


class AtomicStateTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "run-state.json"
        self.previous = b'{"status":"running","tasks":{"T1":{"status":"done"}}}\n'
        self.path.write_bytes(self.previous)
        self.updated = {"status": "paused", "feedback": "等待继续", "tasks": {"T1": {"status": "done"}}}
        self.original_replace = Path.replace

    def test_transient_windows_locks_retry_then_replace_atomically(self):
        for code in (5, 32, 33):
            with self.subTest(winerror=code):
                self.path.write_bytes(self.previous)
                attempts = []

                def replace(source, destination):
                    # Until the real rename succeeds, readers see the complete
                    # previous document; the candidate is also complete JSON.
                    self.assertEqual(destination, self.path)
                    self.assertEqual(self.path.read_bytes(), self.previous)
                    self.assertEqual(json.loads(source.read_text(encoding="utf-8")), self.updated)
                    attempts.append(source)
                    if len(attempts) == 1:
                        raise windows_error(code)
                    return self.original_replace(source, destination)

                with patch.object(Path, "replace", autospec=True, side_effect=replace) as renamed, \
                        patch.object(orchestrator.time, "sleep") as sleep:
                    orchestrator._save_state(self.path, self.updated)
                self.assertEqual(renamed.call_count, 2)
                sleep.assert_called_once_with(0.01)
                self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), self.updated)
                self.assertFalse(self.path.with_suffix(".json.tmp").exists())

    def test_persistent_windows_lock_is_bounded_and_preserves_old_state(self):
        error = windows_error(5)
        with patch.object(Path, "replace", autospec=True, side_effect=error) as renamed, \
                patch.object(orchestrator.time, "sleep") as sleep:
            with self.assertRaises(PermissionError) as raised:
                orchestrator._save_state(self.path, self.updated)
        self.assertIs(raised.exception, error)
        self.assertEqual(renamed.call_count, 6)
        self.assertEqual(sleep.call_args_list, [call(0.01), call(0.02), call(0.04), call(0.08), call(0.16)])
        self.assertLess(sum(args.args[0] for args in sleep.call_args_list), 1)
        self.assertEqual(self.path.read_bytes(), self.previous)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["status"], "running")
        self.assertEqual(json.loads(self.path.with_suffix(".json.tmp").read_text(encoding="utf-8")), self.updated)

    def test_unrelated_errors_raise_immediately_without_retry(self):
        for error in (PermissionError(errno.EACCES, "access denied without Windows lock code"),
                      OSError(errno.EROFS, "read-only filesystem"), windows_error(123)):
            with self.subTest(error=repr(error), winerror=getattr(error, "winerror", None)):
                with patch.object(Path, "replace", autospec=True, side_effect=error) as renamed, \
                        patch.object(orchestrator.time, "sleep") as sleep:
                    with self.assertRaises(OSError) as raised:
                        orchestrator._save_state(self.path, self.updated)
                self.assertIs(raised.exception, error)
                renamed.assert_called_once()
                sleep.assert_not_called()
                self.assertEqual(self.path.read_bytes(), self.previous)

    def test_normal_replacement_needs_no_retry_or_wait(self):
        with patch.object(Path, "replace", autospec=True, side_effect=self.original_replace) as renamed, \
                patch.object(orchestrator.time, "sleep") as sleep:
            orchestrator._save_state(self.path, self.updated)
        renamed.assert_called_once()
        sleep.assert_not_called()
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), self.updated)


if __name__ == "__main__":
    unittest.main()
