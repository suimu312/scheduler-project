"""todo.py 的自动化测试：覆盖添加、列表、完成、删除。

用例之间彻底隔离：每个用例把被测模块复制到独立临时目录并从那里加载，
不依赖模块内部的存储变量名（模型生成的实现可能叫 STORE，也可能叫 TODOS_FILE），
这样无论 todo.py 是模板还是模型生成的，这套测试都能真实跑起来。
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("todo.py")


class TodoTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self._cwd = Path.cwd()
        module_copy = self.dir / "todo.py"
        shutil.copy2(MODULE_PATH, module_copy)
        _spec = importlib.util.spec_from_file_location("todo_under_test", module_copy)
        self.todo = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(self.todo)
        os.chdir(self.dir)  # 兜住按工作目录落盘的实现

    def tearDown(self) -> None:
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_add_and_list(self) -> None:
        item = self.todo.add("写报告", "high")
        self.assertEqual(item["title"], "写报告")
        self.assertEqual(item["priority"], "high")
        self.assertEqual(len(self.todo.list_all()), 1)

    def test_done_and_delete(self) -> None:
        item = self.todo.add("任务一")
        done = self.todo.mark_done(item["id"])
        self.assertIsNotNone(done)
        self.assertTrue(done["done"])
        self.assertTrue(self.todo.delete(item["id"]))
        self.assertEqual(self.todo.list_all(), [])

    def test_missing_item(self) -> None:
        """完成/删除不存在的 ID：返回空，不抛异常。"""
        self.assertIsNone(self.todo.mark_done(999))
        self.assertFalse(self.todo.delete(999))


if __name__ == "__main__":
    unittest.main()
