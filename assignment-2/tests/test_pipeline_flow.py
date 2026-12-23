"""阶段化流程测试：8 阶段、多智能体、独立测试/集成/输出、人工门。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
SAMPLES = HERE.parent / "samples" / "design-specs"
for candidate in (str(SRC), str(HERE.parent), str(SRC.parent.parent)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import pipeline as flow  # noqa: E402
from contracts import TaskEnvelope  # noqa: E402
from decompose_extended import decompose_extended  # noqa: E402
from stages import StageRejected, StageRunner  # noqa: E402


class StageRunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-stage-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _runner(self, decisions=None, max_retry=1):
        class Log:
            def __init__(self):
                self.rows = []

            def emit(self, stage, actor, action, result="", **kwargs):
                self.rows.append({"stage": stage, "actor": actor, "action": action})

        log = Log()
        return StageRunner(self.root, log, decisions=decisions, max_retry=max_retry), log

    def test_retry_reruns_stage(self) -> None:
        runner, log = self._runner(decisions={"work": "retry"})
        calls = []

        def work():
            calls.append(1)
            return {"summary": "done"}

        state = runner.run("work", "工作阶段", "B", work)
        self.assertEqual(len(calls), 2)
        self.assertEqual(state.attempts, 2)
        self.assertEqual(state.status, "done")
        self.assertTrue(any("重试" in row["action"] for row in log.rows))

    def test_reject_stops_pipeline(self) -> None:
        runner, _ = self._runner(decisions={"gate": "reject"})
        with self.assertRaises(StageRejected):
            runner.run("gate", "人工门", "A", lambda: {"summary": "x"})
        state_path = self.root / "stages" / "01-gate.json"
        self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["status"], "rejected")

    def test_stage_state_has_observability_fields(self) -> None:
        runner, _ = self._runner()
        state = runner.run("task", "任务", "B", lambda: {"summary": "ok", "artifacts": ["x.json"]})
        data = json.loads((self.root / "stages" / "01-task.json").read_text(encoding="utf-8"))
        for field in ("started_at", "finished_at", "duration_s", "summary", "artifacts", "decision"):
            self.assertIn(field, data)
        self.assertEqual(state.artifacts, ["x.json"])


class DecomposeExtendedTest(unittest.TestCase):
    def test_execution_plan_parallel_waves(self) -> None:
        spec = json.loads((SAMPLES / "todo-cli-full.json").read_text(encoding="utf-8"))
        tasks = decompose_extended(spec)
        self.assertEqual([task.task_id for task in tasks], [f"A{i}" for i in range(1, 7)])
        self.assertEqual(tasks[3].depends_on, ["A3"])
        self.assertEqual(tasks[4].depends_on, ["A3"])   # A4 / A5 同波次
        self.assertEqual(tasks[5].depends_on, ["A4", "A5"])

    def test_inferred_fallback(self) -> None:
        spec = {
            "spec_id": "X1",
            "requirements": [
                "REQ-1 实现核心模块",
                "REQ-2 编写测试",
            ],
        }
        tasks = decompose_extended(spec)
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0].role, "coder")
        self.assertEqual(tasks[1].role, "test-engineer")
        self.assertEqual(tasks[1].depends_on, ["T1"])


class FullFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-flow-")
        self.output = Path(self._tmp.name) / "flow"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, *extra: str) -> int:
        return flow.run_pipeline([
            "--spec", str(SAMPLES / "todo-cli-full.json"),
            "--output-dir", str(self.output),
            "--mode", "offline", *extra,
        ])

    def test_eight_independent_stages(self) -> None:
        self.assertEqual(self._run(), 0)
        report = json.loads((self.output / "pipeline-report.json").read_text(encoding="utf-8"))
        keys = [stage["key"] for stage in report["stages"]]
        self.assertEqual(keys, [
            "intake", "review", "decompose", "orchestrate",
            "execute", "test", "integrate", "output", "evaluate", "remediate", "online-eval",
        ])
        self.assertTrue(all(stage["status"] == "done" for stage in report["stages"]))
        for stage in report["stages"]:
            name = f"{stage['index']:02d}-{stage['key']}.json"
            self.assertTrue((self.output / "stages" / name).exists(), name)

    def test_multiple_agents_and_independent_outputs(self) -> None:
        self.assertEqual(self._run(), 0)
        plan = json.loads((self.output / "orchestration-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(len({task["role"] for task in plan["tasks"]}), 6)
        self.assertIn(["A4", "A5"], plan["waves"])
        for name in (
            "test-report.json",
            "integration-report.json",
            "delivery-report.json",
            "deliverables/MANIFEST.json",
            "final-project/todo.py",
        ):
            self.assertTrue((self.output / name).exists(), name)

    def test_decision_file_retry_and_reject(self) -> None:
        self.output.mkdir(parents=True, exist_ok=True)
        decisions = self.output / "retry.json"
        decisions.write_text(json.dumps({"execute": "retry"}), encoding="utf-8")
        self.assertEqual(self._run("--decisions", str(decisions)), 0)
        report = json.loads((self.output / "pipeline-report.json").read_text(encoding="utf-8"))
        execute = next(s for s in report["stages"] if s["key"] == "execute")
        self.assertEqual(execute["attempts"], 2)

        reject = self.output / "reject.json"
        reject.write_text(json.dumps({"review": "reject"}), encoding="utf-8")
        self.assertEqual(self._run("--decisions", str(reject)), 3)
        report = json.loads((self.output / "pipeline-report.json").read_text(encoding="utf-8"))
        self.assertEqual([s["key"] for s in report["stages"]], ["intake", "review"])
        self.assertEqual(report["stages"][1]["status"], "rejected")

    def test_events_cover_every_stage(self) -> None:
        self.assertEqual(self._run(), 0)
        rows = [
            json.loads(line) for line in
            (self.output / "events.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        stage_keys = {row["actor"] for row in rows if row["stage"] == "gate"}
        self.assertTrue({"intake", "review", "decompose", "orchestrate",
                         "execute", "test", "integrate", "output"} <= stage_keys)
        self.assertTrue(any(row["action"] == "开始波次" for row in rows))


if __name__ == "__main__":
    unittest.main()
