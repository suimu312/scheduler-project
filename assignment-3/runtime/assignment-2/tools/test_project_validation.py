"""Local regressions for truthful generated-project acceptance and clean checks."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND / "assignment-2" / "src"))
import acceptance  # noqa: E402
import tester  # noqa: E402


class ProjectValidationTest(unittest.TestCase):
    def test_custom_task_app_is_not_forced_to_use_todo_filename(self):
        (self.project / "app.py").write_text("pass\n", encoding="utf-8")
        report = acceptance.business_check(self.project, {"title": "本地学习任务清单"})
        self.assertFalse(report["passed"])
        self.assertEqual(report["status"], "待验收")
        self.assertEqual(report["reason"], "unsupported-business-contract")
        self.assertNotIn("缺少 todo.py", report["evidence"])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="flowpilot-project-check-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "project"
        self.project.mkdir()

    def test_unknown_online_project_is_unverified_and_stays_failed(self):
        (self.project / "app.py").write_text("def main():\n    return 0\n", encoding="utf-8")
        report = acceptance.business_check(self.project, {"title": "实验室设备借用系统"})
        self.assertFalse(report["passed"])
        self.assertEqual(report["status"], "待验收")
        self.assertEqual(report["reason"], "unsupported-business-contract")
        self.assertNotIn("离线", report["evidence"])
        self.assertNotIn("骨架", report["evidence"])

    def test_unknown_project_with_actual_skeleton_names_the_file(self):
        (self.project / "test_e2e.py").write_text(acceptance.SKELETON_NOTICE, encoding="utf-8")
        report = acceptance.business_check(self.project, {"title": "实验室设备借用系统"})
        self.assertFalse(report["passed"])
        self.assertEqual(report["reason"], "skeleton-artifacts")
        self.assertIn("test_e2e.py", report["skeleton_files"])

    def test_no_tests_is_failure(self):
        (self.project / "app.py").write_text("pass\n", encoding="utf-8")
        report = tester.test_project(self.project, self.root / "report")
        self.assertFalse(report["passed"])
        unit = next(c for c in report["checks"] if c["name"] == "unit-test")
        self.assertNotEqual(unit["exit_code"], 0)
        self.assertIn("没有执行任何测试用例", unit["stderr"])

    def test_import_checks_find_broken_service_while_help_and_tests_pass(self):
        (self.project / "app.py").write_text(
            "def main():\n    return 0\nif __name__ == '__main__':\n    raise SystemExit(main())\n",
            encoding="utf-8",
        )
        (self.project / "device_service.py").write_text("from app import get_db_path\n", encoding="utf-8")
        (self.project / "test_app.py").write_text(
            "import unittest\nimport app\nclass EntryTest(unittest.TestCase):\n    def test_main(self):\n        self.assertEqual(app.main(), 0)\n",
            encoding="utf-8",
        )
        report = tester.test_project(self.project, self.root / "report")
        checks = {c["name"]: c for c in report["checks"]}
        self.assertEqual(checks["unit-test"]["exit_code"], 0)
        self.assertEqual(checks["run-project"]["exit_code"], 0)
        self.assertNotEqual(checks["module-imports"]["exit_code"], 0)
        self.assertIn("get_db_path", checks["module-imports"]["stderr"])
        self.assertFalse(report["passed"])

    def test_clean_project_keeps_schema_and_removes_runtime_state(self):
        (self.project / "schema.sql").write_text("CREATE TABLE devices(id);", encoding="utf-8")
        (self.project / "lab_equipment.db").write_bytes(b"local state")
        (self.project / "lab_equipment.db-wal").write_bytes(b"local state")
        clean = self.root / "clean"
        tester._copy_clean_project(self.project, clean)
        self.assertTrue((clean / "schema.sql").exists())
        self.assertFalse((clean / "lab_equipment.db").exists())
        self.assertFalse((clean / "lab_equipment.db-wal").exists())

    def test_known_wordcount_runs_real_business_and_clean_verification(self):
        (self.root / "input-spec.json").write_text(
            json.dumps({"title": "统计行数、词数、字符数"}), encoding="utf-8"
        )
        (self.project / "wordcount.py").write_text(acceptance.WORDCOUNT_PY, encoding="utf-8")
        (self.project / "test_wordcount.py").write_text(acceptance.WORDCOUNT_TEST, encoding="utf-8")
        report = tester.test_project(self.project, self.root / "report")
        self.assertTrue(report["passed"], report["summary"])
        self.assertTrue(all(c["exit_code"] == 0 for c in report["checks"]))
        self.assertEqual(report["functional_status"], "功能已完成")


if __name__ == "__main__":
    unittest.main()
