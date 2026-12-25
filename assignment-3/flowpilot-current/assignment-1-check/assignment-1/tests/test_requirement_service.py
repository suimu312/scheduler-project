# -*- coding: utf-8 -*-
"""需求规格可编辑：改条目、追加新需求、保存成新修订版本。"""

from __future__ import annotations

import json
import pathlib
import shutil
import tempfile
import unittest

import _support  # noqa: F401
from _support import SRC

import requirement_service
import runner

ASSIGNMENT = SRC.parent


def read_json(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


class RequirementEditTest(unittest.TestCase):
    """跑一次真实运行，然后在它的产物上做需求修改。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.root = pathlib.Path(cls.tmp) / "assignment"
        cls.root.mkdir(parents=True)
        (cls.root / "runs" / "web").mkdir(parents=True)
        summary = runner.run_from_dict(
            {"title": "面馆点单", "raw_requirements":
             ["顾客扫桌上二维码就能点单", "后厨要能看到新订单",
              "同一桌的菜要一起上", "打烊后能看当天卖了多少"]},
            out_dir=cls.root / "runs" / "web" / "base",
            overrides={"run_mode": "offline"})
        cls.summary = summary
        cls.out = pathlib.Path(summary["out_dir"])
        # 目录要落在 root 下才能被 web_history 认出来
        cls.token = _token_of(cls.root, cls.out)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def catalog(self):
        return requirement_service.catalog(self.root, self.token)

    def test_catalog_lists_editable_requirements(self):
        catalog = self.catalog()
        self.assertTrue(catalog["items"])
        self.assertTrue(catalog["version"])
        business = [item for item in catalog["items"] if item["origin"] != "design-system"]
        self.assertTrue(business)
        self.assertTrue(all(item["editable"] for item in business))

    def test_frontend_requirement_is_locked(self):
        """固定前端样式那条由程序维护，人工改不了。"""
        catalog = self.catalog()
        locked = [item for item in catalog["items"] if item["origin"] == "design-system"]
        self.assertEqual(len(locked), 1)
        self.assertFalse(locked[0]["editable"])

    def test_edit_creates_a_new_revision_and_keeps_the_original(self):
        catalog = self.catalog()
        target = catalog["items"][0]
        result = requirement_service.save(
            self.root, self.token, catalog["version"],
            {"edits": [{"id": target["id"],
                        "ears": target["ears"] + "（人工补充：下单后能看到历史订单）"}],
             "additions": []})
        self.assertNotEqual(result["revision_id"], self.summary["run_id"])
        original = read_json(self.out / "requirement-spec.json")
        revised = read_json(pathlib.Path(result["snapshot"]["out_dir"])
                            / "requirement-spec.json")
        edited = [r for r in revised["requirements"] if r["id"] == target["id"]][0]
        self.assertIn("人工补充", edited["ears"])
        self.assertNotIn("人工补充", [r for r in original["requirements"]
                                      if r["id"] == target["id"]][0]["ears"])

    def test_addition_gets_id_and_draft_acceptance(self):
        catalog = self.catalog()
        result = requirement_service.save(
            self.root, self.token, catalog["version"],
            {"edits": [],
             "additions": [{"title": "优惠券核销",
                            "ears": "WHEN 店员扫码核销优惠券, THE SYSTEM SHALL 标记该券已使用并拒绝二次使用"}]})
        revised = read_json(pathlib.Path(result["snapshot"]["out_dir"])
                            / "requirement-spec.json")
        added = [r for r in revised["requirements"] if r.get("origin") == "human-addition"]
        self.assertEqual(len(added), 1)
        self.assertTrue(added[0]["acceptance"])
        self.assertTrue(added[0]["id"].startswith("R"))
        # 草稿验收必须标出来，不假装是能直接验收的口径
        self.assertTrue(any("需人工细化" in item for item in revised["open_items"]))

    def test_design_is_regenerated_after_the_change(self):
        catalog = self.catalog()
        result = requirement_service.save(
            self.root, self.token, catalog["version"],
            {"edits": [], "additions": [
                {"title": "库存盘点", "ears": "WHEN 店长发起盘点, THE SYSTEM SHALL 输出当前库存清单"}]})
        self.assertTrue(result["design_regenerated"])
        out = pathlib.Path(result["snapshot"]["out_dir"])
        design = read_json(out / "design-spec.trace.json")
        ids = {t["task_id"] for t in design["tasks"]}
        self.assertTrue(ids)
        # 新需求要有任务承接，否则覆盖矩阵会缺项
        spec = read_json(out / "requirement-spec.json")
        added = [r for r in spec["requirements"] if r.get("origin") == "human-addition"][0]
        refs = {ref for t in design["tasks"] for ref in t.get("requirement_refs", [])}
        self.assertIn(added["id"], refs)
        # 前端契约仍然在
        self.assertIn("frontend", design)

    def test_stale_version_is_rejected(self):
        catalog = self.catalog()
        with self.assertRaises(requirement_service.RequirementError) as ctx:
            requirement_service.save(
                self.root, self.token, "not-the-current-version",
                {"edits": [], "additions": [{"title": "x", "ears": "y"}]})
        self.assertEqual(ctx.exception.status, 409)

    def test_blocking_structure_problem_is_reported(self):
        catalog = self.catalog()
        target = catalog["items"][0]
        with self.assertRaises(requirement_service.RequirementError) as ctx:
            requirement_service.save(
                self.root, self.token, catalog["version"],
                {"edits": [{"id": target["id"], "ears": target["ears"],
                            "acceptance": []}], "additions": []})
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn("验收", str(ctx.exception))

    def test_unknown_requirement_id_is_rejected(self):
        catalog = self.catalog()
        with self.assertRaises(requirement_service.RequirementError) as ctx:
            requirement_service.save(
                self.root, self.token, catalog["version"],
                {"edits": [{"id": "R999", "ears": "WHEN a, THE SYSTEM SHALL b"}],
                 "additions": []})
        self.assertEqual(ctx.exception.status, 409)

    def test_no_change_is_rejected(self):
        catalog = self.catalog()
        with self.assertRaises(requirement_service.RequirementError):
            requirement_service.save(self.root, self.token, catalog["version"],
                                     {"edits": [], "additions": []})


def _token_of(root: pathlib.Path, directory: pathlib.Path) -> str:
    import web_history
    return web_history.run_id(root, directory)


if __name__ == "__main__":
    unittest.main()
