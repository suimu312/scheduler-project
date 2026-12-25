"""统一网站模型选择：校验、状态脱敏与连接测试。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import model_selection as ms  # noqa: E402


class FakeBridge:
    executable = "/fake/codex.exe"
    model = "gpt-6.1-sol"

    def __init__(self, ok: bool = True):
        self.ok = ok

    def complete(self, body):
        if not self.ok:
            raise RuntimeError("Codex 登录失效，请在本机用 ChatGPT 重新登录。")
        return {"model": body["model"], "choices": [{"message": {"content": "pong"}}]}


class ValidateSelectionTest(unittest.TestCase):
    def test_accepts_codex_and_ark(self) -> None:
        self.assertEqual(ms.validate_selection({"provider": "codex", "model": "gpt-6.1-sol"})["provider"], "codex")
        ark = ms.validate_selection({"provider": "ark", "model": "deepseek-flash", "timeout_s": 120})
        self.assertEqual(ark["model"], "deepseek-flash")
        self.assertEqual(ark["timeout_s"], 120)

    def test_rejects_unknown_provider_and_unsafe_model(self) -> None:
        with self.assertRaises(ValueError):
            ms.validate_selection({"provider": "qwen", "model": "qwen-plus"})
        with self.assertRaises(ValueError):
            ms.validate_selection({"provider": "ark", "model": "bad model name!"})
        with self.assertRaises(ValueError):
            ms.validate_selection({"provider": "codex", "model": "gpt-6.1-sol", "timeout_s": 5})


class StatusAndProbeTest(unittest.TestCase):
    def test_status_never_exposes_api_key(self) -> None:
        with patch.dict(os.environ, {"ARK_API_KEY": "secret-do-not-leak"}, clear=False):
            status = ms.provider_status({"provider": "ark", "model": "deepseek-flash"}, FakeBridge())
        self.assertTrue(status["providers"]["ark"]["available"])
        self.assertNotIn("secret-do-not-leak", json.dumps(status, ensure_ascii=False))
        self.assertIn("deepseek-flash", [o["id"] for o in status["options"]["ark"]])

    def test_codex_probe_uses_bridge_and_reports_failure(self) -> None:
        settings = {"provider": "codex", "model": "gpt-6.1-sol"}
        self.assertTrue(ms.test_connection(settings, FakeBridge())["ok"])
        failed = ms.test_connection(settings, FakeBridge(ok=False))
        self.assertFalse(failed["ok"])
        self.assertIn("登录失效", failed["message"])

    def test_ark_probe_requires_key(self) -> None:
        with patch.dict(os.environ, {k: "" for k in ("ARK_API_KEY", "LLM_API_KEY", "OPENAI_API_KEY",
                                                     "LLM_EXEC_API_KEY")}, clear=False), \
             patch.object(ms, "read_private_env", return_value={}):
            result = ms.test_connection({"provider": "ark", "model": "deepseek-flash"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "未配置密钥")


if __name__ == "__main__":
    unittest.main()
