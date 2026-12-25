"""Keep the first and last actual unittest failures available for repair."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "assignment-2" / "src"))
from agents import registry  # noqa: E402
from shared.process_output import captured_output  # noqa: E402
from shared.test_evidence import test_command  # noqa: E402
import tester  # noqa: E402


MULTIPLE_FAILURES = '''import unittest
import helper

class RealBusinessFailures(unittest.TestCase):
    def test_a_first(self):
        helper.run()
        print("FIRST_STDOUT" + "O" * 18000)
        self.fail("FIRST_REAL_FAILURE" + "A" * 20000)

    def test_z_last(self):
        helper.run()
        print("P" * 18000 + "LAST_STDOUT")
        self.fail("Z" * 20000 + "LAST_REAL_FAILURE")
'''


class FailureOutputTests(unittest.TestCase):
    def test_real_multiple_failures_survive_both_generation_and_final_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "helper.py").write_text("def run():\n    return 1\n", encoding="utf-8")
            (project / "test_multiple.py").write_text(MULTIPLE_FAILURES, encoding="utf-8")
            error = registry._test_file_probe("test_multiple.py", MULTIPLE_FAILURES, project)
            report = tester._run(test_command(project, module="test_multiple"), project)
        self.assertIsNotNone(error)
        self.assertNotEqual(report["exit_code"], 0)
        for evidence in (error, report["stderr"] + report["stdout"]):
            self.assertIn("FIRST_REAL_FAILURE", evidence)
            self.assertIn("LAST_REAL_FAILURE", evidence)
            self.assertIn("FIRST_STDOUT", evidence)
            self.assertIn("LAST_STDOUT", evidence)
            self.assertIn("输出已截断", evidence)
            self.assertIn("FAILED (failures=2)", evidence)
        self.assertLessEqual(len(report["stdout"]) + len(report["stderr"]), 24000)
        self.assertLessEqual(len(error), 24020)

    def test_short_failure_output_is_preserved_completely(self):
        self.assertEqual(captured_output("business output", "first error\nlast error", failed=True),
                         ("business output", "first error\nlast error"))

    def test_successful_output_keeps_the_existing_short_limit(self):
        stdout, stderr = captured_output("O" * 5000, "E" * 5000, failed=False)
        self.assertEqual(len(stdout), 2000)
        self.assertEqual(len(stderr), 2000)


if __name__ == "__main__":
    unittest.main()
