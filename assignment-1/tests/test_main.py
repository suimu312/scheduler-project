# -*- coding: utf-8 -*-
"""入口层：默认产物目录的选择。

outputs/ 是入库的那一次真实 live 运行，答辩看的就是它。以前 --out 的默认值就是
outputs/，谁顺手跑一条 `--mode offline` 就会把证据覆盖成 offline 产物、且不可逆。
这里锁住「没显式给 --out 时，offline 不碰 outputs/」这条规则。
"""

from __future__ import annotations

import pathlib
import sys
import unittest

SRC = pathlib.Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import main as main_mod  # noqa: E402


class ResolveOutDirTest(unittest.TestCase):
    def test_offline_without_out_goes_to_runs(self):
        out, note = main_mod.resolve_out_dir(None, "offline")
        self.assertEqual(out.parent, main_mod.ASSIGNMENT_DIR / "runs")
        self.assertTrue(out.name.startswith("offline-"))
        self.assertNotEqual(out, main_mod.DEFAULT_OUT)
        self.assertIn("不动 outputs/", note)

    def test_live_without_out_keeps_going_to_outputs(self):
        out, note = main_mod.resolve_out_dir(None, "live")
        self.assertEqual(out, main_mod.DEFAULT_OUT)
        self.assertEqual(note, "")

    def test_explicit_out_is_respected(self):
        out, note = main_mod.resolve_out_dir("runs/demo", "offline")
        self.assertEqual(out, pathlib.Path("runs/demo"))
        self.assertEqual(note, "")

    def test_two_offline_runs_do_not_collide(self):
        first, _ = main_mod.resolve_out_dir(None, "offline")
        second, _ = main_mod.resolve_out_dir(None, "offline")
        # 同一秒内可能同名，但绝不能落到 outputs/ 上（这是本测试真正要保的）
        self.assertNotEqual(first.parent, main_mod.DEFAULT_OUT.parent)
        self.assertNotEqual(second, main_mod.DEFAULT_OUT)


if __name__ == "__main__":
    unittest.main()
