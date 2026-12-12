# -*- coding: utf-8 -*-
"""Web 入口：不复制流水线逻辑，点运行就是调 runner；出错要给人话不是白屏。

只测「界面接得对不对」，不测浏览器渲染（那是前端自己的事）。
服务用 port=0 随机端口起在进程内，不占 8765，测试之间不打架。
"""

from __future__ import annotations

import json
import pathlib
import shutil
import threading
import unittest
import urllib.error
import urllib.request

import _support  # noqa: F401

import web


class WebEntryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = web.create_server(port=0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _get(self, path: str):
        with urllib.request.urlopen(self.base + path, timeout=20) as resp:
            return resp.status, resp.read()

    def _post(self, path: str, payload: dict):
        req = urllib.request.Request(
            self.base + path, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_index_and_status(self):
        status, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("<!DOCTYPE html>".lower(), body.decode("utf-8", "ignore").lower())
        status, body = self._get("/api/status")
        self.assertEqual(status, 200)
        state = json.loads(body.decode("utf-8"))
        self.assertIn("running", state)
        self.assertIn("out_dir", state)

    def test_blank_input_gets_readable_error(self):
        """空输入要 400 + 人话，不能 500 也不能白屏。"""
        status, body = self._post("/api/run", {"title": "", "mode": "offline", "ideas": ""})
        self.assertEqual(status, 400)
        self.assertEqual(body.get("kind"), "runner")
        self.assertIn("raw_requirements", body.get("error", ""))

    def test_run_writes_artifacts_under_runs_web(self):
        """跑一遍：产物落 runs/web/<run_id>/，四个板块取数的字段都在。"""
        samples = pathlib.Path(__file__).resolve().parent.parent / "samples" / "inputs" / "lab-equipment.json"
        ideas = json.loads(samples.read_text(encoding="utf-8"))["raw_requirements"]
        status, body = self._post("/api/run", {
            "title": "实验室设备借用", "mode": "offline", "ideas": "\n".join(ideas)})
        self.assertEqual(status, 200, body)
        out_dir = pathlib.Path(body["summary"]["out_dir"])
        try:
            self.assertIn("runs", out_dir.parts)
            self.assertIn("web", out_dir.parts)
            self.assertNotIn("outputs", out_dir.parts)   # 绝不覆盖入库证据
            summary = body["summary"]
            self.assertEqual(summary["mode"], "offline")
            self.assertIn("final_score", summary["convergence"])
            self.assertIn("verdict", summary["review"])
            self.assertIn("calls", summary["llm"])
            # 前端四块取数所需的文件都要在
            names = set(body["artifacts"]["json"])
            for need in ("discussion-history.json", "requirement-spec.json",
                         "requirement-spec.trace.json", "design-spec.trace.json",
                         "review-report.json"):
                self.assertIn(need, names)
            # 溯源表（这次新增的可视化点）要能读到
            trace = body["artifacts"]["json"]["requirement-spec.trace.json"]
            self.assertTrue(trace.get("traceability"))
            _, state_body = self._get("/api/status")
            events = json.loads(state_body)["events"]
            self.assertGreater(len(events), 10)
            proposals = [e for e in events if e.get("solution")]
            self.assertGreaterEqual(len(proposals), 3)
            self.assertTrue(proposals[0]["solution"]["features"])
            self.assertEqual(proposals[0]["round"], 1)
            history = body["artifacts"]["json"]["discussion-history.json"]
            self.assertIn("draft", history["rounds"][1])

        finally:
            shutil.rmtree(out_dir, ignore_errors=True)

    def test_missing_file_is_404_not_crash(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/file/nope.json")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
