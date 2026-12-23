"""QA can correct invented assumptions while preserving required behavior."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
from agents import registry  # noqa: E402
from contracts import TaskEnvelope  # noqa: E402


STORAGE = '''import json
from pathlib import Path
import shutil

def load(path):
    path = Path(path)
    try:
        return json.loads(path.read_text()), None
    except ValueError:
        backup = path.with_name(path.stem + ".corrupt.1" + path.suffix)
        shutil.copyfile(path, backup)
        return [], "corrupt original retained"
'''

TEST = '''import unittest
import tempfile
from pathlib import Path
import store

class BackupContractTest(unittest.TestCase):
    def test_backup_preserves_original_and_older_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "tasks.json"
            original = b"invalid json"
            source.write_bytes(original)
            older = root / "earlier.backup"
            older.write_bytes(b"older backup stays")
            tasks, warning = store.load(source)
            self.assertEqual(tasks, [])
            self.assertTrue(warning)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(older.read_bytes(), b"older backup stays")
            self.assertTrue((root / "tasks.json.corrupt.1.json").is_file())
'''


class QaAssertionPolicyTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="flowpilot-qa-policy-")
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        (self.workspace / "store.py").write_text(STORAGE, encoding="utf-8")
        self.task = TaskEnvelope("QA", "qa", "Verify corrupt file backup and original preservation",
                                 outputs=["test_store.py"])

    def check_policy(self, prompt):
        self.assertIn(registry._QA_ASSERTION_POLICY, prompt)
        self.assertIn("只有规格明确约定时", prompt)
        self.assertIn("必须修正错误假设", prompt)
        self.assertIn("等效或更强", prompt)
        self.assertIn("原始字节", prompt)
        self.assertIn("原文件保留", prompt)
        self.assertIn("已有备份未被覆盖", prompt)
        self.assertIn("禁止删除或跳过失败用例", prompt)
        self.assertNotIn("不能跳过失败或修改断言来通过", prompt)

    def test_generation_distinguishes_required_behavior_from_unstated_details(self):
        prompt = registry._build_prompt("test_store.py", self.task, self.workspace)
        self.check_policy(prompt)
        for assumption in ("目录", "文件命名", "精确备份次数", "成功提示非空"):
            self.assertIn(assumption, prompt)

    def test_repair_can_replace_wrong_backup_name_with_stronger_real_assertions(self):
        (self.workspace / "test_store.py").write_text(TEST, encoding="utf-8")
        self.task.inputs["feedback"] = "actual backup filename differs from test-invented prefix"
        wrong = 'self.assertTrue((root / "tasks.json.corrupt.1.json").is_file())'
        stronger = ('backups = [p for p in root.iterdir() if p.is_file() and p not in (source, older)]\n'
                    '            self.assertTrue(backups)\n'
                    '            self.assertTrue(any(p.read_bytes() == original for p in backups))')
        fake = Mock()
        fake.call.return_value = SimpleNamespace(called=True, model="mock-policy-model", text=json.dumps({
            "cause": "The specification requires preserved backup bytes, not this filename prefix.",
            "edits": [{"old": wrong, "new": stronger}],
        }))
        with patch.object(registry, "_execution_client", return_value=fake):
            result = registry.dispatch(self.task, self.workspace, mode="live")
        self.assertEqual(result.status, "done", result.feedback)
        self.assertEqual(fake.call.call_count, 1)
        self.check_policy(fake.call.call_args.args[0])
        fixed = (self.workspace / "test_store.py").read_text(encoding="utf-8")
        self.assertIn("p.read_bytes() == original", fixed)
        self.assertIn("self.assertEqual(source.read_bytes(), original)", fixed)
        self.assertIn('self.assertEqual(older.read_bytes(), b"older backup stays")', fixed)
        self.assertIn("tasks, warning = store.load(source)", fixed)
        self.assertNotIn('tasks.json.corrupt.1.json', fixed)


if __name__ == "__main__":
    unittest.main()
