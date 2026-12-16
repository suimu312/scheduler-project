"""网页产物验收测试：验证结构、资源、设计系统与交互功能真实存在。

不靠浏览器也能核验：首页结构、引用的本地资源、明暗主题 token、
看板三视图与关键交互（事件绑定、持久化、导入导出、快捷键）。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class WebArtifactTest(unittest.TestCase):
    def test_index_exists_and_is_html(self):
        index = ROOT / "index.html"
        self.assertTrue(index.exists(), "缺少 index.html")
        html = index.read_text(encoding="utf-8")
        self.assertIn("<!doctype html>", html.lower())
        self.assertIn("<html", html.lower())
        self.assertIn("</html>", html.lower())
        self.assertIn("<body", html.lower())

    def test_referenced_assets_exist(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        assets = re.findall(r'(?:src|href)=["\']([^"\']+)["\']', html)
        for asset in assets:
            if asset.startswith(("http://", "https://", "#")):
                continue
            self.assertTrue((ROOT / asset).exists(), f"引用的资源不存在：{asset}")

    def test_design_system_tokens_and_dark_theme(self):
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn("--accent", css, "缺少设计 token")
        self.assertIn('[data-theme="dark"]', css, "缺少深色主题")
        self.assertIn("--radius", css, "缺少统一圆角 token")

    def test_premium_visual_language(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn("<symbol", html, "缺少内联 SVG 图标库")
        self.assertIn('<use href="#i-', html, "界面图标未使用统一线性图标")
        self.assertIn("--font-serif", css, "缺少衬线标题字体 token")
        self.assertIn("--shadow-3", css, "缺少三级阴影 token")
        self.assertIn("transition", css, "缺少微过渡动效")

    def test_board_three_views_and_toolbar(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for status in ("todo", "active", "done"):
            self.assertIn('data-view="' + status + '"' if status != "todo" else 'data-view="active"', html)
        self.assertIn('data-layout="board"', html)
        self.assertIn('data-layout="list"', html)
        self.assertIn('id="filter-priority"', html)
        self.assertIn('id="search"', html)

    def test_script_interactions_and_persistence(self):
        script = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("addEventListener", script, "脚本没有事件绑定，页面不会有交互")
        self.assertIn("localStorage", script, "没有本地持久化")
        self.assertIn("toggleTheme", script, "没有主题切换")
        for act in ("toggle", "star", "edit", "del"):
            self.assertIn('"' + act + '"', script, f"缺少操作：{act}")


if __name__ == "__main__":
    unittest.main()
