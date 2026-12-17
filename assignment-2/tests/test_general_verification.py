"""P2 通用验证契约测试：未知业务可验证、空壳仍一票否决。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "assignment-2" / "src"
sys.path.insert(0, str(SRC))

import acceptance  # noqa: E402
import general_verification as gv  # noqa: E402

REAL_ENTRY = '''import sys, json
def main():
    args = sys.argv[1:]
    if "--help" in args:
        print("用法: tool.py <输入>"); return 0
    print(json.dumps({"result": "ok", "args": args}))
if __name__ == "__main__":
    main()
'''


def _check(report: dict, name: str) -> dict | None:
    return next((c for c in report["checks"] if c["name"] == name), None)


class GeneralContractTest(unittest.TestCase):
    def test_real_implementation_passes_without_spec(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p2-real-") as tmp:
            p = Path(tmp)
            (p / "main.py").write_text(REAL_ENTRY, encoding="utf-8")
            report = gv.verify(p)
            self.assertTrue(report["passed"], report["evidence"])
            self.assertEqual(report["status"], "通用验证通过")
            self.assertEqual(report["contract"], "general-v1")
            self.assertIn("declared-artifacts", report["n_a_checks"])

    def test_syntax_error_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p2-syntax-") as tmp:
            p = Path(tmp)
            (p / "main.py").write_text("def broken(:\n pass\n", encoding="utf-8")
            report = gv.verify(p)
            self.assertFalse(report["passed"])
            self.assertIs(_check(report, "syntax-valid")["passed"], False)
            self.assertIn("syntax-valid", report["failed_checks"])

    def test_explicit_skeleton_is_vetoed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p2-skel-") as tmp:
            p = Path(tmp)
            (p / "main.py").write_text(
                acceptance.SKELETON_NOTICE + "print('hi')\n", encoding="utf-8")
            report = gv.verify(p)
            self.assertFalse(report["passed"])
            skeleton = _check(report, "no-skeleton-marker")
            self.assertIs(skeleton["passed"], False)
            self.assertEqual(skeleton["skeleton_files"], ["main.py"])

    def test_declared_artifacts_missing_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p2-decl-") as tmp:
            p = Path(tmp)
            (p / "main.py").write_text(REAL_ENTRY, encoding="utf-8")
            spec = {"execution_plan": [{"outputs": ["main.py", "missing.md"]}]}
            report = gv.verify(p, spec)
            self.assertFalse(report["passed"])
            declared = _check(report, "declared-artifacts")
            self.assertIs(declared["passed"], False)
            self.assertEqual(declared["missing"], ["missing.md"])

    def test_no_entry_and_no_py_is_not_false_positive(self) -> None:
        """空目录：所有检查 N/A，不应误判通过（无可验证证据=未通过）。"""
        with tempfile.TemporaryDirectory(prefix="a2-p2-empty-") as tmp:
            report = gv.verify(Path(tmp))
            self.assertFalse(report["passed"])
            self.assertEqual(report["evaluated"], 0)
            self.assertEqual(len(report["n_a_checks"]), 5)

    def test_entry_locates_declared_py(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p2-entry-") as tmp:
            p = Path(tmp)
            (p / "main.py").write_text(REAL_ENTRY, encoding="utf-8")
            (p / "helper.py").write_text("x = 1\n", encoding="utf-8")
            spec = {"execution_plan": [{"outputs": ["main.py"]}]}
            report = gv.verify(p, spec)
            self.assertEqual(_check(report, "entry-runnable")["entry"], "main.py")

    def test_cli_outputs_report(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p2-cli-") as tmp:
            p = Path(tmp)
            (p / "main.py").write_text(REAL_ENTRY, encoding="utf-8")
            out = Path(tmp) / "report.json"
            proc = subprocess.run(
                [sys.executable, str(SRC / "general_verification.py"),
                 "--project-dir", str(p), "--output", str(out)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertTrue(report["passed"])


class UnknownBusinessAcceptanceTest(unittest.TestCase):
    """未知业务：business_check 走通用契约，真实现通过、骨架判死。"""

    SPEC = {
        "spec_id": "X", "title": "区块链钱包签名服务",
        "requirements": ["实现钱包签名"],
        "execution_plan": [{"outputs": ["wallet.py"]}],
    }

    def test_detect_kind_contract_unchanged(self) -> None:
        """P2 不改识别语义：未知业务仍标 skeleton（生成侧诚实标注）。"""
        self.assertEqual(acceptance.detect_kind(self.SPEC), "skeleton")
        self.assertEqual(acceptance.functional_status(self.SPEC), "skeleton")
        self.assertIsNone(acceptance.template_for("wallet.py", self.SPEC))

    def test_unknown_business_real_impl_passes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p2-accept-real-") as tmp:
            p = Path(tmp)
            (p / "wallet.py").write_text(REAL_ENTRY, encoding="utf-8")
            report = acceptance.business_check(p, self.SPEC)
            self.assertTrue(report["passed"], report["evidence"])
            self.assertEqual(report["status"], "通用验证通过")
            self.assertIn("general_verification", report)

    def test_unknown_business_skeleton_fails(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p2-accept-skel-") as tmp:
            p = Path(tmp)
            (p / "wallet.py").write_text(
                acceptance.SKELETON_NOTICE + "def main(): return 0\n", encoding="utf-8")
            report = acceptance.business_check(p, self.SPEC)
            self.assertFalse(report["passed"])
            self.assertEqual(report["status"], "功能未完成")

    def test_unknown_business_failing_suite_is_rejected(self) -> None:
        """能启动但自带测试红 → 整体仍判失败，不放过真 bug。"""
        with tempfile.TemporaryDirectory(prefix="a2-p2-accept-red-") as tmp:
            p = Path(tmp)
            (p / "wallet.py").write_text(REAL_ENTRY, encoding="utf-8")
            (p / "test_wallet.py").write_text(
                "import unittest\n"
                "class T(unittest.TestCase):\n"
                "    def test_fail(self):\n        self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )
            report = acceptance.business_check(p, self.SPEC)
            self.assertFalse(report["passed"], "测试套件失败不能被通用通过掩盖")
            self.assertIn("测试套件", report["evidence"])
            self.assertFalse(report["suite"]["passed"])


if __name__ == "__main__":
    unittest.main()
