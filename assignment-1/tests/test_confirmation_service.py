"""Persisted confirmation revisions keep originals immutable and hand off truthfully."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import _support  # noqa: F401
import confirmation_service
import web
import web_history
from test_human_confirmation import fixture


HANDOFF_PATH = Path(__file__).resolve().parents[2] / "assignment-3" / "FlowPilot-统一网站" / "handoff.py"
_handoff_spec = importlib.util.spec_from_file_location("confirmation_handoff", HANDOFF_PATH)
handoff = importlib.util.module_from_spec(_handoff_spec)
_handoff_spec.loader.exec_module(handoff)


def valid_source(count=2):
    """A complete rich specification, including executable acceptance and coverage."""
    docs = deepcopy(fixture(count)["json"])
    requirement = docs["requirement-spec.json"]
    requirement["requirements"][0].update(title="添加任务", priority="must", source="登记任务")
    acceptance = "GIVEN 空列表 WHEN 添加任务 THEN 可以读取该任务"
    contract = docs["design-spec.json"]
    contract["requirements"] = ["R1 " + requirement["requirements"][0]["ears"]]
    contract["acceptance"] = [acceptance]
    trace = docs["design-spec.trace.json"]
    trace.update(spec_id=contract["spec_id"], title=contract["title"], requirement_id=requirement["spec_id"])
    trace["requirements"] = deepcopy(contract["requirements"])
    trace["acceptance"] = [acceptance]
    for rich, strict in zip(trace["tasks"], contract["tasks"]):
        rich.update(name=strict["name"], acceptance=[acceptance], verification="python -m unittest", effort="S")
    summary = docs["run-summary.json"]
    summary.update(title=requirement["title"], started="2026-12-11T10:00:00+08:00",
                   finished="2026-12-11T10:01:00+08:00",
                   config={"min_requirements": 1, "min_tasks": 1, "max_tasks": 12},
                   convergence={"status": "converged", "rounds_used": 1})
    docs["raw-input.json"] = {"title": requirement["title"], "raw_requirements": ["登记任务"]}
    return docs


class ConfirmationServiceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="flowpilot-confirm-service-")
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.root = self.workspace / "assignment-1-check" / "assignment-1"
        self.original = self.root / "runs" / "web" / "base-run"
        self.original.mkdir(parents=True)
        self.write_source(valid_source())
        self.token = web_history.run_id(self.root, self.original)

    def write_source(self, docs):
        for name, value in docs.items():
            (self.original / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        (self.original / "requirement-spec.md").write_text("原始文档保持不变", encoding="utf-8")
        event = {"seq": 1, "run_id": "base-run", "stage": "idea", "actor": "input",
                 "action": "读入零散需求", "result": "1 条", "model_called": False, "mode": "live"}
        (self.original / "events.jsonl").write_text(json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")

    def hashes(self, directory):
        return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in directory.iterdir() if path.is_file()}

    def catalog(self, token=None):
        return confirmation_service.get_catalog(self.root, token or self.token)

    def partial(self):
        catalog = self.catalog()
        item = next(row for row in catalog["items"] if row["required"])
        return confirmation_service.save(self.root, self.token, catalog["version"], [
            {"id": item["id"], "action": "modify", "text": "所有任务使用 UTF-8 编码保存文件"}])

    def complete(self, partial):
        snapshot = partial["snapshot"]
        catalog = self.catalog(snapshot["history_id"])
        remaining = next(row for row in catalog["items"] if row["required"] and not row.get("decision"))
        return confirmation_service.save(self.root, snapshot["history_id"], catalog["version"], [
            {"id": remaining["id"], "action": "reject", "note": "本期不采纳该额外约定"}])

    def test_partial_then_complete_creates_immutable_versions_and_effective_context(self):
        original_hashes = self.hashes(self.original)
        with patch("runner.LlmClient", side_effect=AssertionError("confirmation must not call a model")):
            partial = self.partial()
            draft = partial["snapshot"]
            self.assertEqual(draft["status"], "draft")
            self.assertEqual(partial["confirmation"]["counts"]["pending"], 1)
            self.assertNotEqual(draft["history_id"], self.token)
            draft_directory = web_history.resolve_run(self.root, draft["history_id"])
            draft_hashes = self.hashes(draft_directory)
            complete = self.complete(partial)
        snapshot, state = complete["snapshot"], complete["confirmation"]
        self.assertEqual(snapshot["status"], "finished")
        self.assertEqual(state["status"], "confirmed")
        self.assertEqual(state["counts"]["pending"], 0)
        self.assertEqual(state["counts"]["blockers"], 0)
        self.assertNotEqual(snapshot["history_id"], draft["history_id"])
        self.assertNotEqual(state["version"], partial["confirmation"]["version"])
        self.assertEqual(self.hashes(self.original), original_hashes)
        self.assertEqual(self.hashes(draft_directory), draft_hashes)
        docs = snapshot["artifacts"]["json"]
        spec = docs["design-spec.json"]
        self.assertEqual(set(spec), {"spec_id", "title", "goal", "requirements", "tasks", "acceptance"})
        self.assertEqual(len(spec["requirements"]), 1)
        self.assertIn("所有任务使用 UTF-8 编码保存文件", spec["goal"])
        self.assertIn("不采纳", spec["goal"])
        for task in spec["tasks"]:
            self.assertEqual(set(task), {"task_id", "name", "depends_on", "description"})
            self.assertIn("所有任务使用 UTF-8 编码保存文件", task["description"])
            self.assertIn("不采纳", task["description"])
        self.assertEqual(spec["tasks"][1]["depends_on"], ["T1"])
        self.assertEqual(docs["run-summary.json"]["llm"]["calls"], 0)
        self.assertEqual(docs["run-summary.json"]["pre_confirmation"]["llm"]["calls"], 11)
        self.assertEqual(docs["review-report.json"]["verdict"], "needs_revalidation")
        self.assertEqual(len(docs["human-decisions.json"]["history"]), 2)
        self.assertEqual(snapshot["events"][-1]["actor"], "human")
        self.assertFalse(snapshot["events"][-1]["model_called"])
        self.assertTrue(snapshot["events"][0]["inherited"])

    def test_stale_version_unknown_items_and_unknown_run_do_not_publish(self):
        catalog = self.catalog()
        existing = set(web_history.directories(self.root))
        with self.assertRaises(confirmation_service.ConfirmationError) as stale:
            confirmation_service.save(self.root, self.token, "stale", [{"id": catalog["items"][0]["id"], "action": "accept"}])
        self.assertEqual(stale.exception.status, 409)
        with self.assertRaises(confirmation_service.ConfirmationError) as unknown_item:
            confirmation_service.save(self.root, self.token, catalog["version"], [{"id": "unknown-item", "action": "accept"}])
        self.assertEqual(unknown_item.exception.status, 400)
        with self.assertRaises(confirmation_service.ConfirmationError) as unknown_run:
            self.catalog("0" * 16)
        self.assertEqual(unknown_run.exception.status, 404)
        self.assertEqual(set(web_history.directories(self.root)), existing)

    def test_old_source_and_previous_revision_cannot_overwrite_project_head(self):
        catalog = self.catalog()
        partial = self.partial()
        with self.assertRaises(confirmation_service.ConfirmationError) as old:
            confirmation_service.save(self.root, self.token, catalog["version"], [{"id": catalog["items"][1]["id"], "action": "accept"}])
        self.assertEqual(old.exception.status, 409)
        complete = self.complete(partial)
        old_draft = partial["snapshot"]["history_id"]
        draft_catalog = self.catalog(old_draft)
        with self.assertRaises(confirmation_service.ConfirmationError) as previous:
            confirmation_service.save(self.root, old_draft, draft_catalog["version"], [{"id": draft_catalog["items"][0]["id"], "action": "modify", "text": "改用 UTF-16"}])
        self.assertEqual(previous.exception.status, 409)
        current = self.catalog()
        self.assertEqual(current["latest_history_id"], complete["snapshot"]["history_id"])
        self.assertEqual(current["latest_snapshot"]["run_id"], complete["snapshot"]["run_id"])

    def test_disk_change_invalidates_catalog_version(self):
        catalog = self.catalog()
        path = self.original / "design-spec.json"
        spec = json.loads(path.read_text(encoding="utf-8"))
        spec["goal"] += " 来源文件已修改"
        path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(confirmation_service.ConfirmationError) as stale:
            confirmation_service.save(self.root, self.token, catalog["version"], [{"id": catalog["items"][0]["id"], "action": "accept"}])
        self.assertEqual(stale.exception.status, 409)

    def test_handoff_excludes_partial_and_returns_exact_confirmed_contract_with_warning(self):
        partial = self.partial()
        draft_id = partial["snapshot"]["run_id"]
        self.assertNotIn(draft_id, [row["run_id"] for row in handoff.list_specs(self.workspace)])
        complete = self.complete(partial)
        run_id = complete["snapshot"]["run_id"]
        rows = handoff.list_specs(self.workspace)
        source = next(row for row in rows if row["run_id"] == run_id)
        self.assertIsNone(source["review_score"], "the original model score must not describe the revised spec")
        self.assertTrue(any("人工" in warning and ("复核" in warning or "评审" in warning) for warning in source["warnings"]))
        loaded = handoff.load_spec(self.workspace, source["id"])
        self.assertEqual(loaded["spec"], complete["snapshot"]["artifacts"]["json"]["design-spec.json"])
        self.assertEqual(loaded["source"], source)
        self.assertNotIn(draft_id, [row["run_id"] for row in rows])

    def test_structural_blockers_prevent_completed_revision_and_handoff(self):
        docs = valid_source()
        docs["requirement-spec.json"]["requirements"].append(deepcopy(docs["requirement-spec.json"]["requirements"][0]))
        self.write_source(docs)
        catalog = self.catalog()
        result = confirmation_service.save(self.root, self.token, catalog["version"], [
            {"id": item["id"], "action": "accept"} for item in catalog["items"] if item["required"]])
        self.assertEqual(result["snapshot"]["status"], "draft")
        self.assertGreater(result["confirmation"]["counts"]["blockers"], 0)
        self.assertNotIn(result["snapshot"]["run_id"], [row["run_id"] for row in handoff.list_specs(self.workspace)])

    def test_http_confirmation_publishes_local_revision_and_returns_conflict(self):
        state = deepcopy(web._STATE)
        state.update(running=False, confirming=False, out_dir="", events=[], files=[])
        with patch.object(web, "ROOT", self.root), patch.object(web, "_STATE", state), \
                patch.object(web.Handler, "log_message"), \
                patch("runner.run_from_dict", side_effect=AssertionError("confirmation must not execute the pipeline")):
            server = web.create_server("127.0.0.1", 0)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            origin = "http://127.0.0.1:" + str(server.server_port)
            try:
                with urlopen(origin + "/api/confirmations?run=" + self.token, timeout=5) as response:
                    catalog = json.load(response)
                payload = {"run": self.token, "version": catalog["version"], "decisions": [
                    {"id": catalog["items"][0]["id"], "action": "accept"}]}
                cross_origin = Request(origin + "/api/confirmations", data=json.dumps(payload).encode("utf-8"),
                                       headers={"Content-Type": "application/json", "Origin": "http://unrelated.invalid"}, method="POST")
                with self.assertRaises(HTTPError) as denied:
                    urlopen(cross_origin, timeout=5)
                self.assertEqual(denied.exception.code, 403)
                denied.exception.close()
                self.assertEqual(len(list(web_history.directories(self.root))), 1)
                request = Request(origin + "/api/confirmations", data=json.dumps(payload).encode("utf-8"),
                                  headers={"Content-Type": "application/json", "Origin": origin}, method="POST")
                with urlopen(request, timeout=5) as response:
                    saved = json.load(response)
                self.assertEqual(saved["snapshot"]["status"], "draft")
                self.assertEqual(saved["snapshot"]["mode"], "manual")
                self.assertEqual(saved["snapshot"]["summary"]["llm"]["calls"], 0)
                with urlopen(origin + "/api/status", timeout=5) as response:
                    current = json.load(response)
                self.assertEqual(current["run_id"], saved["snapshot"]["run_id"])
                self.assertEqual(current["history_id"], saved["snapshot"]["history_id"])
                self.assertEqual(current["mode"], "manual")
                self.assertFalse(current["running"])
                self.assertEqual(current["model_calls"], 0)
                with self.assertRaises(HTTPError) as old:
                    urlopen(request, timeout=5)
                self.assertEqual(old.exception.code, 409)
                old.exception.close()
                token = saved["snapshot"]["history_id"]
                with urlopen(origin + "/api/file/human-decisions.json?run=" + token, timeout=5) as response:
                    audit = json.load(response)
                self.assertEqual(audit["revision_id"], saved["snapshot"]["run_id"])
                self.assertEqual(len(audit["decisions"]), 1)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
