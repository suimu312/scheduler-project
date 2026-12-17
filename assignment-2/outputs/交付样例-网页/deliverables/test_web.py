"""网页产物验收测试：骨架 + 业务内容都真实存在。
业务断言确保网页内容确实来自设计规格，而不是写死的通用壳。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_NAME = "日常待办"
SEED_TITLE = "周五前交房租"


class WebArtifactTest(unittest.TestCase):
    def test_index_exists_and_is_html(self):
        index = ROOT / "index.html"
        self.assertTrue(index.exists(), "缺少 index.html")
        html = index.read_text(encoding="utf-8")
        for tag in ("<!doctype html>", "<html", "</html>", "<body"):
            self.assertIn(tag, html.lower())

    def test_referenced_assets_exist(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for asset in re.findall(r'(?:src|href)=["\']([^"\']+)["\']', html):
            if asset.startswith(("http://", "https://", "#", "data:")):
                continue
            self.assertTrue((ROOT / asset).exists(), f"引用的资源不存在：{asset}")

    def test_design_system_tokens_and_dark_theme(self):
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        for token in ("--accent", "--radius", "--font-serif", "--shadow-3", "transition"):
            self.assertIn(token, css, f"缺少设计 token：{token}")
        self.assertIn('[data-theme="dark"]', css, "缺少深色主题")

    def test_premium_visual_language(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("<symbol", html, "缺少内联 SVG 图标库")
        self.assertIn('<use href="#i-', html, "界面图标未使用统一线性图标")

    def test_glassmorphism_visual_system(self):
        """玻璃拟态骨架：半透明模糊、渐变氛围底、柔和阴影、大圆角必须齐全。"""
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn("backdrop-filter: blur", css, "缺少卡片毛玻璃模糊")
        self.assertIn("rgba(255,255,255,.55)", css, "缺少半透明白卡片底色")
        self.assertIn("radial-gradient", css, "缺少氛围光斑渐变")
        self.assertIn("linear-gradient", css, "缺少品牌色渐变点缀")
        self.assertIn("--glass-blur: 18px", css, "缺少统一玻璃模糊刻度")
        self.assertIn("--shadow-3", css, "缺少柔和扩散投影")
        self.assertIn("--radius: 16px", css, "卡片圆角未放大")

    def test_board_three_views_and_toolbar(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-view="active"', html)
        self.assertIn('data-view="done"', html)
        self.assertIn('data-layout="board"', html)
        self.assertIn('id="filter-priority"', html)
        self.assertIn('id="search"', html)

    def test_script_interactions_and_persistence(self):
        script = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("addEventListener", script)
        self.assertIn("localStorage", script)
        self.assertIn("toggleTheme", script)
        for act in ("toggle", "star", "edit", "del"):
            self.assertIn('"' + act + '"', script)

    def test_business_content_from_spec(self):
        """网页标题与示例数据必须来自设计规格，不能是写死的通用壳。"""
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        script = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn(APP_NAME, html, "网页标题未采用规格中的应用名")
        if SEED_TITLE:
            self.assertIn(SEED_TITLE, script, "示例数据未来自规格 web_app.seed")


if __name__ == "__main__":
    unittest.main()
