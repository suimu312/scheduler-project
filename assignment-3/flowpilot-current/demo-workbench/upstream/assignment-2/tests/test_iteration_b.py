"""成员 B 迭代项回归测试：P0-5 真实测试套件验收、P0-6 证据包、
P1-4 角色分层选模、P2-3 封存冷启复验。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "assignment-2" / "src"
sys.path.insert(0, str(SRC))

import acceptance  # noqa: E402
import delivery  # noqa: E402
import evidence  # noqa: E402
import integrator  # noqa: E402
import page_kit  # noqa: E402
from agents import registry  # noqa: E402
from unittest.mock import patch  # noqa: E402

SPEC_WORDCOUNT = ROOT / "assignment-2" / "samples" / "design-specs" / "wordcount-cli.json"
SPEC_WEB = ROOT / "assignment-2" / "samples" / "design-specs" / "todo-web.json"
SPEC_DIR = ROOT / "assignment-2" / "samples"


def _web_project(path: Path) -> Path:
    """用真实网页模板搭一个最小网页产物，供验收测试使用。"""
    path.mkdir(parents=True, exist_ok=True)
    (path / "index.html").write_text(acceptance.WEB_INDEX_HTML, encoding="utf-8")
    (path / "styles.css").write_text(acceptance.WEB_STYLES_CSS, encoding="utf-8")
    (path / "app.js").write_text(acceptance.WEB_APP_JS, encoding="utf-8")
    (path / "test_web.py").write_text(acceptance.WEB_TEST, encoding="utf-8")
    return path


class TestSuiteAcceptanceTest(unittest.TestCase):
    """P0-5：项目自带测试套件真跑，失败用例不能被放过。"""

    def test_run_test_suite_reports_case_results(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-suite-") as tmp:
            project = Path(tmp)
            (project / "mymod.py").write_text("def ok():\n    return True\n", encoding="utf-8")
            (project / "test_mymod.py").write_text(
                "import unittest\nimport mymod\n"
                "class T(unittest.TestCase):\n"
                "    def test_ok(self):\n        self.assertTrue(mymod.ok())\n",
                encoding="utf-8",
            )
            suite = acceptance.run_test_suite(project)
            self.assertTrue(suite["executed"])
            self.assertTrue(suite["passed"])
            self.assertEqual(suite["exit_code"], 0)
            self.assertIn("test_ok", str(suite["case_results"]))

    def test_business_check_fails_when_project_suite_fails(self) -> None:
        """探针通过但测试套件里有失败用例 → 整体必须判失败。"""
        with tempfile.TemporaryDirectory(prefix="a2-suite-fail-") as tmp:
            project = Path(tmp)
            (project / "wordcount.py").write_text(acceptance.WORDCOUNT_PY, encoding="utf-8")
            (project / "test_broken.py").write_text(
                "import unittest\n"
                "class T(unittest.TestCase):\n"
                "    def test_always_fails(self):\n        self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )
            spec = json.loads(SPEC_WORDCOUNT.read_text(encoding="utf-8"))
            report = acceptance.business_check(project, spec)
            self.assertTrue(report.get("probe_passed"), "确定性探针本身应通过")
            self.assertFalse(report["passed"], "测试套件失败时整体必须判失败")
            self.assertEqual(report["status"], "功能未完成")
            self.assertIn("测试套件", report["evidence"])
            self.assertFalse(report["suite"]["passed"])

    def test_no_test_file_falls_back_to_probe(self) -> None:
        """没有测试文件时靠探针兜底，兼容老项目，不误判失败。"""
        with tempfile.TemporaryDirectory(prefix="a2-nosuite-") as tmp:
            project = Path(tmp)
            (project / "wordcount.py").write_text(acceptance.WORDCOUNT_PY, encoding="utf-8")
            spec = json.loads(SPEC_WORDCOUNT.read_text(encoding="utf-8"))
            report = acceptance.business_check(project, spec)
            self.assertTrue(report["passed"])
            self.assertFalse(report["suite"]["executed"])


class WebArtifactAcceptanceTest(unittest.TestCase):
    """网页产物：真起 HTTP 服务验收可访问性；资源缺失/套件失败都不许放过。"""

    @staticmethod
    def _spec() -> dict:
        return json.loads(SPEC_WEB.read_text(encoding="utf-8"))

    def test_web_spec_is_detected_as_implemented(self) -> None:
        spec = self._spec()
        self.assertEqual(acceptance.detect_kind(spec), "web")
        self.assertEqual(acceptance.functional_status(spec), "implemented")
        self.assertIsNotNone(acceptance.template_for("index.html", spec))
        self.assertIsNotNone(acceptance.template_for("app.js", spec))

    def test_web_business_check_serves_page_over_http(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-web-ok-") as tmp:
            project = Path(tmp)
            (project / "index.html").write_text(acceptance.WEB_INDEX_HTML, encoding="utf-8")
            (project / "styles.css").write_text(acceptance.WEB_STYLES_CSS, encoding="utf-8")
            (project / "app.js").write_text(acceptance.WEB_APP_JS, encoding="utf-8")
            (project / "test_web.py").write_text(acceptance.WEB_TEST, encoding="utf-8")
            report = acceptance.business_check(project, self._spec())
            self.assertTrue(report["passed"])
            self.assertEqual(report["status"], "功能已完成")
            self.assertTrue(report["suite"]["passed"])
            names = [c["name"] for c in report["checks"]]
            self.assertIn("web-home-http", names)
            self.assertIn("web-asset:app.js", names)

    def test_missing_js_asset_fails_acceptance(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-web-miss-") as tmp:
            project = Path(tmp)
            (project / "index.html").write_text(acceptance.WEB_INDEX_HTML, encoding="utf-8")
            (project / "styles.css").write_text(acceptance.WEB_STYLES_CSS, encoding="utf-8")
            report = acceptance.business_check(project, self._spec())
            self.assertFalse(report["passed"])
            self.assertIn("web-asset:app.js", str(report["checks"]))

    def test_failed_web_test_suite_fails_acceptance(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-web-fail-") as tmp:
            project = Path(tmp)
            (project / "index.html").write_text(acceptance.WEB_INDEX_HTML, encoding="utf-8")
            (project / "styles.css").write_text(acceptance.WEB_STYLES_CSS, encoding="utf-8")
            (project / "app.js").write_text(acceptance.WEB_APP_JS, encoding="utf-8")
            (project / "test_broken.py").write_text(
                "import unittest\n"
                "class T(unittest.TestCase):\n"
                "    def test_always_fails(self):\n        self.assertEqual(1, 2)\n",
                encoding="utf-8",
            )
            report = acceptance.business_check(project, self._spec())
            self.assertTrue(report.get("probe_passed"), "网页本身可访问，探针应通过")
            self.assertFalse(report["passed"], "套件失败时整体必须判失败")
            self.assertFalse(report["suite"]["passed"])

    def test_integration_checks_web_resource_and_dom_contracts(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-web-integration-") as tmp:
            project = Path(tmp)
            (project / "index.html").write_text(acceptance.WEB_INDEX_HTML, encoding="utf-8")
            (project / "app.js").write_text(acceptance.WEB_APP_JS, encoding="utf-8")
            # 故意缺 styles.css，并在脚本里引用页面不存在的 DOM id
            (project / "app.js").write_text(
                acceptance.WEB_APP_JS + "\ndocument.getElementById('ghost');\n",
                encoding="utf-8",
            )
            checks = {c["name"]: c for c in integrator._check_interfaces(project)}
            self.assertFalse(checks["resource:styles.css"]["passed"])
            self.assertFalse(checks["dom-id:ghost"]["passed"])
            # 新模板里脚本真实引用的 DOM id（编辑器标题）必须在页面中找得到
            self.assertTrue(checks["dom-id:editor-title"]["passed"])

    def test_delivery_cold_start_verifies_web_access(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-web-deliver-") as tmp:
            root = Path(tmp)
            project = _web_project(root / "project")
            out = root / "out"
            report = delivery.deliver(project, out)
            self.assertTrue(report["passed"])
            manifest = json.loads(
                (out / "deliverables" / "MANIFEST.json").read_text(encoding="utf-8")
            )
            self.assertIn("index.html", [f["path"] for f in manifest["files"]])
            checks = {c["name"]: c for c in report["checks"]}
            self.assertIn("clean-env-web-access", checks)
            self.assertEqual(checks["clean-env-web-access"]["exit_code"], 0)
            self.assertEqual(report["reverification"]["model_calls"], 0)


class OutputConflictTest(unittest.TestCase):
    """P2-1：同波并发任务的产物冲突在编排阶段被拦截。"""

    def test_output_conflicts_detects_overlap_in_same_wave(self) -> None:
        import orchestrator

        class FakePlan:
            tasks = [
                {"task_id": "A", "outputs": ["shared.py", "a.py"]},
                {"task_id": "B", "outputs": ["shared.py"]},
                {"task_id": "C", "outputs": ["c.py"]},
            ]
            waves = [["A", "B", "C"]]

        conflicts = orchestrator.output_conflicts(FakePlan())
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["file"], "shared.py")
        self.assertIn(conflicts[0]["task_a"], "AB")
        self.assertEqual(conflicts[0]["task_b"], "B")

    def test_no_conflict_across_different_waves(self) -> None:
        import orchestrator

        class FakePlan:
            tasks = [
                {"task_id": "A", "outputs": ["shared.py"]},
                {"task_id": "B", "outputs": ["shared.py"]},
            ]
            waves = [["A"], ["B"]]

        self.assertEqual(orchestrator.output_conflicts(FakePlan()), [])


class RoleModelRoutingTest(unittest.TestCase):
    """P1-4：不同角色可用不同模型，未配置时回退全局，向后兼容。"""

    def test_role_specific_model_overrides_global(self) -> None:
        values = {
            "LLM_EXEC_API_KEY": "sk-exec",
            "LLM_EXEC_MODEL": "qwen-plus",           # 全局默认
            "LLM_EXEC_MODEL_CODER": "qwen-max",       # 编码用强模型
            "LLM_EXEC_MODEL_ANALYST": "qwen-flash",   # 文档用便宜模型
        }
        with patch.object(registry.os, "getenv",
                          side_effect=lambda k, d=None: values.get(k, d)), \
             patch.object(registry, "get_client") as mocked:
            registry._execution_client("live", role="coder")
            self.assertEqual(mocked.call_args.kwargs["model"], "qwen-max")
            registry._execution_client("live", role="analyst")
            self.assertEqual(mocked.call_args.kwargs["model"], "qwen-flash")
            registry._execution_client("live", role="delivery")
            self.assertEqual(mocked.call_args.kwargs["model"], "qwen-plus", "无专用配置回退全局")

    def test_role_key_normalization(self) -> None:
        self.assertEqual(registry._role_model_key("test-engineer"), "TEST_ENGINEER")
        self.assertEqual(registry._role_model_key("coder"), "CODER")


class EvidencePackageTest(unittest.TestCase):
    """P0-6：证据包能复现结论，缺文件如实标记。"""

    def test_export_evidence_collects_sources_and_hashes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-evidence-") as tmp:
            root = Path(tmp)
            (root / "run-state.json").write_text(
                json.dumps({"run_id": "r1", "status": "done", "mode": "live"}), encoding="utf-8"
            )
            (root / "test-report.json").write_text(
                json.dumps({"passed": True, "functional_status": "implemented"}), encoding="utf-8"
            )
            (root / "events.jsonl").write_text(
                json.dumps({"stage": "execute", "model": "qwen-plus"}) + "\n", encoding="utf-8"
            )
            results = root / "task-results"
            results.mkdir()
            (results / "A1.json").write_text(
                json.dumps({"task_id": "A1", "source": "llm", "model": "qwen-plus",
                            "status": "done", "functional_status": "implemented"}),
                encoding="utf-8",
            )
            report = evidence.export_evidence(root)
            self.assertEqual(report["run_id"], "r1")
            self.assertTrue(report["conclusion"]["test_passed"])
            self.assertEqual(report["source_distribution"].get("llm"), 1)
            self.assertEqual(report["model_called_tasks"], 1)
            self.assertTrue((root / "evidence" / "events.jsonl").exists())
            self.assertTrue((root / "evidence" / "task-sources.json").exists())
            self.assertTrue((root / "evidence" / "task-results" / "A1.json").exists())
            ev = json.loads((root / "evidence" / "evidence-report.json").read_text(encoding="utf-8"))
            missing = [a for a in ev["artifacts"] if a.get("missing")]
            self.assertTrue(missing, "未提供的产物应标记 missing 而不是伪造")


class DeliverySealTest(unittest.TestCase):
    """P2-3：封存 + SHA 清单 + 干净环境复验，失败如实留档。"""

    def test_deliver_seals_with_manifest_and_checks(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-deliver-") as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            (project / "app.py").write_text("print('ok')\n", encoding="utf-8")
            (project / "todos.json").write_text("[1,2,3]", encoding="utf-8")
            out = root / "out"
            report = delivery.deliver(project, out, entry="missing.py")
            self.assertTrue((out / "deliverables" / "MANIFEST.json").exists())
            manifest = json.loads((out / "deliverables" / "MANIFEST.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["file_count"], 1, "todos.json 运行数据不应被封存")
            self.assertEqual(manifest["files"][0]["path"], "app.py")
            self.assertEqual(len(manifest["files"][0]["sha256"]), 64)
            self.assertFalse(report["passed"], "入口缺失时复验应失败")
            self.assertIn("未找到入口", str(report["checks"]))
            # P2-3：ZIP 封存 + 零模型调用复验标注
            self.assertTrue((out / "deliverables.zip").exists())
            self.assertEqual(len(report["zip_sha256"]), 64)
            self.assertEqual(report["reverification"]["model_calls"], 0)
            self.assertTrue(report["reverification"]["clean_dir"])
            import zipfile
            with zipfile.ZipFile(out / "deliverables.zip") as zf:
                self.assertIn("app.py", zf.namelist())
                self.assertNotIn("todos.json", zf.namelist())


class SpecDrivenWebRenderTest(unittest.TestCase):
    """网页内容必须来自设计规格的 web_app，骨架统一；杜绝写死的通用壳。"""

    @staticmethod
    def _load(name: str) -> dict:
        return json.loads((ROOT / "assignment-2" / "samples" / "design-specs" / name).read_text(encoding="utf-8"))

    def test_business_content_follows_spec_not_hardcoded(self) -> None:
        todo = self._load("todo-web.json")
        reading = self._load("reading-web.json")
        todo_html = acceptance.template_for("index.html", todo)
        reading_html = acceptance.template_for("index.html", reading)
        todo_js = acceptance.template_for("app.js", todo)
        reading_js = acceptance.template_for("app.js", reading)

        # 每份规格的业务名、实体、示例数据、存储 key 都出现在自己的产物里
        for spec, html, js in ((todo, todo_html, todo_js), (reading, reading_html, reading_js)):
            wa = spec["web_app"]
            self.assertIn(wa["name"], html, "应用名未来自规格")
            self.assertIn(wa["seed"][0]["title"], js, "示例数据未来自规格")
            self.assertIn(wa["storage_key"], js, "存储 key 未来自规格")

        # 两份规格产出的是两个不同的业务网页，不是同一个写死壳
        self.assertNotEqual(todo_html, reading_html)
        self.assertNotEqual(todo_js, reading_js)
        self.assertNotIn("我的书房", todo_html)
        self.assertNotIn("日常待办", reading_html)

    def test_standard_skeleton_is_shared_across_specs(self) -> None:
        """换业务不改骨架：CSS 与设计标记在两份规格间一致。"""
        todo = self._load("todo-web.json")
        reading = self._load("reading-web.json")
        css_todo = acceptance.template_for("styles.css", todo)
        css_reading = acceptance.template_for("styles.css", reading)
        self.assertEqual(css_todo, css_reading, "设计系统骨架应全站统一")
        for token in ("--accent", "--font-serif", "--shadow-3", '[data-theme="dark"]'):
            self.assertIn(token, css_todo)

    def test_glassmorphism_skeleton_is_deterministic(self) -> None:
        """玻璃拟态骨架必须来自渲染器：半透明/模糊/渐变/大圆角缺一不可。"""
        spec = self._load("reading-web.json")
        css = acceptance.template_for("styles.css", spec)
        for token in ("backdrop-filter: blur", "rgba(255,255,255,.55)",
                      "radial-gradient", "linear-gradient", "--glass-blur: 18px",
                      "--radius: 16px", "--radius-lg: 20px"):
            self.assertIn(token, css, f"缺少玻璃拟态骨架元素：{token}")

    def test_rendered_web_passes_own_test_suite(self) -> None:
        """规格渲染出的网页自带测试当场跑通。"""
        spec = self._load("reading-web.json")
        with tempfile.TemporaryDirectory(prefix="a2-render-") as tmp:
            project = Path(tmp)
            for name in ("index.html", "styles.css", "app.js", "test_web.py"):
                (project / name).write_text(acceptance.template_for(name, spec), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-p", "test_*.py"],
                cwd=str(project), capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr[-800:])


class PageKitReusableWebTest(unittest.TestCase):
    """P2-11 可复用网页渲染内核：美化是可复用资产，不随内容写死。"""

    def _load(self, name: str) -> dict:
        p = SPEC_DIR / "page-kit-specs" / name
        return json.loads(p.read_text(encoding="utf-8"))

    def test_same_theme_different_content_produces_different_pages(self) -> None:
        todo = page_kit.render(self._load("wander-todo.json"))
        book = page_kit.render(self._load("bookstore.json"))
        self.assertNotEqual(todo["index.html"], book["index.html"], "换内容应换页面")
        self.assertIn("DAYDREAM", todo["index.html"])
        self.assertIn("纸月书店", book["index.html"])
        self.assertNotIn("纸月书店", todo["index.html"])

    def test_css_and_js_are_theme_assets_not_from_content(self) -> None:
        todo = page_kit.render(self._load("wander-todo.json"))
        book = page_kit.render(self._load("bookstore.json"))
        self.assertEqual(todo["styles.css"], book["styles.css"], "同一主题的 CSS 必须一致")
        self.assertEqual(todo["app.js"], book["app.js"], "框架交互脚本必须一致")
        for token in ("backdrop-filter", "@keyframes float", "scene-dusk", "archetype-gallery"):
            self.assertIn(token, todo["styles.css"], f"主题资产缺少 {token}")

    def test_archetype_and_scene_driven_by_spec(self) -> None:
        todo = page_kit.render(self._load("wander-todo.json"))
        book = page_kit.render(self._load("bookstore.json"))
        self.assertIn("archetype-journal", todo["index.html"])
        self.assertIn("archetype-gallery", book["index.html"])
        self.assertIn("scene-seaside", todo["index.html"])
        self.assertIn("scene-dusk", book["index.html"])

    def test_invalid_theme_or_archetype_rejected(self) -> None:
        with self.assertRaises(ValueError):
            page_kit.render({"theme": "not-a-theme"})
        with self.assertRaises(ValueError):
            page_kit.render({"archetype": "not-a-prototype"})

    def test_generated_assets_common_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            page_kit.write_outputs(self._load("bookstore.json"), d)
            for name in ("index.html", "styles.css", "app.js", "page-model.json"):
                self.assertTrue((d / name).exists(), f"缺少产物 {name}")
            html = (d / "index.html").read_text(encoding="utf-8")
            self.assertIn("<!doctype html>", html)
            self.assertIn('href="styles.css"', html)
            self.assertIn('src="app.js"', html)


if __name__ == "__main__":
    unittest.main()
