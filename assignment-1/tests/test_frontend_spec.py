# -*- coding: utf-8 -*-
"""前端样式契约：token 解析、双主题成对、指纹稳定、前端任务合规。"""

from __future__ import annotations

import unittest

import _support  # noqa: F401

import frontend_spec
import requirement


class TokenParsingTest(unittest.TestCase):
    def test_light_and_dark_tokens_come_from_the_asset(self):
        spec = frontend_spec.build()
        self.assertEqual(spec["id"], "glassmorphism-v1")
        light = spec["tokens"]["light"]["color"]
        dark = spec["tokens"]["dark"]["color"]
        self.assertEqual(light["accent"], "#4f46e5")
        self.assertEqual(dark["accent"], "#8b8bf5")
        self.assertIn("radius", spec["tokens"]["light"]["shape"])

    def test_every_light_token_has_a_dark_counterpart(self):
        """双主题必须成对：深色主题没声明的 token 也要有生效值（继承浅色）。"""
        spec = frontend_spec.build()
        rows = frontend_spec.token_table(spec)
        self.assertTrue(rows)
        for row in rows:
            self.assertTrue(row["light"].strip(), row["token"])
            self.assertTrue(row["dark"].strip(), row["token"])

    def test_fingerprint_is_stable_across_calls(self):
        """同一套设计系统必须同一个指纹：两次跑产物才可比对。"""
        self.assertEqual(frontend_spec.build()["fingerprint"],
                         frontend_spec.build()["fingerprint"])

    def test_css_asset_is_the_single_source_of_truth(self):
        css = frontend_spec.css_text()
        self.assertIn("--accent", css)
        self.assertIn('[data-theme="dark"]', css)
        self.assertEqual(css, frontend_spec.ASSET_PATH.read_text(encoding="utf-8"))

    def test_asset_sha256_matches_the_file_bytes(self):
        """asset_sha256 必须对原始字节成立，作业3 才能直接比对文件。

        `_read_asset()` 走的是 `read_text()`，Python 会把 CRLF 统一成 LF；
        如果资产文件本身是 CRLF，算出来的哈希就跟文件原始字节对不上——
        作业3 拿 `asset_sha256` 比对 `assets/design-system.css` 必然失败。
        这里直接按字节算一遍，逼着资产保持 LF 行尾。
        """
        import hashlib
        raw = frontend_spec.ASSET_PATH.read_bytes()
        self.assertNotIn(b"\r\n", raw, "样式资产出现了 CRLF 行尾，asset_sha256 会与文件字节对不上")
        self.assertEqual(frontend_spec.build()["asset_sha256"],
                         hashlib.sha256(raw).hexdigest())

    def test_emitted_css_matches_the_asset_byte_for_byte(self):
        """产物 frontend-style.css 必须与入库资产逐字节相同（作业3 直接贴）。"""
        import hashlib
        self.assertEqual(hashlib.sha256(frontend_spec.css_text().encode("utf-8")).hexdigest(),
                         hashlib.sha256(frontend_spec.ASSET_PATH.read_bytes()).hexdigest())

    def test_markdown_contains_tokens_components_and_rules(self):
        text = frontend_spec.to_markdown()
        self.assertIn("## 二、设计 token", text)
        self.assertIn("## 三、组件配方", text)
        self.assertIn("## 五、硬性规则", text)
        self.assertIn("```css", text)


class FrontendRequirementTest(unittest.TestCase):
    def test_requirement_item_is_written_by_program_not_model(self):
        item = frontend_spec.requirement_item()
        self.assertIn("glassmorphism-v1", item["ears"])
        self.assertEqual(item["origin"], "design-system")
        for acceptance in item["acceptance"]:
            lowered = acceptance.lower()
            self.assertTrue(all(word in lowered for word in ("given", "when", "then")))

    def test_apply_frontend_requirement_appends_once(self):
        spec = {"requirements": [
            {"id": "R1", "title": "借用登记", "ears": "WHEN a, THE SYSTEM SHALL b",
             "priority": "must", "source": "原始需求", "acceptance": []}]}
        requirement.apply_frontend_requirement(spec)
        self.assertEqual(len(spec["requirements"]), 2)
        self.assertEqual(spec["requirements"][1]["id"], "R2")
        self.assertEqual(spec["requirements"][1]["origin"], "design-system")
        self.assertIn("frontend", spec)
        # 再调一次不能重复追加
        requirement.apply_frontend_requirement(spec)
        self.assertEqual(len(spec["requirements"]), 2)

    def test_existing_ids_are_not_renumbered(self):
        spec = {"requirements": [
            {"id": "R1", "ears": "a", "acceptance": []},
            {"id": "R2", "ears": "b", "acceptance": []}]}
        requirement.apply_frontend_requirement(spec)
        self.assertEqual([r["id"] for r in spec["requirements"]], ["R1", "R2", "R3"])


class FrontendValidationTest(unittest.TestCase):
    def test_missing_ui_task_is_reported(self):
        spec = {"tasks": [{"task_id": "T1", "name": "存储", "module": "store",
                           "kind": "code", "description": "建表"}]}
        findings = frontend_spec.validate_frontend(spec, {})
        self.assertTrue(findings)
        self.assertEqual(findings[0]["severity"], "major")

    def test_ui_task_without_tokens_is_reported(self):
        spec = {"tasks": [{"task_id": "T7", "name": "界面", "module": "ui", "kind": "code",
                           "description": "做一个好看的界面", "acceptance": []}]}
        findings = frontend_spec.validate_frontend(spec, {})
        self.assertTrue(findings)
        self.assertIn("token", findings[0]["message"])

    def test_ui_task_with_tokens_passes(self):
        spec = {"tasks": [{"task_id": "T7", "name": "界面", "module": "ui", "kind": "code",
                           "description": "颜色用 var(--accent)，卡片用 --card，圆角 --radius，"
                                          "阴影 --shadow-2，模糊 --glass-blur，字体 --font",
                           "acceptance": []}]}
        self.assertEqual(frontend_spec.validate_frontend(spec, {}), [])


if __name__ == "__main__":
    unittest.main()
