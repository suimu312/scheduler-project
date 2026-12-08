"""成员 B 执行器测试：live 模式真实生成、校验回退、模型配置独立。

运行：python -m unittest discover -s assignment-2/tests -p "test_*.py"
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
REPO_ROOT = HERE.parent.parent
for candidate in (str(SRC), str(HERE.parent), str(REPO_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import agents.registry as registry  # noqa: E402
from contracts import TaskEnvelope  # noqa: E402

MODEL_TODO = '''def add(title, priority="normal"):
    return {"title": title, "priority": priority}


def list_all():
    return []


def mark_done(item_id):
    return None


def delete(item_id):
    return True


def main():
    print("model generated")
'''


class FakeResponse:
    def __init__(self, text: str) -> None:
        self.text = text
        self.model = "fake-qwen-plus"
        self.mode = "live"
        self.called = True
        self.usage: dict = {}


class FakeClient:
    def __init__(self, text: str) -> None:
        self.text = text

    def call(self, *args: object, **kwargs: object) -> FakeResponse:
        return FakeResponse(self.text)


class AgentRegistryTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-registry-")
        self.workspace = Path(self._tmp.name)
        self.env = TaskEnvelope(
            "T1", "dev", "实现核心模块", outputs=["todo.py"], spec_ref="REQ-1"
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_offline_never_calls_model(self) -> None:
        with patch.object(registry, "_execution_client", side_effect=AssertionError("不应调用模型")):
            result = registry.dispatch(self.env, self.workspace, mode="offline")
        self.assertFalse(result.model_called)
        self.assertTrue((self.workspace / "todo.py").exists())

    def test_live_model_content_is_written(self) -> None:
        with patch.object(registry, "_execution_client", return_value=FakeClient(MODEL_TODO)):
            result = registry.dispatch(self.env, self.workspace, mode="live")
        self.assertTrue(result.model_called)
        self.assertEqual(result.model, "fake-qwen-plus")
        content = (self.workspace / "todo.py").read_text(encoding="utf-8")
        self.assertEqual(content.strip(), MODEL_TODO.strip())
        self.assertIn("模型真实生成 1 个", result.summary)

    def test_markdown_fence_is_stripped(self) -> None:
        fenced = "```python\n" + MODEL_TODO + "```\n"
        with patch.object(registry, "_execution_client", return_value=FakeClient(fenced)):
            result = registry.dispatch(self.env, self.workspace, mode="live")
        self.assertTrue(result.model_called)
        content = (self.workspace / "todo.py").read_text(encoding="utf-8")
        self.assertEqual(content.strip(), MODEL_TODO.strip())
        self.assertNotIn("```", content)

    def test_invalid_generation_falls_back_to_template(self) -> None:
        with patch.object(registry, "_execution_client", return_value=FakeClient("def broken(")):
            result = registry.dispatch(self.env, self.workspace, mode="live")
        self.assertTrue(result.model_called)
        content = (self.workspace / "todo.py").read_text(encoding="utf-8")
        self.assertIn("STORE = Path", content)
        self.assertNotIn("def broken", content)
        self.assertIn("已回退模板", result.summary)

    def test_missing_contract_function_falls_back(self) -> None:
        """模型自造接口名（如 add_todo）必须被拦下并回退模板，保证集成可用。"""
        wrong_api = '''def add_todo(title):
    return {"title": title}


def main():
    pass
'''
        with patch.object(registry, "_execution_client", return_value=FakeClient(wrong_api)):
            result = registry.dispatch(self.env, self.workspace, mode="live")
        self.assertTrue(result.model_called)
        self.assertIn("契约函数", result.summary)
        content = (self.workspace / "todo.py").read_text(encoding="utf-8")
        self.assertIn("def add(title: str", content)
        self.assertNotIn("def add_todo", content)

    def test_unittest_mock_is_allowed_import(self) -> None:
        """unittest.mock 是标准库子模块，不应被误判为本地模块。"""
        env = TaskEnvelope("T2", "qa", "写测试", outputs=["test_t2.py"], spec_ref="REQ-2")
        valid_test = '''import unittest
from unittest.mock import patch


class T2(unittest.TestCase):
    def test_add(self):
        self.assertTrue(True)
'''
        with patch.object(registry, "_execution_client", return_value=FakeClient(valid_test)):
            result = registry.dispatch(env, self.workspace, mode="live")
        self.assertTrue(result.model_called)
        self.assertNotIn("回退模板", result.summary)

    def test_exec_config_is_independent(self) -> None:
        values = {
            "LLM_EXEC_API_KEY": "sk-exec",
            "LLM_EXEC_BASE_URL": "https://exec.example/v1",
            "LLM_EXEC_MODEL": "qwen-plus",
        }
        with patch.object(
            registry.os, "getenv", side_effect=lambda key, default=None: values.get(key, default)
        ), patch.object(registry, "get_client") as mocked:
            registry._execution_client("live")
        kwargs = mocked.call_args.kwargs
        self.assertEqual(kwargs["api_key"], "sk-exec")
        self.assertEqual(kwargs["base_url"], "https://exec.example/v1")
        self.assertEqual(kwargs["model"], "qwen-plus")


if __name__ == "__main__":
    unittest.main()
