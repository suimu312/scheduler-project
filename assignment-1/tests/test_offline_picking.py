# -*- coding: utf-8 -*-
"""规则引擎的功能点识别：既要认得准，也不能因为认不全就整块退回兜底。

回归的是一个真事故：社团报名样例里因为「提前提醒我一下」（说的是场地）命中
「提醒」、「统计人数」命中「统计」，需求规格里冒出「超期提醒（设备未归还）」
「月度借用报表导出（按设备汇总）」——主题对不上，演示时一眼看出硬凑。
"""

import json
import pathlib
import unittest

import _support  # noqa: F401  - 把 src/ 放进 import 路径
import offline

SAMPLES = pathlib.Path(__file__).resolve().parent.parent / "samples" / "inputs"


def _load(name):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


class CatalogPickingTest(unittest.TestCase):
    def test_single_keyword_hit_is_not_enough(self):
        """「提醒」一个词单独出现不算命中：它是通用词，任何主题都会提到。"""
        data = {"title": "社团", "raw_requirements": ["能不能提前提醒我一下"]}
        self.assertEqual(offline._pick_features(data), [])

    def test_club_sample_picks_three_relevant_features(self):
        picked = offline._picked_features(_load("club-signup.json"), 3)
        titles = [item["title"] for item in picked]
        self.assertEqual(titles, ["活动报名", "现场签到", "名单与人数统计"])
        self.assertNotIn("超期提醒", titles)
        self.assertNotIn("月度借用报表导出", titles)

    def test_lab_sample_still_uses_pure_catalog(self):
        picked = offline._picked_features(_load("lab-equipment.json"), 3)
        self.assertEqual([item["key"] for item in picked],
                         ["register", "query", "notify", "approve", "export"])
        self.assertFalse(any(item.get("fallback") for item in picked))

    def test_excluded_line_becomes_non_goal_not_feature(self):
        raw = _load("club-signup.json")
        excluded = offline._excluded_lines(raw)
        self.assertEqual(excluded, ["预算和物资这块不用管，先不做"])
        titles = [item["title"] for item in offline._picked_features(raw, 3)]
        self.assertNotIn("预算和物资这块不用管", titles)

    def test_partial_catalog_still_fills_up_to_floor(self):
        """目录只认出一条时，剩下的原始需求补成通用功能点，而不是整块退回兜底。"""
        data = {"title": "社团", "raw_requirements":
                ["学生能报名并且名额要卡住", "活动前一天发提醒邮件", "结束后导出名单"]}
        picked = offline._picked_features(data, 3)
        self.assertEqual(picked[0]["title"], "活动报名")          # 目录命中留下
        self.assertGreaterEqual(len(picked), 3)                  # 补齐到下限
        self.assertTrue(any(item.get("fallback") for item in picked[1:]))


if __name__ == "__main__":
    unittest.main()
