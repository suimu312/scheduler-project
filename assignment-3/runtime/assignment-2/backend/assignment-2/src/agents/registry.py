"""成员 B · 步骤 1：角色执行器注册表。

编排器按 role 分发到这里注册的 handler；handler 接收 TaskEnvelope，
在工作区生成真实文件，回写 TaskResult（含 model_called / mode）。

offline 模式用确定性模板产出，保证没有 key 也能跑通；
live 模式由模型按任务信封真实生成文件内容，调用在事件流留痕。
模型生成失败或校验不通过时保留失败证据并阻止下游把骨架当作实现。

B 侧模型配置独立于 A：优先读 LLM_EXEC_API_KEY / LLM_EXEC_BASE_URL /
LLM_EXEC_MODEL，未配置时回退到 LLM_*；两边可以接不同的模型。
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
from pathlib import Path
from typing import Callable, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

_SRC_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _SRC_ROOT not in sys.path:
    sys.path.insert(0, _SRC_ROOT)

from contracts import TaskEnvelope, TaskResult  # noqa: E402
from shared.llm import get_client, is_fatal_llm_error, load_dotenv  # noqa: E402
from shared.test_evidence import test_command  # noqa: E402
from shared.process_output import captured_output  # noqa: E402
from runtime_contract import contract_prompt, local_task_list, output_runtime_errors  # noqa: E402
import acceptance  # noqa: E402

Handler = Callable[[TaskEnvelope, Path, str], TaskResult]
_REGISTRY: dict[str, Handler] = {}

_QA_ASSERTION_POLICY = (
    "【测试断言与有效规格】\n"
    "必须保留有效规格和公开契约要求的业务覆盖、失败场景与真实代码执行；"
    "禁止删除或跳过失败用例、放宽原规格的业务要求或用测试内替身替代生产实现。\n"
    "严格区分规格要求与测试自创假设：只有规格明确约定时，才能把目录、文件命名、"
    "内部文件布局、精确备份次数、成功提示文本或成功提示非空要求设为固定验收条件。\n"
    "若规格未限定且现有假设与实际源码或运行证据冲突，必须修正错误假设，"
    "替换为等效或更强的真实行为断言；这是纠正测试依据，不是弱化业务要求。"
    "不能仅删掉出错断言、改成无条件成功或按当前错误实现放宽已经明确的规格。\n"
    "例如备份验证应核对实际备份的原始字节、原文件保留以及已有备份未被覆盖，"
    "不能只依赖规格未约定的文件名前缀，也不能只检查任意文件存在。"
)

TODO_PY = '''"""命令行待办清单：支持 add / list / done / delete，JSON 文件持久化。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

STORE = Path(__file__).with_name("todos.json")


def load() -> list[dict]:
    if not STORE.exists():
        return []
    return json.loads(STORE.read_text(encoding="utf-8"))


def save(items: list[dict]) -> None:
    STORE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def add(title: str, priority: str = "normal") -> dict:
    items = load()
    item = {"id": len(items) + 1, "title": title, "priority": priority, "done": False}
    items.append(item)
    save(items)
    return item


def list_all() -> list[dict]:
    return load()


def mark_done(item_id: int) -> dict | None:
    items = load()
    for item in items:
        if item["id"] == int(item_id):
            item["done"] = True
            save(items)
            return item
    return None


def delete(item_id: int) -> bool:
    items = load()
    kept = [item for item in items if item["id"] != int(item_id)]
    save(kept)
    return len(kept) != len(items)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("用法: todo.py add <标题> | list | done <id> | delete <id>")
        return 0
    command, *rest = argv
    if command == "add":
        if len(rest) >= 2:
            title, priority = " ".join(rest[:-1]), rest[-1]
        else:
            title, priority = " ".join(rest), "normal"
        print(json.dumps(add(title, priority), ensure_ascii=False))
    elif command == "list":
        print(json.dumps(list_all(), ensure_ascii=False, indent=2))
    elif command == "done":
        result = mark_done(rest[0])
        print(json.dumps(result, ensure_ascii=False) if result else "未找到")
    elif command == "delete":
        print("已删除" if delete(rest[0]) else "未找到")
    else:
        print(f"未知命令：{command}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

TEST_PY = '''"""todo.py 的自动化测试：覆盖添加、列表、完成、删除。

用例之间彻底隔离：每个用例把被测模块复制到独立临时目录并从那里加载，
不依赖模块内部的存储变量名（模型生成的实现可能叫 STORE，也可能叫 TODOS_FILE），
这样无论 todo.py 是模板还是模型生成的，这套测试都能真实跑起来。
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("todo.py")


class TodoTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self._cwd = Path.cwd()
        module_copy = self.dir / "todo.py"
        shutil.copy2(MODULE_PATH, module_copy)
        _spec = importlib.util.spec_from_file_location("todo_under_test", module_copy)
        self.todo = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(self.todo)
        os.chdir(self.dir)  # 兜住按工作目录落盘的实现

    def tearDown(self) -> None:
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_add_and_list(self) -> None:
        item = self.todo.add("写报告", "high")
        self.assertEqual(item["title"], "写报告")
        self.assertEqual(item["priority"], "high")
        self.assertEqual(len(self.todo.list_all()), 1)

    def test_done_and_delete(self) -> None:
        item = self.todo.add("任务一")
        done = self.todo.mark_done(item["id"])
        self.assertIsNotNone(done)
        self.assertTrue(done["done"])
        self.assertTrue(self.todo.delete(item["id"]))
        self.assertEqual(self.todo.list_all(), [])

    def test_missing_item(self) -> None:
        """完成/删除不存在的 ID：返回空，不抛异常。"""
        self.assertIsNone(self.todo.mark_done(999))
        self.assertFalse(self.todo.delete(999))


if __name__ == "__main__":
    unittest.main()
'''

README_MD = '''# 命令行待办清单

由作业 2 的编排器与智能体自动生成的可运行成果。

## 运行

```bash
python todo.py add "写报告" high
python todo.py list
python todo.py done 1
python todo.py delete 1
```

数据保存在同目录的 `todos.json`。

## 测试

```bash
python -m unittest discover -p "test_*.py"
```
'''


def register(role: str) -> Callable[[Handler], Handler]:
    def decorator(fn: Handler) -> Handler:
        _REGISTRY[role] = fn
        return fn
    return decorator


GENERIC_MODULE = '''"""{description}

规格引用：{spec_ref}　任务：{task_id}
本文件由作业 2 的执行智能体生成，是可直接运行的命令行骨架：
--help 能列出参数，--json 输出结构化结果，方便被集成与测试。
"""

from __future__ import annotations

import argparse
import json
import sys


def run(inputs: list[str] | None = None) -> dict:
    """处理入口：把输入整理成结构化结果，测试与 CLI 共用。"""
    return {{
        "task": {task_id!r},
        "role": {role!r},
        "spec_ref": {spec_ref!r},
        "inputs": list(inputs or []),
    }}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description={summary!r})
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    parser.add_argument("inputs", nargs="*", help="输入参数")
    args = parser.parse_args(argv)
    payload = run(args.inputs)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[{{payload['task']}}] {{payload['spec_ref']}} 骨架就绪，输入 {{len(payload['inputs'])}} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

GENERIC_TEST = '''"""冒烟测试：{module} 能被导入，入口能跑通。"""

from __future__ import annotations

import importlib
import unittest

MODULE = "{module}"


class SmokeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = importlib.import_module(MODULE)

    def test_has_entry(self) -> None:
        self.assertTrue(callable(getattr(self.module, "main", None)))

    def test_main_returns_zero(self) -> None:
        self.assertEqual(self.module.main([]), 0)


if __name__ == "__main__":
    unittest.main()
'''

GENERIC_README = '''# {title}

由作业 2 的编排器与智能体自动生成的可运行成果。

## 文件

{files}

## 运行

```bash
python {entry} --help
python {entry} --json
```

## 测试

```bash
python -m unittest discover -p "test_*.py"
```
'''

GENERIC_DOC = '''# {title}

> 角色：{role}　任务：{task_id}　规格引用：{spec_ref}

## 背景与职责

{description}

## 结论

{acceptance}

## 验收对照

{checklist}
'''


def _is_todo_project(workspace: Path | None, env: TaskEnvelope) -> bool:
    """当前工作区是不是那个待办示例；是才用 todo 专用模板。"""
    if any(Path(name).name.lower() == "todo.py" for name in env.outputs):
        return True
    return bool(workspace and (Path(workspace) / "todo.py").exists())


def _module_of_test(filename: str) -> str:
    stem = Path(filename).stem
    return stem[5:] if stem.lower().startswith("test_") else stem


def _test_target(filename: str, workspace: Path | None) -> str | None:
    """A test suffix names its subject only when that module actually exists."""
    module = _module_of_test(filename)
    return module if workspace and (Path(workspace) / f"{module}.py").is_file() else None


def _content_for(filename: str, env: TaskEnvelope, workspace: Path | None = None) -> str:
    # 先按本轮设计规格找真实业务模板；识别不出才落到下面的骨架，且必须显式标记
    real = acceptance.template_for(filename, acceptance.load_spec(workspace), env)
    if real is not None:
        return real
    name = filename.lower()
    is_todo = _is_todo_project(workspace, env)
    if name == "todo.py":
        return TODO_PY
    if name.startswith("test_") and name.endswith(".py"):
        # 待办示例的测试写死了 todo 的接口，只有工作区里真有 todo.py 时才用
        if is_todo:
            return TEST_PY
        module = _test_target(filename, workspace)
        if module:
            return acceptance.SKELETON_NOTICE + GENERIC_TEST.format(module=module)
        # A missing generated E2E test must remain visibly incomplete. Guessing
        # an "e2e" module produces an unrelated ImportError and hides the cause.
        return acceptance.SKELETON_NOTICE + '''import unittest


class MissingAcceptanceTests(unittest.TestCase):
    def test_acceptance_not_implemented(self):
        self.fail("端到端业务测试未生成，请补充覆盖设计规格的真实测试")


if __name__ == "__main__":
    unittest.main()
'''
    if name == "readme.md":
        if is_todo:
            return README_MD
        return GENERIC_README.format(
            title=env.description[:40] or env.task_id,
            files="\n".join(f"- `{item}`" for item in env.outputs) or "- （待补）",
            entry=f"{_module_of_test(env.outputs[0])}.py" if env.outputs else "main.py",
        )
    if name.endswith(".md"):
        role_titles = {
            "analyst": "需求分析", "architect": "架构设计", "reviewer": "使用说明",
            "delivery": "交付清单", "integrator": "集成说明", "coder": "实现模块",
            "test-engineer": "测试说明",
        }
        title = role_titles.get(env.role, Path(filename).stem)
        checklist = "\n".join(f"- {item}" for item in env.acceptance) or "- （待补）"
        return GENERIC_DOC.format(
            title=title, role=env.role, task_id=env.task_id, spec_ref=env.spec_ref,
            description=(env.description or "（待补）").replace('"', "'"),
            acceptance=(env.description or "（待补）").replace('"', "'"),
            checklist=checklist,
        )
    return acceptance.SKELETON_NOTICE + GENERIC_MODULE.format(
        description=(env.description or "模块骨架").replace('"', "'")[:120],
        spec_ref=env.spec_ref,
        task_id=env.task_id,
        role=env.role,
        summary=(env.description or env.task_id)[:60].replace('"', "'"),
    )


def _execution_client(mode: str = "live"):
    """B 侧专用模型客户端：LLM_EXEC_* 优先，未配置时回退到 LLM_*。"""
    load_dotenv()  # 先加载仓库根 .env，否则下面的 getenv 读不到 B 侧配置
    return get_client(
        mode,
        api_key=os.getenv("LLM_EXEC_API_KEY") or None,
        base_url=os.getenv("LLM_EXEC_BASE_URL") or None,
        model=os.getenv("LLM_EXEC_MODEL") or None,
    )


def _strip_code_fence(text: str) -> str:
    """去掉模型常见的 markdown 代码块包裹。"""
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].lstrip().startswith("```"):
            lines = lines[1:]
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


# 契约规定的接口：模型生成与离线模板必须对齐，否则集成后测试必然失败
CONTRACT_FUNCTIONS: dict[str, tuple[str, ...]] = {
    "todo.py": ("add", "list_all", "mark_done", "delete", "main"),
}
REQUIRED_SYMBOLS: dict[str, tuple[str, ...]] = {
    "todo.py": ("def add", "def main"),
    "test_t2.py": ("unittest", "def test_"),
}

# 行为探针：静态检查通过不代表逻辑对（模型可能把 delete 写成只标记不删除），
# 所以在临时目录里真的调一遍增删改查。探针失败 → 带错误重生成一次 → 仍失败回退模板。
_PROBE_TODO = r'''
import importlib.util, os, sys

module_path, workdir = sys.argv[1], sys.argv[2]
os.chdir(workdir)
spec = importlib.util.spec_from_file_location("probe_todo", module_path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def fail(msg):
    print("PROBE-FAIL: " + msg)
    sys.exit(1)


try:
    item = mod.add("写报告", priority="high")
except TypeError:
    try:
        item = mod.add("写报告")
    except Exception as exc:  # noqa: BLE001
        fail("add() 调用失败：%r" % (exc,))
except Exception as exc:  # noqa: BLE001
    fail("add() 调用失败：%r" % (exc,))

items = mod.list_all()
if len(items) != 1:
    fail("add 之后 list_all() 应有 1 条，实际 %d 条" % len(items))
item = item if isinstance(item, dict) else items[-1]
tid = item.get("id")
if tid is None:
    fail("新增条目没有 id 字段")

try:
    mod.mark_done(tid)
except Exception as exc:  # noqa: BLE001
    fail("mark_done() 调用失败：%r" % (exc,))
items = mod.list_all()
if not items or not items[0].get("done"):
    fail("mark_done 之后条目未标记完成")

try:
    mod.delete(tid)
except Exception as exc:  # noqa: BLE001
    fail("delete() 调用失败：%r" % (exc,))
items = mod.list_all()
if items:
    fail("delete 之后 list_all() 应为空，实际仍有 %d 条：%r" % (len(items), items))

print("PROBE-OK")
'''

# 哪些文件值得跑行为探针（目前只有待办示例有确定契约）
BEHAVIOR_PROBES: dict[str, str] = {"todo.py": _PROBE_TODO}


def _copy_probe_workspace(workspace: Optional[Path], target: Path) -> None:
    """Keep generated resources beside code, excluding mutable local state."""
    import shutil

    if workspace and Path(workspace).is_dir():
        shutil.copytree(
            workspace, target, dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(
                ".git", ".env", "__pycache__", "*.pyc", "*.db", "*.sqlite",
                "*.sqlite3", "*-wal", "*-shm", "todos.json",
            ),
        )


def _behavior_probe(filename: str, content: str, workspace: Optional[Path] = None) -> Optional[str]:
    """在临时目录真实调用契约函数；返回 None 表示行为正确。"""
    probe = BEHAVIOR_PROBES.get(filename.lower())
    if not probe:
        return None
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory(prefix="a2-probe-") as tmp:
        tmp_path = Path(tmp)
        target = tmp_path / filename
        _copy_probe_workspace(workspace, tmp_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        probe_env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        try:
            proc = subprocess.run(
                [sys.executable, "-c", probe, str(target), str(tmp_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                env=probe_env,
            )
        except subprocess.TimeoutExpired:
            return "行为探针超时（60s）"
        if proc.returncode == 0 and "PROBE-OK" in (proc.stdout or ""):
            # 函数层没问题，再确认命令行入口真的被执行（缺 __main__ 守卫时命令会静默什么都不做）
            if filename.lower() == "todo.py":
                cli = subprocess.run(
                    [sys.executable, str(target), "list"],
                    cwd=str(tmp_path),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=60,
                    env=probe_env,
                )
                if cli.returncode != 0:
                    return f"命令行入口退出码 {cli.returncode}：{(cli.stderr or '').strip()[:200]}"
                if not (cli.stdout or "").strip():
                    return "命令行入口没有任何输出，main() 可能没被 __main__ 守卫调用"
            return None
        detail = ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()
        return "行为探针未通过：" + (" / ".join(detail[-3:])[:300] if detail else f"退出码 {proc.returncode}")


def _test_file_probe(
    filename: str, content: str, workspace: Optional[Path] = None, *, full_suite: bool = False,
) -> Optional[str]:
    """生成的测试文件必须在当前工作区真跑一遍；跑不通说明它引用了不存在的接口。"""
    if not filename.lower().startswith("test_") or not filename.lower().endswith(".py"):
        return None
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory(prefix="a2-testprobe-") as tmp:
        tmp_path = Path(tmp)
        _copy_probe_workspace(workspace, tmp_path)
        target = tmp_path / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        try:
            proc = subprocess.run(
                test_command(tmp_path, module=None if full_suite else Path(filename).stem),
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
        except subprocess.TimeoutExpired:
            return "测试执行超时（180s）"
        if "Ran 0 tests" in proc.stderr:
            return "测试文件没有执行任何测试用例"
        if proc.returncode == 0:
            return None
        # The final four unittest lines only contain its summary. Retain the
        # actual assertion/exception so the model can repair the real failure.
        stdout, stderr = captured_output(proc.stdout or "", proc.stderr or "", failed=True)
        detail = (stderr + "\n" + stdout).strip()
        return "测试跑不通：" + (detail if detail else f"退出码 {proc.returncode}")


def _probe_content(
    filename: str, content: str, workspace: Optional[Path] = None, *, full_test_suite: bool = False,
) -> Optional[str]:
    """当前文件需要通过的运行时检查（代码看行为，测试看能否真跑）。"""
    if Path(filename).name.lower() == "app.py" and local_task_list(acceptance.load_spec(workspace)):
        import tempfile
        from tasklist_acceptance import check_local_task_list
        with tempfile.TemporaryDirectory(prefix="a2-entry-probe-") as temporary:
            candidate = Path(temporary)
            _copy_probe_workspace(workspace, candidate)
            (candidate / filename).parent.mkdir(parents=True, exist_ok=True)
            (candidate / filename).write_text(content, encoding="utf-8")
            report = check_local_task_list(candidate)
            if not report["passed"]:
                failed = next((check for check in reversed(report.get("checks", []))
                               if not check.get("passed")), {})
                evidence = {"evidence": report["evidence"], "failed_check": failed}
                return "真实入口业务探针失败：" + json.dumps(evidence, ensure_ascii=False)
    return _behavior_probe(filename, content, workspace) or _test_file_probe(
        filename, content, workspace, full_suite=full_test_suite
    )



def _validate_content(
    filename: str, content: str, workspace: Optional[Path] = None, env: Optional[TaskEnvelope] = None
) -> Optional[str]:
    """返回 None 表示通过，否则返回失败原因。"""
    if not content.strip():
        return "内容为空"
    # 早期按小型 Python 文件设的 200_000 上限容不下多栏目拼接后的 app.js；
    # 这里只兜底异常重复/失控输出，真实质量由浏览器验收把关。
    if len(content) > 1_000_000:
        return "内容超长"
    name = filename.lower()
    runtime_errors = output_runtime_errors([filename])
    if runtime_errors:
        return "；".join(runtime_errors)
    if name.endswith(".py"):
        try:
            tree = ast.parse(content)
        except SyntaxError as exc:
            return f"Python 语法错误：{exc.msg}（第 {exc.lineno} 行）"
        for symbol in REQUIRED_SYMBOLS.get(name, ()):
            if symbol not in content:
                return f"缺少必需结构：{symbol}"
        # 非待办项目：测试文件要能被 unittest 发现，主模块要有命令行入口
        if name.startswith("test_") and name not in REQUIRED_SYMBOLS:
            if "unittest" not in content:
                return "测试文件没有使用 unittest"
            if "def test_" not in content:
                return "测试文件里没有 test_ 开头的方法"
        if not name.startswith("test_") and name not in CONTRACT_FUNCTIONS and name.endswith(".py"):
            # 只对任务的入口文件要求 main()，辅助模块可以只提供函数
            is_entry = Path(name).name in {"app.py", "main.py", "cli.py", "wordcount.py"} or bool(
                env and env.inputs.get("runtime_contract_integration")
            )
            if is_entry and "def main" not in content:
                return "模块缺少 main() 命令行入口"
        # 主模块的公开函数必须与契约一致（测试模板按这些名字调用）
        defined = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for func in CONTRACT_FUNCTIONS.get(name, ()):
            if func not in defined:
                return f"缺少契约函数 {func}()"
        # 有 main() 但没被调用，命令行跑起来什么都不会发生（退出码还是 0，很容易漏）
        if (
            "def main" in content
            and "__main__" not in content
            and not name.startswith("test_")
        ):
            return "缺少 if __name__ == \"__main__\" 调用入口，命令行执行不会生效"
        # All generated files share actual imports, not just test files. Detect
        # missing exported functions before accepting an incompatible service.
        if workspace:
            stems = {p.stem for p in Path(workspace).glob("*.py")} | {Path(filename).stem}
            if env:
                # Files in one task are generated in sequence. A declared
                # sibling may legitimately be written later in that same task.
                stems.update(Path(item).stem for item in env.outputs if item.endswith(".py"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    root = node.module.split(".")[0]
                    if root not in stems and root not in _STDLIB:
                        return f"引用了不存在的本地模块：{node.module}"
                    peer = Path(workspace) / f"{root}.py"
                    if node.module == root and peer.is_file() and peer.name.lower() != name:
                        try:
                            peer_tree = ast.parse(peer.read_text(encoding="utf-8"))
                        except (OSError, SyntaxError):
                            continue
                        exported = {
                            item.name for item in peer_tree.body
                            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                        }
                        for item in peer_tree.body:
                            if isinstance(item, (ast.Assign, ast.AnnAssign)):
                                targets = item.targets if isinstance(item, ast.Assign) else [item.target]
                                exported.update(t.id for t in targets if isinstance(t, ast.Name))
                            elif isinstance(item, ast.Import):
                                exported.update(alias.asname or alias.name.split(".")[0] for alias in item.names)
                            elif isinstance(item, ast.ImportFrom):
                                exported.update(alias.asname or alias.name for alias in item.names)
                        # Modules using dynamic exports cannot be checked statically.
                        if "__getattr__" not in exported and not any(
                            isinstance(item, ast.ImportFrom) and any(a.name == "*" for a in item.names)
                            for item in peer_tree.body
                        ):
                            missing = [a.name for a in node.names if a.name != "*" and a.name not in exported]
                            if missing:
                                return f"上游模块 {root} 未提供接口：{', '.join(missing)}"
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        if root not in stems and root not in _STDLIB:
                            return f"引用了不存在的本地模块：{root}"
    return None


_STDLIB = set(sys.stdlib_module_names) | {
    "os", "sys", "json", "re", "io", "time", "tempfile", "unittest", "pathlib",
    "typing", "datetime", "shutil", "subprocess", "collections", "functools",
    "itertools", "math", "random", "string", "csv", "argparse", "dataclasses",
}


def _spec_context(workspace: Optional[Path] = None, limit: int = 12) -> str:
    """把本轮设计规格的标题/目标/需求塞进提示词，避免模型凭空想象业务（比如把 CLI 工具写成微服务）。"""
    if not workspace:
        return ""
    candidates = [Path(workspace).parent / "input-spec.json", Path(workspace) / "input-spec.json"]
    spec_path = next((p for p in candidates if p.exists()), None)
    if spec_path is None:
        return ""
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return ""
    if not isinstance(spec, dict):
        return ""
    requirements = [str(item) for item in (spec.get("requirements") or [])][:limit]
    lines = [
        "\n\n项目背景（来自本轮设计规格，必须贴合它，不要自行发明无关的系统）：",
        f"- 项目：{spec.get('title') or spec.get('spec_id') or '（未命名）'}",
        f"- 目标：{spec.get('goal') or '（未填写）'}",
    ]
    if requirements:
        lines.append("- 需求清单：")
        lines.extend(f"  {item}" for item in requirements)
    return "\n".join(lines) + "\n"


def _doc_guidance(role: str, filename: str) -> str:
    """文档类产出的写法要求：必须贴着规格里的真实项目写，不许套通用技术栈模板。"""
    common = (
        "\n\n文档必须围绕「项目背景」里那个具体项目来写，不要写与本项目无关的技术栈"
        "（微服务、网关、数据库集群、消息队列等），除非需求里明确要求；"
        "所有命令、文件名、数据字段都要和这个项目的实际交付物一致，"
        "正文里必须出现规格里列出的真实产出文件名（例如 todo.py、todos.json 这类），不能只写抽象概念。\n"
    )
    if role == "analyst":
        return (
            "4. 这是需求规格说明，用 Markdown 写，包含：功能点清单（每条对应一条 REQ）、"
            "每个功能的输入/输出与边界、可验证的验收口径（写成能照着测的步骤）。" + common
        )
    if role == "architect":
        return (
            "4. 这是架构说明，用 Markdown 写，包含：模块/文件划分（与交付物文件名一致）、"
            "数据结构（如 JSON 存储的字段与类型）、函数接口签名、异常与边界处理。"
            "控制在几十行，讲清楚怎么实现，不要堆概念。" + common
        )
    if role == "reviewer":
        return (
            "4. 这是使用说明，用 Markdown 写，包含：环境要求、安装步骤、各子命令用法与示例、"
            "如何跑测试、常见问题。" + common
        )
    if role == "delivery":
        return (
            "4. 这是交付清单，用 Markdown 写，包含：交付文件列表及用途、验收对照表"
            "（需求 → 实现 → 怎么验证）、干净环境复验步骤。" + common
        )
    return "4. 这是项目文档，用 Markdown 写，包含运行命令与测试命令。" + common


def _upstream_interfaces(workspace: Optional[Path], filename: str, limit: int = 18000) -> str:
    """Expose actual function signatures and schemas instead of module names alone."""
    if not workspace:
        return ""
    sections: list[str] = []
    for path in sorted(Path(workspace).glob("*.py")):
        if path.name == filename or path.name.startswith("test_"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        lines = [f"\n{path.name} 的真实接口："]
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not node.name.startswith("_"):
                    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
                    lines.append(f"def {node.name}({ast.unparse(node.args)}){returns}")
                    if ast.get_docstring(node):
                        lines.append("  " + ast.get_docstring(node)[:500])
            elif isinstance(node, ast.ClassDef):
                lines.append(f"class {node.name}:")
                for method in node.body:
                    if isinstance(method, ast.AnnAssign) and isinstance(method.target, ast.Name):
                        lines.append("  " + ast.unparse(method))
                    elif isinstance(method, ast.Assign):
                        lines.append("  " + ast.unparse(method))
                    if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                        not method.name.startswith("_") or method.name == "__init__"
                    ):
                        decorators = [
                            decorator.id if isinstance(decorator, ast.Name)
                            else decorator.attr if isinstance(decorator, ast.Attribute)
                            else ""
                            for decorator in method.decorator_list
                        ]
                        if any(name in {"property", "cached_property", "getter"} for name in decorators):
                            annotation = ast.unparse(method.returns) if method.returns else "Any"
                            lines.append(
                                f"  {method.name}: {annotation}"
                                "  # 属性，通过 instance." + method.name + " 读取，不要加 ()"
                            )
                        elif "setter" in decorators:
                            arguments = method.args.posonlyargs + method.args.args
                            value = arguments[-1] if len(arguments) > 1 else None
                            annotation = ast.unparse(value.annotation) if value and value.annotation else "Any"
                            lines.append(
                                f"  {method.name}: {annotation}"
                                "  # 属性赋值：instance." + method.name + " = value"
                            )
                        elif "deleter" in decorators:
                            lines.append(f"  # 属性删除：del instance.{method.name}")
                        else:
                            returns = f" -> {ast.unparse(method.returns)}" if method.returns else ""
                            lines.append(f"  def {method.name}({ast.unparse(method.args)}){returns}")
                        if ast.get_docstring(method):
                            lines.append("    " + ast.get_docstring(method)[:500])
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                lines.append(ast.unparse(node))
            elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
                value = node.value.value
                if isinstance(value, str) and "CREATE TABLE" in value.upper():
                    lines.append(value[:3500])
                else:
                    lines.append(ast.unparse(node))
        sections.append("\n".join(lines))
    for path in sorted(Path(workspace).glob("*.sql")):
        try:
            sections.append(f"\n{path.name} 的实际数据库结构：\n{path.read_text(encoding='utf-8')[:6000]}")
        except OSError:
            continue
    if not sections:
        return ""
    return (
        "\n上游接口与数据契约（必须复用已有签名、同一个数据库路径与表结构；"
        "不要自造另一套数据表或以吞掉异常的回退掩盖不兼容）：\n"
        + "\n".join(sections)[:limit] + "\n"
    )


def _upstream_source_context(
    workspace: Optional[Path], filename: str, candidate: str, error: str, limit: int = 24000,
) -> str:
    """Read actual imported implementations, prioritizing the failure evidence."""
    if not workspace or limit <= 0:
        return ""
    try:
        tree = ast.parse(candidate)
    except SyntaxError:
        return ""
    modules: dict[str, list[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.setdefault(alias.name, [])
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.setdefault(node.module, []).extend(alias.name for alias in node.names)
    root = Path(workspace).resolve()
    terms = set(re.findall(r"[a-zA-Z_][a-zA-Z_0-9]{3,}", error.lower()))
    terms -= {"true", "false", "none", "tasks", "stats", "message", "total", "undone"}
    # Probe names and provider messages often use a noun while the source uses
    # its adjective (corruption/corrupted, persistence/persisted).
    terms |= {term[:6] for term in terms if len(term) > 7}
    sources: list[tuple[int, str, str]] = []
    for module, symbols in modules.items():
        path = root / (module.replace(".", "/") + ".py")
        if path.resolve() == (root / filename).resolve() or root not in path.resolve().parents:
            continue
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        lowered = source.lower()
        score = sum(min(lowered.count(term), 8) for term in terms)
        score += 50 if path.name.lower() in error.lower() else 0
        score += sum(3 for symbol in symbols if any(term in symbol.lower() for term in terms))
        sources.append((score, str(path.relative_to(root)), source))
    sections: list[str] = []
    prefix = "\n修复相关的上游源码；不能仅凭函数名猜测成功/警告/错误字段：\n"
    remaining = limit - len(prefix)
    for _, relative, source in sorted(sources, key=lambda item: -item[0]):
        heading = f"\n{relative} 的实际实现（仅供核对接口语义，不修改该文件）：\n"
        if remaining <= len(heading):
            break
        body = source[:remaining - len(heading)]
        sections.append(heading + body)
        remaining -= len(heading) + len(body)
    if not sections:
        return ""
    return (prefix + "\n".join(sections))[:limit]


def _apply_literal_edits(previous: str, payload: dict) -> str:
    """Apply edits to unique, non-overlapping spans of the current candidate."""
    edits = payload.get("edits")
    if not isinstance(edits, list) or not edits or len(edits) > 20:
        raise ValueError("edits 必须包含 1 到 20 个精确替换")
    spans: list[tuple[int, int, str]] = []
    for edit in edits:
        if not isinstance(edit, dict) or not isinstance(edit.get("old"), str) or not isinstance(edit.get("new"), str):
            raise ValueError("每个替换必须提供字符串 old 和 new")
        old, new = edit["old"], edit["new"]
        if not old or previous.count(old) != 1:
            raise ValueError("old 必须在当前文件中恰好匹配一次")
        start = previous.index(old)
        spans.append((start, start + len(old), new))
    spans.sort()
    if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
        raise ValueError("替换片段相互重叠，未修改当前文件")
    candidate = previous
    for start, end, new in reversed(spans):
        candidate = candidate[:start] + new + candidate[end:]
    return candidate


def _build_prompt(
    filename: str,
    env: TaskEnvelope,
    workspace: Optional[Path] = None,
    *,
    include_failed_content: bool = True,
) -> str:
    # 让下游任务看到上游真实生成的模块名，避免各自发明接口名导致集成失败
    peers: list[str] = []
    if workspace:
        workspace = Path(workspace)
        peers = sorted(p.stem for p in workspace.glob("*.py") if p.name != filename)
    peer_note = (
        f"\n工作区已有的上游模块：{', '.join(peers)}。"
        "如果你的文件要引用它们，必须使用这里列出的真实模块名，不要自己发明模块名。\n"
        if peers
        else ""
    )
    failed_content = ""
    if workspace and env.inputs.get("feedback") and include_failed_content:
        try:
            previous = (workspace / filename).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            pass
        else:
            failed_content = (
                "\n本任务当前保留的失败产物（请结合上游输入中的 feedback 在此版本上修复，"
                "保留已经实现的功能）：\n```\n" + previous + "\n```\n"
            )
    name = filename.lower()

    # 待办示例是固定契约，单独给死接口；其它规格一律按任务信封生成，不预设业务
    if name == "todo.py":
        specifics = (
            "4. 待办工具的主模块固定叫 todo.py，数据用同目录 todos.json 持久化；"
            "必须定义这五个顶层函数且签名如下（测试会按这些名字调用，改名会导致校验失败）：\n"
            "   - add(title: str, priority: str = 'normal') -> dict  返回含 title/priority/done 的字典\n"
            "   - list_all() -> list[dict]  返回所有待办\n"
            "   - mark_done(item_id) -> dict | None  标记完成\n"
            "   - delete(item_id) -> bool  删除，成功返回 True\n"
            "   - main() -> int  命令行入口，支持 add/list/done/delete 四个子命令\n"
        )
    elif name.startswith("test_") and name.endswith(".py"):
        module = _test_target(filename, workspace)
        subject = (
            f"被测模块是工作区实际存在的 {module}.py。"
            if module else
            "这是集成/端到端测试，文件名后缀不代表存在同名业务模块。"
        )
        specifics = (
            f"4. 这是测试文件。{subject}只能引用工作区实际存在的模块，按上游真实接口调用。\n"
            "5. 用标准库 unittest 写，类名任意但方法名必须以 test_ 开头，"
            "用临时数据库隔离数据，覆盖任务描述里的业务与异常分支，"
            "核对真实业务结果，不能仅检查 main 返回值。\n"
            "6. 测试必须导入并调用本次交付的真实业务模块；不允许在测试文件里重新实现"
            "Storage、App、业务规则等另一套实现后只验证替身。允许 mock 时钟、网络等依赖，"
            "但被测业务本身必须实际执行。只有 import 而不调用也不能通过真实性检查。\n"
            "7. 如果实际交付业务是 JS，须用 subprocess 调用 Node 加载并执行真实 JS 模块，"
            "或测试对应真实入口；禁止为了运行 Python 测试把业务另写一份 Python 实现。"
            "每个测试都必须有真实代码执行或实际交付业务资源读取的证据。\n"
            "8. 故障注入必须触达被测进程：父进程的 mock.patch 不会影响 subprocess 子进程。"
            "可在同一进程 patch os.replace 后调用真实 app.main(argv)，配合 redirect_stdout 解析 JSON；"
            "或在子进程内部先 patch 再 runpy 执行真实入口。不要用 chmod 只读目录作为 Windows 写失败注入。\n"
        ) + "\n" + _QA_ASSERTION_POLICY + "\n"
    elif name.endswith(".py"):
        is_entry = Path(name).name in {"app.py", "main.py", "cli.py", "wordcount.py"} or bool(
            env.inputs.get("runtime_contract_integration")
        )
        specifics = (f"4. 这是 Python 3 源码模块 {filename}，只用标准库。\n"
                     + ("这是最终入口，必须提供 main(argv=None) -> int，以 argparse 实现外部命令契约。\n"
                        if is_entry else
                        "这是辅助业务模块，只实现本任务职责并提供清晰API、类型、返回数据契约；不要求单独的CLI，不要另造主程序。\n")
                     + "5. 必须能被同目录其他模块和测试 import；模块导入时不得交互、写盘或启动程序。\n")
    else:
        specifics = _doc_guidance(env.role, filename)

    return (
        f"你是代码生成智能体。请为一个多智能体项目生成单个文件：{filename}。\n"
        f"{_spec_context(workspace)}\n"
        f"{contract_prompt(acceptance.load_spec(workspace))}\n"
        f"任务编号：{env.task_id}\n"
        f"角色：{env.role}\n"
        f"任务描述：{env.description}\n"
        f"规格引用：{env.spec_ref}\n"
        f"验收标准：{json.dumps(env.acceptance, ensure_ascii=False)}\n"
        f"上游输入：{json.dumps(env.inputs, ensure_ascii=False)}\n"
        f"{peer_note}\n"
        f"{_upstream_interfaces(workspace, filename)}\n"
        f"{failed_content}\n"
        "严格要求：\n"
        "1. 只输出这个文件的完整内容，不要解释、前言或 markdown 代码块标记。\n"
        "2. 从第一行开始就是源码/正文，到文件末尾结束。\n"
        "3. Python 文件必须能被 Python 3 解析，实现任务描述要求的功能。\n"
        + specifics
    )


def _requires_full_test_suite(env: TaskEnvelope) -> bool:
    scopes = (env.inputs.get("validation_scope"), env.inputs.get("feedback_scope"))
    return any(isinstance(scope, str) and scope in {"full-suite", "final-suite"} for scope in scopes) or (
        "最终验收未通过" in str(env.inputs.get("feedback", ""))
    )


def _previous_model(workspace: Path, env: TaskEnvelope, filename: str) -> Optional[str]:
    """Read provenance for a previously generated file without inventing a call."""
    try:
        edits = json.loads((workspace.parent / "human-edits.json").read_text(encoding="utf-8"))
        if filename in edits.get("paths", []):
            return None
    except (OSError, UnicodeError, ValueError, AttributeError):
        pass
    try:
        result = json.loads((workspace.parent / "task-results" / f"{env.task_id}.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return None
    if not isinstance(result, dict):
        return None
    sources = result.get("file_sources")
    source = sources.get(filename, result.get("source")) if isinstance(sources, dict) else result.get("source")
    model = result.get("model")
    return model if source == "llm" and isinstance(model, str) and model else None


def _generate_content(
    filename: str, env: TaskEnvelope, mode: str, workspace: Optional[Path] = None
) -> tuple[str, bool, Optional[str], Optional[str]]:
    """返回 (文件内容, 是否真实调用模型, 模型名, 失败原因)。"""
    unsupported = output_runtime_errors([filename])
    if unsupported:
        return "", False, None, "；".join(unsupported)
    template = _content_for(filename, env, workspace)
    if mode != "live":
        return template, False, None, None
    full_test_suite = _requires_full_test_suite(env)

    # A failed task already has a concrete candidate and a precise failure.
    # Repair that candidate first instead of generating a fresh implementation
    # that can discard fixes made during the previous attempt.
    if workspace and env.inputs.get("feedback"):
        try:
            previous = (Path(workspace) / filename).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            previous = ""
        if previous.strip():
            current_error = _validate_content(filename, previous, workspace, env)
            if current_error is None:
                current_error = _probe_content(filename, previous, workspace, full_test_suite=full_test_suite)
            meaningful_probe = filename.lower().startswith("test_") and filename.lower().endswith(".py")
            meaningful_probe = meaningful_probe or (
                Path(filename).name.lower() == "app.py" and local_task_list(acceptance.load_spec(workspace))
            )
            if current_error is None and meaningful_probe:
                previous_model = _previous_model(Path(workspace), env, filename)
                if previous_model:
                    return previous, False, previous_model, None
            if current_error:
                # Acceptance rules or dependencies can change between attempts.
                # Feed the current reproduction instead of an obsolete failure.
                env = TaskEnvelope.from_dict({
                    **env.to_dict(), "inputs": {
                        **env.inputs, "feedback": current_error,
                        **({"validation_scope": "full-suite"} if full_test_suite else {}),
                    },
                })
            metadata: dict = {}
            content, error = _regenerate_with_evidence(
                filename, env, workspace, previous, str(env.inputs["feedback"]), metadata=metadata,
            )
            reason = f"模型修复未通过校验（{error}），保留最新产物待修复" if error else None
            return content, bool(metadata.get("called")), metadata.get("model"), reason

    try:
        response = _execution_client("live").call(
            _build_prompt(filename, env, workspace),
            system="你是严谨的程序员，只输出文件内容本身，不要输出解释或代码块标记。",
            temperature=0.2,
        )
    except Exception as exc:
        return "", False, None, f"模型调用失败：{exc}"

    if not response.called:
        return "", False, None, "在线模型未返回有效响应"

    content = _strip_code_fence(response.text)
    error = _validate_content(filename, content, workspace, env)
    if error is None:
        error = _probe_content(filename, content, workspace, full_test_suite=full_test_suite)
    if error:
        content, error = _regenerate_with_evidence(filename, env, workspace, content, error)
        if error is None:
            return content, True, response.model, None
        # Keep the latest candidate and its current failure, including progress
        # from a repair that fixed one defect but exposed the next blocker.
        return content, True, response.model, f"模型生成未通过校验（{error}），保留最新产物待修复"
    return content, True, response.model, None


def _regenerate_with_feedback(
    filename: str,
    env: TaskEnvelope,
    workspace: Optional[Path],
    previous: str,
    error: str,
) -> Optional[str]:
    """Compatibility wrapper: return a successful repair, otherwise None."""
    candidate, repair_error = _regenerate_with_evidence(filename, env, workspace, previous, error)
    return candidate if repair_error is None else None


def _regenerate_with_evidence(
    filename: str,
    env: TaskEnvelope,
    workspace: Optional[Path],
    previous: str,
    error: str,
    *,
    metadata: Optional[dict] = None,
) -> tuple[str, Optional[str]]:
    """Return the latest repair together with its validation failure, if any."""
    contract_hint = ""
    if filename.lower() in CONTRACT_FUNCTIONS:
        contract_hint = (
            "\n\n必须严格实现这些函数并保证语义：\n"
            "- add(title, priority='normal') 新增并持久化，返回含 id 的条目；\n"
            "- list_all() 从同一份存储读出全部条目；\n"
            "- mark_done(item_id) 把该条目 done 置为 True 并持久化；\n"
            "- delete(item_id) 必须真的把条目从存储中移除，之后 list_all() 查不到；\n"
            "- main() 提供 add / list / done / delete 四个命令行子命令。"
        )
    elif filename.lower().startswith("test_") and workspace and (Path(workspace) / "todo.py").is_file():
        contract_hint = (
            "\n\n测试只能调用被测模块里真实存在的函数：add(title, priority='normal')、"
            "list_all()、mark_done(item_id)、delete(item_id)，不要自造 clear_todos 之类的辅助函数；"
            "每个用例开始前用唯一标题或临时工作目录隔离数据，避免用例之间互相干扰。"
        )
    elif filename.lower().startswith("test_"):
        contract_hint = (
            "\n\n测试按上方工作区的真实接口与数据结构修正，使用临时目录/数据库隔离。"
            "保留有效规格要求的业务断言；上游实现缺失时让测试明确报错，不得跳过或弱化业务要求。"
            "若失败来自规格未限定的错误测试假设，按上方测试口径纠正，保留等效或更强的真实行为验证。"
        )
    prompt = (
        _build_prompt(filename, env, workspace, include_failed_content=False)
        + contract_hint
        + "\n\n上一版实现没有通过程序化校验，问题如下：\n"
        + error
        + _upstream_source_context(workspace, filename, previous, error)
        + "\n\n上一版内容：\n```\n"
        + previous
        + "\n```\n\n请在上一版上精确修正问题，保留所有未涉及的实现与已修复行为。"
        "先根据失败命令、真实调用顺序和上游实现定位根因，明确哪个调用产生了副作用。"
        "返回失败、修改输出字段或补上错误提示，不等于撤销已经发生的写入或状态变更。"
        "涉及拒绝操作或保护已有数据时，校验与守卫必须先于真实变更；"
        "涉及回滚时必须恢复真实状态和外部数据。修复失败路径时保持原有成功路径与业务断言。"
        "本次只输出 JSON 对象：{\"cause\":\"简述依据实际调用和副作用定位到的根因\","
        "\"edits\":[{\"old\":\"当前文件中唯一匹配的原文\","
        "\"new\":\"替换后的原文\"}]}。old 必须逐字符精确且只匹配一次，多个片段不得重叠；"
        "可以包含换行，使用合法 JSON 转义。不要输出完整重写文件、解释或代码块标记。"
    )
    try:
        response = _execution_client("live").call(
            prompt,
            system="你是严谨的程序员，只输出包含简短 cause 定位依据与精确 old/new 替换的 JSON 修复补丁。",
            json_mode=True,
            temperature=0.1,
        )
    except Exception as exc:
        return previous, f"{error}；修复模型调用失败：{exc}"
    if not response.called:
        return previous, f"{error}；修复模型未返回有效响应"
    if metadata is not None:
        metadata.update(called=True, model=getattr(response, "model", None))
    raw = _strip_code_fence(response.text)
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        if raw.lstrip().startswith(("{", "[")):
            return previous, f"{error}；修复补丁未应用：响应不是合法 JSON"
        # Compatible callers and older models may still return a complete
        # file. It must pass the same full validation and behavioral probes.
        candidate = raw
    else:
        try:
            if not isinstance(payload, dict):
                raise ValueError("修复响应必须是包含 edits 的 JSON 对象")
            candidate = _apply_literal_edits(previous, payload)
        except ValueError as exc:
            return previous, f"{error}；修复补丁未应用：{exc}"
    repair_error = _validate_content(filename, candidate, workspace, env)
    if repair_error is None:
        repair_error = _probe_content(
            filename, candidate, workspace, full_test_suite=_requires_full_test_suite(env),
        )
    return candidate, repair_error


def _execute(env: TaskEnvelope, workspace: Path, mode: str, role: str) -> TaskResult:
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    model_generated: list[str] = []
    model_reused: list[str] = []
    reasons: list[str] = []
    file_sources: dict[str, str] = {}
    model_called = False
    model: Optional[str] = None
    fatal = False
    filenames = env.outputs or [f"module_{env.task_id.lower()}.py"]
    spec = acceptance.load_spec(workspace)
    func_status = acceptance.functional_status(spec)
    skeleton_files: list[str] = []

    for filename in filenames:
        content, called, used_model, error = _generate_content(filename, env, mode, workspace)
        target = workspace / filename
        if mode == "live" and error and not called:
            # A refused request produced no deliverable. Preserve any previous
            # implementation rather than overwriting it with a fallback skeleton.
            reasons.append(f"{filename}: {error}")
            fatal = fatal or is_fatal_llm_error(error)
            if fatal:
                break
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        written.append(filename)
        if content.lstrip().startswith("# ⚠️ 功能未完成"):
            skeleton_files.append(filename)
        if called and error is None:
            file_sources[filename] = "llm"
            model_generated.append(filename)
        elif not called and used_model and error is None:
            file_sources[filename] = "llm"
            model_reused.append(filename)
            model = used_model
        elif error:
            file_sources[filename] = "llm" if called else "template"
            reasons.append(f"{filename}: {error}")
            fatal = fatal or is_fatal_llm_error(error)
        else:
            # 没调模型：区分「规则生成的真实实现」和「只有骨架的模板」
            is_skeleton = content.lstrip().startswith("# ⚠️ 功能未完成")
            file_sources[filename] = "template" if is_skeleton else "rule"
        if called:
            model_called = True
            model = used_model
        if fatal:
            break

    order = {"template": 0, "rule": 1, "human": 2, "llm": 3}
    if skeleton_files:
        func_status = "skeleton"
    elif model_generated or model_reused:
        # Generation provenance is not proof that the requirements passed.
        func_status = "unverified"
    source = max(file_sources.values(), key=lambda s: order.get(s, 0)) if file_sources else "none"
    source_label = {"llm": "大模型生成", "rule": "规则生成", "template": "模板骨架", "human": "人工修改", "none": "未生成"}
    if not written:
        func_status = "unknown"
    summary = f"{role} 生成 {len(written)} 个文件：" + ", ".join(written) if written else f"{role} 未生成文件"
    if model_generated:
        summary += f"；模型真实生成 {len(model_generated)} 个：" + ", ".join(model_generated)
    if model_reused:
        summary += f"；复验通过并沿用 {len(model_reused)} 个已有模型产物（本次未调用模型）：" + ", ".join(model_reused)
    summary += f"；来源={source_label.get(source, source)}（" + ", ".join(
        f"{name}:{source_label.get(src, src)}" for name, src in file_sources.items()
    ) + "）"
    if skeleton_files:
        summary += "；⚠️ 存在未实现骨架：" + ", ".join(skeleton_files)
    elif func_status == "unverified":
        summary += "；业务功能待验收"
    if reasons:
        summary += "；生成或校验失败：" + "；".join(reasons[:3])
    elif mode == "live" and not model_called and not model_reused:
        summary += "；模型未返回响应，已用模板"

    return TaskResult(
        task_id=env.task_id,
        status="failed" if reasons or skeleton_files else "done",
        fatal=fatal,
        feedback="；".join(reasons) or ("存在未实现骨架：" + ", ".join(skeleton_files) if skeleton_files else ""),
        outputs=written,
        model_called=model_called,
        model=model,
        mode=mode,
        summary=summary,
        source=source,
        source_detail="；".join(reasons[:5]),
        functional_status=func_status,
        file_sources=file_sources,
    )


@register("dev")
def _dev(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
    return _execute(env, workspace, mode, "dev")


@register("qa")
def _qa(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
    return _execute(env, workspace, mode, "qa")


@register("reviewer")
def _reviewer(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
    return _execute(env, workspace, mode, "reviewer")


# 扩展专职角色：与 dev/qa/reviewer 走同一文件生成流程，模板按产出后缀区分文档 / 代码 / 测试
for _role in ("analyst", "architect", "coder", "test-engineer", "integrator", "delivery"):
    def _make_handler(role: str):
        def _handler(env: TaskEnvelope, workspace: Path, mode: str) -> TaskResult:
            return _execute(env, workspace, mode, role)
        return _handler
    register(_role)(_make_handler(_role))


def dispatch(env: TaskEnvelope, workspace: Path, mode: str = "offline") -> TaskResult:
    """编排器调用的唯一入口：按 role 找 handler。"""
    handler = _REGISTRY.get(env.role)
    if handler is None:
        return TaskResult(
            task_id=env.task_id,
            status="failed",
            summary=f"未注册的角色：{env.role}",
            mode=mode,
        )
    return handler(env, workspace, mode)


def registered_roles() -> list[str]:
    return sorted(_REGISTRY)
