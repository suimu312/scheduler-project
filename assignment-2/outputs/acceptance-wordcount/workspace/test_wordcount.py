"""wordcount.py 的业务测试：用已知文本断言真实统计结果。

不依赖「能启动就算通过」；每个用例都核对具体的行数 / 词数 / 字符数。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).with_name("wordcount.py")

SAMPLES = [
    ("", 0, 0, 0),
    ("hello", 1, 1, 5),
    ("aa bb\ncc dd ee\n", 2, 5, 15),
]


class WordCountTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.module_copy = self.dir / "wordcount.py"
        shutil.copy2(MODULE, self.module_copy)
        sys.path.insert(0, str(self.dir))
        import wordcount
        self.wordcount = wordcount

    def tearDown(self) -> None:
        sys.path.remove(str(self.dir))
        sys.modules.pop("wordcount", None)
        self.tmp.cleanup()

    def test_count_text_known_values(self) -> None:
        for text, lines, words, chars in SAMPLES:
            result = self.wordcount.count_text(text)
            self.assertEqual(result["lines"], lines, text)
            self.assertEqual(result["words"], words, text)
            self.assertEqual(result["chars"], chars, text)

    def test_count_file_and_cli_json(self) -> None:
        text = "aa bb\ncc dd ee\n"
        sample = self.dir / "sample.txt"
        sample.write_text(text, encoding="utf-8")
        self.assertEqual(
            self.wordcount.count_file(sample),
            {"lines": 2, "words": 5, "chars": 15},
        )
        proc = subprocess.run(
            [sys.executable, str(self.module_copy), str(sample), "--json"],
            capture_output=True, text=True, encoding="utf-8", cwd=str(self.dir),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), {"lines": 2, "words": 5, "chars": 15})


if __name__ == "__main__":
    unittest.main()
