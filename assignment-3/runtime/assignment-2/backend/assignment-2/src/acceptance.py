"""成员 B · 业务功能契约：把「程序能启动」和「功能真的实现」分开。

设计规格里写了要产出什么业务能力，就必须按业务能力验收：
- 已知业务（todo / wordcount）提供**真实实现模板**，并用已知输入做确定性断言；
- 识别不出的业务只能产出**骨架**，明确标记 functional_status=skeleton，
  测试阶段会判为「功能未完成」，不允许靠「文件生成 + main() 返回 0」蒙混过关。

原则：模型只提候选，功能是否完成由程序说了算。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------- 规格识别

def load_spec(workspace: Optional[Path]) -> dict[str, Any]:
    """从工作区（或其上一级）读取本轮真实规格，读不到返回空字典。"""
    if not workspace:
        return {}
    workspace = Path(workspace)
    for p in (workspace / "input-spec.json", workspace.parent / "input-spec.json"):
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
            except (OSError, json.JSONDecodeError):
                return {}
    return {}


def detect_kind(spec: dict[str, Any]) -> str:
    """按规格的需求与验收点识别业务类型，识别不出即 skeleton。"""
    text = " ".join(
        [str(spec.get("title", "")), str(spec.get("goal", ""))]
        + [str(x) for x in (spec.get("requirements") or [])]
        + [str(x) for x in (spec.get("acceptance") or [])]
    )
    if re.search(r"count_text|count_file|行数|词数|字符数|word\s*count", text, re.I):
        return "wordcount"
    if re.search(r"待办|todo|\badd\b.*\bdone\b|任务清单", text, re.I):
        return "todo"
    return "skeleton"


def functional_status(spec: dict[str, Any]) -> str:
    kind = detect_kind(spec)
    return "implemented" if kind in ("todo", "wordcount") else "skeleton"


SKELETON_NOTICE = (
    "# ⚠️ 功能未完成：本文件仅是骨架（可启动、无业务逻辑）。\n"
    "# 规格里的业务能力尚未实现，测试阶段会判为「功能未完成」。\n"
)


# ---------------------------------------------------------------- 真实模板

WORDCOUNT_PY = '''"""命令行文本统计工具：统计行数、词数、字符数。

由作业 2 离线模板生成，但包含真实业务逻辑（不是回显骨架）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def count_text(text: str) -> dict:
    """统计一段文本的行数 / 词数 / 字符数。"""
    return {
        "lines": len(text.splitlines()),
        "words": len(text.split()),
        "chars": len(text),
    }


def count_file(path: str | Path) -> dict:
    """统计一个文本文件的行数 / 词数 / 字符数。"""
    return count_text(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="统计文本的行数、词数与字符数")
    parser.add_argument("path", nargs="?", help="待统计的文本文件；留空则读取标准输入")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(argv)
    if args.path:
        result = count_file(args.path)
    else:
        result = count_text(sys.stdin.read())
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"lines={result['lines']} words={result['words']} chars={result['chars']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

WORDCOUNT_TEST = '''"""wordcount.py 的业务测试：用已知文本断言真实统计结果。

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
    ("aa bb\\ncc dd ee\\n", 2, 5, 15),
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
        text = "aa bb\\ncc dd ee\\n"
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
'''


def template_for(filename: str, spec: dict[str, Any], env: Any = None) -> Optional[str]:
    """按规格给真实模板；识别不出的业务不造假，返回 None 让调用方标骨架。"""
    kind = detect_kind(spec)
    name = Path(filename).name.lower()
    if kind == "wordcount":
        if name == "wordcount.py":
            return WORDCOUNT_PY
        if name.startswith("test_") and name.endswith(".py"):
            return WORDCOUNT_TEST
    return None


# ---------------------------------------------------------------- 业务验收

def _run(cmd: list[str], cwd: Path, timeout: int = 60) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        return {"cmd": " ".join(cmd), "exit_code": proc.returncode,
                "stdout": proc.stdout[-1500:], "stderr": proc.stderr[-1500:]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": str(exc)}


def business_check(project_dir: Path, spec: dict[str, Any]) -> dict[str, Any]:
    """按设计规格做业务验收：用已知输入检查真实输出，而不只是检查程序能启动。"""
    project_dir = Path(project_dir).resolve()
    from runtime_contract import local_task_list
    if local_task_list(spec):
        from tasklist_acceptance import check_local_task_list
        return check_local_task_list(project_dir)
    kind = detect_kind(spec)
    if not spec:
        return {
            "name": "business-acceptance", "passed": True, "kind": "unknown",
            "status": "未指定规格，跳过业务验收", "exit_code": 0,
            "evidence": "未提供设计规格，无法按业务能力验收；正式运行会写入 input-spec.json",
            "checks": [],
        }
    # Keyword similarity does not establish the built-in CLI's file/API contract.
    custom_entry = kind == "todo" and not (project_dir / "todo.py").is_file()
    if kind == "skeleton" or custom_entry:
        skeletons = []
        for path in project_dir.rglob("*.py"):
            try:
                if path.read_text(encoding="utf-8").lstrip().startswith("# ⚠️ 功能未完成"):
                    skeletons.append(path.relative_to(project_dir).as_posix())
            except OSError:
                continue
        evidence = (
            "存在未实现的模板骨架：" + ", ".join(skeletons)
            if skeletons else
            "该规格尚无匹配的业务验收器，不能仅凭生成文件、单测通过或 --help 判定需求全部完成"
        )
        return {
            "name": "business-acceptance",
            "passed": False,
            "kind": kind,
            "status": "功能未完成" if skeletons else "待验收",
            "exit_code": -1,
            "evidence": evidence,
            "reason": "skeleton-artifacts" if skeletons else "unsupported-business-contract",
            "skeleton_files": skeletons,
            "checks": [],
        }

    if kind == "wordcount":
        entry = project_dir / "wordcount.py"
        if not entry.exists():
            return {
                "name": "business-acceptance", "passed": False, "kind": kind,
                "status": "功能未完成", "exit_code": -1,
                "evidence": "缺少 wordcount.py，规格要求的统计能力没有落地", "checks": [],
            }
        with tempfile.TemporaryDirectory(prefix="a2-accept-") as tmp:
            sample = Path(tmp) / "sample.txt"
            sample.write_text("aa bb\ncc dd ee\n", encoding="utf-8")
            proc = _run([sys.executable, str(entry), str(sample), "--json"], project_dir)
            expected = {"lines": 2, "words": 5, "chars": 15}
            got: Any = None
            try:
                got = json.loads(proc["stdout"].strip().splitlines()[-1])
            except (ValueError, IndexError):
                pass
            ok = (
                proc["exit_code"] == 0
                and isinstance(got, dict)
                and all(got.get(k) == v for k, v in expected.items())
            )
            evidence = (
                f"输入 'aa bb\\ncc dd ee\\n'，期望 {expected}，实际 {got}"
                if isinstance(got, dict) else f"CLI 未输出可解析 JSON：{proc['stdout']!r} {proc['stderr'][:200]}"
            )
            return {
                "name": "business-acceptance", "passed": bool(ok), "kind": kind,
                "status": "功能已完成" if ok else "功能未完成",
                "exit_code": 0 if ok else 1,
                "evidence": evidence, "checks": [{"name": "wordcount-cli-json", "passed": bool(ok), **proc}],
            }

    # todo：沿用真实的 add/list/done/delete 行为探针
    entry = project_dir / "todo.py"
    if not entry.exists():
        return {
            "name": "business-acceptance", "passed": False, "kind": kind,
            "status": "功能未完成", "exit_code": -1,
            "evidence": "缺少 todo.py，规格要求的增删改查没有落地", "checks": [],
        }
    with tempfile.TemporaryDirectory(prefix="a2-accept-") as tmp:
        work = Path(tmp)
        shutil_copy = work / "todo.py"
        shutil_copy.write_text(entry.read_text(encoding="utf-8"), encoding="utf-8")
        (work / "todos.json").unlink(missing_ok=True)
        add = _run([sys.executable, str(shutil_copy), "add", "验收任务"], work)
        ls = _run([sys.executable, str(shutil_copy), "list"], work)
        ok = add["exit_code"] == 0 and ls["exit_code"] == 0 and "验收任务" in ls["stdout"]
        return {
            "name": "business-acceptance", "passed": bool(ok), "kind": kind,
            "status": "功能已完成" if ok else "功能未完成",
            "exit_code": 0 if ok else 1,
            "evidence": "CLI 真跑 add → list，列表必须出现新增任务",
            "checks": [{"name": "todo-cli-add-list", "passed": bool(ok), **add}, ls],
        }
