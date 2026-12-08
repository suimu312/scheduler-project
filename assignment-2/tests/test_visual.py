"""可视化执行引擎测试：验证真实驱动、逐步可观测、人工门、测试可修改。"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "assignment-2" / "visual"))

from engine import VisualEngine  # noqa: E402


def _read_state(path: Path, attempts: int = 25, delay: float = 0.02) -> dict:
    """读 state.json。

    Windows 上写侧用 os.replace 换文件，读者可能正好撞上换名瞬间拿到 PermissionError；
    这属于正常的并发窗口，重试即可，不该判为功能缺陷。
    """
    last: Exception | None = None
    for _ in range(attempts):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except (PermissionError, json.JSONDecodeError) as exc:  # 换名中 / 还没写完
            last = exc
            time.sleep(delay)
    raise AssertionError(f"state.json 连续 {attempts} 次读不到：{last}")


def _wait(engine: VisualEngine, statuses, timeout: float = 60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = engine.snapshot()
        if state["status"] in statuses:
            return state
        time.sleep(0.15)
    return engine.snapshot()


class VisualEngineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a2-visual-test-")
        self.engine = VisualEngine(self.tmp.name)

    def tearDown(self) -> None:
        self.engine.reset()
        self.tmp.cleanup()

    def test_full_run_offline_real_stages(self) -> None:
        self.engine.configure(mode="offline", auto_approve=True, pause_at_test=False)
        self.assertTrue(self.engine.start())
        state = _wait(self.engine, {"done", "failed", "rejected"})
        self.assertEqual(state["status"], "done", state["error"])
        self.assertEqual(len(state["stages"]), 8)
        self.assertTrue(all(s["status"] == "done" for s in state["stages"]))
        self.assertEqual(len(state["tasks"]), 6)
        self.assertTrue(all(t["status"] == "done" for t in state["tasks"]))
        self.assertEqual(len(state["waves"]), 5)
        self.assertTrue(state["critical_path"])
        self.assertTrue(state["events"])
        self.assertIsNotNone(state["test"]["report"])
        self.assertTrue(state["test"]["report"]["passed"])
        self.assertTrue(state["delivery"]["passed"])

    def test_state_file_written_progressively(self) -> None:
        self.engine.configure(mode="offline", auto_approve=True, pause_at_test=False)
        self.engine.start()
        seen_running = False
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            saved = _read_state(Path(self.tmp.name) / "state.json")
            if any(s["status"] == "running" for s in saved["stages"]):
                seen_running = True
                break
            if saved["status"] in ("done", "failed"):
                break
            time.sleep(0.05)
        self.assertTrue(seen_running, "state.json 应出现阶段 running 中间态")

    def test_human_gate_decision(self) -> None:
        self.engine.configure(mode="offline", auto_approve=False, pause_at_test=False)
        self.engine.start()
        state = _wait(self.engine, {"waiting_gate"})
        self.assertEqual(state["status"], "waiting_gate")
        self.assertIsNotNone(state["gate"])
        self.assertTrue(self.engine.decide("approve"))
        state = _wait(self.engine, {"waiting_gate", "done"})
        done = [s for s in state["stages"] if s["status"] == "done"]
        self.assertGreaterEqual(len(done), 1)
        self.assertEqual(done[0]["decision"], "approve")

    def test_test_script_editable_and_rerunnable(self) -> None:
        self.engine.configure(mode="offline", auto_approve=True, pause_at_test=False)
        self.engine.start()
        state = _wait(self.engine, {"done", "failed"})
        self.assertEqual(state["status"], "done")
        scripts = self.engine.list_test_scripts()
        self.assertTrue(scripts, "执行阶段后应生成测试脚本")
        name = scripts[0]["name"]
        original = scripts[0]["content"]
        self.assertTrue(self.engine.save_test_script(name, original + "\n# 人工修改标记\n"))
        self.assertIn("人工修改标记", self.engine.list_test_scripts()[0]["content"])
        report = self.engine.run_tests()
        self.assertTrue(report["passed"])
        self.assertFalse(self.engine.save_test_script("bad_name.py", "x = 1"))
        self.assertFalse(self.engine.save_test_script(name, "def broken(:\n"))

    def test_configure_clears_previous_run_artifacts(self) -> None:
        self.engine.configure(mode="offline", auto_approve=True, pause_at_test=False)
        self.engine.start()
        self.assertEqual(_wait(self.engine, {"done", "failed"})["status"], "done")
        # 模拟上一轮残留：集成阶段会把它当成冲突文件
        stale = Path(self.tmp.name) / "workspace" / "stale_marker.py"
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_text("stale = True\n", encoding="utf-8")
        self.assertTrue(stale.exists())
        self.engine.configure(mode="offline", auto_approve=True, pause_at_test=False)
        self.assertFalse(stale.exists(), "新一轮配置应清理上一轮残留，避免集成冲突")
        self.engine.start()
        state = _wait(self.engine, {"done", "failed"})
        self.assertEqual(state["status"], "done", state["error"])
        report = json.loads((Path(self.tmp.name) / "integration-report.json").read_text(encoding="utf-8"))
        self.assertEqual(report.get("conflicts"), [], report.get("conflicts"))

    def test_single_step_pauses(self) -> None:
        self.engine.configure(mode="offline", auto_approve=False, pause_at_test=False)
        self.engine.start(single=True)
        state = _wait(self.engine, {"waiting_gate", "paused"})
        self.assertIn(state["status"], ("waiting_gate", "paused"))
        done = [s for s in state["stages"] if s["status"] == "done"]
        self.assertEqual(len(done), 1, "单步应只完成一个阶段")


if __name__ == "__main__":
    unittest.main()
