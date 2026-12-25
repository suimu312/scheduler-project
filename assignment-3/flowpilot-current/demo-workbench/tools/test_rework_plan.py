"""Offline regressions for reworking the actual owner of a failed dependency."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
from rework import build_rework_request  # noqa: E402


def task(task_id, outputs, dependencies=()):
    return {"task_id": task_id, "outputs": outputs, "depends_on": list(dependencies)}


def plan():
    return [
        task("T1", ["storage.py", "constants.py"]),
        task("T2", ["task_model.py"], ["T1"]),
        task("T6", ["delete_task.py"], ["T2"]),
        task("T8", ["unrelated.py"]),
        task("T9", ["app.py"], ["T2", "T6"]),
        task("T10", ["test_acceptance.py"], ["T9"]),
        task("T11", ["README.md"], ["T9", "T10"]),
    ]


TRACEBACK = '''app.py: 真实入口业务探针失败：delete-confirmation：
  File "<frozen runpy>", line 88, in _run_code
  File "C:\\Temp\\probe\\project\\app.py", line 223, in _handle_delete
    result = delete_task_module.delete_task(model, task_id, confirm=True)
  File "C:\\Temp\\probe\\project\\delete_task.py", line 114, in delete_task
    save_tasks(model.path, model.snapshot())
AttributeError: 'TaskModel' object has no attribute 'path'
'''


class ReworkPlanTests(unittest.TestCase):
    @staticmethod
    def probe_feedback(trace=TRACEBACK):
        payload = {"evidence": "delete-confirmation：入口返回异常", "failed_check": {
            "name": "delete-confirmation", "passed": False, "exit_code": 1,
            "cmd": "python app.py --json delete 1 --confirm", "stdout": "", "stderr": trace,
        }}
        probe = "真实入口业务探针失败：" + json.dumps(payload, ensure_ascii=False)
        return "app.py: 模型生成未通过校验（" + probe + "），保留最新产物待修复"

    def test_actual_probe_json_payload_locates_upstream_traceback_owner(self):
        feedback = self.probe_feedback()
        request = build_rework_request(plan(), {"tasks": {"T9": {
            "status": "failed", "feedback": feedback,
        }}}, {}, "T9")
        self.assertEqual(request["repair_task_ids"], ["T6", "T9"])
        self.assertEqual(request["feedback"]["T9"], feedback)
        self.assertIn(r"C:\Temp\probe\project\delete_task.py", request["feedback"]["T6"])

    def test_multiple_json_feedback_layers_preserve_windows_paths(self):
        trace = TRACEBACK.replace(r"C:\Temp\probe\project", r"D:\new\tests\项目")
        feedback = self.probe_feedback(trace)
        feedback = json.dumps({"feedback": json.dumps(feedback, ensure_ascii=False)}, ensure_ascii=False)
        feedback = "封装后的失败反馈：" + json.dumps({"error": feedback}, ensure_ascii=False) + "；请修复"
        request = build_rework_request(plan(), {"tasks": {"T9": {
            "status": "failed", "feedback": feedback,
        }}}, {}, "T9")
        self.assertEqual(request["repair_task_ids"], ["T6", "T9"])
        self.assertIn(r"D:\new\tests\项目\delete_task.py", request["feedback"]["T6"])
        self.assertEqual(request["feedback"]["T9"], feedback)

    def test_wrapped_stack_still_requires_unique_owner_and_proven_dependency(self):
        unrelated = TRACEBACK + '\n File "C:/probe/project/unrelated.py", line 9\n'
        for tasks, trace in ((plan(), unrelated), (plan(), TRACEBACK)):
            if trace == TRACEBACK:
                tasks[3]["outputs"] = ["delete_task.py"]
            with self.subTest(trace=trace):
                request = build_rework_request(tasks, {"tasks": {"T9": {
                    "status": "failed", "feedback": self.probe_feedback(trace),
                }}}, {}, "T9")
                self.assertEqual(request["repair_task_ids"], ["T9"])

    def test_unknown_business_json_fields_are_not_treated_as_stack_evidence(self):
        feedback = json.dumps({"tasks": [{"name": TRACEBACK}]}, ensure_ascii=False)
        request = build_rework_request(plan(), {"tasks": {"T9": {
            "status": "failed", "feedback": feedback,
        }}}, {}, "T9")
        self.assertEqual(request["repair_task_ids"], ["T9"])

    def test_invalid_json_escaped_text_is_not_blindly_unescaped(self):
        feedback = r'app.py: File \"C:\new\tests\delete_task.py\", line 1 : malformed diagnostic'
        request = build_rework_request(plan(), {"tasks": {"T9": {
            "status": "failed", "feedback": feedback,
        }}}, {}, "T9")
        self.assertEqual(request["repair_task_ids"], ["T9"])

    def test_current_failure_repairs_owned_upstream_and_all_affected_tasks(self):
        tasks = plan()
        state = {"tasks": {"T9": {"status": "failed", "feedback": TRACEBACK}}}
        before = copy.deepcopy((tasks, state))
        request = build_rework_request(tasks, state, {}, "T9")
        self.assertEqual(request["selected_task_id"], "T9")
        self.assertEqual(request["repair_task_ids"], ["T6", "T9"])
        self.assertEqual(request["rerun"], ["T6", "T9", "T10", "T11"])
        self.assertEqual(request["feedback"]["T9"], TRACEBACK)
        self.assertIn("依赖任务 T9", request["feedback"]["T6"])
        self.assertIn("delete_task.py", request["feedback"]["T6"])
        self.assertIn(TRACEBACK, request["feedback"]["T6"])
        self.assertEqual((tasks, state), before)

    def test_deepest_owned_frame_must_be_a_proven_dependency(self):
        evidence = TRACEBACK + '\n  File "C:/probe/project/unrelated.py", line 5, in callback\n'
        state = {"tasks": {"T9": {"status": "failed", "feedback": evidence}}}
        request = build_rework_request(plan(), state, {}, "T9")
        self.assertEqual(request["repair_task_ids"], ["T9"])
        self.assertEqual(request["rerun"], ["T9", "T10", "T11"])

    def test_ambiguous_output_names_do_not_guess_a_repair_owner(self):
        tasks = plan()
        tasks[3]["outputs"] = ["delete_task.py"]
        request = build_rework_request(
            tasks, {"tasks": {"T9": {"status": "failed", "feedback": TRACEBACK}}}, {}, "T9"
        )
        self.assertEqual(request["repair_task_ids"], ["T9"])

    def test_shortened_ambiguous_filename_does_not_retarget(self):
        tasks = plan()
        tasks[2]["outputs"] = ["first/delete_task.py"]
        tasks[3]["outputs"] = ["second/delete_task.py"]
        evidence = '  File "delete_task.py", line 114, in delete_task\nAttributeError: path'
        request = build_rework_request(
            tasks, {"tasks": {"T9": {"status": "failed", "feedback": evidence}}}, {}, "T9"
        )
        self.assertEqual(request["repair_task_ids"], ["T9"])

    def test_relative_output_path_can_disambiguate_the_owner(self):
        tasks = plan()
        tasks[2]["outputs"] = ["first/delete_task.py"]
        tasks[3]["outputs"] = ["second/delete_task.py"]
        evidence = TRACEBACK.replace("project\\delete_task.py", "project\\first\\delete_task.py")
        request = build_rework_request(
            tasks, {"tasks": {"T9": {"status": "failed", "feedback": evidence}}}, {}, "T9"
        )
        self.assertEqual(request["repair_task_ids"], ["T6", "T9"])

    def test_multi_output_owner_invalidates_every_dependent_branch(self):
        tasks = [
            task("T1", ["storage.py", "constants.py"]),
            task("T2", ["storage_client.py"], ["T1"]),
            task("T3", ["constants_client.py"], ["T1"]),
            task("T4", ["app.py"], ["T2", "T3"]),
            task("T5", ["independent.py"]),
        ]
        request = build_rework_request(tasks, {"tasks": {"T1": {"status": "done"}}}, {}, "T1")
        self.assertEqual(request["repair_task_ids"], ["T1"])
        self.assertEqual(request["rerun"], ["T1", "T2", "T3", "T4"])

    def test_result_feedback_takes_priority_over_a_generic_state_summary(self):
        request = build_rework_request(
            plan(), {"tasks": {"T9": {"status": "failed", "summary": "执行失败"}}},
            {"T9": {"feedback": TRACEBACK}}, "T9",
        )
        self.assertEqual(request["feedback"]["T9"], TRACEBACK)
        self.assertEqual(request["repair_task_ids"], ["T6", "T9"])

    def test_non_failed_current_state_ignores_stale_failure_traceback(self):
        request = build_rework_request(
            plan(), {"tasks": {"T9": {"status": "done"}}},
            {"T9": {"status": "failed", "feedback": TRACEBACK}}, "T9",
        )
        self.assertEqual(request["repair_task_ids"], ["T9"])

    def test_plain_mentions_of_filenames_cannot_retarget_tasks(self):
        request = build_rework_request(
            plan(), {"tasks": {"T9": {"status": "failed", "feedback": "delete_task.py maybe has a bug"}}},
            {}, "T9",
        )
        self.assertEqual(request["repair_task_ids"], ["T9"])

    def test_unknown_selected_task_is_rejected(self):
        with self.assertRaises(ValueError):
            build_rework_request(plan(), {}, {}, "missing")


if __name__ == "__main__":
    unittest.main()
