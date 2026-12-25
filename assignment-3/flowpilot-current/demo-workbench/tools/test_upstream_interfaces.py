"""Regressions for the actual API contract supplied to downstream agents."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[1] / "backend" / "assignment-2" / "src"
sys.path.insert(0, str(SRC))
from agents.registry import _upstream_interfaces  # noqa: E402


class UpstreamInterfaceTests(unittest.TestCase):
    def describe(self, source: str) -> str:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "storage.py").write_text(source, encoding="utf-8")
            return _upstream_interfaces(workspace, "test_app.py")

    def test_properties_are_values_while_methods_remain_callable(self):
        contract = self.describe('''
raise RuntimeError("interface discovery must not import production code")
class LoadResult:
    @property
    def corrupted(self) -> bool:
        """Whether the original storage was damaged."""
        return True

    @builtins.property
    def missing(self) -> bool:
        return False

    @cached_property
    def backup_path(self) -> str | None:
        return None

    def has_notice(self) -> bool:
        return True
''')
        self.assertIn("corrupted: bool", contract)
        self.assertIn("instance.corrupted 读取，不要加 ()", contract)
        self.assertIn("missing: bool", contract)
        self.assertIn("backup_path: str | None", contract)
        self.assertIn("Whether the original storage was damaged.", contract)
        self.assertNotIn("def corrupted(", contract)
        self.assertNotIn("def missing(", contract)
        self.assertNotIn("def backup_path(", contract)
        self.assertIn("def has_notice(self) -> bool", contract)

    def test_property_setters_keep_assignment_semantics_and_value_types(self):
        contract = self.describe('''
class Task:
    @property
    def done(self) -> bool:
        return False

    @done.setter
    def done(self, value: bool) -> None:
        pass

    @done.deleter
    def done(self) -> None:
        pass
''')
        self.assertIn("done: bool  # 属性赋值：instance.done = value", contract)
        self.assertIn("del instance.done", contract)
        self.assertNotIn("def done(", contract)

    def test_annotated_constants_and_record_defaults_are_preserved(self):
        contract = self.describe('''
MAX_NAME_LENGTH: int = 100
class Task:
    id: int
    name: str
    done: bool = False
''')
        self.assertIn("MAX_NAME_LENGTH: int = 100", contract)
        self.assertIn("id: int", contract)
        self.assertIn("name: str", contract)
        self.assertIn("done: bool = False", contract)


if __name__ == "__main__":
    unittest.main()
