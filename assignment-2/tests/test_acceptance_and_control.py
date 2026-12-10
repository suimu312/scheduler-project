"""功能验收与暂停/修改/继续的回归测试。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "assignment-2" / "src"
sys.path.insert(0, str(SRC))

import acceptance  # noqa: E402
import main as a2_main  # noqa: E402

SPEC_WORDCOUNT = ROOT / "assignment-2" / "samples" / "design-specs" / "wordcount-cli.json"
SPEC_TODO = ROOT / "assignment-2" / "samples" / "design-specs" / "todo-cli-full.json"


class BusinessAcceptanceTest(unittest.TestCase):
    def test_wordcount_spec_gets_real_implementation(self) -> None:
        spec = json.loads(SPEC_WORDCOUNT.read_text(encoding="utf-8"))
        self.assertEqual(acceptance.detect_kind(spec), "wordcount")
        self.assertEqual(acceptance.functional_status(spec), "implemented")
        self.assertIsNotNone(acceptance.template_for("wordcount.py", spec))
        self.assertIn("count_text", acceptance.template_for("wordcount.py", spec))

    def test_unknown_business_is_marked_skeleton(self) -> None:
        spec = {"spec_id": "X", "title": "区块链钱包签名服务", "requirements": ["实现钱包签名"]}
        self.assertEqual(acceptance.detect_kind(spec), "skeleton")
        self.assertEqual(acceptance.functional_status(spec), "skeleton")
        self.assertIsNone(acceptance.template_for("wallet.py", spec))

    def test_wordcount_business_check_uses_known_input(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-accept-test-") as tmp:
            project = Path(tmp)
            (project / "wordcount.py").write_text(
                acceptance.WORDCOUNT_PY, encoding="utf-8"
            )
            spec = json.loads(SPEC_WORDCOUNT.read_text(encoding="utf-8"))
            report = acceptance.business_check(project, spec)
            self.assertTrue(report["passed"], report["evidence"])
            self.assertIn("lines", report["evidence"])
            self.assertIn("实际", report["evidence"])

    def test_wordcount_business_check_rejects_echo_stub(self) -> None:
        """回显输入的假实现不能靠「能启动」蒙混过关。"""
        with tempfile.TemporaryDirectory(prefix="a2-accept-stub-") as tmp:
            project = Path(tmp)
            (project / "wordcount.py").write_text(
                "import sys\nprint(' '.join(sys.argv[1:]))\n", encoding="utf-8"
            )
            spec = json.loads(SPEC_WORDCOUNT.read_text(encoding="utf-8"))
            report = acceptance.business_check(project, spec)
            self.assertFalse(report["passed"])
            self.assertEqual(report["status"], "功能未完成")


class PauseResumeTest(unittest.TestCase):
    def test_pause_resume_keeps_human_edits_and_reruns_downstream(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-control-test-") as tmp:
            output = Path(tmp) / "run"
            args = [
                "--spec", str(SPEC_TODO), "--mode", "offline", "--output-dir", str(output)
            ]
            self.assertEqual(a2_main.main(args), 0)

            marker = "# 人工修改标记\n"
            edited = output / "workspace" / "test_T4.py"
            edited.write_text(edited.read_text(encoding="utf-8") + marker, encoding="utf-8")
            (output / "control.json").write_text(
                json.dumps(
                    {"pause": False, "rerun": ["A4"], "human_edited": ["test_T4.py"]},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            self.assertEqual(a2_main.main(args + ["--resume"]), 0)

            state = json.loads((output / "run-state.json").read_text(encoding="utf-8"))
            self.assertFalse(state["tasks"]["A4"].get("resumed"), "A4 应按 control.json 重跑")
            self.assertTrue(state["tasks"]["A1"].get("resumed"), "未受影响的任务应沿用")
            self.assertIn(marker.strip(), edited.read_text(encoding="utf-8"), "人工修改不能被覆盖")
            result = json.loads(
                (output / "task-results" / "A4.json").read_text(encoding="utf-8")
            )
            self.assertEqual(result.get("source"), "human")
            self.assertIn("人工修改", result.get("source_detail", ""))


if __name__ == "__main__":
    unittest.main()
