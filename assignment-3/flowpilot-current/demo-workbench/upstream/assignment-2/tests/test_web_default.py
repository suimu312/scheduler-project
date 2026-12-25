"""默认产物必须是网页，不是命令行工具。

背景：作业 2 的交付物是可在浏览器打开的静态站点。曾因默认规格钉死在
todo-cli-full.json，导致不传 --spec 时跑出 todo.py 命令行工具。本测试锁死：
默认规格指向网页规格、默认端到端产出 index.html 三件套、CLI 仅显式可选。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / "src"
SAMPLES = ROOT / "samples" / "design-specs"
for candidate in (str(SRC), str(ROOT), str(SRC.parent.parent)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import pipeline as flow  # noqa: E402
import main as a2_main  # noqa: E402
import decompose_extended as de  # noqa: E402
from acceptance import detect_kind  # noqa: E402


class WebDefaultTest(unittest.TestCase):
    def test_pipeline_default_spec_is_web(self) -> None:
        self.assertEqual(flow.DEFAULT_SPEC.name, "todo-web.json",
                         "流水线默认规格必须是网页规格")
        spec = json.loads(flow.DEFAULT_SPEC.read_text(encoding="utf-8"))
        self.assertEqual(detect_kind(spec), "web", "默认规格须被识别为网页业务")
        self.assertIn("web_app", spec, "网页规格须带 web_app 业务模型")

    def test_main_default_spec_is_web(self) -> None:
        self.assertEqual(a2_main.DEFAULT_SPEC.name, "todo-web.json",
                         "一键入口默认规格必须是网页规格")

    def test_coder_fallback_is_html_not_cli(self) -> None:
        """需求文本未写产物名时，coder 兜底应是网页而非 todo.py。"""
        spec = {"spec_id": "S", "requirements": ["实现核心功能"], "tasks": []}
        tasks = de.decompose_extended(spec)
        coders = [t for t in tasks if t.role == "coder"]
        self.assertTrue(coders, "应拆出 coder 任务")
        for task in coders:
            self.assertIn("index.html", task.outputs,
                          "coder 默认产物应是 index.html，不得退回 todo.py")

    def test_default_pipeline_emits_web_artifacts(self) -> None:
        """端到端：不传 --spec 跑默认流程，final-project 应是网页三件套。"""
        with tempfile.TemporaryDirectory(prefix="a2-web-default-") as tmp:
            out = Path(tmp)
            rc = flow.run_pipeline([
                "--mode", "offline", "--output-dir", str(out),
            ])
            self.assertEqual(rc, 0, "默认流程应跑通")
            project = out / "final-project"
            for name in ("index.html", "styles.css", "app.js"):
                self.assertTrue((project / name).exists(), f"应产出网页文件 {name}")
            self.assertFalse((project / "todo.py").exists(), "默认产物不得是命令行工具")
            report = json.loads((out / "test-report.json").read_text(encoding="utf-8"))
            biz = next((c for c in report["checks"]
                        if c.get("name") == "business-acceptance"), None)
            self.assertIsNotNone(biz)
            self.assertEqual(biz.get("kind"), "web")
            self.assertTrue(biz.get("passed"), "网页业务验收应通过")


if __name__ == "__main__":
    unittest.main(verbosity=2)
