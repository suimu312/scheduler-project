"""Artifact handoff checks; temp fixtures never invoke models or the network."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest


MODULE_PATH = Path(__file__).resolve().parents[1] / "handoff.py"
MODULE_SPEC = importlib.util.spec_from_file_location("handoff_under_test", MODULE_PATH)
assert MODULE_SPEC and MODULE_SPEC.loader
handoff = importlib.util.module_from_spec(MODULE_SPEC)
MODULE_SPEC.loader.exec_module(handoff)


def contract() -> dict:
    return {
        "spec_id": "SPEC-001", "title": "设备借用", "goal": "登记借用并查询状态",
        "requirements": ["R1 登记借用", "R2 查询状态"],
        "tasks": [
            {"task_id": "T1", "name": "存储", "depends_on": [], "description": "保存数据"},
            {"task_id": "T2", "name": "查询", "depends_on": ["T1"], "description": "查询数据"},
        ],
        "acceptance": ["可以登记并查询"],
    }


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.base = self.workspace / "assignment-1-check" / "assignment-1"

    def write(self, run: str, *, spec=None, status="finished", finished="2026-12-11T10:00:00+08:00",
              mode="live", summary=True) -> Path:
        directory = self.base / ("outputs" if run == "outputs" else "runs/web/" + run)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "design-spec.json").write_text(
            json.dumps(contract() if spec is None else spec, ensure_ascii=False), encoding="utf-8")
        if summary:
            (directory / "run-summary.json").write_text(json.dumps({
                "run_id": run, "status": status, "finished": finished, "mode": mode,
                "model": "deepseek-test" if mode == "live" else "",
                "review": {"verdict": "passed_with_warnings", "score": 7.5},
                "convergence": {"status": "converged"}, "requirement": {"open_items": 2},
            }), encoding="utf-8")
        return directory

    def test_completed_contract_is_loaded_without_injecting_or_reducing_fields(self):
        original = contract()
        self.write("online", spec=original)
        rows = handoff.list_specs(self.workspace)
        self.assertEqual(len(rows), 1)
        payload = handoff.load_spec(self.workspace, rows[0]["id"])
        self.assertEqual(payload["spec"], original)
        self.assertEqual(set(payload["spec"]), set(original))
        self.assertEqual(len(payload["spec"]["tasks"]), 2)
        self.assertNotIn("execution_plan", payload["spec"])
        self.assertEqual(payload["source"], rows[0])
        self.assertFalse(Path(rows[0]["path"]).is_absolute())

    def test_live_and_offline_metadata_are_truthful(self):
        self.write("online", mode="live")
        self.write("offline", mode="offline")
        rows = {row["run_id"]: row for row in handoff.list_specs(self.workspace)}
        self.assertEqual(rows["online"]["mode"], "live")
        self.assertEqual(rows["online"]["model"], "deepseek-test")
        self.assertEqual(rows["offline"]["mode"], "offline")
        self.assertEqual(rows["offline"]["model"], "")
        self.assertEqual(rows["online"]["requirement_count"], 2)
        self.assertEqual(rows["online"]["task_count"], 2)
        self.assertEqual(rows["online"]["review_score"], 7.5)
        self.assertEqual(rows["online"]["open_items"], 2)
        self.assertTrue(rows["online"]["warnings"])

    def test_incomplete_and_corrupt_artifacts_are_not_listed(self):
        self.write("valid")
        for state in ("running", "interrupted", "failed", "paused"):
            self.write(state, status=state)
        self.write("nosummary", summary=False)
        bad = self.write("malformed")
        (bad / "design-spec.json").write_text("{broken", encoding="utf-8")
        bad = self.write("badsummary")
        (bad / "run-summary.json").write_text("null", encoding="utf-8")
        self.assertEqual([row["run_id"] for row in handoff.list_specs(self.workspace)], ["valid"])

    def test_invalid_contracts_and_dependency_cycles_are_excluded(self):
        mutations = []
        extra = contract(); extra["execution_plan"] = {}; mutations.append(extra)
        missing = contract(); del missing["goal"]; mutations.append(missing)
        wrong = contract(); wrong["requirements"] = [1]; mutations.append(wrong)
        duplicate = contract(); duplicate["tasks"][1]["task_id"] = "T1"; mutations.append(duplicate)
        unknown = contract(); unknown["tasks"][1]["depends_on"] = ["T99"]; mutations.append(unknown)
        cyclic = contract(); cyclic["tasks"][0]["depends_on"] = ["T2"]; mutations.append(cyclic)
        for index, spec in enumerate(mutations):
            self.write(f"invalid-{index}", spec=spec)
        self.assertEqual(handoff.list_specs(self.workspace), [])

    def test_valid_root_output_without_summary_is_available_with_warning(self):
        self.write("outputs", summary=False)
        rows = handoff.list_specs(self.workspace)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["mode"], "unknown")
        self.assertTrue(rows[0]["warnings"])
        self.assertEqual(handoff.load_spec(self.workspace, rows[0]["id"])["spec"], contract())

    def test_current_valid_directory_precedes_newest_and_outside_is_ignored(self):
        first = self.write("older", finished="2026-12-10T23:59:59+08:00")
        self.write("newer", finished="2026-12-11T00:00:00+08:00")
        self.assertEqual(handoff.list_specs(self.workspace)[0]["run_id"], "newer")
        self.assertEqual(handoff.list_specs(self.workspace, str(first))[0]["run_id"], "older")
        self.assertEqual(handoff.list_specs(self.workspace, "../../")[0]["run_id"], "newer")

    def test_ids_are_stable_opaque_and_reject_paths_or_unknown_ids(self):
        self.write("valid")
        identifier = handoff.list_specs(self.workspace)[0]["id"]
        self.assertRegex(identifier, r"^[0-9a-f]{16}$")
        self.assertEqual(handoff.list_specs(self.workspace)[0]["id"], identifier)
        for bad in ("../outputs/design-spec.json", str(self.workspace), "f" * 16, None):
            with self.subTest(bad=bad), self.assertRaisesRegex(FileNotFoundError, "未找到"):
                handoff.load_spec(self.workspace, bad)
        # A source interrupted after listing cannot still be imported by old ID.
        self.write("valid", status="interrupted")
        with self.assertRaises(FileNotFoundError):
            handoff.load_spec(self.workspace, identifier)

    def test_listing_is_capped_but_existing_identifiers_still_load(self):
        for index in range(33):
            self.write(f"run-{index:02d}")
        rows = handoff.list_specs(self.workspace)
        self.assertEqual(len(rows), 30)
        self.assertEqual(handoff.load_spec(self.workspace, rows[0]["id"])["spec"], contract())

    def test_symlink_escape_cannot_expose_outside_source(self):
        outside = self.workspace / "unrelated"
        outside.mkdir()
        (outside / "design-spec.json").write_text(json.dumps(contract()), encoding="utf-8")
        outputs = self.base / "outputs"
        outputs.parent.mkdir(parents=True)
        try:
            outputs.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            if os.name != "nt":
                self.skipTest(f"无法创建链接: {exc}")
            # Windows junctions require no developer-mode/symlink privilege and
            # exercise the same escape boundary as directory symlinks.
            try:
                import _winapi
                _winapi.CreateJunction(str(outside), str(outputs))
            except (OSError, AttributeError) as junction_error:
                self.skipTest(f"无法创建目录链接: {junction_error}")
        self.assertEqual(handoff.list_specs(self.workspace), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
