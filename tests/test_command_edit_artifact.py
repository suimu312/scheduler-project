"""O2 命令：edit_artifact 只改 fork 副本，父运行不被回写。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SPEC = REPO / "examples" / "design_spec_wechat.json"


def cli(*args: str) -> dict:
    # Windows 控制台默认可能是 GBK：强制子进程用 UTF-8 输出 JSON，
    # 同时容错解码，避免中文注释/报错把 stdout 读崩。
    env = dict(__import__("os").environ)
    env["PYTHONIOENCODING"] = "utf-8"
    out = subprocess.run(
        [sys.executable, "-m", "src.scheduler.cli", "--run-root", str(ARGS.root), *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=True,
    )
    return json.loads(out.stdout)


class ARGS:
    root = ""


class EditArtifactTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        ARGS.root = self.tmp.name
        cli("start", "--run-id", "EDIT-A", "--design-spec", str(SPEC))
        cli("run", "--run-id", "EDIT-A", "--max-steps", "1")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_edit_artifact_forks_and_leaves_parent_untouched(self) -> None:
        root = Path(ARGS.root)
        parent_art = root / "EDIT-A" / "artifacts" / "idea_card.json"
        before = parent_art.read_text(encoding="utf-8")

        patch_path = Path(self.tmp.name) / "patch.json"
        payload = {"meta": {"schema_version": "1.0"}, "data": {"edited": True}}
        patch_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

        result = cli(
            "command",
            "--run-id", "EDIT-A",
            "--action", "edit_artifact",
            "--target", "idea_card",
            "--file", str(patch_path),
            "--note", "课堂上改一条产物",
        )
        fork_id = result["command"]["fork_run_id"]
        self.assertTrue(fork_id.startswith("EDIT-A.fork."))
        self.assertEqual(result["effect"]["status"], "waiting_human")

        # 父运行产物一字未改
        self.assertEqual(parent_art.read_text(encoding="utf-8"), before)
        # fork 副本已被替换
        fork_art = root / fork_id / "artifacts" / "idea_card.json"
        self.assertEqual(json.loads(fork_art.read_text(encoding="utf-8")), payload)

        events = [
            json.loads(line)
            for line in (root / fork_id / "events.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertTrue(any(e["event_type"] == "artifact.edited" for e in events))

    def test_edit_artifact_requires_target_and_file(self) -> None:
        with self.assertRaises(subprocess.CalledProcessError):
            cli("command", "--run-id", "EDIT-A", "--action", "edit_artifact", "--target", "idea_card")


if __name__ == "__main__":
    unittest.main()
