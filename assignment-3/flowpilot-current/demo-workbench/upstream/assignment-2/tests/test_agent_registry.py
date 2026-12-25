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

MODEL_TODO = '''"""模型生成版待办模块：行为真的能跑通，才能通过校验。"""

import json
from pathlib import Path

STORE = Path(__file__).with_name("todos.json")


def load():
    if not STORE.exists():
        return []
    return json.loads(STORE.read_text(encoding="utf-8"))


def save(items):
    STORE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def add(title, priority="normal"):
    items = load()
    item = {"id": (items[-1]["id"] + 1) if items else 1, "title": title,
            "priority": priority, "done": False}
    items.append(item)
    save(items)
    return item


def list_all():
    return load()


def mark_done(item_id):
    items = load()
    for item in items:
        if item["id"] == item_id:
            item["done"] = True
    save(items)


def delete(item_id):
    save([item for item in load() if item["id"] != item_id])


def main():
    print("model generated")


if __name__ == "__main__":
    main()
'''

# 逻辑错（delete 只标记不删除）：静态检查全过，只有行为探针能拦下
BROKEN_TODO = MODEL_TODO.replace(
    '''def delete(item_id):
    save([item for item in load() if item["id"] != item_id])''',
    '''def delete(item_id):
    items = load()
    for item in items:
        if item["id"] == item_id:
            item["done"] = True
    save(items)''',
)


class FakeResponse:
    def __init__(self, text: str) -> None:
        self.text = text
        self.model = "fake-qwen-plus"
        self.mode = "live"
        self.called = True
        self.usage: dict = {}


class FakeClient:
    """按顺序返回预设内容；返回 String 时每次都给同一份。"""

    def __init__(self, text) -> None:
        self.texts = list(text) if isinstance(text, (list, tuple)) else None
        self.text = text if self.texts is None else self.texts[0]
        self.calls: list[str] = []

    def call(self, *args: object, **kwargs: object) -> FakeResponse:
        prompt = args[0] if args else kwargs.get("prompt", "")
        self.calls.append(prompt if isinstance(prompt, str) else "")
        if self.texts:
            self.text = self.texts[0] if len(self.texts) == 1 else self.texts.pop(0)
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

    def test_missing_main_guard_is_rejected(self) -> None:
        """有 main() 没有 __main__ 守卫：命令行跑起来静默退出，必须拦下。"""
        no_guard = MODEL_TODO.replace(
            '\n\nif __name__ == "__main__":\n    main()\n', "\n"
        )
        with patch.object(registry, "_execution_client", return_value=FakeClient(no_guard)):
            result = registry.dispatch(self.env, self.workspace, mode="live")
        self.assertIn("__main__", result.summary)
        content = (self.workspace / "todo.py").read_text(encoding="utf-8")
        self.assertIn('if __name__ == "__main__"', content)

    def test_model_logic_bug_is_caught_by_probe_and_fixed_on_retry(self) -> None:
        """模型把 delete 写成只标记：静态检查看不出，行为探针拦下并让它自己修好。"""
        client = FakeClient([BROKEN_TODO, MODEL_TODO])
        with patch.object(registry, "_execution_client", return_value=client):
            result = registry.dispatch(self.env, self.workspace, mode="live")
        self.assertEqual(len(client.calls), 2, "应当带着失败原因再让模型修一次")
        self.assertIn("PROBE-FAIL", client.calls[1])
        self.assertTrue(result.model_called)
        self.assertNotIn("回退模板", result.summary)
        content = (self.workspace / "todo.py").read_text(encoding="utf-8")
        self.assertIn("save([item for item in load()", content)

    def test_model_logic_bug_falls_back_when_retry_still_broken(self) -> None:
        client = FakeClient([BROKEN_TODO, BROKEN_TODO])
        with patch.object(registry, "_execution_client", return_value=client):
            result = registry.dispatch(self.env, self.workspace, mode="live")
        self.assertIn("行为探针", result.summary)
        self.assertIn("已回退模板", result.summary)
        content = (self.workspace / "todo.py").read_text(encoding="utf-8")
        self.assertIn("def delete", content)
        # 兜底模板本身必须是行为正确的（跑一遍探针确认）
        self.assertIsNone(registry._behavior_probe("todo.py", content, self.workspace))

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
