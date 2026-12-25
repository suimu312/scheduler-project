"""可视化阶段命名契约测试：契约 JSON 与 pipeline.STAGES 逐阶段一致。

目的：锁死前后端阶段命名。可视化前端读契约 JSON 渲染阶段名/编号/侧别，
后端权威是 src/pipeline.py :: STAGES。若有人只改一边，本测试失败。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / "src"
CONTRACT = ROOT / "可视化组-阶段命名契约.json"
for candidate in (str(SRC), str(ROOT), str(SRC.parent.parent)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import pipeline as flow  # noqa: E402


class VisualContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        cls.stages = cls.contract["stages"]
        cls.authority = [(key, name, side) for key, name, side, _fn in flow.STAGES]

    def test_contract_file_exists_and_versioned(self) -> None:
        self.assertTrue(CONTRACT.exists(), "命名契约文件必须存在")
        self.assertTrue(self.contract.get("contract_version"), "契约必须有版本号")
        self.assertEqual(self.contract.get("authority"), "assignment-2/src/pipeline.py :: STAGES")

    def test_total_stage_count_matches_authority(self) -> None:
        self.assertEqual(self.contract["total_stages"], 11)
        self.assertEqual(len(self.stages), len(self.authority), "契约阶段数须等于 STAGES 阶段数")
        self.assertEqual(len(self.authority), 11, "权威流程应为 11 阶段")

    def test_each_stage_matches_pipelineverbatim(self) -> None:
        for i, (stage, (key, name, side)) in enumerate(zip(self.stages, self.authority), start=1):
            with self.subTest(stage=i):
                self.assertEqual(stage["id"], f"S{i}", f"第 {i} 阶段编号")
                self.assertEqual(stage["key"], key, f"S{i} 的 key 须与 STAGES 一致")
                self.assertEqual(stage["name"], name, f"S{i} 的标准名须与 STAGES 逐字一致")
                self.assertEqual(stage["side"], side, f"S{i} 的侧别须与 STAGES 一致")

    def test_state_file_naming_is_derived_from_index_and_key(self) -> None:
        for i, stage in enumerate(self.stages, start=1):
            with self.subTest(stage=stage["id"]):
                self.assertEqual(
                    stage["state_file"], f"stages/{i:02d}-{stage['key']}.json",
                    "状态文件路径须为 stages/NN-key.json，与阶段落盘一致",
                )

    def test_keys_are_unique_and_stage_ids_sequential(self) -> None:
        keys = [s["key"] for s in self.stages]
        ids = [s["id"] for s in self.stages]
        self.assertEqual(len(keys), len(set(keys)), "key 不得重复")
        self.assertEqual(ids, [f"S{i}" for i in range(1, 12)], "编号须为 S1–S11 连续")

    def test_deprecated_names_not_used_as_current_names(self) -> None:
        current = {s["name"] for s in self.stages} | {s["short"] for s in self.stages}
        current |= {s["key"] for s in self.stages}
        # 已作废 key 不得出现在现行 key/短标签里
        for bad in ("input", "deliver"):
            self.assertNotIn(bad, {s["key"] for s in self.stages}, f"不得使用旧 key {bad}")
        self.assertTrue(current.isdisjoint({"输出成果", "八阶段"}), "不得使用已作废名称")

    def test_side_split_is_four_planning_plus_seven_execution(self) -> None:
        sides = [s["side"] for s in self.stages]
        self.assertEqual(sides[:4], ["A"] * 4, "S1–S4 为规划侧")
        self.assertEqual(sides[4:], ["B"] * 7, "S5–S11 为执行侧")

    def test_default_product_is_web(self) -> None:
        prod = self.contract["default_product"]
        self.assertEqual(prod["kind"], "web", "默认产物必须是网页")
        self.assertEqual(prod["entry"], "final-project/index.html")
        self.assertIn("styles.css", prod["assets"])
        self.assertIn("app.js", prod["assets"])

    def test_cross_cutting_reports_declared(self) -> None:
        cross = self.contract["cross_cutting_reports"]
        for name in ("verification-report.json", "usage-report.json",
                     "pipeline-report.json", "events.jsonl"):
            self.assertIn(name, cross, f"跨阶段报告 {name} 须在契约中声明")


if __name__ == "__main__":
    unittest.main(verbosity=2)
