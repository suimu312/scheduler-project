"""B 侧多模型选择：环境传参、任务结果真实模型名与失败回退记录。"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agents import registry  # noqa: E402
from contracts import TaskEnvelope  # noqa: E402


def _envelope(role: str = "coder") -> TaskEnvelope:
    return TaskEnvelope(
        task_id="A4", role=role, description="生成网页业务脚本",
        inputs=[], outputs=["app.js"], depends_on=[], acceptance=[], spec_ref="R1",
    )


class ExecutionClientTest(unittest.TestCase):
    def test_selected_model_reaches_execution_client(self) -> None:
        with patch.dict(os.environ, {
            "LLM_EXEC_API_KEY": "dummy",
            "LLM_EXEC_BASE_URL": "http://127.0.0.1:1/v1",
            "LLM_EXEC_MODEL": "deepseek-flash",
            "LLM_MODEL": "gpt-6.1-sol",
        }, clear=False):
            client = registry._execution_client("live")
        self.assertEqual(client.model, "deepseek-flash")
        self.assertEqual(client.api_key, "dummy")

    def test_role_model_overrides_default(self) -> None:
        with patch.dict(os.environ, {
            "LLM_EXEC_API_KEY": "dummy",
            "LLM_EXEC_MODEL": "gpt-6.1-sol",
            "LLM_EXEC_MODEL_CODER": "deepseek-flash",
        }, clear=False):
            self.assertEqual(registry._execution_client("live", role="coder").model, "deepseek-flash")
            self.assertEqual(registry._execution_client("live", role="analyst").model, "gpt-6.1-sol")

    def test_codex_loopback_credentials_are_passed(self) -> None:
        with patch.dict(os.environ, {
            "LLM_EXEC_API_KEY": "loopback-token",
            "LLM_EXEC_BASE_URL": "http://127.0.0.1:8880/internal/codex/v1",
            "LLM_EXEC_MODEL": "gpt-6.1-sol",
        }, clear=False):
            client = registry._execution_client("live")
        self.assertEqual(client.api_key, "loopback-token")
        self.assertEqual(client.model, "gpt-6.1-sol")
        self.assertEqual(client.base_url, "http://127.0.0.1:8880/internal/codex/v1")


class TaskResultModelTruthTest(unittest.TestCase):
    def test_switching_model_is_reflected_in_task_result(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            for selected in ("gpt-6.1-sol", "deepseek-flash"):
                with self.subTest(selected=selected), \
                     patch.dict(os.environ, {"LLM_EXEC_MODEL": selected}, clear=False), \
                     patch.object(registry, "_generate_content",
                                  side_effect=lambda fn, env, mode, ws, m=selected:
                                  ("// generated", True, m, None)):
                    result = registry._execute(_envelope(), workspace, "live", "coder")
                self.assertEqual(result.model, selected)
                self.assertTrue(result.model_called)
                self.assertEqual(result.file_sources.get("app.js"), "llm")

    def test_failure_falls_back_with_reason_and_no_fake_model(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            with patch.dict(os.environ, {"LLM_EXEC_MODEL": "deepseek-flash"}, clear=False), \
                 patch.object(registry, "_generate_content",
                              return_value=("// fallback", False, None, "模型调用失败：HTTP 429 额度受限")):
                result = registry._execute(_envelope(), workspace, "live", "coder")
        self.assertFalse(result.model_called)
        self.assertIsNone(result.model)
        self.assertIn("模型调用失败", result.source_detail)
        self.assertIn("回退原因", result.summary)


if __name__ == "__main__":
    unittest.main()
