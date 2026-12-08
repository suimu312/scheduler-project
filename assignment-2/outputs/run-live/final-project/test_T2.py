"""todo.py 的自动化测试：覆盖添加、列表、完成、删除。"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("todo.py")
_spec = importlib.util.spec_from_file_location("todo_under_test", MODULE_PATH)
todo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(todo)


class TodoTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        todo.STORE = Path(self._tmp.name) / "todos.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_add_and_list(self) -> None:
        item = todo.add("写报告", "high")
        self.assertEqual(item["title"], "写报告")
        self.assertEqual(item["priority"], "high")
        self.assertEqual(len(todo.list_all()), 1)

    def test_done_and_delete(self) -> None:
        item = todo.add("任务一")
        done = todo.mark_done(item["id"])
        self.assertIsNotNone(done)
        self.assertTrue(done["done"])
        self.assertTrue(todo.delete(item["id"]))
        self.assertEqual(todo.list_all(), [])

    def test_missing_item(self) -> None:
        """完成/删除不存在的 ID：返回空，不抛异常。"""
        self.assertIsNone(todo.mark_done(999))
        self.assertFalse(todo.delete(999))


if __name__ == "__main__":
    unittest.main()
