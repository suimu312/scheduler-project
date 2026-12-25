"""Local integration tests. Replace the CLI process, never use a real account."""
import http.client
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch


SITE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE))
import codex_bridge as codex

spec = importlib.util.spec_from_file_location("gateway_codex_test", SITE / "server.py")
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)
MODEL = "gpt-6.1-sol"
SETTINGS = {"provider": "codex", "model": MODEL, "timeout_s": 300}
REQUEST = {"model": MODEL, "messages": [{"role": "user", "content": "测试"}],
           "response_format": {"type": "json_object"}}


def completed(*events, status=0, stderr=b""):
    return subprocess.CompletedProcess([], status, b"\n".join(json.dumps(e).encode() for e in events), stderr)


LOGIN = completed(stderr=b"Logged in using ChatGPT")
REPLY = completed(
    {"type": "item.completed", "item": {"type": "agent_message", "text": "进度", "phase": "commentary"}},
    {"type": "item.completed", "item": {"type": "agent_message", "text": '{"ok":true}', "phase": "final_answer"}},
    {"type": "turn.completed", "usage": {"input_tokens": 13, "output_tokens": 4, "cached_input_tokens": 5}},
)


class CodexTest(unittest.TestCase):
    def setUp(self):
        with patch.object(codex, "find_codex", return_value="codex.exe"):
            self.bridge = codex.CodexBridge(8880, MODEL, 300)

    def test_planning_and_execution_only_receive_loopback_credentials(self):
        old = {"ARK_API_KEY": "ark", "LLM_EXEC_API_KEY": "old", "OPENAI_API_KEY": "api",
               "LLM_BASE_URL": "https://example.invalid", "LLM_EXEC_MODEL_CODER": "unrelated"}
        with patch.dict(os.environ, old, clear=True):
            for name in gateway.APPS:
                env = gateway.worker_environment(name, SETTINGS, self.bridge)
                for prefix in ("LLM_", "LLM_EXEC_"):
                    self.assertEqual(env[prefix + "API_KEY"], self.bridge.token)
                    self.assertEqual(env[prefix + "MODEL"], MODEL)
                    self.assertEqual(env[prefix + "BASE_URL"], self.bridge.base_url)
                self.assertNotIn("ARK_API_KEY", env)
                self.assertNotIn("OPENAI_API_KEY", env)
                self.assertNotIn("LLM_EXEC_MODEL_CODER", env)
                self.assertGreater(int(env["LLM_TIMEOUT_S"]), self.bridge.timeout)
            self.assertEqual(dict(os.environ), old)
            with self.assertRaises(RuntimeError):
                gateway.worker_environment("assignment-1", SETTINGS)

    def test_noninteractive_command_and_usage(self):
        with patch.object(codex.subprocess, "run", side_effect=[LOGIN, REPLY]) as run:
            reply = self.bridge.complete(REQUEST)
        args = run.call_args.args[0]
        self.assertEqual(args[args.index("--model")+1], MODEL)
        self.assertIn("read-only", args)
        self.assertIn("--ephemeral", args)
        self.assertIn("--ignore-user-config", args)
        self.assertNotIn("测试", " ".join(args))
        self.assertIn("测试", run.call_args.kwargs["input"].decode())
        self.assertEqual(reply["choices"][0]["message"]["content"], '{"ok":true}')
        self.assertEqual(reply["usage"]["total_tokens"], 17)
        self.assertEqual(reply["usage"]["prompt_tokens_details"]["cached_tokens"], 5)

    def test_cli_relocated_after_desktop_update(self):
        with patch.object(codex, "find_codex", return_value="updated-codex.exe"), \
                patch.object(codex.subprocess, "run", side_effect=[FileNotFoundError(), LOGIN, REPLY]) as run:
            self.bridge.complete(REQUEST)
        self.assertEqual(self.bridge.executable, "updated-codex.exe")
        commands = [call.args[0][:2] for call in run.call_args_list]
        self.assertEqual(commands, [["codex.exe", "login"], ["updated-codex.exe", "login"],
                                    ["updated-codex.exe", "exec"]])

    def test_do_not_charge_api_key_or_use_another_model(self):
        with patch.object(codex.subprocess, "run", return_value=completed(stderr=b"Logged in using an API key")) as run:
            with self.assertRaises(ValueError):
                self.bridge.complete(dict(REQUEST, model="unrelated"))
            with self.assertRaises(codex.CodexError) as raised:
                self.bridge.complete(REQUEST)
            self.assertEqual(raised.exception.status, 401)
            self.assertEqual(run.call_count, 1)

    def test_incomplete_response_quota_and_timeout(self):
        for value, status in (
            (completed({"type": "item.completed", "item": {"type": "agent_message", "text": "partial"}}), 502),
            (completed({"type": "turn.failed", "error": "usage limit: private text"}, status=1), 429),
            (subprocess.TimeoutExpired([], 300), 504),
        ):
            with self.subTest(status=status), patch.object(codex.subprocess, "run", side_effect=[LOGIN, value]):
                with self.assertRaises(codex.CodexError) as raised:
                    self.bridge.complete(REQUEST)
                self.assertEqual(raised.exception.status, status)
                self.assertNotIn("private text", str(raised.exception))

    def test_http_auth_and_workbench_clients(self):
        with gateway.ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler) as host:
            host.codex = self.bridge
            self.bridge.base_url = f"http://127.0.0.1:{host.server_port}/internal/codex/v1"
            thread = threading.Thread(target=host.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.object(self.bridge, "_execute", return_value=codex.parse_result(REPLY)) as execute:
                    for headers in ({}, {"Origin": "http://localhost", "Authorization": "Bearer " + host.codex.token}):
                        conn = http.client.HTTPConnection("127.0.0.1", host.server_port, timeout=3)
                        conn.request("POST", host.codex.route, json.dumps(REQUEST), headers)
                        self.assertEqual(conn.getresponse().status, 403)
                        conn.close()
                    execute.assert_not_called()
                    # Exercise all three client copies with their normal imports in isolated processes.
                    for directory, script in (
                        ("assignment-1-check/assignment-1/src",
                         "import config,llm; c=llm.LlmClient(config.load_config(overrides={'run_mode':'live'})); "
                         "assert c.chat_json('系统','测试')['ok'] and c.completion_tokens==4"),
                        ("demo-workbench/backend",
                         "from shared.llm import get_client; c=get_client('live'); "
                         "assert c.call('测试',json_mode=True).usage['total_tokens']==17; "
                         "assert not get_client('offline').call('测试').called"),
                        ("demo-workbench/web-runtime/assignment-2/src",
                         "from agents.registry import _execution_client; c=_execution_client('live','coder'); "
                         "assert c.timeout>300 and c.call('测试').called"),
                    ):
                        app = "assignment-1" if directory.startswith("assignment-1") else "assignment-2"
                        result = subprocess.run([sys.executable, "-X", "utf8", "-c", script],
                                                cwd=SITE.parent/directory, capture_output=True, timeout=20,
                                                env=gateway.worker_environment(app, SETTINGS, self.bridge))
                        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
                    self.assertEqual(execute.call_count, 3)
            finally:
                host.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
