"""Read only the visual contract and temporary output fixtures, never execute an assignment."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import visual_reports as reports


class VisualReportsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        contract = ROOT / "backend" / "assignment-2" / reports.CONTRACT
        (self.root / reports.CONTRACT).write_bytes(contract.read_bytes())
        self.output = self.root / "outputs" / "workbench" / "validation-test"
        self.output.mkdir(parents=True)

    def put(self, name, obj):
        path = self.output / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8-sig")

    def test_desktop_tests_match_only_the_exercised_artifacts(self):
        self.assertEqual(reports.desktop_report(self.output), {})
        hashes = {}
        for name in ("index.html", "app.js", "styles.css"):
            self.put("deliverables/" + name, name)
            path = self.output / "deliverables" / name
            hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        record = {"hashes": hashes, "cases": [{"name": "新增待办", "passed": True}]}
        self.put("desktop-tests.json", record)
        self.assertEqual(reports.desktop_report(self.output), record)
        self.put("deliverables/app.js", "changed")
        self.assertEqual(reports.desktop_report(self.output), {})

    def test_early_failure_and_partial_files(self):
        self.put("spec-validation.json", {"passed": False, "blockers": [{"message": "缺少规格编号"}]})
        self.put("review-report.json", '{"partial":')
        self.assertEqual(reports.folders(self.root), {"workbench/validation-test": self.output})
        run = reports.archive(self.root, self.output)
        self.assertFalse(run["validation"]["passed"])
        self.assertEqual(run["review"], {})
        self.assertEqual(run["documents"]["review"], "")
        self.assertEqual(len(run["stage_files"]), 11)
        self.assertFalse(run["stage_files"]["review"])

    def test_documents_and_receipts_only_from_selected_run(self):
        self.put("review-report.md", "# 评审意见")
        self.put("task-list.md", "## 覆盖矩阵")
        self.put("orchestration-plan.md", "## WBS")
        self.put(".env", "not-a-document")
        self.put("stages/02-review.json", {"artifacts": [".env"], "verification": {
            "passed": False, "checks": [{"passed": False, "name": "结论合法"}]}})
        self.put("stages/03-decompose.json", {"verification": {"passed": None}})
        self.put("verification-report.json", {"stages": [{"key": "decompose", "passed": None}]})
        other = self.root / "outputs" / "different"
        other.mkdir()
        (other / "spec-validation.json").write_text('{"passed":true}', encoding="utf-8")
        data = reports.archive(self.root, self.output)
        self.assertEqual(data["documents"], {
            "review": "# 评审意见", "decompose": "## 覆盖矩阵", "orchestrate": "## WBS"})
        self.assertFalse(data["stage_files"]["review"]["verification"]["checks"][0]["passed"])
        self.assertIsNone(data["stage_files"]["decompose"]["verification"]["passed"])
        self.assertIsNone(data["verification"]["stages"][0]["passed"])
        self.assertEqual(data["validation"], {})
        self.assertNotIn("not-a-document", json.dumps(data))
        current = {}
        reports.attach(current, self.root, self.output)
        self.assertEqual(current["documents"], data["documents"])


if __name__ == "__main__":
    unittest.main()
