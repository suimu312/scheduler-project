"""Provider account failures stop planning without live network requests."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "assignment-2" / "src"))
from shared.llm import LLMAPIError, is_fatal_llm_error  # noqa: E402
from shared.llm import client  # noqa: E402
from decomposer import decompose_detail  # noqa: E402
from review import review_spec  # noqa: E402
import main as a2_main  # noqa: E402


def spec():
    return {"spec_id": "SERVICE", "title": "本地计算工具", "goal": "交付命令行工具",
            "requirements": ["R1 实现 app.py 命令行程序"],
            "acceptance": ["运行命令后能够输出计算结果"]}


def http_error(status, code="", message="provider failure", padding=""):
    body = json.dumps({"padding": padding, "error": {"code": code, "message": message}}).encode()
    return HTTPError("https://example.invalid", status, "failure", {}, io.BytesIO(body))


class ProviderErrorTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        loader = patch.object(client, "load_dotenv")
        loader.start()
        self.addCleanup(env.stop)
        self.addCleanup(loader.stop)
        self.client = client.LLMClient(mode="live", api_key="test-only", model="test-model")

    def test_billing_code_is_parsed_before_truncation_and_not_retried(self):
        error = http_error(403, "AccountOverdueError", "account overdue", "x" * 800)
        with patch.object(client.urllib.request, "urlopen", side_effect=error) as post:
            with self.assertRaises(LLMAPIError) as caught:
                self.client.call("mock", json_mode=True)
        failure = caught.exception
        self.assertEqual(post.call_count, 1)
        self.assertEqual(failure.status_code, 403)
        self.assertEqual(failure.provider_code, "AccountOverdueError")
        self.assertTrue(failure.fatal)
        self.assertFalse(failure.retryable)
        self.assertIn("欠费", str(failure))
        self.assertIn("HTTP 403", str(failure))
        self.assertIn("AccountOverdueError", str(failure))
        self.assertIn("x" * 800, failure.detail)
        self.assertTrue(is_fatal_llm_error(str(failure)))

    def test_billing_code_prevents_even_json_mode_400_compatibility_retry(self):
        with patch.object(client.urllib.request, "urlopen", side_effect=http_error(400, "AccountOverdueError")) as post:
            with self.assertRaises(LLMAPIError) as caught:
                self.client.call("mock", json_mode=True)
        self.assertEqual(post.call_count, 1)
        self.assertTrue(caught.exception.fatal)

    def test_authentication_errors_are_fatal_in_typed_and_string_paths(self):
        for status in (401, 403):
            with self.subTest(status=status), patch.object(
                client.urllib.request, "urlopen", side_effect=http_error(status, "AccessDenied"),
            ) as post:
                with self.assertRaises(LLMAPIError) as caught:
                    self.client.call("mock", json_mode=True)
                self.assertTrue(is_fatal_llm_error(caught.exception))
                self.assertTrue(is_fatal_llm_error(str(caught.exception)))
                self.assertFalse(caught.exception.retryable)
                self.assertEqual(post.call_count, 1)

    def test_rate_limits_and_service_failures_remain_retryable(self):
        for status in (429, 500, 503):
            with self.subTest(status=status), patch.object(
                client.urllib.request, "urlopen", side_effect=http_error(status, "TemporaryError"),
            ):
                with self.assertRaises(LLMAPIError) as caught:
                    self.client.call("mock")
                self.assertFalse(caught.exception.fatal)
                self.assertTrue(caught.exception.retryable)
                self.assertFalse(is_fatal_llm_error(str(caught.exception)))

    def test_json_mode_retry_preserves_actual_second_http_failure(self):
        with patch.object(client.urllib.request, "urlopen", side_effect=[
            http_error(400, "UnsupportedFormat"), http_error(403, "AccountOverdueError"),
        ]) as post:
            with self.assertRaises(LLMAPIError) as caught:
                self.client.call("mock", json_mode=True)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(caught.exception.status_code, 403)
        self.assertEqual(caught.exception.provider_code, "AccountOverdueError")
        self.assertIn("去掉 JSON 模式后仍失败", str(caught.exception))

    def test_classifier_does_not_promote_generic_business_or_network_errors(self):
        for text in ("timeout", "HTTP 403 from a business fixture", "AccountOverdueErrorLike",
                     "模型调用失败 HTTP 429", "模型调用失败 HTTP 503"):
            self.assertFalse(is_fatal_llm_error(RuntimeError(text)), text)
        self.assertTrue(is_fatal_llm_error("模型调用失败 HTTP 403: AccountOverdueError"))
        custom = LLMAPIError("permanent provider block", fatal=True)
        self.assertTrue(is_fatal_llm_error(custom))
        self.assertTrue(is_fatal_llm_error(str(custom)))


class PlanningServiceErrorTest(unittest.TestCase):
    def test_review_and_decompose_propagate_fatal_errors_without_rules_fallback(self):
        for entry in (review_spec, decompose_detail):
            with self.subTest(entry=entry.__name__):
                error = LLMAPIError("account overdue", status_code=403, provider_code="AccountOverdueError")
                fake = SimpleNamespace(mode="live", call=Mock(side_effect=error))
                with self.assertRaises(LLMAPIError):
                    entry(spec(), mode="live", client=fake)
                self.assertEqual(fake.call.call_count, 1)

    def test_transient_planning_errors_keep_existing_rules_fallback(self):
        for entry in (review_spec, decompose_detail):
            with self.subTest(entry=entry.__name__):
                fake = SimpleNamespace(mode="live", call=Mock(side_effect=LLMAPIError("busy", status_code=503)))
                result = entry(spec(), mode="live", client=fake)
                if entry is review_spec:
                    self.assertEqual(result["reviewer"], "rules")
                else:
                    tasks, source = result
                    self.assertTrue(tasks)
                    self.assertTrue(source.startswith("rule"))

    def test_main_persists_review_or_decompose_fatal_error_before_codegen(self):
        review_response = SimpleNamespace(called=True, model="test-model", text=json.dumps({"conclusion": "go"}))
        for failed_stage in ("review", "decompose"):
            with self.subTest(stage=failed_stage), tempfile.TemporaryDirectory(prefix="flowpilot-provider-stop-") as tmp:
                root = Path(tmp)
                spec_path = root / "spec.json"
                spec_path.write_text(json.dumps(spec()), encoding="utf-8")
                output = root / "output"
                error = LLMAPIError("account overdue", status_code=403, provider_code="AccountOverdueError")
                responses = [error] if failed_stage == "review" else [review_response, error]
                fake = SimpleNamespace(mode="live", call=Mock(side_effect=responses))
                with contextlib.redirect_stdout(io.StringIO()), \
                        patch.object(a2_main, "_resolve_modes", return_value=("live", "live")), \
                        patch.object(a2_main, "get_client", return_value=fake), \
                        patch.object(a2_main, "dispatch") as codegen, \
                        patch.object(a2_main, "_execute_and_deliver") as execute:
                    code = a2_main.main(["--spec", str(spec_path), "--mode", "live", "--output-dir", str(output)])
                self.assertNotEqual(code, 0)
                codegen.assert_not_called()
                execute.assert_not_called()
                report = json.loads((output / "model-service-error.json").read_text(encoding="utf-8"))
                state = json.loads((output / "run-state.json").read_text(encoding="utf-8"))
                self.assertEqual(report["stage"], failed_stage)
                self.assertEqual(report["provider_code"], "AccountOverdueError")
                self.assertEqual(report["status_code"], 403)
                self.assertTrue(report["fatal"])
                self.assertFalse(report["retryable"])
                self.assertEqual(state["status"], "failed")
                self.assertEqual(state["tasks"], {})
                self.assertIn("欠费", state["error"])
                self.assertEqual(state["feedback"], report["message"])
                self.assertFalse((output / "task-list.json").exists())
                self.assertEqual(fake.call.call_count, 1 if failed_stage == "review" else 2)


if __name__ == "__main__":
    unittest.main()
