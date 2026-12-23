"""Failure feedback preserves bounded fixture metadata before test cleanup."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
from shared.test_evidence import (  # noqa: E402
    _failure_fixture_tree, _FIXTURE_MAX_ENTRIES, _FIXTURE_MAX_ROOTS,
    _FIXTURE_HASH_FILE_BYTES, _FIXTURE_HASH_TOTAL_BYTES, test_command,
)


TEST_SOURCE = '''import json, pathlib, shutil, tempfile, unittest
import business
class FixtureTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_file = pathlib.Path(self.temp_dir.name) / 'tasks.json'
        self.data_file.write_bytes(b'broken JSON fixture')
        backups = self.data_file.parent / 'backups'
        backups.mkdir()
        shutil.copyfile(self.data_file, backups / 'tasks.corrupt.1.json')
    def tearDown(self):
        root = self.temp_dir.name
        self.temp_dir.cleanup()
        pathlib.Path('cleanup-marker.json').write_text(json.dumps({'root': root, 'exists': pathlib.Path(root).exists()}))
    def test_example(self):
        self.assertEqual(business.value(), EXPECTED_VALUE, 'ORIGINAL ASSERTION')
'''


class FailureFixtureTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="fixture-diagnostics-project-")
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name)
        (self.project / "business.py").write_text("def value():\n    return 7\n", encoding="utf-8")

    def run_candidate(self, source):
        (self.project / "test_fixture.py").write_text(source, encoding="utf-8")
        return subprocess.run(test_command(self.project), cwd=self.project, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=30,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def test_failure_preserves_actual_names_and_matching_hashes_before_cleanup(self):
        result = self.run_candidate(TEST_SOURCE.replace("EXPECTED_VALUE", "8"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ORIGINAL ASSERTION", result.stderr)
        self.assertIn("failures=1", result.stderr)
        self.assertIn("[FAILED-TEST FIXTURE FILES]", result.stderr)
        self.assertIn("backups/tasks.corrupt.1.json", result.stderr)
        digest = hashlib.sha256(b"broken JSON fixture").hexdigest()
        self.assertEqual(result.stderr.count("sha256=" + digest), 2)
        self.assertIn("size=19", result.stderr)
        cleaned = json.loads((self.project / "cleanup-marker.json").read_text())
        self.assertFalse(cleaned["exists"])
        self.assertFalse(Path(cleaned["root"]).exists(), "the observed fixture really was cleaned up")

    def test_original_error_gets_diagnostics_without_becoming_a_failure(self):
        source = TEST_SOURCE.replace(
            "self.assertEqual(business.value(), EXPECTED_VALUE, 'ORIGINAL ASSERTION')",
            "business.value(); raise RuntimeError('ORIGINAL ERROR')",
        )
        result = self.run_candidate(source)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ORIGINAL ERROR", result.stderr)
        self.assertIn("errors=1", result.stderr)
        self.assertIn("backups/tasks.corrupt.1.json", result.stderr)

    def test_passing_test_outputs_no_fixture_diagnostics(self):
        result = self.run_candidate(TEST_SOURCE.replace("EXPECTED_VALUE", "7"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("FAILED-TEST FIXTURE", result.stderr)
        self.assertNotIn("tasks.corrupt.1.json", result.stderr)

    def test_project_fixture_paths_are_allowed_but_unrelated_roots_are_not(self):
        fixture = self.project / "fixtures"
        fixture.mkdir()
        (fixture / "actual.json").write_text("{}")
        with tempfile.TemporaryDirectory(prefix="unrelated-fixture-") as outside:
            (Path(outside) / "unrelated-secret.txt").write_text("do not inspect")
            test = SimpleNamespace(fixture_dir=fixture, unrelated=Path(outside),
                                   system_temp=Path(tempfile.gettempdir()), project=self.project,
                                   id=lambda: "range-test")
            output = _failure_fixture_tree(test, self.project)
        self.assertIn("actual.json", output)
        self.assertNotIn("unrelated-secret", output)
        self.assertNotIn("business.py", output, "the project root must not be scanned wholesale")
        self.assertNotIn("system_temp", output)

    def test_env_files_are_neither_listed_nor_read(self):
        fixture = self.project / "fixtures"
        fixture.mkdir()
        (fixture / ".env").write_text("SECRET=never-read")
        (fixture / ".env.local").write_text("SECRET=never-read")
        (fixture / "actual.json").write_text("{}")
        original_open = Path.open
        opened = []

        def guarded_open(path, *args, **kwargs):
            self.assertFalse(path.name.startswith(".env"), "diagnostics must not read private env files")
            opened.append(path.name)
            return original_open(path, *args, **kwargs)

        with patch.object(Path, "open", autospec=True, side_effect=guarded_open):
            output = _failure_fixture_tree(SimpleNamespace(fixture=fixture, id=lambda: "env-test"), self.project)
        self.assertNotIn(".env", output)
        self.assertNotIn("SECRET", output)
        self.assertEqual(opened, ["actual.json"])

    def test_file_tree_is_bounded_and_deep_paths_are_not_followed(self):
        fixture = self.project / "fixtures"
        fixture.mkdir()
        for index in range(_FIXTURE_MAX_ENTRIES + 30):
            (fixture / f"file-{index:03}.txt").write_text("fixture")
        output = _failure_fixture_tree(SimpleNamespace(fixture=fixture, id=lambda: "limit-test"), self.project)
        self.assertLessEqual(sum(line.startswith("    ") for line in output.splitlines()), _FIXTURE_MAX_ENTRIES)
        self.assertIn("[truncated:", output)
        self.assertLessEqual(len(output), 12000)
        deep = self.project / "deep-fixture" / "a" / "b" / "c" / "d" / "e"
        deep.mkdir(parents=True)
        (deep / "too-deep.txt").write_text("never inspect")
        output = _failure_fixture_tree(SimpleNamespace(fixture=self.project / "deep-fixture", id=lambda: "deep-test"), self.project)
        self.assertNotIn("too-deep.txt", output)
        self.assertIn("[truncated:", output)

    def test_hashing_has_per_file_and_total_byte_limits(self):
        fixture = self.project / "fixtures"
        fixture.mkdir()
        for index in range(3):
            (fixture / f"small-{index}.bin").write_bytes(b"x" * _FIXTURE_HASH_FILE_BYTES)
        (fixture / "large.bin").write_bytes(b"x" * (_FIXTURE_HASH_FILE_BYTES + 1))
        original_open = Path.open
        opened = []

        def bounded_open(path, *args, **kwargs):
            self.assertNotEqual(path.name, "large.bin", "large files require metadata only")
            opened.append(path)
            return original_open(path, *args, **kwargs)

        with patch.object(Path, "open", autospec=True, side_effect=bounded_open):
            output = _failure_fixture_tree(SimpleNamespace(fixture=fixture, id=lambda: "bytes-test"), self.project)
        self.assertEqual(len(opened), _FIXTURE_HASH_TOTAL_BYTES // _FIXTURE_HASH_FILE_BYTES)
        self.assertEqual(output.count("sha256="), len(opened))
        self.assertIn("large.bin | size=", output)

    def test_owned_temporary_directory_roots_are_bounded(self):
        with contextlib.ExitStack() as stack:
            owners = {}
            for index in range(_FIXTURE_MAX_ROOTS + 2):
                owner = tempfile.TemporaryDirectory()
                stack.callback(owner.cleanup)
                (Path(owner.name) / "fixture.txt").write_text("fixture")
                owners[f"temp_{index}"] = owner
            output = _failure_fixture_tree(SimpleNamespace(**owners, id=lambda: "roots-test"), self.project)
        self.assertEqual(output.count("  root "), _FIXTURE_MAX_ROOTS)


if __name__ == "__main__":
    unittest.main()
