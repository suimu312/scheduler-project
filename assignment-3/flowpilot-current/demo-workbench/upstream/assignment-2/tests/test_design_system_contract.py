"""作业1固定样式契约：assets/design-system.css 唯一事实来源与 B 侧确定性套用。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agents import registry  # noqa: E402
from contracts import TaskEnvelope  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSET = REPO_ROOT / "assignment-1" / "assets" / "design-system.css"


def _web_workspace(folder: Path) -> Path:
    (folder / "input-spec.json").write_text(json.dumps({
        "spec_id": "web-style-test",
        "title": "单页旅行手册网站施工与验收规格",
        "goal": "交付一个可在浏览器打开的静态网页",
        "requirements": ["R1 页面含目的地选择与随机选择"],
        "tasks": [],
        "acceptance": ["页面含真实业务文案与交互"],
        "product_kind": "web",
    }, ensure_ascii=False), encoding="utf-8")
    return folder


def _envelope(filename: str) -> TaskEnvelope:
    return TaskEnvelope(
        task_id="A4", role="coder", description="生成网页静态文件",
        inputs=[], outputs=[filename], depends_on=[], acceptance=[], spec_ref="R1",
    )


class DesignSystemContractTest(unittest.TestCase):
    def test_asset_matches_runtime_css(self) -> None:
        self.assertTrue(ASSET.is_file(), "作业1固定样式资产缺失")
        asset = ASSET.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
        self.assertEqual(asset, registry.DESIGN_SYSTEM_CSS.replace("\r\n", "\n").strip())
        self.assertIn("--glass-blur", asset)
        self.assertIn('[data-theme="dark"]', asset)

    def test_styles_css_is_deterministic_without_model_call(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            workspace = _web_workspace(Path(folder))
            with patch.object(registry, "_execution_client", side_effect=AssertionError("不应调用模型")):
                content, called, model, error = registry._generate_content(
                    "styles.css", _envelope("styles.css"), "live", workspace
                )
            self.assertEqual(content, registry.DESIGN_SYSTEM_CSS)
            self.assertFalse(called)
            self.assertIsNone(model)
            self.assertIsNone(error)

    def test_index_html_must_use_design_system_classes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            workspace = _web_workspace(Path(folder))
            freeform = "<!doctype html><html><body><div class='workspace'><h1>旅行手册</h1></div></body></html>"
            error = registry._validate_content("index.html", freeform, workspace)
            self.assertIsNotNone(error)
            self.assertIn("assets/design-system.css", error or "")
            glass = (
                '<!doctype html><html><body><div class="app">'
                '<aside class="sidebar"><nav class="nav"><button class="nav-item">首页</button></nav></aside>'
                '<div class="main"><header class="topbar"></header><main class="content">'
                '<section class="stats"><div class="stat"><strong>3</strong></div></section>'
                '<div class="board"><div class="column"><div class="card">'
                '<button class="btn btn-primary">生成</button><span class="badge">参考</span>'
                '</div></div></div></main></div></div></body></html>'
            )
            self.assertIsNone(registry._validate_content("index.html", glass, workspace))
            bad_ref = glass.replace('<header class="topbar">', '<header class="topbar"><link rel="stylesheet" href="./assets/design-system.css">')
            ref_error = registry._validate_content("index.html", bad_ref, workspace)
            self.assertIsNotNone(ref_error)
            self.assertIn("./styles.css", ref_error or "")

    def test_prompt_locks_style_but_keeps_tests_generic(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            workspace = _web_workspace(Path(folder))
            html_prompt = registry._build_prompt("index.html", _envelope("index.html"), workspace)
            self.assertIn("assets/design-system.css", html_prompt)
            self.assertIn(".app/.sidebar/.topbar/.content", html_prompt)
            test_prompt = registry._build_prompt("test_web.py", _envelope("test_web.py"), workspace)
            self.assertIn("不要断言任何具体 CSS 变量名", test_prompt)


if __name__ == "__main__":
    unittest.main()
