"""P0 节点验证回执测试。

判据（对应老师反馈）：每个节点可交付、可验证；没回执标 unverified；
哈希指向真实产物且可复验；诊断结论不改机械退出码。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
SAMPLES = HERE.parent / "samples" / "design-specs"
for candidate in (str(SRC), str(HERE.parent), str(SRC.parent.parent)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import pipeline as flow  # noqa: E402
from stages import StageRunner  # noqa: E402
from verification import (  # noqa: E402
    make_receipt, unverified_receipt, build_verification_report,
    finalize_receipts, write_verification_report, recheck, sha256_file,
)


class ReceiptUnitTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-receipt-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_receipt_hashes_real_files_and_marks_missing_as_none(self) -> None:
        (self.root / "exists.json").write_text('{"ok": true}', encoding="utf-8")
        receipt = make_receipt(
            "checker.x", self.root,
            inputs=["exists.json", "missing.json"],
            outputs=["exists.json"],
            passed=True,
        )
        self.assertEqual(receipt["status"], "verified")
        self.assertEqual(receipt["inputs"]["exists.json"], sha256_file(self.root / "exists.json"))
        self.assertIsNone(receipt["inputs"]["missing.json"])  # 缺文件不静默当成功
        self.assertEqual(receipt["checker"], "checker.x")

    def test_unverified_receipt_is_explicit(self) -> None:
        receipt = unverified_receipt("测试原因")
        self.assertEqual(receipt["status"], "unverified")
        self.assertIn("测试原因", receipt["reason"])
        self.assertIsNone(receipt["checker"])

    def test_report_counts_verified_unverified_passed_failed(self) -> None:
        stages = [
            {"index": 1, "key": "ok", "name": "通过", "side": "A", "status": "done",
             "verification": make_receipt("c", self.root, passed=True)},
            {"index": 2, "key": "bad", "name": "失败", "side": "B", "status": "failed",
             "verification": make_receipt("c", self.root, passed=False)},
            {"index": 3, "key": "unverified", "name": "无回执", "side": "B", "status": "done",
             "verification": unverified_receipt()},
            {"index": 4, "key": "na", "name": "不适用", "side": "B", "status": "done",
             "verification": make_receipt("c", self.root, passed=None)},
            {"index": 5, "key": "skipped", "name": "跳过", "side": "B", "status": "skipped",
             "verification": unverified_receipt()},
        ]
        report = build_verification_report(stages)
        self.assertEqual(report["verified_count"], 3)      # ok/bad/na
        self.assertEqual(report["unverified_count"], 2)    # unverified/skipped
        self.assertEqual(report["passed_count"], 1)
        self.assertEqual(report["failed_count"], 1)
        self.assertEqual(report["na_count"], 1)
        self.assertIn("unverified", report["unverified_stages"])
        self.assertIn("bad", report["failed_stages"])
        self.assertFalse(report["all_passed"])  # 有 unverified + failed

    def test_na_does_not_block_all_passed(self) -> None:
        """只有 N/A 与通过时，all_passed 仍为真（N/A 不当失败）。"""
        stages = [
            {"index": 1, "key": "ok", "status": "done",
             "verification": make_receipt("c", self.root, passed=True)},
            {"index": 2, "key": "na", "status": "done",
             "verification": make_receipt("c", self.root, passed=None)},
        ]
        report = build_verification_report(stages)
        self.assertTrue(report["all_passed"])

    def test_finalize_and_recheck_detect_tampering(self) -> None:
        target = self.root / "artifact.json"
        target.write_text('{"v": 1}', encoding="utf-8")
        stages = [{"index": 1, "key": "k", "status": "done",
                   "verification": make_receipt("c", self.root, outputs=["artifact.json"], passed=True)}]
        finalize_receipts(stages, self.root)
        report = build_verification_report(stages)
        write_verification_report(report, self.root)
        self.assertTrue(recheck(report, self.root)["match"])

        target.write_text('{"v": 2}', encoding="utf-8")
        after = recheck(report, self.root)
        self.assertFalse(after["match"])
        self.assertTrue(any(m["stage"] == "k" and m["path"] == "artifact.json"
                            for m in after["mismatches"]))


class StageReceiptTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-stage-receipt-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _runner(self):
        class Log:
            def emit(self, *a, **k):
                pass
        return StageRunner(self.root, Log())

    def test_stage_without_receipt_is_marked_unverified(self) -> None:
        runner = self._runner()
        state = runner.run("work", "工作", "B", lambda: {"summary": "ok"})
        self.assertEqual(state.verification["status"], "unverified")
        data = json.loads((self.root / "stages" / "01-work.json").read_text(encoding="utf-8"))
        self.assertEqual(data["verification"]["status"], "unverified")

    def test_stage_receipt_is_persisted(self) -> None:
        runner = self._runner()
        receipt = make_receipt("c", self.root, passed=True, detail="d")

        def work():
            return {"summary": "ok", "verification": receipt}

        state = runner.run("work", "工作", "B", work)
        self.assertEqual(state.verification["status"], "verified")
        data = json.loads((self.root / "stages" / "01-work.json").read_text(encoding="utf-8"))
        self.assertEqual(data["verification"]["checker"], "c")

    def test_stage_exception_marks_unverified_with_reason(self) -> None:
        runner = self._runner()

        def work():
            raise RuntimeError("boom")

        state = runner.run("work", "工作", "B", work)
        self.assertEqual(state.status, "failed")
        self.assertEqual(state.verification["status"], "unverified")
        self.assertIn("boom", state.verification["reason"])


class FullFlowVerificationTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-flow-verify-")
        self.output = Path(self._tmp.name) / "flow"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_all_eleven_stages_have_receipts_and_report_is_recheckable(self) -> None:
        code = flow.run_pipeline([
            "--spec", str(SAMPLES / "todo-cli-full.json"),
            "--output-dir", str(self.output), "--mode", "offline",
        ])
        self.assertEqual(code, 0)

        report = json.loads((self.output / "verification-report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["stage_count"], 11)
        self.assertEqual(report["verified_count"], 11)
        self.assertEqual(report["unverified_count"], 0)
        self.assertTrue(report["all_passed"])
        for stage in report["stages"]:
            self.assertEqual(stage["hash_scope"], "final")
            self.assertIsNotNone(stage["checker"])
            self.assertIsInstance(stage["passed"], bool)

        # 交付态复验：回执哈希与真实产物一致；篡改后必须报错
        self.assertTrue(recheck(report, self.output)["match"])
        spec = self.output / "input-spec.json"
        original = spec.read_text(encoding="utf-8")
        spec.write_text(original + " ", encoding="utf-8")
        self.assertFalse(recheck(report, self.output)["match"])
        spec.write_text(original, encoding="utf-8")

    def test_task_list_now_landed_as_stage3_artifact(self) -> None:
        self.assertEqual(flow.run_pipeline([
            "--spec", str(SAMPLES / "todo-cli-full.json"),
            "--output-dir", str(self.output), "--mode", "offline",
        ]), 0)
        tasks = json.loads((self.output / "task-list.json").read_text(encoding="utf-8"))
        self.assertEqual(tasks["task_count"], 6)
        self.assertIn("coverage", tasks)


if __name__ == "__main__":
    unittest.main()
