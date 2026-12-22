"""作业1 设计契约 → 作业3 导入链路的回归测试。

背景：作业1 的 `design-spec.json` 里 `requirements` 曾经从字符串数组改成对象数组
（`{id, text, priority, acceptance}`，作业2 S1 模板口径）。`handoff.py` 的校验一度
只收字符串数组，于是**所有新产物被静默丢弃**——导入列表永远是空的，还不报错。

这类"校验口径漂移"最危险的地方在于它不抛异常，只是让产物凭空消失，
所以这里直接拿仓库里真实入库的那份产物做端到端断言。
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import unittest


_REPO_ROOT = Path(__file__).resolve().parents[2]
_HANDOFF_PATH = _REPO_ROOT / "assignment-3" / "FlowPilot-统一网站" / "handoff.py"


def _load_handoff():
    spec = importlib.util.spec_from_file_location("a3_handoff", _HANDOFF_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["a3_handoff"] = module
    spec.loader.exec_module(module)
    return module


class HandoffContractTest(unittest.TestCase):
    """handoff 必须能发现并原样读出作业1 的入库产物。"""

    @classmethod
    def setUpClass(cls):
        cls.handoff = _load_handoff()

    def test_requirement_entries_accept_object_form(self):
        """对象数组形态的 requirements 必须通过校验。"""
        spec = {
            "spec_id": "SPEC-001",
            "title": "示例",
            "goal": "示例目标",
            "requirements": [
                {"id": "R1", "text": "WHEN x THEN y", "priority": "must",
                 "acceptance": ["GIVEN x WHEN y THEN z"]},
            ],
            "tasks": [{"task_id": "T1", "name": "任务一", "depends_on": [],
                       "description": "做一件事"}],
            "acceptance": ["整体验收条目"],
        }
        self.handoff._validate_spec(spec)

    def test_requirement_entries_reject_missing_acceptance(self):
        """需求对象缺可测验收要拦下——作业2 拿到这种条目没法判定。"""
        spec = {
            "spec_id": "SPEC-001",
            "title": "示例",
            "goal": "示例目标",
            "requirements": [{"id": "R1", "text": "WHEN x THEN y"}],
            "tasks": [{"task_id": "T1", "name": "任务一", "depends_on": [],
                       "description": "做一件事"}],
            "acceptance": ["整体验收条目"],
        }
        with self.assertRaises(ValueError):
            self.handoff._validate_spec(spec)

    def test_duplicate_requirement_id_is_rejected(self):
        """需求编号重复会让作业2 溯源失效。"""
        spec = {
            "spec_id": "SPEC-001",
            "title": "示例",
            "goal": "示例目标",
            "requirements": [
                {"id": "R1", "text": "WHEN x THEN y", "acceptance": ["GIVEN x THEN y"]},
                {"id": "R1", "text": "WHEN z THEN w", "acceptance": ["GIVEN z THEN w"]},
            ],
            "tasks": [{"task_id": "T1", "name": "任务一", "depends_on": [],
                       "description": "做一件事"}],
            "acceptance": ["整体验收条目"],
        }
        with self.assertRaises(ValueError):
            self.handoff._validate_spec(spec)

    def test_legacy_string_requirements_still_accepted(self):
        """历史产物是字符串数组，不能因为兼容新格式就把旧的弄丢。"""
        spec = {
            "spec_id": "SPEC-001",
            "title": "示例",
            "goal": "示例目标",
            "requirements": ["R1 需要什么"],
            "tasks": [{"task_id": "T1", "name": "任务一", "depends_on": [],
                       "description": "做一件事"}],
            "acceptance": ["整体验收条目"],
        }
        self.handoff._validate_spec(spec)

    def test_repo_outputs_are_discoverable(self):
        """端到端：仓库里入库的那份产物必须出现在导入列表里。

        这条断言就是防止"产物静默消失"的那道闸——它不依赖任何桩数据，
        直接读 `assignment-1/outputs/design-spec.json`。
        """
        rows = self.handoff.list_specs(_REPO_ROOT)
        self.assertTrue(rows, "导入列表为空：作业1 的入库产物没被发现")
        paths = [row["path"] for row in rows]
        self.assertIn("assignment-1/outputs/design-spec.json", paths)

    def test_repo_output_is_loaded_without_rewriting(self):
        """load_spec 必须原样返回六字段契约，不做归一化或改写。"""
        rows = self.handoff.list_specs(_REPO_ROOT)
        target = next(row for row in rows
                      if row["path"] == "assignment-1/outputs/design-spec.json")
        loaded = self.handoff.load_spec(_REPO_ROOT, target["id"])
        spec = loaded["spec"]
        self.assertEqual(set(spec), {"spec_id", "title", "goal", "requirements",
                                     "tasks", "acceptance"})
        for task in spec["tasks"]:
            self.assertEqual(set(task), {"task_id", "name", "depends_on", "description"})

        on_disk = json.loads((_REPO_ROOT / "assignment-1" / "outputs" / "design-spec.json")
                             .read_text(encoding="utf-8"))
        self.assertEqual(spec, on_disk, "读出来的契约被改写了")


class FrontendContractTest(unittest.TestCase):
    """作业3 直接引用作业1 的前端样式契约。"""

    @classmethod
    def setUpClass(cls):
        cls.handoff = _load_handoff()

    def test_frontend_contract_is_available(self):
        self.assertTrue(self.handoff.frontend_available(_REPO_ROOT))

    def test_frontend_contract_exposes_tokens_and_rules(self):
        frontend = self.handoff.load_frontend(_REPO_ROOT)
        spec = frontend["spec"]
        self.assertEqual(spec["id"], "glassmorphism-v1")
        self.assertIn("light", spec["tokens"])
        self.assertIn("dark", spec["tokens"])
        self.assertTrue(spec["components"])
        self.assertTrue(spec["rules"])
        self.assertTrue(frontend["fingerprint"])

    def test_frontend_css_matches_the_source_asset_byte_for_byte(self):
        """样式表必须与入库资产逐字节相同——作业3 是直接贴进实现的。"""
        import hashlib
        frontend = self.handoff.load_frontend(_REPO_ROOT)
        asset = (_REPO_ROOT / "assignment-1" / "assets" / "design-system.css").read_bytes()
        self.assertEqual(hashlib.sha256(frontend["css"].encode("utf-8")).hexdigest(),
                         hashlib.sha256(asset).hexdigest())

    def test_asset_sha256_matches_the_source_asset(self):
        """契约里记的 asset_sha256 必须对源文件字节成立，作业3 才能直接比对。"""
        import hashlib
        frontend = self.handoff.load_frontend(_REPO_ROOT)
        asset = (_REPO_ROOT / "assignment-1" / "assets" / "design-system.css").read_bytes()
        self.assertEqual(frontend["asset_sha256"], hashlib.sha256(asset).hexdigest())

    def test_missing_frontend_raises_file_not_found(self):
        """没有契约时抛 FileNotFoundError，与 load_spec 的缺失语义一致。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                self.handoff.load_frontend(Path(tmp))
            self.assertFalse(self.handoff.frontend_available(Path(tmp)))



if __name__ == "__main__":
    unittest.main()
