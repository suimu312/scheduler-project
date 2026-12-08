"""作业 2 全链路测试：契约、评审、分解、编排、独立跑、换规格跑、联合跑。

运行：python -m unittest discover -s assignment-2/tests -p "test_*.py"
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
SAMPLES = HERE.parent / "samples" / "design-specs"
REPO_ROOT = HERE.parent.parent
for candidate in (str(SRC), str(HERE.parent), str(REPO_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import main as a2_main  # noqa: E402
from contracts import OrchestrationPlan, TaskEnvelope, TaskResult  # noqa: E402
from decomposer import decompose, validate_tasks  # noqa: E402
from orchestrator import build_plan, critical_path, topological_waves, validate_plan  # noqa: E402
from review import review_spec  # noqa: E402


class ContractTest(unittest.TestCase):
    def test_roundtrip(self) -> None:
        envelope = TaskEnvelope("T1", "dev", "实现核心模块", spec_ref="REQ-1")
        self.assertEqual(TaskEnvelope.from_dict(envelope.to_dict()).spec_ref, "REQ-1")
        result = TaskResult("T1", status="done", mode="offline")
        self.assertEqual(TaskResult.from_dict(result.to_dict()).status, "done")
        plan = OrchestrationPlan("S1", waves=[["T1"]])
        self.assertEqual(OrchestrationPlan.from_dict(plan.to_dict()).waves, [["T1"]])


class ReviewTest(unittest.TestCase):
    def test_go(self) -> None:
        data = json.loads((SAMPLES / "todo-cli.json").read_text(encoding="utf-8"))
        self.assertEqual(review_spec(data)["conclusion"], "go")

    def test_no_go(self) -> None:
        result = review_spec({"spec_id": "S1"})
        self.assertEqual(result["conclusion"], "no-go")
        self.assertGreater(len(result["gaps"]), 0)


class DecomposerTest(unittest.TestCase):
    def test_cycle_detected(self) -> None:
        tasks = [
            TaskEnvelope("T1", "dev", "a", depends_on=["T2"], spec_ref="REQ-1"),
            TaskEnvelope("T2", "dev", "b", depends_on=["T1"], spec_ref="REQ-2"),
        ]
        spec = {"spec_id": "S", "requirements": ["REQ-1 a", "REQ-2 b"]}
        errors = validate_tasks(tasks, spec)
        self.assertTrue(any("成环" in error for error in errors), errors)

    def test_waves_and_critical_path(self) -> None:
        dag = {"T1": [], "T2": ["T1"], "T3": ["T1"]}
        self.assertEqual(topological_waves(dag), [["T1"], ["T2", "T3"]])
        self.assertEqual(critical_path(dag), ["T1", "T2"])
        plan = build_plan("S", [TaskEnvelope("T1", "dev", "a", spec_ref="REQ-1")])
        self.assertEqual(validate_plan(plan), [])

    def test_decompose_sample(self) -> None:
        data = json.loads((SAMPLES / "todo-cli.json").read_text(encoding="utf-8"))
        tasks = decompose(data)
        self.assertEqual([task.task_id for task in tasks], ["T1", "T2", "T3"])
        self.assertEqual([task.role for task in tasks], ["dev", "qa", "reviewer"])


class ModeResolveTest(unittest.TestCase):
    """A/B 两侧模型配置独立：只有一侧有 key 时不应互相挡路。"""

    def test_b_only_key(self) -> None:
        values = {"LLM_EXEC_API_KEY": "sk-b-only", "LLM_API_KEY": "", "OPENAI_API_KEY": ""}
        with patch.dict(os.environ, values, clear=False), patch.object(a2_main, "load_dotenv"):
            planning, execution = a2_main._resolve_modes("live")
        self.assertEqual(planning, "offline")
        self.assertEqual(execution, "live")

    def test_a_only_key(self) -> None:
        values = {"LLM_API_KEY": "sk-a-only", "OPENAI_API_KEY": "", "LLM_EXEC_API_KEY": ""}
        with patch.dict(os.environ, values, clear=False), patch.object(a2_main, "load_dotenv"):
            planning, execution = a2_main._resolve_modes("live")
        self.assertEqual(planning, "live")
        self.assertEqual(execution, "offline")

    def test_no_key(self) -> None:
        with patch.dict(os.environ, {}, clear=True), patch.object(a2_main, "load_dotenv"):
            with self.assertRaises(ValueError):
                a2_main._resolve_modes("live")


class PipelineTest(unittest.TestCase):
    """两条独立验收路径 + 联合路径。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-test-")
        self.output_dir = Path(self._tmp.name) / "outputs"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, spec_path: Path) -> int:
        return a2_main.main(
            [
                "--spec", str(spec_path),
                "--output-dir", str(self.output_dir),
                "--mode", "offline",
            ]
        )

    def _assert_artifacts(self) -> None:
        for relative in (
            "review-report.json",
            "orchestration-plan.json",
            "integration-report.json",
            "test-report.json",
            "events.jsonl",
            "task-results/T1.json",
            "final-project/todo.py",
            "final-project/test_T2.py",
            "final-project/README.md",
        ):
            self.assertTrue((self.output_dir / relative).exists(), f"缺少产物：{relative}")
        report = json.loads((self.output_dir / "test-report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["passed"], report["summary"])

    def test_builtin_sample(self) -> None:
        """自带样例规格独立跑通。"""
        self.assertEqual(self._run(SAMPLES / "todo-cli.json"), 0)
        self._assert_artifacts()

    def test_external_spec(self) -> None:
        """换一份符合契约的别的规格也能跑通。"""
        data = json.loads((SAMPLES / "todo-cli.json").read_text(encoding="utf-8"))
        data["spec_id"] = "EXTERNAL-001"
        data["title"] = "外部团队提供的设计规格"
        external = Path(self._tmp.name) / "external-design-spec.json"
        external.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self._run(external), 0)
        self._assert_artifacts()
        plan = json.loads((self.output_dir / "orchestration-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["spec_id"], "EXTERNAL-001")

    def test_task1_artifact_as_input(self) -> None:
        """作业 1 产物作为输入（联合跑路径）。"""
        data = json.loads((SAMPLES / "todo-cli.json").read_text(encoding="utf-8"))
        data["spec_id"] = "A1-LINK-001"
        task1_output = Path(self._tmp.name) / "assignment-1-outputs" / "design-spec.json"
        task1_output.parent.mkdir(parents=True, exist_ok=True)
        task1_output.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self._run(task1_output), 0)
        self._assert_artifacts()


if __name__ == "__main__":
    unittest.main()
