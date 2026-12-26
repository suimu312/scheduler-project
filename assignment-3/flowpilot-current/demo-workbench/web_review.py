"""Connect the isolated 11-stage pipeline to the workbench over stdin/stdout."""
import argparse
import json
import sys
import time
from pathlib import Path

import web_controls

sys.path.insert(0, str(Path(__file__).parent / "web-runtime" / "assignment-2" / "src"))
import pipeline
import web_plan
from contracts import TaskEnvelope
from orchestrator import load_plan
from stages import StageState, unverified_receipt


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def pause_requested(folder):
    return web_controls.visual_reports.read(folder / "control.json").get("pause")


class ReviewRunner(pipeline.StageRunner):
    single = False
    pace = 0.0
    pause_after_decompose = False
    checkpoint = False

    def command(self, editable, gate_state=None):
        # Edits never consume a decision or release the scheduler's pause.
        while True:
            line = sys.stdin.readline()
            command = json.loads(line) if line else {"action": "reject"}
            if command.get("action") != "plan":
                return command
            try:
                if not editable:
                    raise ValueError("当前阶段不支持修改任务分解")
                result = web_plan.edit(self, command, gate_state)
            except (ValueError, OSError, TypeError, KeyError) as exc:
                result = {"error": str(exc)}
            print("FLOWPILOT_PLAN " + json.dumps({"request": command["request"], **result},
                                                ensure_ascii=False), flush=True)

    def wait_for_resume(self, editable):
        print("FLOWPILOT_PAUSED" + (" plan" if editable else ""), flush=True)
        if self.command(editable).get("action") != "resume":
            raise SystemExit(3)

    def execute_plan(self, plan, executor, workspace, output_dir, *rest, **kwargs):
        while True:
            previous = web_controls.visual_reports.read(output_dir / "run-state.json")
            if previous.get("status") == "paused":
                kwargs["resume_state"] = previous
            results = pipeline.run_plan(self.context["plan"], executor, workspace, output_dir, *rest, **kwargs)
            if web_controls.visual_reports.read(output_dir / "run-state.json").get("status") != "paused":
                return results
            self.wait_for_resume(True)

    def run(self, key, name, side, fn, **kwargs):
        ctx = self.context
        if self.checkpoint and key != "execute":
            # A copied S5 checkpoint carries the completed S1–S4 receipts.
            path = self.stage_dir / f"{len(self.history)+1:02d}-{key}.json"
            state = StageState(**web_controls.visual_reports.read(path))
            if state.status not in ("done", "skipped"):
                raise ValueError("暂停点的前置阶段不完整")
            self.history.append(state)
            if key == "intake":
                ctx["spec"] = pipeline.load_spec(ctx["spec_path"])
            if key == "orchestrate":
                plan = load_plan(self.output_dir / "orchestration-plan.json")
                # The Codex CLI may need several minutes to generate a complex
                # single-file application. The process budget must exceed the
                # request budget; a timeout still stops at a real failure gate.
                if self.context.get("exec_mode") == "live":
                    plan.policies["timeout_s"] = max(1200, plan.policies.get("timeout_s", 0))
                ctx.update(plan=plan, plan_version=plan.plan_version,
                           tasks=[TaskEnvelope.from_dict(t) for t in plan.tasks])
            return state
        if key == "execute":
            web_controls.check_page_files([name for task in ctx["tasks"] for name in task.outputs])
            ctx["execute_plan"] = self.execute_plan
            if self.checkpoint:
                self.checkpoint = False
                self.wait_for_resume(True)

        def perform():
            if self.pace:
                time.sleep(self.pace)
            if pause_requested(self.output_dir):
                self.wait_for_resume(key in ("orchestrate", "execute") and bool(ctx.get("tasks")))
            return fn()
        state = super().run(key, name, side, perform, **kwargs)
        if key == "decompose" and state.status == "done" and self.pause_after_decompose and not self.single:
            write_json(self.output_dir / "control.json", {"pause": True})
            self.wait_for_resume(True)
        return state

    def _edit_test(self, edit):
        target = web_controls.scripts(self.output_dir).get(edit["name"])
        if not target or web_controls.script_data(target)["sha256"] != edit["sha256"]:
            raise ValueError("脚本在审查时发生变化，请重新打开")
        # Check metadata before replacing the working copy. Never modify a sealed project.
        name = target.name
        temp = target.with_suffix(".py.tmp")
        temp.write_text(edit["content"], encoding="utf-8")
        temp.replace(target)
        web_controls.mark_human(self.output_dir, name)
        ledger = self.output_dir / "human-edits.json"
        paths = set(web_controls.visual_reports.read(ledger).get("paths", []))
        write_json(ledger, {"paths": sorted(paths | {name})})
        self.event_log.emit("test", "human", "修改测试脚本", name, mode="human")

    def _conflict_choices(self):
        report = self.output_dir / "integration-report.json"
        if not report.is_file():
            return {}
        data = web_controls.visual_reports.read(report)
        candidates = data.get("conflict_candidates") or {}
        conflicts = set(data.get("conflicts") or [])
        if not conflicts:
            return {}
        return {name: items for name, items in candidates.items()
                if name in conflicts and isinstance(items, list) and len(items) > 1}

    def _ask(self, state):
        failed = state.status == "failed"
        # A 侧规格/分解失败仍需修正规格，不允许直接放行；其余失败或测试审查都交给用户决定。
        if self.context.get("exec_mode") == "live" and not self.single:
            if failed:
                return "retry" if state.attempts == 1 and state.key == "execute" else "reject"
            if state.key == "test":
                return "approve"
        if not failed and not self.single and state.key != "test":
            return super()._ask(state)
        if failed and state.side == "A" and state.key in ("intake", "review", "decompose", "orchestrate"):
            return super()._ask(state)
        state.status = "awaiting_review"
        self._save(state)
        gate = {"task_id": f"{state.key}-{state.attempts}", "stage": state.key,
                "attempt": state.attempts, "ready": True, "single": self.single,
                "can_retry": self.single or state.attempts == 1,
                "failed": failed, "summary": state.summary}
        if failed and state.key == "integrate":
            gate["conflict_choices"] = self._conflict_choices()
        while True:
            print("FLOWPILOT_GATE " + json.dumps(gate, ensure_ascii=False), flush=True)
            command = self.command(state.key in ("decompose", "orchestrate") and bool(self.context.get("tasks")), state)
            if "edit" in command:
                try:
                    self._edit_test(command["edit"])
                except (ValueError, OSError) as exc:
                    gate["error"] = str(exc)
                    continue
            break
        decision = command["action"]
        entry = {"stage": state.key, "attempt": state.attempts, "action": decision,
                 "feedback": command.get("feedback", "")}
        if "edit" in command:
            entry["script"] = command["edit"]["name"]
        if isinstance(command.get("choices"), dict):
            entry["choices"] = command["choices"]
        with (self.output_dir / "review-decisions.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.event_log.emit("gate", state.key, "人工审查 " + decision, entry["feedback"], mode="human")
        if decision == "continue" and isinstance(command.get("choices"), dict) and state.key == "integrate":
            import integrator
            try:
                integrator.resolve_conflicts(self.output_dir, command["choices"])
            except (ValueError, OSError) as exc:
                gate["error"] = str(exc)
                return self._ask_after_error(state, gate)
        if decision == "retry":
            self.max_retry = max(self.max_retry, state.attempts)
            state.status = "running"
            state.verification = unverified_receipt("本阶段正在重新执行")
        return decision

    def _ask_after_error(self, state, gate):
        """版本选择无效时把错误回显给用户，允许重新选择，不结束进程。"""
        while True:
            print("FLOWPILOT_GATE " + json.dumps(gate, ensure_ascii=False), flush=True)
            command = self.command(False, state)
            if command.get("action") != "continue" or not isinstance(command.get("choices"), dict):
                return command["action"]
            import integrator
            try:
                integrator.resolve_conflicts(self.output_dir, command["choices"])
                with (self.output_dir / "review-decisions.jsonl").open("a", encoding="utf-8") as log:
                    log.write(json.dumps({"stage": state.key, "attempt": state.attempts,
                                          "action": "continue", "choices": command["choices"]},
                                         ensure_ascii=False) + "\n")
                return "continue"
            except (ValueError, OSError) as exc:
                gate["error"] = str(exc)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec")
    parser.add_argument("folder")
    parser.add_argument("mode", choices=("offline", "live"), nargs="?", default="offline")
    parser.add_argument("control", choices=("test", "step"), nargs="?", default="test")
    parser.add_argument("delay", type=float, nargs="?", default=0)
    parser.add_argument("--pause-after-decompose", action="store_true")
    parser.add_argument("--checkpoint", action="store_true")
    args = parser.parse_args()
    ReviewRunner.single = args.control == "step"
    ReviewRunner.pace = args.delay
    ReviewRunner.pause_after_decompose = args.pause_after_decompose
    ReviewRunner.checkpoint = args.checkpoint
    pipeline.StageRunner = ReviewRunner
    dispatch = pipeline.dispatch
    decompose = pipeline.decompose_extended

    def checked_tasks(*args, **kwargs):
        tasks = decompose(*args, **kwargs)
        for task in tasks:
            web_controls.check_task(task.task_id, task.outputs)
        web_controls.check_page_files([name for task in tasks for name in task.outputs])
        return tasks

    def paced_task(*args, **kwargs):
        if ReviewRunner.pace:
            time.sleep(ReviewRunner.pace)
        return dispatch(*args, **kwargs)

    pipeline.decompose_extended = checked_tasks
    pipeline.dispatch = paced_task
    return pipeline.run_pipeline(["--spec", args.spec, "--output-dir", args.folder, "--mode", args.mode,
                                  "--max-retry", "1"])


if __name__ == "__main__":
    raise SystemExit(main())
