"""成员 A 侧测试：评审、分解、编排计划、运行时状态机、人工门、入口。

运行：python -m unittest discover -s assignment-2/tests -p "test_*.py"
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
SAMPLES = HERE.parent / "samples" / "design-specs"
REPO_ROOT = HERE.parent.parent
for candidate in (str(SRC), str(HERE.parent), str(REPO_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import main as a2_main  # noqa: E402
from contracts import OrchestrationPlan, TaskEnvelope, TaskResult  # noqa: E402
from decomposer import (  # noqa: E402
    coverage_matrix,
    decompose,
    decompose_checks,
    decompose_detail,
    write_task_list,
)
from events import get_event_log  # noqa: E402
from orchestrator import (  # noqa: E402
    build_plan,
    critical_path,
    run_plan,
    topological_waves,
    validate_plan,
)
from review import review_checks, review_spec, validate_spec_schema, write_review_report  # noqa: E402


def _sample() -> dict:
    return json.loads((SAMPLES / "todo-cli.json").read_text(encoding="utf-8"))


class FakeResponse:
    def __init__(self, text: str) -> None:
        self.text = text
        self.model = "fake-planner"
        self.mode = "live"
        self.called = True
        self.usage: dict = {}


class FakeClient:
    def __init__(self, text: str) -> None:
        self.text = text
        self.model = "fake-planner"
        self.mode = "live"
        self.calls = 0

    def call(self, *args: object, **kwargs: object) -> FakeResponse:
        self.calls += 1
        return FakeResponse(self.text)


class ReviewTest(unittest.TestCase):
    def test_sample_spec_is_go_with_full_scores(self) -> None:
        report = review_spec(_sample())
        self.assertEqual(report["conclusion"], "go")
        self.assertEqual(report["scores"]["overall"], 1.0)
        self.assertEqual(report["reviewer"], "rules")

    def test_duplicate_requirement_id_blocks(self) -> None:
        spec = {
            "spec_id": "S",
            "title": "t",
            "goal": "g",
            "requirements": ["REQ-1 甲", "REQ-1 乙"],
            "acceptance": ["能运行"],
        }
        report = review_spec(spec)
        self.assertEqual(report["conclusion"], "no-go")
        self.assertTrue(any("重复" in gap for gap in report["gaps"]))

    def test_missing_requirement_id_is_warning(self) -> None:
        spec = {
            "spec_id": "S",
            "title": "t",
            "goal": "g",
            "requirements": ["做一个能运行的工具"],
            "acceptance": ["能运行并输出结果"],
        }
        report = review_spec(spec)
        self.assertEqual(report["conclusion"], "go")
        self.assertTrue(report["ambiguities"])

    def test_llm_risks_do_not_block_by_default(self) -> None:
        """模型提的缺口默认只记风险；门禁仍然由规则决定。"""
        payload = json.dumps(
            {
                "conclusion": "no-go",
                "gaps": ["没有说明数据存在哪里"],
                "ambiguities": [],
                "non_acceptable": [],
                "suggestions": ["补一段持久化说明"],
            },
            ensure_ascii=False,
        )
        report = review_spec(_sample(), mode="live", client=FakeClient(payload))
        self.assertEqual(report["conclusion"], "go-with-risks")
        self.assertEqual(report["model_conclusion"], "no-go")
        self.assertTrue(report["model_called"])
        self.assertIn("rules+llm", report["reviewer"])
        self.assertTrue(report["risks"])
        self.assertEqual(report["gaps"], [])

    def test_strict_review_blocks_on_llm_no_go(self) -> None:
        payload = json.dumps(
            {"conclusion": "no-go", "gaps": ["需求自相矛盾"], "ambiguities": [],
             "non_acceptable": [], "suggestions": []},
            ensure_ascii=False,
        )
        report = review_spec(_sample(), mode="live", client=FakeClient(payload), strict=True)
        self.assertEqual(report["conclusion"], "no-go")
        self.assertTrue(report["gaps"])

    def test_live_without_model_response_falls_back_to_rules(self) -> None:
        """live 模式但模型没返回结果时，报告要老实写 offline + 规则评审。"""
        client = FakeClient("{}")
        client.call = lambda *a, **k: type("R", (), {"called": False, "text": "", "model": None})()
        report = review_spec(_sample(), mode="live", client=client)
        self.assertEqual(report["conclusion"], "go")
        self.assertFalse(report["model_called"])
        self.assertEqual(report["mode"], "offline")
        self.assertEqual(report["requested_mode"], "live")
        self.assertTrue(any(item["code"] == "llm_unavailable" for item in report["findings"]))


class TemplateAndMarkdownTest(unittest.TestCase):
    def test_template_sample_passes_schema(self) -> None:
        spec = json.loads((HERE.parent / "samples" / "design-spec-template.json").read_text(encoding="utf-8"))
        blockers = [item for item in validate_spec_schema(spec) if item["severity"] == "blocker"]
        self.assertEqual(blockers, [])

    def test_legacy_sample_has_no_schema_blockers(self) -> None:
        blockers = [item for item in validate_spec_schema(_sample()) if item["severity"] == "blocker"]
        self.assertEqual(blockers, [])

    def test_object_requirement_without_acceptance_blocks(self) -> None:
        spec = {
            "spec_id": "S", "title": "t", "goal": "g",
            "requirements": [{"id": "REQ-1", "text": "做一个工具"}],
            "acceptance": ["能运行"],
        }
        codes = [item["code"] for item in validate_spec_schema(spec) if item["severity"] == "blocker"]
        self.assertIn("requirement_without_acceptance", codes)

    def test_dangling_dependency_blocks(self) -> None:
        spec = {
            "spec_id": "S", "title": "t", "goal": "g",
            "requirements": [{"id": "REQ-1", "text": "做一个工具", "acceptance": ["能运行"]}],
            "execution_plan": [{"task_id": "A1", "outputs": ["a.py"], "depends_on": ["A404"]}],
            "acceptance": ["能运行"],
        }
        codes = [item["code"] for item in validate_spec_schema(spec) if item["severity"] == "blocker"]
        self.assertIn("task_dependency_missing", codes)

    def test_review_markdown_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = review_spec(_sample())
            write_review_report(report, tmp)
            markdown = Path(tmp) / "review-report.md"
            self.assertTrue(markdown.exists())
            text = markdown.read_text(encoding="utf-8")
            self.assertIn("# 规格评审报告", text)
            self.assertIn("结论", text)

    def test_review_checks_pass_for_sample_and_catch_missing_ids(self) -> None:
        spec = _sample()
        report = review_spec(spec)
        checks = review_checks(report, spec)
        self.assertTrue(all(item["passed"] for item in checks), checks)
        broken = dict(report, requirement_ids=[])
        failed = [item["name"] for item in review_checks(broken, spec) if not item["passed"]]
        self.assertIn("需求编号全部进入报告", failed)

    def test_decompose_checks_pass_for_sample(self) -> None:
        spec = _sample()
        checks = decompose_checks(decompose(spec), spec)
        self.assertTrue(all(item["passed"] for item in checks), checks)
        empty = decompose_checks([], spec)
        self.assertFalse(empty[0]["passed"])

    def test_task_list_markdown_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec = _sample()
            tasks = decompose(spec)
            write_task_list(tasks, spec, tmp)
            markdown = Path(tmp) / "task-list.md"
            self.assertTrue(markdown.exists())
            text = markdown.read_text(encoding="utf-8")
            self.assertIn("需求 → 任务 覆盖矩阵", text)
            self.assertIn("T1", text)
            self.assertIn("任务清单", text)


class DecomposeTest(unittest.TestCase):
    def test_rule_tasks_build_parallel_waves(self) -> None:
        tasks = decompose(_sample())
        by_id = {task.task_id: task for task in tasks}
        self.assertEqual(by_id["T1"].depends_on, [])
        self.assertEqual(by_id["T2"].depends_on, ["T1"])
        self.assertEqual(by_id["T3"].depends_on, ["T1"])
        plan = build_plan("S", tasks)
        self.assertEqual(plan.waves, [["T1"], ["T2", "T3"]])

    def test_outputs_are_taken_from_requirement_text(self) -> None:
        by_id = {task.task_id: task for task in decompose(_sample())}
        self.assertEqual(by_id["T1"].outputs, ["todo.py"])
        self.assertEqual(by_id["T3"].outputs, ["README.md"])

    def test_explicit_tasks_take_priority(self) -> None:
        """规格里写了显式 tasks：先按它拆，缺的需求自动补任务。"""
        spec = {
            "spec_id": "S1",
            "title": "t",
            "goal": "g",
            "requirements": [
                "REQ-1 实现核心模块 a.py",
                "REQ-2 编写测试 test_a.py",
                "REQ-3 编写 README.md",
            ],
            "tasks": [
                {"task_id": "T1", "name": "显式任务", "description": "REQ-1 实现核心模块 a.py", "depends_on": []}
            ],
            "acceptance": ["能运行"],
        }
        tasks = decompose(spec)
        self.assertEqual(len(tasks), 3)
        self.assertEqual(tasks[0].description, "REQ-1 实现核心模块 a.py")
        self.assertEqual(sorted(task.spec_ref for task in tasks), ["REQ-1", "REQ-2", "REQ-3"])

    def test_coverage_matrix_complete(self) -> None:
        coverage = coverage_matrix(decompose(_sample()), _sample())
        self.assertEqual(coverage["uncovered"], [])
        self.assertEqual(coverage["coverage_ratio"], 1.0)

    def test_uncovered_requirement_fails(self) -> None:
        spec = _sample()
        tasks = [task for task in decompose(spec) if task.task_id != "T3"]
        from decomposer import validate_tasks

        errors = validate_tasks(tasks, spec)
        self.assertTrue(any("没有被任何任务覆盖" in error for error in errors), errors)

    def test_llm_garbage_falls_back_to_rules(self) -> None:
        tasks, source = decompose_detail(_sample(), mode="live", client=FakeClient("not json"))
        self.assertTrue(source.startswith("rule"))
        self.assertEqual([task.task_id for task in tasks], ["T1", "T2", "T3"])

    def test_task_list_file_written(self) -> None:
        with tempfile.TemporaryDirectory(prefix="a2-tasklist-") as tmp:
            path = write_task_list(decompose(_sample()), _sample(), tmp, source="rule")
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["task_count"], 3)
            self.assertEqual(payload["coverage"]["coverage_ratio"], 1.0)


class PlanTest(unittest.TestCase):
    def test_topological_waves_sorted(self) -> None:
        dag = {"T1": [], "T3": ["T1"], "T2": ["T1"]}
        self.assertEqual(topological_waves(dag), [["T1"], ["T2", "T3"]])

    def test_critical_path_uses_estimate(self) -> None:
        dag = {"T1": [], "T2": ["T1"], "T3": ["T1"]}
        # T3 的工作量更大，关键路径应走 T3
        self.assertEqual(critical_path(dag, {"T1": 1, "T2": 1, "T3": 5}), ["T1", "T3"])
        self.assertEqual(critical_path(dag), ["T1", "T2"])

    def test_plan_has_wbs_phases_and_cpm(self) -> None:
        plan = build_plan("S", decompose(_sample()))
        self.assertEqual([phase["name"] for phase in plan.phases], ["实现", "测试", "评审"])
        self.assertEqual(plan.metrics["phase_count"], 3)
        self.assertGreater(plan.schedule["total_duration"], 0)
        self.assertTrue(all("es" in info for info in plan.schedule["tasks"].values()))

    def test_phase_order_violation_detected(self) -> None:
        tasks = [
            TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1", phase="测试"),
            TaskEnvelope("T2", "qa", "b", outputs=["b.py"], depends_on=["T1"], spec_ref="REQ-2", phase="实现"),
        ]
        plan = build_plan("S", tasks)
        errors = validate_plan(plan)
        self.assertTrue(any("阶段顺序违反依赖" in error for error in errors), errors)

    def test_plan_has_edges_and_metrics(self) -> None:
        plan = build_plan("S", decompose(_sample()))
        self.assertEqual(len(plan.edges), 2)
        self.assertEqual(plan.metrics["max_parallel"], 2)
        self.assertEqual(plan.metrics["parallel_gain"], 1.2)

    def test_validate_plan_detects_wave_order_violation(self) -> None:
        plan = OrchestrationPlan(
            spec_id="S",
            tasks=[
                {"task_id": "T1", "role": "dev", "depends_on": [], "outputs": ["a.py"]},
                {"task_id": "T2", "role": "qa", "depends_on": ["T1"], "outputs": ["b.py"]},
            ],
            dag={"T1": [], "T2": ["T1"]},
            waves=[["T2", "T1"]],
            critical_path=["T1", "T2"],
        )
        errors = validate_plan(plan)
        self.assertTrue(any("波次顺序违反依赖" in error for error in errors), errors)

    def test_validate_plan_detects_cycle_path(self) -> None:
        plan = OrchestrationPlan(
            spec_id="S",
            tasks=[
                {"task_id": "T1", "role": "dev", "depends_on": ["T2"], "outputs": ["a.py"]},
                {"task_id": "T2", "role": "dev", "depends_on": ["T1"], "outputs": ["b.py"]},
            ],
            dag={"T1": ["T2"], "T2": ["T1"]},
            waves=[],
        )
        errors = validate_plan(plan)
        self.assertTrue(any("成环" in error for error in errors), errors)

    def test_duplicate_task_id_detected(self) -> None:
        plan = OrchestrationPlan(spec_id="S", tasks=[{"task_id": "T1"}, {"task_id": "T1"}], dag={"T1": []}, waves=[["T1"]])
        self.assertTrue(any("不唯一" in error for error in validate_plan(plan)))


class RuntimeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-run-")
        self.output = Path(self._tmp.name) / "outputs"
        self.output.mkdir(parents=True)
        self.workspace = self.output / "workspace"
        self.events = get_event_log(self.output, run_id="test-run")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _plan(self, tasks: list[TaskEnvelope], **policies: object) -> OrchestrationPlan:
        return build_plan("S", tasks, policies=dict(policies), run_id="test-run")

    def test_retry_until_success(self) -> None:
        attempts = {"n": 0}

        def flaky(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            attempts["n"] += 1
            status = "failed" if attempts["n"] == 1 else "done"
            if status == "done":
                (workspace / "a.py").write_text("x", encoding="utf-8")
            return TaskResult(task_id=env.task_id, status=status, summary=f"第 {attempts['n']} 次")

        tasks = [TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1")]
        results = run_plan(self._plan(tasks, max_retry=1), flaky, self.workspace, self.output, self.events)
        self.assertEqual(results[0].status, "done")
        self.assertEqual(results[0].attempts, 2)

    def test_failure_skips_downstream(self) -> None:
        def dev_fails(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            return TaskResult(task_id=env.task_id, status="failed", summary="故意失败")

        tasks = [
            TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1"),
            TaskEnvelope("T2", "qa", "b", outputs=["b.py"], depends_on=["T1"], spec_ref="REQ-2"),
        ]
        results = run_plan(self._plan(tasks, max_retry=0), dev_fails, self.workspace, self.output, self.events)
        self.assertEqual([result.status for result in results], ["failed", "skipped"])
        state = json.loads((self.output / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["counters"]["skipped"], 1)

    def test_timeout_marks_failed(self) -> None:
        def slow(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            time.sleep(0.6)
            return TaskResult(task_id=env.task_id, status="done")

        tasks = [TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1")]
        results = run_plan(
            self._plan(tasks, timeout_s=0.1, max_retry=0), slow, self.workspace, self.output, self.events
        )
        self.assertEqual(results[0].status, "failed")
        self.assertIn("超时", results[0].summary)

    def test_retry_backoff_waits_between_attempts(self) -> None:
        """retry_backoff_s 要真的生效：两次尝试之间至少等待这个时间。"""
        calls = {"n": 0}

        def flaky(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            calls["n"] += 1
            status = "failed" if calls["n"] == 1 else "done"
            if status == "done":
                (workspace / "a.py").write_text("x", encoding="utf-8")
            return TaskResult(task_id=env.task_id, status=status, summary="x")

        tasks = [TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1")]
        plan = self._plan(tasks, max_retry=1, retry_backoff_s=0.08)
        started = time.monotonic()
        results = run_plan(plan, flaky, self.workspace, self.output, self.events)
        elapsed = time.monotonic() - started
        self.assertEqual(results[0].status, "done")
        self.assertEqual(calls["n"], 2)
        self.assertGreaterEqual(elapsed, 0.08)

    def test_fatal_failure_is_not_retried(self) -> None:
        """fatal=True 的失败重试也没用：只尝试一次，下游标 skipped。"""
        calls = {"n": 0}

        def fatal_once(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            calls["n"] += 1
            return TaskResult(task_id=env.task_id, status="failed", summary="鉴权失败", fatal=True)

        tasks = [
            TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1"),
            TaskEnvelope("T2", "qa", "b", outputs=["b.py"], depends_on=["T1"], spec_ref="REQ-2"),
        ]
        results = run_plan(
            self._plan(tasks, max_retry=3), fatal_once, self.workspace, self.output, self.events
        )
        self.assertEqual(calls["n"], 1)
        self.assertEqual([result.status for result in results], ["failed", "skipped"])
        self.assertTrue(results[0].fatal)

    def test_verify_result_recorded_in_state(self) -> None:
        def executor(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            (workspace / "a.py").write_text("x", encoding="utf-8")
            return TaskResult(task_id=env.task_id, status="done", summary="done")

        tasks = [TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1")]
        run_plan(self._plan(tasks), executor, self.workspace, self.output, self.events)
        state = json.loads((self.output / "run-state.json").read_text(encoding="utf-8"))
        verify = state["tasks"]["T1"]["verify"]
        self.assertTrue(verify["passed"])
        self.assertTrue(verify["checks"])

    def test_missing_declared_outputs_mark_failed(self) -> None:
        """声称 done 但没有产出文件：证据判定把它打回 failed。"""
        def liar(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            return TaskResult(task_id=env.task_id, status="done", summary="我做完了", outputs=["missing.py"])

        tasks = [TaskEnvelope("T1", "dev", "a", outputs=["missing.py"], spec_ref="REQ-1")]
        results = run_plan(self._plan(tasks, max_retry=0), liar, self.workspace, self.output, self.events)
        self.assertEqual(results[0].status, "failed")
        self.assertIn("产物缺失", results[0].summary)
        state = json.loads((self.output / "run-state.json").read_text(encoding="utf-8"))
        self.assertFalse(state["tasks"]["T1"]["verify"]["passed"])

    def test_resume_skips_done_tasks(self) -> None:
        """续跑：上次 done 的任务不再执行，其余照跑。"""
        calls: list[str] = []

        def executor(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            calls.append(env.task_id)
            for name in env.outputs:
                (workspace / name).write_text("x", encoding="utf-8")
            return TaskResult(task_id=env.task_id, status="done", summary="done")

        tasks = [
            TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1"),
            TaskEnvelope("T2", "qa", "b", outputs=["b.py"], depends_on=["T1"], spec_ref="REQ-2"),
        ]
        resume = {"tasks": {"T1": {"status": "done", "outputs": ["a.py"], "summary": "上次完成"}}}
        results = run_plan(
            self._plan(tasks), executor, self.workspace, self.output, self.events, resume_state=resume
        )
        self.assertEqual(calls, ["T2"])
        self.assertEqual(results[0].status, "done")
        state = json.loads((self.output / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["resumed_tasks"], ["T1"])

    def test_gate_reject_triggers_rework(self) -> None:
        calls = {"n": 0}

        def executor(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            calls["n"] += 1
            (workspace / "a.py").write_text(f"v{calls['n']}", encoding="utf-8")
            return TaskResult(task_id=env.task_id, status="done", summary=f"第 {calls['n']} 版")

        decisions = [{"action": "reject", "feedback": "补注释"}, {"action": "approve", "feedback": "通过"}]

        def gate(env: TaskEnvelope, result: TaskResult) -> dict:
            return decisions.pop(0)

        tasks = [TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1")]
        plan = self._plan(tasks, human_gates=["T1"])
        results = run_plan(
            plan, executor, self.workspace, self.output, self.events, gate=gate
        )
        self.assertEqual(calls["n"], 2)
        self.assertEqual(results[0].status, "done")
        state = json.loads((self.output / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["tasks"]["T1"]["gate_action"], "approve")
        self.assertEqual(state["counters"]["gated"], 1)

    def test_auto_passes_needs_human(self) -> None:
        def executor(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            return TaskResult(task_id=env.task_id, status="needs_human", summary="要人看一眼")

        tasks = [TaskEnvelope("T1", "dev", "a", outputs=["a.py"], spec_ref="REQ-1")]
        results = run_plan(self._plan(tasks), executor, self.workspace, self.output, self.events)
        self.assertEqual(results[0].status, "done")
        state = json.loads((self.output / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["tasks"]["T1"]["gate_action"], "auto")


class MainTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-main-")
        self.output = Path(self._tmp.name) / "outputs"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, *extra: str) -> int:
        return a2_main.main(
            ["--spec", str(SAMPLES / "todo-cli.json"), "--output-dir", str(self.output), "--mode", "offline", *extra]
        )

    def test_dry_run_stops_before_execution(self) -> None:
        self.assertEqual(self._run("--dry-run"), 0)
        self.assertTrue((self.output / "orchestration-plan.json").exists())
        self.assertTrue((self.output / "orchestration-plan.md").exists())
        self.assertTrue((self.output / "task-list.json").exists())
        self.assertFalse((self.output / "final-project").exists())

    def test_no_go_spec_exits_2(self) -> None:
        broken = Path(self._tmp.name) / "broken.json"
        broken.write_text(json.dumps({"spec_id": "X"}, ensure_ascii=False), encoding="utf-8")
        code = a2_main.main(["--spec", str(broken), "--output-dir", str(self.output), "--mode", "offline"])
        self.assertEqual(code, 2)

    def test_second_sample_runs_end_to_end(self) -> None:
        code = a2_main.main(
            [
                "--spec", str(SAMPLES / "wordcount-cli.json"),
                "--output-dir", str(self.output),
                "--mode", "offline",
            ]
        )
        self.assertEqual(code, 0)
        report = json.loads((self.output / "test-report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["passed"], report["summary"])
        self.assertTrue((self.output / "final-project" / "wordcount.py").exists())

    def test_plan_snapshots_are_versioned(self) -> None:
        self.assertEqual(self._run("--dry-run"), 0)
        self.assertEqual(self._run("--dry-run"), 0)
        plan = json.loads((self.output / "orchestration-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["plan_version"], 2)
        self.assertTrue((self.output / "plan-v1.json").exists())
        self.assertTrue((self.output / "plan-v2.json").exists())

    def test_plan_mode_skips_decompose(self) -> None:
        """--plan：用人工调整后的计划直接执行，不重新评审/分解。"""
        spec = json.loads((SAMPLES / "todo-cli.json").read_text(encoding="utf-8"))
        tasks = decompose(spec)
        plan = build_plan("A2-DEMO-TODO", tasks, run_id="plan-test")
        plan_file = Path(self._tmp.name) / "edited-plan.json"
        plan_file.write_text(json.dumps(plan.to_dict(), ensure_ascii=False), encoding="utf-8")

        code = a2_main.main(
            ["--plan", str(plan_file), "--output-dir", str(self.output), "--mode", "offline"]
        )
        self.assertEqual(code, 0)
        self.assertFalse((self.output / "review-report.json").exists())
        self.assertFalse((self.output / "task-list.json").exists())
        self.assertTrue((self.output / "final-project" / "todo.py").exists())
        state = json.loads((self.output / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["status"], "done")


if __name__ == "__main__":
    unittest.main()
