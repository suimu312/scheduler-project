"""基线取样器的可用性判定（D / OBS-02）。

取样器不是"算个平均数就完事"——它的主要职责是**敢说这条基线不可用**。
现网 7 个阶段全部判成不可用，这个结论要是错了，OBS-02 的汇报口径就跟着错，
所以这里把三种"不可用"的判定各钉一个测试。

运行：python -m unittest tests.test_stage_baseline -v
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from observability import signals as sig  # noqa: E402


def _load_tool():
    """tools/ 不是包，按文件路径加载，避免为了一个测试去动包结构。"""
    path = ROOT / "tools" / "stage_baseline.py"
    spec = importlib.util.spec_from_file_location("stage_baseline_tool", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


tool = _load_tool()


class TestBaselineUsability(unittest.TestCase):
    def test_diverse_samples_are_usable(self):
        """样本够、取值分散、p95 为正 → 可用，阈值才有分辨力。"""
        rows = tool.summarise({"P3": [800, 900, 1000, 1200, 3000, 5000]})
        self.assertTrue(rows["P3"]["usable"])
        self.assertEqual(rows["P3"]["samples"], 6)
        self.assertEqual(rows["P3"]["p95_ms"], 5000)

    def test_two_distinct_values_are_unusable(self):
        """现网的真实形状：事件 ts 精度秒级，样本只取到 0 与 1000 → 判不可用。"""
        rows = tool.summarise({"P3": [0, 0, 0, 1000, 0, 0]})
        self.assertFalse(rows["P3"]["usable"])
        self.assertIn("ts 精度", rows["P3"]["reason"])

    def test_zero_p95_is_unusable(self):
        """p95 = 0 时 2×p95 还是 0，任何停留都算超时——这种基线不能拿去判。"""
        rows = tool.summarise({"P5": [0, 0, 0, 0, 0, 0]})
        self.assertFalse(rows["P5"]["usable"])
        self.assertEqual(rows["P5"]["p95_ms"], 0.0)

    def test_p95_can_hide_a_single_slow_sample(self):
        """P5 的真实现象：27 个样本里 1 次 1000ms，p95 仍然是 0。

        这不是 bug，是分位数的性质；但汇报时若只说"P95 为 0 说明没慢过"就错了。
        判定层不依赖 max，取样器把 max 一起报出来，就是为了让人能看见这个长尾。
        """
        rows = tool.summarise({"P5": [0] * 26 + [1000]})
        self.assertEqual(rows["P5"]["p95_ms"], 0.0)
        self.assertEqual(rows["P5"]["max_ms"], 1000.0)
        self.assertEqual(rows["P5"]["nonzero"], 1)

    def test_few_samples_are_unusable(self):
        rows = tool.summarise({"P4": [0, 500, 1200]})
        self.assertFalse(rows["P4"]["usable"])
        self.assertIn("少于门槛", rows["P4"]["reason"])

    def test_yaml_snippet_marks_status(self):
        """生成的 yaml 片段必须带 status，否则人手抄进 signals.yaml 时会把不可用的当可用。"""
        rows = tool.summarise({"P3": [0, 1000], "P9": [700, 800, 900, 1000, 1100, 1200]})
        snippet = tool.yaml_snippet(rows)
        self.assertIn("P3:", snippet)
        self.assertIn("status: unusable", snippet)
        self.assertIn("status: usable", snippet)
        self.assertIn(f"fallback_ceiling_ms: {sig.FALLBACK_DWELL_CEILING_MS}", snippet)


if __name__ == "__main__":
    unittest.main()
