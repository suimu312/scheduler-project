# -*- coding: utf-8 -*-
"""文本相似度：分数要能复算，且对「加词/改写」不敏感、对「不相干」敏感。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401

from textsim import cluster_items, list_similarity, similarity, tokens


class SimilarityTest(unittest.TestCase):
    def test_same_text_is_one(self):
        self.assertEqual(similarity("借用登记", "借用登记"), 1.0)

    def test_prefix_extension_still_high(self):
        self.assertGreaterEqual(similarity("借用登记", "设备借用登记"), 0.7)
        self.assertGreaterEqual(similarity("设备借用登记", "借用登记"), 0.7)

    def test_paraphrase_short_vs_long(self):
        # 模型常把「月报导出」写成「月度借用报表导出」，不能因此判成两件事
        self.assertGreaterEqual(similarity("月报导出", "月度借用报表导出"), 0.45)

    def test_unrelated_is_low(self):
        self.assertLess(similarity("权限分级", "借用登记"), 0.25)

    def test_tokens_drop_stopwords(self):
        self.assertNotIn("系统", tokens("系统"))
        self.assertIn("登记", tokens("借用登记"))

    def test_list_similarity_dice(self):
        score, pairs, missing = list_similarity(
            ["借用登记", "空闲查询", "超期提醒"], ["借用登记", "空闲查询"])
        self.assertGreater(score, 0.7)
        self.assertEqual(len(pairs), 2)
        self.assertEqual(len(missing), 1)

    def test_list_similarity_empty(self):
        self.assertEqual(list_similarity([], [])[0], 1.0)
        self.assertEqual(list_similarity(["借用登记"], [])[0], 0.0)

    def test_cluster_items_groups_same_thing(self):
        clusters = cluster_items([["借用登记", "超期提醒"], ["设备借用登记"]])
        self.assertEqual(len(clusters), 2)
        holders = sorted(len(c["holders"]) for c in clusters)
        self.assertEqual(holders, [1, 2])


if __name__ == "__main__":
    unittest.main()
