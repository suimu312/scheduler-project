"""工作台后端测试：规格列表、流水线阶段推导、快照摘要。

不启真实 HTTP 服务（那个用 tools 里的手工 curl 验证），只测纯函数，
保证工作台展示的状态和产物文件一致。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "workbench"))

import server as wb  # noqa: E402


class WorkbenchTest(unittest.TestCase):
    def test_specs_include_builtin_samples(self) -> None:
        specs = wb._specs()
        paths = [item["path"] for item in specs]
        self.assertTrue(any(path.endswith("todo-cli.json") for path in paths), paths)
        self.assertTrue(any(path.endswith("wordcount-cli.json") for path in paths), paths)

    def test_stages_follow_artifacts(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-wb-") as tmp:
            out = Path(tmp)
            (out / "final-project").mkdir()
            (out / "test-report.json").write_text("{}", encoding="utf-8")
            run = wb.Run("t1", wb.SAMPLES / "todo-cli.json", "offline", "")
            run.output_dir = out
            payload = {
                "plan": {"tasks": [], "waves": []},
                "review": {"conclusion": "go"},
                "task_list": {"tasks": []},
                "state": {"status": "done", "counters": {"done": 3}},
                "integration": {},
                "test": {"passed": True},
            }
            stages = wb._stages(run, payload)
            self.assertEqual(stages["规格评审"], "done")
            self.assertEqual(stages["智能体执行"], "done")
            self.assertEqual(stages["测试"], "done")
            self.assertEqual(stages["最终成果"], "done")

    def test_summary_from_artifacts(self) -> None:
        payload = {
            "state": {"counters": {"done": 2, "failed": 1, "skipped": 0}},
            "plan": {"tasks": [{"task_id": "T1"}], "waves": [["T1"]], "metrics": {"max_parallel": 2, "parallel_gain": 1.5}},
            "task_list": {"tasks": [{"task_id": "T1"}, {"task_id": "T2"}]},
            "review": {"conclusion": "go-with-risks"},
            "test": {"passed": True, "summary": "3 项检查全部通过"},
        }
        summary = wb._summary(payload)
        self.assertEqual(summary["task_count"], 2)
        self.assertEqual(summary["max_parallel"], 2)
        self.assertEqual(summary["done"], 2)
        self.assertEqual(summary["conclusion"], "go-with-risks")
        self.assertTrue(summary["test_passed"])

    def test_validate_payload_reuses_pipeline_rules(self) -> None:
        spec_path = wb.SAMPLES / "todo-cli.json"
        base = {
            "role": "dev", "description": "实现", "acceptance": ["能跑"],
            "estimate": 2, "inputs": {},
        }
        tasks = [
            {"task_id": "T1", "depends_on": [], "outputs": ["same.py"], "spec_ref": "REQ-1", **base},
            {"task_id": "T2", "depends_on": [], "outputs": ["same.py"], "spec_ref": "REQ-2", **base},
        ]
        errors, plan = wb._validate_plan_payload(spec_path, tasks)
        self.assertTrue(any("同一产出文件" in error for error in errors), errors)
        self.assertEqual(plan, {})

    def test_valid_payload_builds_plan(self) -> None:
        spec_path = wb.SAMPLES / "todo-cli.json"
        base = {
            "role": "dev", "description": "实现", "acceptance": ["能跑"],
            "estimate": 2, "inputs": {},
        }
        tasks = [
            {"task_id": "T1", "depends_on": [], "outputs": ["a.py"], "spec_ref": "REQ-1", **base},
            {"task_id": "T2", "depends_on": ["T1"], "outputs": ["b.py"], "spec_ref": "REQ-2", **base},
            {"task_id": "T3", "depends_on": ["T1"], "outputs": ["README.md"], "spec_ref": "REQ-3", "role": "reviewer", **base},
        ]
        errors, plan = wb._validate_plan_payload(spec_path, tasks)
        self.assertEqual(errors, [])
        self.assertEqual(plan["waves"], [["T1"], ["T2", "T3"]])

    def test_history_lists_pipeline_runs(self) -> None:
        items = wb._history_items()
        self.assertTrue(items, "outputs/ 下应该有可回看的运行")
        self.assertTrue(any(item["kind"] == "pipeline" for item in items), items)

    def test_external_snapshot_reads_roles_and_models(self) -> None:
        items = [item for item in wb._history_items() if item["name"] == "flow-live"]
        if not items:
            self.skipTest("仓库里没有 flow-live 样例产物")
        snap = wb._external_snapshot(items[0]["dir"])
        roles = {task["role"] for task in snap["plan"]["tasks"]}
        self.assertIn("analyst", roles)
        self.assertEqual(len(snap["plan"]["tasks"]), 6)
        self.assertTrue(all(info.get("model") for info in snap["state"]["tasks"].values()))

    def test_broken_json_returns_empty_dict(self) -> None:
        # 半截 JSON 不能把工作台带崩，读出来要是空 dict
        with tempfile.TemporaryDirectory(prefix="a2-wb-") as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(wb._read_json(path), {})


if __name__ == "__main__":
    unittest.main()
