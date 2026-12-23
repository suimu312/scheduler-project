"""网页产物静态测试：不靠浏览器，也能验证结构与资源引用完整。"""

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
        assets = re.findall(r'(?:src|href)="([^"]+)"', html)
        for asset in assets:
            if asset.startswith(("http://", "https://", "#")):
                continue
            self.assertTrue((ROOT / asset).exists(), f"引用的资源不存在：{asset}")

    def test_script_has_logic(self):
        script = ROOT / "app.js"
        self.assertTrue(script.exists(), "缺少 app.js")
        code = script.read_text(encoding="utf-8")
        self.assertIn("addEventListener", code, "脚本没有事件绑定，页面不会有交互")


if __name__ == "__main__":
    unittest.main()
