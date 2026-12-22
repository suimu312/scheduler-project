"""Truthful live phases and exact, bounded historical artifact selection."""
from __future__ import annotations

import io
import json
import pathlib
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from unittest import mock

import _support  # noqa: F401
import config as config_mod
import discuss
import llm_planner
import offline
import runner
import web
import web_history
from events import EventLog


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.first = self.root / "outputs"
        self.second = self.root / "runs" / "web" / "new"
        for path, title, time in ((self.first, "旧文档", "2026-12-10T12:00:00+08:00"),
                                  (self.second, "新文档", "2026-12-11T12:00:00+08:00")):
            write_json(path / "run-summary.json", {"run_id": path.name, "title": title,
                       "status": "finished", "started": time, "mode": "offline"})
            write_json(path / "design-spec.json", {"title": title})

    def tearDown(self):
        self.tmp.cleanup()

    def test_sorted_history_and_exact_selection(self):
        rows = web_history.list_runs(self.root)
        self.assertEqual([r["title"] for r in rows], ["新文档", "旧文档"])
        self.assertNotEqual(rows[0]["id"], rows[1]["id"])
        selected = web_history.resolve_run(self.root, rows[1]["id"])
        doc = web_history.snapshot(self.root, selected)
        self.assertEqual(doc["artifacts"]["json"]["design-spec.json"]["title"], "旧文档")
        self.assertIsNone(doc["raw_input"], "Never invent the input of an old saved run")

    def test_paths_and_nonartifact_files_are_not_accepted(self):
        for value in ("../outputs", "..%2foutputs", str(self.first), "f" * 16):
            self.assertIsNone(web_history.resolve_run(self.root, value))
        for value in ("../design-spec.json", "artifacts/index.json", ".env"):
            self.assertIsNone(web_history.safe_file(self.root, self.first, value))

    def test_symlink_directory_and_artifact_cannot_escape(self):
        with tempfile.TemporaryDirectory() as external:
            outside = pathlib.Path(external)
            write_json(outside / "run-summary.json", {"title": "outside"})
            write_json(outside / "design-spec.json", {"secret": True})
            link = self.root / "runs" / "web" / "outside"
            try:
                link.symlink_to(outside, target_is_directory=True)
                (self.first / "requirement-spec.json").symlink_to(outside / "design-spec.json")
            except OSError:
                self.skipTest("This Windows account cannot create symlinks")
            self.assertNotIn(link, list(web_history.directories(self.root)))
            self.assertIsNone(web_history.safe_file(self.root, self.first, "requirement-spec.json"))

    def test_incomplete_or_invalid_json_does_not_break_history(self):
        (self.second / "run-summary.json").write_text("{", encoding="utf-8")
        write_json(self.first / "run-state.json", [])
        self.assertEqual(len(web_history.list_runs(self.root)), 2)


class WebProgressTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.old = self.root / "outputs"
        write_json(self.old / "run-summary.json", {"run_id": "old", "title": "旧文档",
                   "status": "finished"})
        write_json(self.old / "design-spec.json", {"title": "旧文档"})
        self.old_token = web_history.run_id(self.root, self.old)
        self.state = dict(web._STATE)
        web._state(running=False, model_calls=0, message="", mode="offline", run_id="old",
                   out_dir=str(self.old), events=[], files=[], title="", raw_input=None,
                   status="idle", error="")
        self.patches = [mock.patch.object(web, "ROOT", self.root),
                        mock.patch.object(runner, "ASSIGNMENT_DIR", self.root)]
        for patch in self.patches:
            patch.start()
        self.server = web.create_server(port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for patch in reversed(self.patches):
            patch.stop()
        web._STATE.clear()
        web._STATE.update(self.state)
        self.tmp.cleanup()

    def request(self, path, payload=None):
        req = urllib.request.Request(self.base + path,
              data=json.dumps(payload).encode() if payload is not None else None,
              headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def test_historical_detail_file_download_and_bad_token(self):
        code, body = self.request("/api/runs")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["items"][0]["id"], self.old_token)
        code, body = self.request("/api/runs/" + self.old_token)
        self.assertEqual(json.loads(body)["title"], "旧文档")
        code, body = self.request("/api/file/design-spec.json?run=" + self.old_token)
        self.assertEqual(json.loads(body)["title"], "旧文档")
        code, body = self.request("/api/download?run=" + self.old_token)
        self.assertEqual(code, 200)
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            self.assertEqual(json.loads(archive.read("design-spec.json"))["title"], "旧文档")
        for path in ("/api/runs/../../outputs", "/api/download?run=../outputs",
                     "/api/file/design-spec.json?run=ffffffffffffffff",
                     "/api/file/..%2fdesign-spec.json?run=" + self.old_token):
            self.assertEqual(self.request(path)[0], 404, path)

    def test_live_requirement_ready_before_design_and_new_run_never_uses_old_files(self):
        ready = threading.Event()
        release = threading.Event()
        original = runner.run_from_dict
        response = []

        def paused(*args, **kwargs):
            subscriber = kwargs.get("on_event")

            def observe(event):
                subscriber(event)
                if event["action"] == "需求规格已保存":
                    ready.set()
                    release.wait(15)

            kwargs["on_event"] = observe
            return original(*args, **kwargs)

        payload = {"title": "新运行", "ideas": "设备能登记\n能查空闲\n归还设备", "mode": "offline"}
        with mock.patch.object(runner, "run_from_dict", side_effect=paused):
            posting = threading.Thread(target=lambda: response.append(self.request("/api/run", payload)))
            posting.start()
            try:
                self.assertTrue(ready.wait(15))
                code, body = self.request("/api/status")
                state = json.loads(body)
                self.assertTrue(state["running"])
                self.assertEqual(state["title"], "新运行")
                self.assertIn("requirement-spec.json", state["artifacts"]["json"])
                self.assertNotIn("design-spec.json", state["artifacts"]["json"])
                self.assertEqual(state["stages"]["requirement"], "completed")
                self.assertNotEqual(state["history_id"], self.old_token)
                self.assertEqual(self.request("/api/file/design-spec.json")[0], 404)
                self.assertEqual(self.request("/api/file/requirement-spec.json")[0], 200)
                self.assertEqual(self.request("/api/file/design-spec.json?run=" + self.old_token)[0], 200)
                self.assertEqual(self.request("/api/run", payload)[0], 409)
            finally:
                release.set()
                posting.join(20)
        self.assertEqual(response[0][0], 200, response)
        result = json.loads(response[0][1])
        self.assertEqual(result["artifacts"]["json"]["raw-input.json"]["title"], "新运行")
        self.assertEqual(json.loads((self.old / "design-spec.json").read_text(encoding="utf-8"))["title"], "旧文档")

    def test_failed_new_input_does_not_restore_old_artifacts(self):
        self.assertEqual(self.request("/api/run", {"ideas": "", "mode": "offline"})[0], 400)
        state = json.loads(self.request("/api/status")[1])
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["artifacts"]["files"], [])
        self.assertIsNone(state["history_id"])
        self.assertEqual(self.request("/api/file/design-spec.json?run=" + self.old_token)[0], 200)


class DiscussionProgressTest(unittest.TestCase):
    INPUT = {"title": "设备借用", "raw_requirements": ["能登记", "能查空闲", "能归还"]}

    def test_next_round_is_announced_only_after_actual_failed_consistency(self):
        cfg = config_mod.load_config(None, {"run_mode": "offline", "max_rounds": 3})
        for results in ([True], [False, True]):
            with self.subTest(results=results), tempfile.TemporaryDirectory() as tmp:
                seen = []
                events = EventLog(pathlib.Path(tmp) / "events.jsonl", "test", "offline", "offline", sink=seen.append)
                score_round = discuss.consistency.score_round
                decisions = iter(results)

                def score(*args):
                    value = score_round(*args)
                    value["consistent"] = next(decisions)
                    return value

                with mock.patch.object(discuss.consistency, "score_round", side_effect=score):
                    talk = discuss.run_discussion(offline.build(cfg), self.INPUT, cfg, events)
                starts = [e for e in seen if e.get("round_status") == "started"]
                self.assertEqual([e["round"] for e in starts], list(range(1, len(results) + 1)))
                self.assertEqual(len(talk["rounds"]), len(results))
                if len(results) == 2:
                    failed = next(e for e in seen if e.get("decision") == "continue")
                    self.assertLess(failed["seq"], starts[1]["seq"])
                    self.assertFalse(failed["consistency"]["consistent"])

    def test_live_callback_publishes_each_candidate_once_before_next_call(self):
        cfg = config_mod.load_config(None, {"run_mode": "offline", "max_rounds": 1})
        seen = []

        class Client:
            model = "mock-model"

            def __init__(self):
                self.calls = 0

            def chat_json(self, *_args, **_kwargs):
                self.calls += 1
                self_outer.assertEqual(len([e for e in seen if e.get("solution")]), self.calls - 1)
                return {"goal": "能管理设备", "features": [{"title": "设备登记", "detail": "登记设备"}],
                        "acceptance": ["登记后能查询"], "constraints": [], "non_goals": []}

        self_outer = self
        client = Client()
        with tempfile.TemporaryDirectory() as tmp:
            events = EventLog(pathlib.Path(tmp) / "events.jsonl", "test", "live", client.model, sink=seen.append)
            discuss.run_discussion(llm_planner.LlmPlanner(cfg, client), self.INPUT, cfg, events)
        self.assertEqual(client.calls, 3)
        proposals = [e for e in seen if e.get("solution")]
        self.assertEqual(len(proposals), 3)
        self.assertEqual([e["solution"]["solution_id"] for e in proposals], ["S1", "S2", "S3"])

    def test_design_draft_is_saved_before_review_model_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp)
            cfg = config_mod.load_config(None, {"run_mode": "offline"})
            planner = offline.build(cfg)
            judge = planner.judge_design
            checked = []

            def inspect_draft(*args, **kwargs):
                self.assertTrue((target / "discussion-history.json").is_file())
                self.assertTrue((target / "requirement-spec.json").is_file())
                self.assertTrue((target / "design-spec.json").is_file())
                self.assertFalse((target / "review-report.json").exists())
                docs = runner.load_artifacts(target)
                self.assertEqual(web_history.stages(docs, [], "running")["design"], "draft")
                checked.append(True)
                return judge(*args, **kwargs)

            with mock.patch.object(planner, "judge_design", side_effect=inspect_draft), \
                 mock.patch.object(offline, "build", return_value=planner):
                runner.run_from_dict(self.INPUT, out_dir=target, overrides={"run_mode": "offline"})
            self.assertTrue(checked)


if __name__ == "__main__":
    unittest.main()
