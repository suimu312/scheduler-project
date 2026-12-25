"""Verify compatible-provider request options without making network calls."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from shared.llm import client  # noqa: E402


class RequestOptionsTest(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.loader = patch.object(client, "load_dotenv")
        self.loader.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.loader.stop)
        self.client = client.LLMClient(
            mode="live", api_key="test-key", base_url="https://example.invalid/v1", model="test-model"
        )

    @staticmethod
    def response():
        return io.BytesIO(json.dumps({
            "choices": [{"message": {"content": "{\"ok\": true}"}}],
            "model": "test-model", "usage": {"total_tokens": 10},
        }).encode())

    def test_defaults_preserve_callers_temperature_and_omit_token_limit(self):
        with patch.object(client.urllib.request, "urlopen", return_value=self.response()) as post:
            result = self.client.call("test", temperature=0.4)
        payload = json.loads(post.call_args.args[0].data)
        self.assertEqual(payload["temperature"], 0.4)
        self.assertNotIn("max_tokens", payload)
        self.assertNotIn("thinking", payload)
        self.assertEqual(post.call_args.kwargs["timeout"], 60)
        self.assertTrue(result.called)

    def test_provider_options_override_temperature_and_limit_tokens(self):
        with patch.dict(os.environ, {"LLM_TEMPERATURE": "0.6", "LLM_MAX_TOKENS": "2048", "LLM_THINKING": "disabled"}):
            with patch.object(client.urllib.request, "urlopen", return_value=self.response()) as post:
                self.client.call("test", temperature=0.2)
        payload = json.loads(post.call_args.args[0].data)
        self.assertEqual(payload["temperature"], 0.6)
        self.assertEqual(payload["max_tokens"], 2048)
        self.assertEqual(payload["thinking"], {"type": "disabled"})

    def test_timeout_override_applies_to_http_request(self):
        with patch.dict(os.environ, {"LLM_TIMEOUT_S": "180.5"}):
            configured = client.LLMClient(mode="live", api_key="test-key", timeout=15)
        with patch.object(client.urllib.request, "urlopen", return_value=self.response()) as post:
            configured.call("test")
        self.assertEqual(post.call_args.kwargs["timeout"], 180.5)
        self.assertEqual(client.LLMClient(mode="live", api_key="test-key", timeout=15).timeout, 15)

    def test_invalid_timeout_is_rejected_before_network_request(self):
        for value in ("0", "-1", "inf", "nan", "invalid"):
            with self.subTest(value=value), patch.dict(os.environ, {"LLM_TIMEOUT_S": value}):
                with self.assertRaises(ValueError):
                    client.LLMClient(mode="live", api_key="test-key")

    def test_invalid_thinking_option_is_rejected_before_network_request(self):
        with patch.dict(os.environ, {"LLM_THINKING": "invalid"}):
            with patch.object(client.urllib.request, "urlopen") as post:
                with self.assertRaises(ValueError):
                    self.client.call("test")
        post.assert_not_called()

    def test_json_mode_retry_keeps_provider_options(self):
        unsupported = HTTPError("https://example.invalid", 400, "unsupported", {}, io.BytesIO(b"JSON mode"))
        with patch.dict(os.environ, {"LLM_TEMPERATURE": "1", "LLM_MAX_TOKENS": "1024", "LLM_THINKING": "enabled"}):
            with patch.object(client.urllib.request, "urlopen", side_effect=[unsupported, self.response()]) as post:
                self.client.call("test", json_mode=True)
        first, retry = [json.loads(call.args[0].data) for call in post.call_args_list]
        self.assertIn("response_format", first)
        self.assertNotIn("response_format", retry)
        self.assertEqual(retry["temperature"], 1.0)
        self.assertEqual(retry["max_tokens"], 1024)
        self.assertEqual(retry["thinking"], {"type": "enabled"})


if __name__ == "__main__":
    unittest.main()
