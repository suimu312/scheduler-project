"""冒烟测试：wordcount 能被导入，入口能跑通。"""

from __future__ import annotations

import importlib
import unittest

MODULE = "wordcount"


class SmokeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = importlib.import_module(MODULE)

    def test_has_entry(self) -> None:
        self.assertTrue(callable(getattr(self.module, "main", None)))

    def test_main_returns_zero(self) -> None:
        self.assertEqual(self.module.main([]), 0)


if __name__ == "__main__":
    unittest.main()
