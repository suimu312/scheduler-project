"""The stage runner rejects retired task reruns without changing saved evidence."""
from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


APP = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("demo_rework_route_tests", APP / "server.py")
assert spec and spec.loader
demo = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = demo
spec.loader.exec_module(demo)


class ReworkRouteTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="a2-rework-route-")
        self.addCleanup(temporary.cleanup)
        self.out = Path(temporary.name)
        self.failure = ('Traceback (most recent call last):\n'
                        '  File "C:\\probe\\project\\app.py", line 20, in main\n'
                        '    delete_task(model)\n'
                        '  File "C:\\probe\\project\\delete_task.py", line 8, in delete_task\n'
                        '    save_tasks(model.path, tasks)\n'
                        "AttributeError: 'TaskModel' object has no attribute 'path'")
        self.tasks = [
            {"task_id": "T2", "outputs": ["task_model.py"], "depends_on": []},
            {"task_id": "T6", "outputs": ["delete_task.py"], "depends_on": ["T2"]},
            {"task_id": "T7", "outputs": ["stats.py"], "depends_on": ["T2"]},
            {"task_id": "T9", "outputs": ["app.py"], "depends_on": ["T6", "T7"]},
            {"task_id": "T10", "outputs": ["test_app.py"], "depends_on": ["T9"]},
        ]
        self.plan = {"tasks": self.tasks}
        (self.out / "orchestration-plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        self.state = {"tasks": {"T9": {"status": "failed", "feedback": self.failure}}}
        (self.out / "run-state.json").write_text(json.dumps(self.state), encoding="utf-8")
        (self.out / "task-results").mkdir()
        self.run = SimpleNamespace(id="repair-test", output_dir=self.out, status="failed",
                                   spec=self.out / "spec.json", mode="live", gates="",
                                   pace_seconds=0, plan_payload=None, web_pipeline=True)

    def test_historical_cli_record_cannot_launch_a_repair(self):
        self.run.web_pipeline = False
        response, resumed, constructor = self.request("T9")
        self.assertEqual(response.args[1], 409)
        constructor.assert_not_called()
        resumed.start.assert_not_called()
        self.assertFalse((self.out / "control.json").exists())

    def request(self, task_id):
        handler = demo.Handler.__new__(demo.Handler)
        body = json.dumps({"task_id": task_id}).encode()
        handler.headers = {"Content-Length": str(len(body))}
        handler.rfile = io.BytesIO(body)
        handler.path = "/api/run/repair-test/rerun"
        handler._json = Mock()
        replacement = Mock()
        with patch.dict(demo.engine.RUNS, {self.run.id: self.run}, clear=True), \
                patch.object(demo, "DemoRun", return_value=replacement) as constructor:
            handler._handle_post()
        return handler._json.call_args, replacement, constructor

    def test_completed_web_run_requires_stage_retry_or_new_run(self):
        response, resumed, constructor = self.request("T9")
        payload = response.args[0]
        self.assertEqual(response.args[1], 409)
        self.assertIn("阶段审查", payload["error"])
        self.assertFalse((self.out / "control.json").exists())
        constructor.assert_not_called()
        resumed.start.assert_not_called()
        self.assertEqual(json.loads((self.out / "orchestration-plan.json").read_text(encoding="utf-8")), self.plan)

    def test_running_request_cannot_start_a_second_repair(self):
        self.run.status = "running"
        response, resumed, constructor = self.request("T9")
        self.assertEqual(response.args[1], 409)
        constructor.assert_not_called()
        resumed.start.assert_not_called()
        self.assertFalse((self.out / "control.json").exists())

    def test_unknown_task_does_not_write_control_or_launch(self):
        response, resumed, constructor = self.request("unknown")
        self.assertEqual(response.args[1], 409)
        constructor.assert_not_called()
        resumed.start.assert_not_called()
        self.assertFalse((self.out / "control.json").exists())


if __name__ == "__main__":
    unittest.main()
