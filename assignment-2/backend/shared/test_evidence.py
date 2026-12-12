"""Run unittest while checking that passing tests exercise delivered artifacts.

This is an execution-evidence guard, not a claim of sufficient business coverage.
It permits mocks of dependencies, but a passing test must still call real project
code, execute a delivered Node module, or read a delivered non-code resource.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from urllib.parse import unquote, urlparse


_CODE_SUFFIXES = {".py", ".pyc", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"}
_RESOURCE_SUFFIXES = {".html", ".htm", ".css", ".sql", ".json", ".txt", ".csv", ".xml", ".yaml", ".yml"}
_IGNORED_PARTS = {".git", "__pycache__", "node_modules", ".venv", "venv", "tests", "test"}
_FIXTURE_MAX_ROOTS = 4
_FIXTURE_MAX_ENTRIES = 40
_FIXTURE_MAX_VISITED = 200
_FIXTURE_MAX_DEPTH = 4
_FIXTURE_HASH_FILE_BYTES = 64 * 1024
_FIXTURE_HASH_TOTAL_BYTES = 128 * 1024


def _failure_fixture_tree(test, project: Path) -> str:
    """Describe only test-owned fixtures while they still exist before tearDown.

    File contents are never printed. Small-file hashes let failure feedback
    compare an original with its actual backup without imposing a filename.
    """
    project = project.resolve()
    temp_base = Path(tempfile.gettempdir()).resolve()
    home = Path.home().resolve()
    roots: list[tuple[str, Path]] = []
    values = list(vars(test).items())[:100]

    def acceptable(path: Path, *, owned: bool) -> Path | None:
        try:
            if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
                return None
            path = path.resolve()
            if (path in {project, temp_base, home, Path(path.anchor)}
                    or temp_base.is_relative_to(path) or home.is_relative_to(path)):
                return None
            if not owned and not path.is_relative_to(project):
                return None
            if any(part in {".git", ".venv", "venv", "node_modules", "__pycache__"}
                   or part.lower().startswith(".env") for part in path.parts):
                return None
            return path if path.exists() else None
        except (OSError, ValueError, TypeError):
            return None

    def add(label: str, path: Path, *, owned: bool) -> None:
        path = acceptable(path, owned=owned)
        if path is None or len(roots) >= _FIXTURE_MAX_ROOTS:
            return
        if any(path == previous or path.is_relative_to(previous) for _, previous in roots):
            return
        roots.append((label[:60], path))

    # TemporaryDirectory instances explicitly own their entire isolated root.
    # Plain paths are only accepted inside this delivered project, never by
    # enumerating the process-wide temp directory or arbitrary outside paths.
    for name, value in values:
        if isinstance(value, tempfile.TemporaryDirectory):
            add("self." + name + " (TemporaryDirectory)", Path(value.name), owned=True)
    for name, value in values:
        if isinstance(value, (str, Path)) and not name.startswith("_"):
            try:
                add("self." + name, Path(value), owned=False)
            except (OSError, ValueError, TypeError):
                pass
    if not roots:
        return ""

    lines = ["[FAILED-TEST FIXTURE FILES] " + test.id() + " (before tearDown; metadata only)"]
    count = visited = hashed = 0
    truncated = False
    for label, root in roots:
        if count >= _FIXTURE_MAX_ENTRIES or visited >= _FIXTURE_MAX_VISITED:
            truncated = True
            break
        lines.append("  root " + label)
        pending = [(root, 0)]
        while pending:
            path, depth = pending.pop()
            if count >= _FIXTURE_MAX_ENTRIES or visited >= _FIXTURE_MAX_VISITED:
                truncated = True
                break
            visited += 1
            try:
                if (path.name.lower().startswith(".env") or path.name in
                        {".git", ".venv", "venv", "node_modules", "__pycache__"}
                        or path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())):
                    continue
                resolved = path.resolve()
                if resolved != root and not resolved.is_relative_to(root):
                    continue
                relative = path.relative_to(root) if root.is_dir() else Path(path.name)
                if path.is_dir():
                    if path != root:
                        lines.append("    " + relative.as_posix()[:240] + "/")
                        count += 1
                    if depth >= _FIXTURE_MAX_DEPTH:
                        truncated = True
                        continue
                    with os.scandir(path) as entries:
                        for entry in entries:
                            if visited + len(pending) >= _FIXTURE_MAX_VISITED:
                                truncated = True
                                break
                            pending.append((Path(entry.path), depth + 1))
                    continue
                if not path.is_file():
                    continue
                size = path.stat().st_size
                description = "    " + relative.as_posix()[:240] + " | size=" + str(size)
                if size <= _FIXTURE_HASH_FILE_BYTES and hashed + size <= _FIXTURE_HASH_TOTAL_BYTES:
                    with path.open("rb") as stream:
                        content = stream.read(min(_FIXTURE_HASH_FILE_BYTES + 1,
                                                  _FIXTURE_HASH_TOTAL_BYTES - hashed))
                    hashed += len(content)
                    if len(content) == size:
                        description += " | sha256=" + hashlib.sha256(content).hexdigest()
                lines.append(description)
                count += 1
            except (OSError, ValueError, TypeError):
                continue
    if truncated:
        lines.append("  [truncated: fixture entry/depth/scan limits reached]")
    return "\n".join(lines)[:12000]


def test_command(project: Path, *, module: str | None = None) -> list[str]:
    """Use an absolute runner path so isolated generated projects need no imports."""
    argv = [sys.executable, str(Path(__file__).resolve()), "--project", str(project)]
    if module:
        argv.extend(["--module", module])
    return argv


class _Evidence:
    def __init__(self, project: Path, coverage: Path):
        self.project = project.resolve()
        self.coverage = coverage
        self.active = False
        self.hits: set[str] = set()
        self.sources: dict[Path, str] = {}
        self.resources: set[Path] = set()
        self.fingerprints: set[str] = set()
        self._source_cache: dict[str, bool] = {}
        for path in self.project.rglob("*"):
            relative = path.relative_to(self.project)
            if not path.is_file() or any(part in _IGNORED_PARTS for part in relative.parts):
                continue
            if path.name.startswith("test_") or path.name in {"input-spec.json", "design-spec.json", "package.json", "package-lock.json"}:
                continue
            if path.suffix.lower() in _CODE_SUFFIXES - {".pyc"}:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                self.sources[path.resolve()] = digest
                self.fingerprints.add(digest)
            elif path.suffix.lower() in _RESOURCE_SUFFIXES:
                self.resources.add(path.resolve())

    def is_source(self, filename: str) -> bool:
        if filename in self._source_cache:
            return self._source_cache[filename]
        try:
            path = Path(filename).resolve()
            # Tests may copy a module to a temporary directory to isolate state.
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            valid = (path in self.sources and actual == self.sources[path]) or actual in self.fingerprints
        except (OSError, ValueError):
            valid = False
        self._source_cache[filename] = valid
        return valid

    def profile(self, frame, event, arg):
        if self.active and event == "call" and frame.f_code.co_name != "<module>":
            filename = frame.f_code.co_filename
            if filename.endswith(".py") and self.is_source(filename):
                self.hits.add("python:" + filename)

    def audit(self, event, args):
        if not self.active:
            return
        if event == "subprocess.Popen":
            self.python_cli(args)
            return
        if event != "open" or not args or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        try:
            mode = args[1] if len(args) > 1 else None
            flags = args[2] if len(args) > 2 else 0
            # Writing a fixture is not evidence of reading a delivered resource.
            reading = "r" in mode or "+" in mode if isinstance(mode, str) else not flags & (os.O_WRONLY | os.O_RDWR)
            if reading and Path(os.fsdecode(args[0])).resolve() in self.resources:
                self.hits.add("resource:" + os.fsdecode(args[0]))
        except (OSError, ValueError, TypeError):
            return

    def python_cli(self, args):
        """Recognize direct Python CLI tests; -c text mentioning a file is insufficient."""
        if len(args) < 3:
            return
        argv = args[1]
        if isinstance(argv, str):
            # Windows normalizes Popen's original list to a command-line string.
            argv = [part.strip('"') for part in shlex.split(argv, posix=False)]
        if not isinstance(argv, (list, tuple)):
            return
        if not argv:
            return
        executable = Path(os.fsdecode(argv[0]))
        if executable.name.lower() not in {"python", "python3", "python.exe", "python3.exe"}:
            return
        directory = Path(args[2]).resolve() if args[2] else Path.cwd()
        index = 1
        while index < len(argv):
            token = os.fsdecode(argv[index])
            if token in {"-c", "--help", "--version"}:
                return
            if token == "-m":
                if index + 1 >= len(argv):
                    return
                target = directory / (os.fsdecode(argv[index + 1]).replace(".", os.sep) + ".py")
                break
            if token in {"-X", "-W"}:
                index += 2
                continue
            if token.startswith("-"):
                index += 1
                continue
            target = Path(token)
            if not target.is_absolute():
                target = directory / target
            break
        else:
            return
        if self.is_source(str(target)):
            self.hits.add("python-cli:" + str(target))

    def node_hits(self, before: set[Path]) -> set[str]:
        hits: set[str] = set()
        for path in self.coverage.glob("*.json"):
            if path in before:
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                for item in data.get("result", []):
                    url = urlparse(item.get("url", ""))
                    if url.scheme != "file":
                        continue
                    source = unquote(url.path)
                    if os.name == "nt" and len(source) > 2 and source[0] == "/" and source[2] == ":":
                        source = source[1:]
                    # Ignore the module wrapper: importing a module without
                    # calling its implementation does not exercise behavior.
                    executed = any(
                        any(r.get("count", 0) > 0 for r in fn.get("ranges", []))
                        for fn in item.get("functions", [])[1:]
                    )
                    if executed and self.is_source(source):
                        hits.add("node:" + source)
            except (OSError, ValueError, TypeError):
                continue
        return hits


def run(project: Path, *, module: str | None = None) -> int:
    project = project.resolve()
    os.chdir(project)
    sys.path.insert(0, str(project))
    with tempfile.TemporaryDirectory(prefix="a2-node-evidence-") as temporary:
        evidence = _Evidence(project, Path(temporary))
        previous_coverage = os.environ.get("NODE_V8_COVERAGE")
        os.environ["NODE_V8_COVERAGE"] = temporary
        previous_profile = sys.getprofile()
        sys.addaudithook(evidence.audit)

        class EvidenceResult(unittest.TextTestResult):
            def _fixture_diagnostics(self, test):
                # Diagnostic collection must never alter a test's outcome or
                # count as execution evidence for an otherwise unrelated test.
                active = evidence.active
                evidence.active = False
                try:
                    diagnostics = _failure_fixture_tree(test, project)
                    if diagnostics:
                        self.stream.write("\n" + diagnostics + "\n")
                        self.stream.flush()
                except Exception:
                    pass
                finally:
                    evidence.active = active

            def addFailure(self, test, err):
                super().addFailure(test, err)
                self._fixture_diagnostics(test)

            def addError(self, test, err):
                super().addError(test, err)
                self._fixture_diagnostics(test)

            def startTest(self, test):
                super().startTest(test)
                evidence.hits.clear()
                evidence._source_cache.clear()
                self.node_before = set(evidence.coverage.glob("*.json"))
                self.failures_before = len(self.failures) + len(self.errors)
                self.skipped_before = len(self.skipped)
                evidence.active = True

            def stopTest(self, test):
                evidence.active = False
                hits = evidence.hits | evidence.node_hits(self.node_before)
                if (not hits and len(self.failures) + len(self.errors) == self.failures_before
                        and len(self.skipped) == self.skipped_before):
                    try:
                        raise AssertionError(
                            "测试未执行真实交付代码或读取业务资源：" + test.id()
                            + "。禁止在测试中重新实现业务后只验证替身；请导入并调用当前业务模块，"
                            "或通过 Node 执行实际 JS 模块。仅 import、全量 mock 被测业务不算验证。"
                        )
                    except AssertionError:
                        self.addFailure(test, sys.exc_info())
                super().stopTest(test)

        try:
            suite = unittest.defaultTestLoader.loadTestsFromName(module) if module else unittest.defaultTestLoader.discover(str(project), pattern="test_*.py")
            sys.setprofile(evidence.profile)
            result = unittest.TextTestRunner(verbosity=1, resultclass=EvidenceResult).run(suite)
            if result.testsRun == 0:
                print("没有执行任何测试用例，不能判定测试通过。", file=sys.stderr)
                return 1
            if len(result.skipped) == result.testsRun:
                print("所有测试均被跳过，不能判定测试通过。", file=sys.stderr)
                return 1
            return 0 if result.wasSuccessful() else 1
        finally:
            evidence.active = False
            sys.setprofile(previous_profile)
            if previous_coverage is None:
                os.environ.pop("NODE_V8_COVERAGE", None)
            else:
                os.environ["NODE_V8_COVERAGE"] = previous_coverage


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--module")
    args = parser.parse_args()
    raise SystemExit(run(args.project, module=args.module))
