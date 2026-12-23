"""Unavailable model accounts must stop retries and preserve delivered code."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "assignment-2/src"))
from agents import registry
from contracts import TaskEnvelope
from events import get_event_log
from orchestrator import build_plan, run_plan


BILLING = '模型调用失败 HTTP 403: {"error":{"code":"AccountOverdueError","message":"overdue balance"}}'


class ModelServiceFailureTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="model-service-failure-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()

    def test_billing_does_not_overwrite_existing_code_or_call_next_output(self):
        original = 'def calculate():\n    return "previous implementation"\n'
        (self.workspace / "helper.py").write_text(original, encoding="utf-8")
        task = TaskEnvelope("T1", "dev", "helper", outputs=["helper.py", "other.py"])
        client = Mock()
        client.call.side_effect = RuntimeError(BILLING)
        with patch.object(registry, "_execution_client", return_value=client):
            result = registry.dispatch(task, self.workspace, mode="live")
        self.assertTrue(result.fatal)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.source, "none")
        self.assertEqual(result.outputs, [])
        self.assertEqual((self.workspace / "helper.py").read_text(encoding="utf-8"), original)
        self.assertFalse((self.workspace / "other.py").exists())
        client.call.assert_called_once()

    def test_billing_after_generation_keeps_candidate_and_stops_other_files(self):
        candidate = "def invalid(\n"
        task = TaskEnvelope("T1", "dev", "helper", outputs=["helper.py", "other.py"])
        client = Mock()
        client.call.side_effect = [SimpleNamespace(called=True, model="fake", text=candidate), RuntimeError(BILLING)]
        with patch.object(registry, "_execution_client", return_value=client):
            result = registry.dispatch(task, self.workspace, mode="live")
        self.assertTrue(result.fatal)
        self.assertIn("AccountOverdueError", result.feedback)
        self.assertEqual((self.workspace / "helper.py").read_text(encoding="utf-8"), candidate.strip())
        self.assertFalse((self.workspace / "other.py").exists())
        self.assertEqual(client.call.call_count, 2)

    def test_network_timeout_keeps_existing_code_and_remains_retryable(self):
        original = "# keep previous code\n"
        (self.workspace / "helper.py").write_text(original, encoding="utf-8")
        task = TaskEnvelope("T1", "dev", "helper", outputs=["helper.py"])
        client = Mock()
        client.call.side_effect = RuntimeError("模型调用失败（网络）：timed out")
        with patch.object(registry, "_execution_client", return_value=client):
            result = registry.dispatch(task, self.workspace, mode="live")
        self.assertFalse(result.fatal)
        self.assertEqual(result.status, "failed")
        self.assertEqual((self.workspace / "helper.py").read_text(encoding="utf-8"), original)

    def test_specialist_document_cannot_pass_when_account_is_overdue(self):
        from agents.specialists import _run_specialist
        original = "# Previous reviewed design\n"
        (self.workspace / "design.md").write_text(original, encoding="utf-8")
        task = TaskEnvelope("T1", "architect", "design", outputs=["design.md"])
        client = Mock()
        client.call.side_effect = RuntimeError(BILLING)
        with patch.object(registry, "_execution_client", return_value=client):
            result = _run_specialist(task, self.workspace, "live", "architect")
        self.assertTrue(result.fatal)
        self.assertEqual(result.status, "failed")
        self.assertEqual((self.workspace / "design.md").read_text(encoding="utf-8"), original)
        client.call.assert_called_once()

    def test_actual_executor_billing_runs_once_even_with_three_retries(self):
        tasks = [TaskEnvelope("T1", "dev", "helper", outputs=["helper.py"]),
                 TaskEnvelope("T2", "qa", "tests", outputs=["test_helper.py"], depends_on=["T1"])]
        plan = build_plan("billing-test", tasks, policies={"max_retry": 3}, run_id="billing-test")
        client = Mock()
        client.call.side_effect = RuntimeError(BILLING)
        with patch.object(registry, "_execution_client", return_value=client):
            results = run_plan(plan, registry.dispatch, self.workspace, self.root,
                               get_event_log(self.root, run_id="billing-test"), mode="live")
        result = {item.task_id: item for item in results}
        self.assertTrue(result["T1"].fatal)
        self.assertEqual(result["T1"].attempts, 1)
        self.assertEqual(result["T2"].status, "skipped")
        client.call.assert_called_once()


if __name__ == "__main__":
    unittest.main()
