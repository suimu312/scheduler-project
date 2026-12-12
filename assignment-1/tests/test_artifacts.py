# -*- coding: utf-8 -*-
"""工件版本化：版本递增、旧版置 superseded、当前版本副本、inputs 链。

这一组盯的是「同一输出目录重跑两次，能不能看出改了什么」——
版本链唯一的用处就是这个，做不到就等于多了一堆同内容文件。
"""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

import _support  # noqa: F401
import artifacts


class FrontMatterTests(unittest.TestCase):
    def test_roundtrip(self):
        meta = {"id": "a1-x/requirement", "kind": "requirement", "status": "approved",
                "version": 2, "inputs": ["proposal.v1", "discussion.v1"],
                "created": "2026-12-10T17:00:00+08:00"}
        text = artifacts.front_matter(meta) + "\n# 正文\n"
        back = artifacts.parse_front_matter(text)
        self.assertEqual(back["kind"], "requirement")
        self.assertEqual(back["version"], "2")
        self.assertEqual(back["inputs"], ["proposal.v1", "discussion.v1"])
        self.assertTrue(text.startswith("---\n"))

    def test_no_front_matter_returns_empty(self):
        self.assertEqual(artifacts.parse_front_matter("# 只有正文\n"), {})

    def test_list_field_survives_newline_in_value(self):
        """值里有换行会把 YAML 冲坏，写的时候必须压掉。"""
        text = artifacts.front_matter({"id": "a\nb", "inputs": ["c\nd"]})
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), 4)          # --- / id / inputs / ---
        self.assertEqual(lines[1], "id: a b")


class WriteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.store = artifacts.ArtifactStore(self.root, "a1-test")

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_write_is_v1_and_creates_current_copy(self):
        got = self.store.write("requirement", "# 需求\n", status="approved")
        self.assertEqual(got["version"], 1)
        self.assertTrue((self.root / "artifacts" / "requirement.v1.md").exists())
        current = (self.root / "artifacts" / "requirement.md").read_text(encoding="utf-8")
        self.assertIn("version: 1", current)
        self.assertIn("# 需求", current)

    def test_second_write_supersedes_previous(self):
        self.store.write("design", "# 初稿\n", status="draft")
        got = self.store.write("design", "# 终稿\n", status="approved")
        self.assertEqual(got["version"], 2)

        v1 = (self.root / "artifacts" / "design.v1.md").read_text(encoding="utf-8")
        v2 = (self.root / "artifacts" / "design.v2.md").read_text(encoding="utf-8")
        self.assertIn("status: superseded", v1)
        self.assertIn("# 初稿", v1)                 # 正文一个字不能动
        self.assertIn("status: approved", v2)

        current = (self.root / "artifacts" / "design.md").read_text(encoding="utf-8")
        self.assertEqual(current, v2)

    def test_index_tracks_every_version_and_its_status(self):
        self.store.write("review", "第一版\n", status="reviewed")
        self.store.write("review", "第二版\n", status="reviewed")
        index = json.loads((self.root / "artifacts" / "index.json").read_text(encoding="utf-8"))
        entry = index["kinds"]["review"]
        self.assertEqual(entry["current"], "review.v2.md")
        self.assertEqual(entry["version"], 2)
        self.assertEqual([v["version"] for v in entry["versions"]], [1, 2])
        self.assertEqual(entry["versions"][0]["status"], "superseded")   # 和文件里一致
        self.assertEqual(index["run_id"], "a1-test")

    def test_inputs_become_a_chain(self):
        self.store.write("proposal", "方案\n")
        self.store.write("requirement", "需求\n", inputs=["proposal.v1"])
        self.store.write("design", "设计\n", inputs=["requirement.v1"])
        self.assertEqual(self.store.chain(), {"proposal": [], "requirement": ["proposal.v1"],
                                             "design": ["requirement.v1"]})

    def test_reopening_keeps_counting(self):
        """换一个 store 实例（等于进程重启）也要接着上一版，不能退回 v1 覆盖。"""
        self.store.write("proposal", "一\n")
        reopened = artifacts.ArtifactStore(self.root, "a1-test")
        self.assertEqual(reopened.write("proposal", "二\n")["version"], 2)

    def test_unknown_kind_or_status_raises(self):
        with self.assertRaises(ValueError):
            self.store.write("changelog", "x")
        with self.assertRaises(ValueError):
            self.store.write("proposal", "x", status="done")

    def test_corrupt_index_falls_back_to_empty(self):
        (self.root / "artifacts").mkdir(parents=True, exist_ok=True)
        (self.root / "artifacts" / "index.json").write_text("{坏掉的", encoding="utf-8")
        store = artifacts.ArtifactStore(self.root, "a1-test")
        self.assertEqual(store.write("proposal", "x")["version"], 1)


if __name__ == "__main__":
    unittest.main()
