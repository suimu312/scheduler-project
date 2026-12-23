# -*- coding: utf-8 -*-
"""断点续跑（从失败处继续）回归测试。"""

import json
import pathlib
import shutil
import unittest
import uuid

import _support  # noqa: F401 - 副作用：把 src/ 加进 sys.path

import runner
import web_history

INPUT = {"title": "断点续跑验证", "raw_requirements": ["支持登记书目", "支持按作者检索", "支持导出清单"]}


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.run_id = "a1-resume-test-" + uuid.uuid4().hex[:8]
        self.target = runner.default_out_dir(self.run_id)

    def tearDown(self):
        if self.target.exists():
            shutil.rmtree(self.target)

    def test_resume_after_requirement_failure_skips_discussion(self):
        baseline = runner.run_from_dict(INPUT, overrides={"run_mode": "offline"}, quiet=True)
        src = pathlib.Path(baseline["out_dir"])
        shutil.copytree(src, self.target)

        events = web_history.load_events(runner.ASSIGNMENT_DIR, self.target)
        cut = max(i for i, e in enumerate(events)
                  if e.get("action") == "方案确认：通过") + 1
        kept = events[:cut]
        (self.target / "events.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in kept) + "\n", encoding="utf-8")
        for name in ("requirement-spec.json", "requirement-spec.trace.json", "requirement-spec.md",
                     "design-spec.json", "design-spec.trace.json", "design-spec.md",
                     "review-report.json", "run-summary.json", "gates.json", "gates.md"):
            (self.target / name).unlink(missing_ok=True)
        idx = json.loads((self.target / "artifacts" / "index.json").read_text(encoding="utf-8"))
        idx["kinds"] = {k: v for k, v in idx["kinds"].items() if k in ("proposal", "discussion")}
        (self.target / "artifacts" / "index.json").write_text(
            json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")
        state = json.loads((self.target / "run-state.json").read_text(encoding="utf-8"))
        state.update(run_id=self.run_id, status="failed",
                     error="模型调用超时（>180.0s，requirement|spec）")
        (self.target / "run-state.json").write_text(
            json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

        summary = runner.run_from_dict(
            {}, overrides={"run_mode": "offline"}, quiet=True, resume_run_id=self.run_id)
        after = web_history.load_events(runner.ASSIGNMENT_DIR, self.target)
        added = after[len(kept):]

        self.assertEqual(summary["status"], "finished")
        self.assertEqual(summary["resumed_from"], self.run_id)
        self.assertEqual([e["seq"] for e in after], list(range(1, len(after) + 1)))
        self.assertFalse(any(e.get("action") in ("读入零散需求", "讨论产物已保存") for e in added))
        self.assertTrue((self.target / "requirement-spec.json").exists())
        self.assertTrue((self.target / "design-spec.json").exists())
        self.assertTrue((self.target / "review-report.json").exists())
        gates = json.loads((self.target / "gates.json").read_text(encoding="utf-8"))
        self.assertEqual([g["id"] for g in gates["gates"]],
                         ["gate_proposal", "gate_requirement", "gate_design", "gate_review"])

    def test_resume_without_discussion_is_rejected(self):
        self.target.mkdir(parents=True, exist_ok=True)
        (self.target / "run-state.json").write_text(
            json.dumps({"run_id": self.run_id, "status": "failed", "mode": "offline"}), encoding="utf-8")
        with self.assertRaises(runner.RunnerError):
            runner.run_from_dict({}, quiet=True, resume_run_id=self.run_id)


if __name__ == "__main__":
    unittest.main()
