"""Run the delivered application rather than an alphabetically earlier helper."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
import tester  # noqa: E402


class EntrySelectionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="flowpilot-entry-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.write_script("add.py", 0)

    def write_script(self, name, exit_code):
        (self.project / name).write_text(
            f"if __name__ == '__main__':\n    raise SystemExit({exit_code})\n",
            encoding="utf-8",
        )

    def run_entry(self, spec):
        (self.root / "input-spec.json").write_text(json.dumps(spec), encoding="utf-8")
        # This regression exercises the real entry subprocess. Other test and
        # business stages have their own suites and do not affect its selection.
        unit = {"cmd": "isolated-unit-stage", "exit_code": 0, "stdout": "", "stderr": ""}
        business = {"name": "business-acceptance", "exit_code": 0, "passed": True,
                    "status": "功能已完成", "evidence": "isolated-business-stage"}
        with patch.object(tester, "_unit_tests", return_value=unit), \
                patch.object(tester.acceptance, "business_check", return_value=business):
            report = tester.test_project(self.project, self.root / "report")
        return next(c for c in report["checks"] if c["name"] == "run-project")

    @staticmethod
    def list_spec():
        return {"title": "本地任务清单", "goal": "默认仅看未完成，删除需要确认"}

    def test_successful_helper_cannot_hide_failing_local_list_app(self):
        self.write_script("app.py", 17)
        check = self.run_entry(self.list_spec())
        self.assertEqual(check["exit_code"], 17)
        self.assertIn("app.py", check["cmd"])
        self.assertNotIn("add.py", check["cmd"])

    def test_missing_required_app_does_not_run_helper_or_other_entry(self):
        self.write_script("main.py", 0)
        check = self.run_entry(self.list_spec())
        self.assertNotEqual(check["exit_code"], 0)
        self.assertIn("app.py", check["stderr"])
        self.assertIn("缺失", check["stderr"])

    def test_general_project_prefers_cli_names_before_helper(self):
        for name in ("app.py", "main.py", "cli.py", "wordcount.py"):
            with self.subTest(entry=name):
                self.write_script(name, 19)
                check = self.run_entry({"title": "离线计算工具"})
                self.assertEqual(check["exit_code"], 19)
                self.assertIn(name, check["cmd"])
                (self.project / name).unlink()

    def test_todo_sample_still_runs_list_on_todo_entry(self):
        (self.project / "todo.py").write_text(
            "import sys\nif __name__ == '__main__':\n"
            "    raise SystemExit(0 if sys.argv[1:] == ['list'] else 29)\n",
            encoding="utf-8",
        )
        self.write_script("app.py", 23)
        check = self.run_entry({"title": "待办 CLI"})
        self.assertEqual(check["exit_code"], 0)
        self.assertIn("todo.py list", check["cmd"])

    def test_wordcount_sample_keeps_its_entry_with_other_common_filename(self):
        self.write_script("wordcount.py", 31)
        self.write_script("app.py", 0)
        check = self.run_entry({"title": "统计行数、词数、字符数"})
        self.assertEqual(check["exit_code"], 31)
        self.assertIn("wordcount.py", check["cmd"])


if __name__ == "__main__":
    unittest.main()
