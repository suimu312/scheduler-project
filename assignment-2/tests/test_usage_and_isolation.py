"""P3 用量汇总与执行隔离测试。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "assignment-2" / "src"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(SRC))

from shared.llm import get_client, set_usage_collector  # noqa: E402
from usage_ledger import UsageLedger, write_usage_report  # noqa: E402
from execution_sandbox import run_in_temp_copy, run_isolated  # noqa: E402


class UsageLedgerTest(unittest.TestCase):
    def test_offline_call_is_recorded(self) -> None:
        ledger = UsageLedger()
        set_usage_collector(ledger.record)
        try:
            resp = get_client("offline").call("测试提示词")
            self.assertFalse(resp.called)
        finally:
            set_usage_collector(None)
        self.assertEqual(len(ledger.records), 1)
        summary = ledger.summary()
        self.assertEqual(summary["calls"], 1)
        self.assertEqual(summary["offline_calls"], 1)
        self.assertEqual(summary["live_calls"], 0)

    def test_live_call_records_token_aliases(self) -> None:
        ledger = UsageLedger()
        # 直接喂不同服务命名的 usage，验证别名归一
        ledger.record({"model": "qwen-plus", "mode": "live", "called": True,
                       "usage": {"input_tokens": 12, "output_tokens": 8, "total_tokens": 20}})
        ledger.record({"model": "qwen-plus", "mode": "live", "called": True,
                       "usage": {"prompt_tokens": 3, "completion_tokens": 2}})
        summary = ledger.summary()
        self.assertEqual(summary["live_calls"], 2)
        self.assertEqual(summary["tokens"]["prompt_tokens"], 15)
        self.assertEqual(summary["tokens"]["completion_tokens"], 10)
        self.assertEqual(summary["tokens"]["total_tokens"], 20)
        self.assertEqual(summary["by_model"]["qwen-plus"]["calls"], 2)
        self.assertEqual(summary["token_reported_calls"], 2)

    def test_missing_token_is_zero_not_guessed(self) -> None:
        ledger = UsageLedger()
        ledger.record({"model": "m", "mode": "live", "called": True, "usage": {}})
        summary = ledger.summary()
        self.assertEqual(summary["tokens"]["total_tokens"], 0)
        self.assertEqual(summary["token_reported_calls"], 0)
        self.assertIn("未返回 usage", summary["note"])

    def test_collector_exception_does_not_break_call(self) -> None:
        def broken(_record: dict) -> None:
            raise RuntimeError("采集器故意抛错")
        set_usage_collector(broken)
        try:
            resp = get_client("offline").call("仍然要能返回")
            self.assertIn("offline", resp.text)
        finally:
            set_usage_collector(None)

    def test_write_usage_report(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p3-usage-") as tmp:
            out = Path(tmp)
            path = write_usage_report({"calls": 0, "tokens": {}}, out)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["calls"], 0)


class IsolationTest(unittest.TestCase):
    def test_side_effect_is_confined_to_temp_copy(self) -> None:
        """入口在原目录写文件：隔离执行后原目录不受污染。"""
        with tempfile.TemporaryDirectory(prefix="a2-p3-iso-") as tmp:
            project = Path(tmp)
            (project / "main.py").write_text(
                "from pathlib import Path\n"
                "Path('SIDE_EFFECT.txt').write_text('污染')\n"
                "print('ok')\n",
                encoding="utf-8",
            )
            result = run_in_temp_copy(project, "main.py")
            self.assertEqual(result["exit_code"], 0)
            self.assertIn("ok", result["stdout"])
            self.assertFalse((project / "SIDE_EFFECT.txt").exists(),
                             "副作用不能落到原产物目录")
            self.assertTrue(result["sandbox"]["isolated"])
            self.assertIn("timeout_s", result["sandbox"])

    def test_timeout_is_capped_and_reported(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p3-timeout-") as tmp:
            project = Path(tmp)
            (project / "main.py").write_text("import time; time.sleep(5)\n", encoding="utf-8")
            result = run_in_temp_copy(project, "main.py", timeout=1)
            self.assertEqual(result["exit_code"], -1)
            self.assertIn("超时", result["stderr"])
            self.assertEqual(result["sandbox"]["timeout_s"], 1)

    def test_argv_builder_gets_copy_path(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-p3-argv-") as tmp:
            project = Path(tmp)
            (project / "tool.py").write_text(
                "import sys\nprint('|'.join(sys.argv[1:]))\n", encoding="utf-8")
            result = run_isolated(project, lambda copy: [sys.executable, str(copy / "tool.py"), "a", "b"])
            self.assertIn("a|b", result["stdout"])


if __name__ == "__main__":
    unittest.main()
