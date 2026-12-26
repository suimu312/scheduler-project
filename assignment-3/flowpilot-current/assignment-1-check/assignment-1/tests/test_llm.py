# -*- coding: utf-8 -*-
"""模型客户端的超时与记账：不联网，用假的 urlopen 顶替真实请求。

为什么要测超时：`urlopen(timeout=...)` 只管单次 socket 操作，
代理隧道挂住时一个请求能拖两小时（实测 2h10m），页面上就是白等。
这里验证的是「墙钟到点就返回」，不是 socket 有没有按时断。
"""

import json
import time
import unittest
from unittest import mock

import _support  # noqa: F401  - 把 src/ 放进 import 路径
import llm


def _cfg(timeout_s=0.3, **llm_extra):
    payload = {"model": "fake-model", "base_url": "http://example.invalid/v1",
               "api_key": "sk-test", "timeout_s": timeout_s}
    payload.update(llm_extra)
    return {"run_mode": "live", "llm": payload}


class _Resp:
    def __init__(self, body):
        self._body = json.dumps(body).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _reply(content):
    return {"choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


class TimeoutTest(unittest.TestCase):
    def test_hanging_request_returns_at_deadline(self):
        """连接挂住 5 秒、防火墙给 0.3 秒：调用方必须在 0.3 秒左右返回。"""
        def slow(*a, **k):
            time.sleep(5)
            return _Resp(_reply("{}"))

        client = llm.LlmClient(_cfg())
        started = time.time()
        with mock.patch.object(llm.urllib.request, "urlopen", slow):
            with self.assertRaises(llm.LlmError) as ctx:
                client.chat_json("s", "u", tag="requirement|spec")
        elapsed = time.time() - started
        self.assertLess(elapsed, 2.0, f"没有在截止时间返回，实际 {elapsed:.1f}s")
        self.assertIn("超时", str(ctx.exception))
        self.assertEqual(client.ledger()["fail"], 1)
        self.assertEqual(client.ledger()["calls"], 1)


    def test_reset_retries_without_changing_prompt(self):
        client = llm.LlmClient(_cfg(timeout_s=2))
        with mock.patch.object(llm.urllib.request, "urlopen",
                               side_effect=[ConnectionResetError(), _Resp(_reply("{}"))]) as post, \
             mock.patch.object(llm.time, "sleep") as sleep:
            self.assertEqual(client.chat_json("s", "u"), {})
            self.assertEqual(post.call_count, 2)
            sleep.assert_called_once_with(3)
            self.assertEqual(post.call_args_list[0].args[0].data, post.call_args_list[1].args[0].data)


class LedgerTest(unittest.TestCase):
    def test_success_records_usage(self):
        client = llm.LlmClient(_cfg())
        with mock.patch.object(llm.urllib.request, "urlopen",
                               lambda *a, **k: _Resp(_reply('{"ok": true}'))):
            self.assertEqual(client.chat_json("s", "u", tag="design|tasks"), {"ok": True})
        ledger = client.ledger()
        self.assertEqual((ledger["calls"], ledger["ok"], ledger["fail"]), (1, 1, 0))
        self.assertEqual((ledger["prompt_tokens"], ledger["completion_tokens"]), (10, 5))

    def test_hook_receives_each_call(self):
        seen = []
        client = llm.LlmClient(_cfg())
        client.hook = seen.append
        with mock.patch.object(llm.urllib.request, "urlopen",
                               lambda *a, **k: _Resp(_reply("{}"))):
            client.chat_json("s", "u", tag="review|judge")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["tag"], "review|judge")
        self.assertTrue(seen[0]["ok"])


if __name__ == "__main__":
    unittest.main()
