"""Regressions: green tests must exercise actual delivered project artifacts."""
from __future__ import annotations

from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "assignment-2" / "src"))
from agents import registry  # noqa: E402
from contracts import TaskEnvelope  # noqa: E402
from shared.test_evidence import test_command  # noqa: E402
import tester  # noqa: E402


class RealBusinessTestsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="a2-real-tests-")
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name)
        (self.project / "business.py").write_text(
            "def read_value():\n    return 7\ndef calculate():\n    return read_value() * 2\n",
            encoding="utf-8",
        )

    def run_candidate(self, candidate):
        (self.project / "test_business.py").write_text(candidate, encoding="utf-8")
        return subprocess.run(test_command(self.project), cwd=self.project, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=30,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def test_self_contained_business_can_be_green_but_is_rejected(self):
        candidate = '''import unittest
class Store:
    def __init__(self): self.items = []
    def add(self, value): self.items.append(value)
class App:
    def __init__(self): self.store = Store()
    def create(self, value): self.store.add(value)
class BusinessTest(unittest.TestCase):
    def test_create(self):
        app = App()
        app.create("task")
        self.assertEqual(app.store.items, ["task"])
'''
        result = self.run_candidate(candidate)
        raw = subprocess.run([sys.executable, "-m", "unittest", "discover"], cwd=self.project,
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(raw.returncode, 0)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("测试未执行真实交付代码", result.stderr)

    def test_import_without_execution_does_not_make_a_fake_test_real(self):
        result = self.run_candidate('''import unittest
import business
class BusinessTest(unittest.TestCase):
    def test_fake(self):
        self.assertEqual(7 * 2, 14)
''')
        self.assertNotEqual(result.returncode, 0)

    def test_shadowed_import_does_not_count(self):
        result = self.run_candidate('''import unittest
from business import calculate
def calculate(): return 14
class BusinessTest(unittest.TestCase):
    def test_fake(self): self.assertEqual(calculate(), 14)
''')
        self.assertNotEqual(result.returncode, 0)

    def test_actual_import_and_business_call_pass(self):
        result = self.run_candidate('''import unittest
import business
class BusinessTest(unittest.TestCase):
    def test_real(self): self.assertEqual(business.calculate(), 14)
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_mocking_a_dependency_keeps_the_real_business_under_test(self):
        result = self.run_candidate('''import unittest
from unittest.mock import patch
import business
class BusinessTest(unittest.TestCase):
    def test_real(self):
        with patch("business.read_value", return_value=9):
            self.assertEqual(business.calculate(), 18)
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_mocking_all_of_the_subject_is_insufficient(self):
        result = self.run_candidate('''import unittest
from unittest.mock import patch
import business
class BusinessTest(unittest.TestCase):
    def test_fake(self):
        with patch("business.calculate", return_value=14):
            self.assertEqual(business.calculate(), 14)
''')
        self.assertNotEqual(result.returncode, 0)

    def test_actual_python_cli_is_allowed(self):
        (self.project / "cli.py").write_text("if __name__ == '__main__':\n    print(14)\n", encoding="utf-8")
        result = self.run_candidate('''import subprocess
import sys
import unittest
class CliTest(unittest.TestCase):
    def test_cli(self):
        output = subprocess.check_output([sys.executable, "-X", "utf8", "cli.py"], text=True)
        self.assertEqual(output.strip(), "14")
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_python_c_text_mentioning_source_is_not_execution(self):
        result = self.run_candidate('''import subprocess
import sys
import unittest
class FakeCliTest(unittest.TestCase):
    def test_fake(self):
        output = subprocess.check_output([sys.executable, "-c", "print('business.py')"], text=True)
        self.assertEqual(output.strip(), "business.py")
''')
        self.assertNotEqual(result.returncode, 0)

    def test_unmodified_temporary_module_copy_is_real(self):
        result = self.run_candidate('''import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest
class BusinessTest(unittest.TestCase):
    def test_real(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "isolated.py"
            shutil.copy2("business.py", path)
            spec = importlib.util.spec_from_file_location("isolated", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertEqual(module.calculate(), 14)
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_delivered_resource_tests_are_allowed(self):
        (self.project / "schema.sql").write_text("CREATE TABLE tasks(id INTEGER);", encoding="utf-8")
        result = self.run_candidate('''from pathlib import Path
import unittest
class ResourceTest(unittest.TestCase):
    def test_schema(self):
        self.assertIn("CREATE TABLE tasks", Path("schema.sql").read_text(encoding="utf-8"))
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_each_passing_test_requires_its_own_execution_evidence(self):
        result = self.run_candidate('''import unittest
import business
class BusinessTest(unittest.TestCase):
    def test_real(self): self.assertEqual(business.calculate(), 14)
    def test_unrelated(self): self.assertEqual(2 + 2, 4)
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("test_unrelated", result.stderr)

    def test_original_failure_is_preserved(self):
        error = registry._test_file_probe("test_business.py", '''import unittest
class BusinessTest(unittest.TestCase):
    def test_missing(self): self.fail("original upstream defect")
''', self.project)
        self.assertIn("original upstream defect", error)

    def test_registry_probe_and_final_tester_share_the_guard(self):
        candidate = '''import unittest
class FakeTest(unittest.TestCase):
    def test_fake(self): self.assertEqual(1, 1)
'''
        error = registry._test_file_probe("test_business.py", candidate, self.project)
        self.assertIn("测试未执行真实交付代码", error)
        (self.project / "test_business.py").write_text(candidate, encoding="utf-8")
        check = tester._unit_tests(self.project)
        self.assertNotEqual(check["exit_code"], 0)
        self.assertIn("测试未执行真实交付代码", check["stderr"])

    def test_prompt_forbids_reimplementing_delivered_business(self):
        task = TaskEnvelope("T1", "qa", "真实业务测试", outputs=["test_acceptance.py"])
        prompt = registry._build_prompt("test_acceptance.py", task, self.project)
        self.assertIn("不允许在测试文件里重新实现", prompt)
        self.assertIn("真实 JS 模块", prompt)

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_node_tests_execute_the_delivered_js(self):
        (self.project / "business.js").write_text(
            "exports.add = (a, b) => a + b;", encoding="utf-8")
        result = self.run_candidate('''import subprocess
import unittest
class NodeBusinessTest(unittest.TestCase):
    def test_real(self):
        output = subprocess.check_output(["node", "-e", "console.log(require('./business.js').add(1, 2))"], text=True)
        self.assertEqual(output.strip(), "3")
    def test_real_again(self):
        output = subprocess.check_output(["node", "-e", "console.log(require('./business.js').add(3, 4))"], text=True)
        self.assertEqual(output.strip(), "7")
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_node_import_without_behavior_is_insufficient(self):
        (self.project / "business.js").write_text("exports.add = (a, b) => a + b;", encoding="utf-8")
        result = self.run_candidate('''import subprocess
import unittest
class NodeBusinessTest(unittest.TestCase):
    def test_fake(self):
        output = subprocess.check_output(["node", "-e", "require('./business.js');console.log(3)"], text=True)
        self.assertEqual(output.strip(), "3")
''')
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
