"""Resume preserves task ownership instead of decomposing a fresh plan."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
from contracts import TaskEnvelope  # noqa: E402
from orchestrator import build_plan, write_plan  # noqa: E402
import main as a2_main  # noqa: E402


class ResumePlanTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="flowpilot-resume-plan-")
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name)
        self.previous = {"status": "failed", "tasks": {
            "T1": {"status": "done"}, "T9": {"status": "failed", "feedback": "exact failure"},
        }}
        (self.output / "run-state.json").write_text(json.dumps(self.previous), encoding="utf-8")
        self.plan = build_plan("SAVED", [
            TaskEnvelope("T1", "dev", "Save", outputs=["storage.py"]),
            TaskEnvelope("T9", "dev", "Integrate", outputs=["app.py"], depends_on=["T1"]),
        ])

    def invoke(self, extra=(), modes=("offline", "offline")):
        with contextlib.redirect_stdout(io.StringIO()), \
                patch.object(a2_main, "_resolve_modes", return_value=modes), \
                patch.object(a2_main, "load_spec", side_effect=AssertionError("resume read a new spec")), \
                patch.object(a2_main, "review_spec", side_effect=AssertionError("resume reviewed a new spec")), \
                patch.object(a2_main, "decompose_detail", side_effect=AssertionError("resume decomposed new tasks")), \
                patch.object(a2_main, "_execute_and_deliver", return_value=37) as execute:
            code = a2_main.main(["--resume", "--output-dir", str(self.output), *extra])
        return code, execute

    def test_resume_uses_saved_plan_and_preserves_execution_mode(self):
        write_plan(self.plan, self.output)
        code, execute = self.invoke(modes=("offline", "live"))
        self.assertEqual(code, 37)
        passed_plan, _, _, _, mode, state = execute.call_args.args
        self.assertEqual(passed_plan.tasks, self.plan.tasks)
        self.assertEqual(passed_plan.dag, self.plan.dag)
        self.assertEqual(passed_plan.waves, self.plan.waves)
        self.assertEqual(mode, "live")
        self.assertEqual(state, self.previous)

    def test_explicit_plan_takes_precedence_over_saved_plan(self):
        write_plan(self.plan, self.output)
        explicit = build_plan("EDITED", [TaskEnvelope("CUSTOM", "dev", "Custom", outputs=["custom.py"])])
        explicit_path = self.output / "explicit.json"
        explicit_path.write_text(json.dumps(explicit.to_dict()), encoding="utf-8")
        code, execute = self.invoke(["--plan", str(explicit_path)])
        self.assertEqual(code, 37)
        self.assertEqual(execute.call_args.args[0].tasks, explicit.tasks)

    def test_missing_saved_plan_fails_without_replanning(self):
        code, execute = self.invoke()
        self.assertEqual(code, 3)
        execute.assert_not_called()

    def test_invalid_saved_plan_fails_without_replanning(self):
        (self.output / "orchestration-plan.json").write_text("not json", encoding="utf-8")
        code, execute = self.invoke()
        self.assertEqual(code, 3)
        execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
