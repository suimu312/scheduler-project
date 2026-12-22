# -*- coding: utf-8 -*-
"""验证给 Web / 作业3 用的进程内入口，以及规则引擎的通用兜底。

这两块是「界面随便填一句话也能跑完」的前提，必须钉住：
- 内存输入与文件输入走同一条流水线、产物同名同契约；
- Web 默认产物目录不碰入库的 outputs/；
- 事件能实时订阅（SSE 用），且订阅方出错不能把流水线带崩；
- 规则引擎遇到功能目录以外的主题时兜底，既不崩、也不静默丢需求。
"""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

import _support  # noqa: F401 - 副作用：把 src/ 加进 sys.path

import offline
import runner


def read_json(path: pathlib.Path):
    return json.loads(path.read_text(encoding="utf-8"))


class RunnerInputTests(unittest.TestCase):
    """输入校验：该拦的拦住，该跑的通。"""

    def test_missing_raw_requirements_rejected(self):
        with self.assertRaises(runner.RunnerError) as ctx:
            runner.run_from_dict({"title": "空项目"}, overrides={"run_mode": "offline"})
        self.assertIn("raw_requirements", str(ctx.exception))

    def test_non_dict_input_rejected(self):
        with self.assertRaises(runner.RunnerError):
            runner.run_from_dict(["不是字典"], overrides={"run_mode": "offline"})  # type: ignore[arg-type]

    def test_blank_items_rejected(self):
        with self.assertRaises(runner.RunnerError):
            runner.run_from_dict({"title": "x", "raw_requirements": ["  ", ""]},
                                 overrides={"run_mode": "offline"})

    def test_single_line_is_enough(self):
        """页面上只填一行想法也要能跑——门槛高了演示就卡在第一屏。"""
        with tempfile.TemporaryDirectory() as tmp:
            summary = runner.run_from_dict(
                {"raw_requirements": ["设备借出去要能登记"]},
                out_dir=tmp, overrides={"run_mode": "offline"})
            self.assertEqual(summary["title"], "未命名项目")  # 没填标题给默认值，不报错
            self.assertTrue((pathlib.Path(tmp) / "design-spec.json").exists())

    def test_check_input_reports_count(self):
        info = runner.check_input({"title": "社团", "raw_requirements": ["a", "b"]})
        self.assertEqual(info["count"], 2)
        self.assertEqual(info["title"], "社团")


class RunnerRunTests(unittest.TestCase):
    """跑一遍，检查产物与契约。"""

    SAMPLE = {
        "title": "社团活动报名",
        "raw_requirements": ["社团能发布活动", "学生能报名", "名额满了自动候补"],
    }

    def test_run_writes_all_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = runner.run_from_dict(self.SAMPLE, out_dir=tmp,
                                           overrides={"run_mode": "offline"})
            out = pathlib.Path(tmp)
            for name in ("design-spec.json", "requirement-spec.json",
                         "discussion-history.json", "review-report.json",
                         "run-summary.json", "events.jsonl"):
                self.assertTrue((out / name).exists(), f"缺产物 {name}")
            self.assertEqual(summary["mode"], "offline")

    def test_contract_fields_match_cli(self):
        """Web 跑出来的 design-spec 必须和 CLI 同一套契约字段。"""
        with tempfile.TemporaryDirectory() as tmp:
            runner.run_from_dict(self.SAMPLE, out_dir=tmp, overrides={"run_mode": "offline"})
            spec = read_json(pathlib.Path(tmp) / "design-spec.json")
            self.assertEqual(set(spec), {"spec_id", "title", "goal", "requirements",
                                         "tasks", "acceptance"})
            self.assertTrue(spec["tasks"])
            for task in spec["tasks"]:
                self.assertTrue({"task_id", "name", "depends_on", "description"} <= set(task))

    def test_summary_carries_out_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = runner.run_from_dict(self.SAMPLE, out_dir=tmp,
                                           overrides={"run_mode": "offline"})
            self.assertEqual(pathlib.Path(summary["out_dir"]).resolve(),
                             pathlib.Path(tmp).resolve())

    def test_default_out_dir_under_runs_not_outputs(self):
        """Web 不给目录时绝不能写进 outputs/ —— 那是入库的交付证据。"""
        path = runner.default_out_dir("a1-test-0000")
        self.assertIn("runs", path.parts)
        self.assertNotIn("outputs", path.parts)

    def test_load_artifacts_returns_parsed_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner.run_from_dict(self.SAMPLE, out_dir=tmp, overrides={"run_mode": "offline"})
            artifacts = runner.load_artifacts(tmp)
            self.assertIn("design-spec.json", artifacts["json"])
            self.assertIn("design-spec.md", artifacts["text"])
            self.assertIn("run-summary.json", artifacts["files"])

    def test_load_artifacts_on_missing_dir_is_empty(self):
        """目录不存在时不该抛异常把页面搞白屏。"""
        artifacts = runner.load_artifacts("不存在的目录-xyz")
        self.assertEqual(artifacts["files"], [])
        self.assertEqual(artifacts["json"], {})


class RunnerEventTests(unittest.TestCase):
    """事件订阅：SSE 用它做实时推送。"""

    def test_events_streamed_with_increasing_seq(self):
        seen = []
        with tempfile.TemporaryDirectory() as tmp:
            runner.run_from_dict(
                {"title": "订阅测试", "raw_requirements": ["能登记", "能查", "能导出"]},
                out_dir=tmp, overrides={"run_mode": "offline"},
                on_event=seen.append)
            self.assertGreater(len(seen), 3)
            seqs = [e["seq"] for e in seen]
            self.assertEqual(seqs, sorted(seqs))
            self.assertEqual(len(seqs), len(set(seqs)))
            stages = {e["stage"] for e in seen}
            self.assertIn("discussion", stages)
            self.assertIn("review", stages)

    def test_streamed_events_equal_file_events(self):
        seen = []
        with tempfile.TemporaryDirectory() as tmp:
            runner.run_from_dict(
                {"title": "一致性", "raw_requirements": ["能登记", "能查", "能导出"]},
                out_dir=tmp, overrides={"run_mode": "offline"}, on_event=seen.append)
            lines = (pathlib.Path(tmp) / "events.jsonl").read_text(encoding="utf-8").splitlines()
            from_file = [json.loads(line) for line in lines if line.strip()]
            self.assertEqual([e["seq"] for e in seen], [e["seq"] for e in from_file])
            self.assertEqual([e["action"] for e in seen], [e["action"] for e in from_file])

    def test_broken_subscriber_does_not_kill_pipeline(self):
        """订阅方写崩了（比如 SSE 连接断了），流水线必须照常跑完。"""
        def boom(_event):
            raise RuntimeError("SSE 连接已断开")

        with tempfile.TemporaryDirectory() as tmp:
            summary = runner.run_from_dict(
                {"title": "容错", "raw_requirements": ["能登记", "能查", "能导出"]},
                out_dir=tmp, overrides={"run_mode": "offline"}, on_event=boom)
            self.assertTrue((pathlib.Path(tmp) / "design-spec.json").exists())
            self.assertIn(summary["convergence"]["status"], ("converged", "unconverged"))


class RunnerConfigTests(unittest.TestCase):
    """overrides 的子字典必须合并，不能整体替换。

    页面上「换模型」下拉框传 {"llm": {"model": "deepseek-chat"}} 时，
    如果整体替换就会把 api_key 一起冲掉，报错会变成莫名其妙的一句「没有 key」。
    """

    def test_llm_override_keeps_other_keys(self):
        import config as config_mod
        cfg = config_mod.load_config(None, {"llm": {"model": "deepseek-chat"}})
        self.assertEqual(cfg["llm"]["model"], "deepseek-chat")
        self.assertIn("base_url", cfg["llm"])
        self.assertIn("timeout_s", cfg["llm"])

    def test_top_level_override_still_replaces(self):
        import config as config_mod
        cfg = config_mod.load_config(None, {"consistency_threshold": 0.9})
        self.assertEqual(cfg["consistency_threshold"], 0.9)

    def test_none_override_is_ignored(self):
        import config as config_mod
        base = config_mod.load_config(None, None)
        cfg = config_mod.load_config(None, {"consistency_threshold": None})
        self.assertEqual(cfg["consistency_threshold"], base["consistency_threshold"])


class OfflineFallbackTests(unittest.TestCase):
    """规则引擎的通用兜底：主题不在功能目录里也要跑通，且不许静默丢需求。"""

    def setUp(self):
        self.cfg = {"min_requirements": 3}

    def test_generic_title_keeps_meaning(self):
        title = offline._generic_title("我们希望顾客扫码就能点单，别装 App")
        self.assertIn("顾客扫码就能点单", title)
        self.assertLessEqual(len(title), 14)

    def test_fallback_covers_every_raw_requirement(self):
        lines = ["顾客扫码点单", "后厨看新订单", "同桌上菜", "打烊看当日销量", "会员记积分"]
        data = {"title": "面馆", "raw_requirements": lines}
        picked = offline._picked_features(data, 3)
        self.assertEqual(len(picked), len(lines))  # 一条原文一个功能点，不截断
        self.assertTrue(all(item.get("fallback") for item in picked))

    def test_unknown_theme_does_not_mix_catalog_noise(self):
        """「社团」这类输入里出现「提醒」「统计」字样，不该掺进设备类的目录条目。"""
        data = {"title": "社团", "raw_requirements":
                ["社团能发布活动", "学生能报名", "名额满了自动候补", "活动前一天发提醒邮件"]}
        picked = offline._picked_features(data, 3)
        titles = [item["title"] for item in picked]
        self.assertNotIn("超期提醒", titles)
        self.assertNotIn("借用登记", titles)
        self.assertNotIn("月度借用报表导出", titles)
        # 每条原始需求都要有落点：要么被某个功能点的关键词覆盖，要么补成通用功能点
        keywords = [kw for item in picked for kw in item.get("keywords", [])]
        sources = [item.get("source_line", "") for item in picked if item.get("fallback")]
        for line in data["raw_requirements"]:
            self.assertTrue(any(kw in line for kw in keywords) or line in sources,
                            f"「{line}」没有任何落点")

    def test_known_theme_still_uses_catalog(self):
        """标准主题必须继续走目录条目，不能被兜底顶掉（否则 EARS 与验收质量下降）。"""
        data = {"title": "实验室设备借用", "raw_requirements":
                ["设备借走谁借的要能登记", "想查哪台设备现在是空闲的", "贵重设备借出要审批",
                 "快到期要提醒", "月底要给学院导出一张表"]}
        picked = offline._picked_features(data, 3)
        self.assertFalse(any(item.get("fallback") for item in picked))
        self.assertIn("借用登记", [item["title"] for item in picked])

    def test_end_to_end_free_text_input(self):
        """完全不含目录关键词的输入，整条链要能跑完并标出兜底来源。"""
        with tempfile.TemporaryDirectory() as tmp:
            summary = runner.run_from_dict(
                {"title": "面馆点单", "raw_requirements":
                 ["顾客扫桌上二维码就能点单", "后厨要能看到新订单",
                  "同一桌的菜要一起上", "打烊后能看当天卖了多少"]},
                out_dir=tmp, overrides={"run_mode": "offline"})
            out = pathlib.Path(tmp)
            req = read_json(out / "requirement-spec.json")
            # 业务需求 4 条（这条输入不含目录关键词，全部走兜底）；
            # 另外还有 1 条程序写入的「固定前端样式」，不算兜底。
            business = [r for r in req["requirements"] if r.get("origin") != "design-system"]
            frontend = [r for r in req["requirements"] if r.get("origin") == "design-system"]
            self.assertEqual(len(business), 4)
            self.assertTrue(all("规则引擎兜底" in r["source"] for r in business))
            self.assertEqual(len(frontend), 1)
            self.assertTrue(any("需人工细化" in item for item in req["open_items"]))
            self.assertEqual(summary["design"]["coverage"], summary["design"]["coverage_total"])


if __name__ == "__main__":
    unittest.main()
