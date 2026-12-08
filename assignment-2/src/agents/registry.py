"""成员 B · 步骤 1：角色执行器注册表。

编排器按 role 分发到这里注册的 handler；handler 接收 TaskEnvelope，
在工作区生成真实文件，回写 TaskResult（含 model_called / mode）。

offline 模式用确定性模板产出，保证没有 key 也能跑通；
live 模式由模型按任务信封真实生成文件内容，调用在事件流留痕。
模型生成失败或校验不通过时回退到模板，保证流程不中断。

B 侧模型配置独立于 A：优先读 LLM_EXEC_API_KEY / LLM_EXEC_BASE_URL /
LLM_EXEC_MODEL，未配置时回退到 LLM_*；两边可以接不同的模型。
"""

from __future__ import annotations

import ast
import json
import os
import sys
from pathlib import Path
from typing import Callable, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contracts import TaskEnvelope, TaskResult  # noqa: E402
from shared.llm import get_client, load_dotenv  # noqa: E402

Handler = Callable[[TaskEnvelope, Path, str], TaskResult]
_REGISTRY: dict[str, Handler] = {}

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

TEST_PY = '''"""todo.py 的自动化测试：覆盖添加、列表、完成、删除。"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("todo.py")
_spec = importlib.util.spec_from_file_location("todo_under_test", MODULE_PATH)
todo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(todo)


class TodoTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        todo.STORE = Path(self._tmp.name) / "todos.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_add_and_list(self) -> None:
        item = todo.add("写报告", "high")
        self.assertEqual(item["title"], "写报告")
        self.assertEqual(item["priority"], "high")
        self.assertEqual(len(todo.list_all()), 1)

    def test_done_and_delete(self) -> None:
        item = todo.add("任务一")
        done = todo.mark_done(item["id"])
        self.assertIsNotNone(done)
        self.assertTrue(done["done"])
        self.assertTrue(todo.delete(item["id"]))
        self.assertEqual(todo.list_all(), [])

    def test_missing_item(self) -> None:
        """完成/删除不存在的 ID：返回空，不抛异常。"""
        self.assertIsNone(todo.mark_done(999))
        self.assertFalse(todo.delete(999))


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


def _is_todo_project(workspace: Path | None, env: TaskEnvelope) -> bool:
    """当前工作区是不是那个待办示例；是才用 todo 专用模板。"""
    if any(Path(name).name.lower() == "todo.py" for name in env.outputs):
        return True
    return bool(workspace and (Path(workspace) / "todo.py").exists())


def _module_of_test(filename: str) -> str:
    stem = Path(filename).stem
    return stem[5:] if stem.lower().startswith("test_") else stem


def _content_for(filename: str, env: TaskEnvelope, workspace: Path | None = None) -> str:
    name = filename.lower()
    is_todo = _is_todo_project(workspace, env)
    if name == "todo.py":
        return TODO_PY
    if name.startswith("test_") and name.endswith(".py"):
        # 待办示例的测试写死了 todo 的接口，只有工作区里真有 todo.py 时才用
        return TEST_PY if is_todo else GENERIC_TEST.format(module=_module_of_test(filename))
    if name == "readme.md":
        if is_todo:
            return README_MD
        return GENERIC_README.format(
            title=env.description[:40] or env.task_id,
            files="\n".join(f"- `{item}`" for item in env.outputs) or "- （待补）",
            entry=f"{_module_of_test(env.outputs[0])}.py" if env.outputs else "main.py",
        )
    return GENERIC_MODULE.format(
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


def _validate_content(
    filename: str, content: str, workspace: Optional[Path] = None, env: Optional[TaskEnvelope] = None
) -> Optional[str]:
    """返回 None 表示通过，否则返回失败原因。"""
    if not content.strip():
        return "内容为空"
    if len(content) > 200_000:
        return "内容超长"
    name = filename.lower()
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
            is_entry = env is None or not env.outputs or Path(env.outputs[0]).name.lower() == name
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
                return f"缺少契约函数 {func}()，已回退模板保证集成可用"
        # 测试文件 import 的本地模块必须在工作区真实存在，否则集成必失败
        if name.startswith("test_") and workspace:
            stems = {p.stem for p in Path(workspace).glob("*.py")} | {Path(filename).stem}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    root = node.module.split(".")[0]
                    if root not in stems and root not in _STDLIB:
                        return f"引用了不存在的本地模块：{node.module}"
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        if root not in stems and root not in _STDLIB:
                            return f"引用了不存在的本地模块：{root}"
    return None


_STDLIB = {
    "os", "sys", "json", "re", "io", "time", "tempfile", "unittest", "pathlib",
    "typing", "datetime", "shutil", "subprocess", "collections", "functools",
    "itertools", "math", "random", "string", "csv", "argparse", "dataclasses",
}


def _build_prompt(filename: str, env: TaskEnvelope, workspace: Optional[Path] = None) -> str:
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
        module = _module_of_test(filename)
        specifics = (
            f"4. 这是测试文件，必须用 import {module} 引用同目录的主模块 {module}.py"
            "（名字以工作区里真实存在的文件为准，不要写不存在的模块名）。\n"
            "5. 用标准库 unittest 写，类名任意但方法名必须以 test_ 开头，"
            "覆盖任务描述里要求的行为，必须能被 unittest discover 发现并通过。\n"
        )
    elif name.endswith(".py"):
        specifics = (
            f"4. 这是可独立运行的 Python 3 模块，文件名就是 {filename}；"
            "必须提供 main(argv=None) -> int 命令行入口，用 argparse 定义参数，"
            "只用标准库，不要依赖第三方包。\n"
            "5. 文件要能被同目录的测试 import，模块级不要有副作用代码（只在 __main__ 里跑 main）。\n"
        )
    else:
        specifics = "4. 这是项目说明文档，用 Markdown 写，包含运行命令与测试命令。\n"

    return (
        f"你是代码生成智能体。请为一个多智能体项目生成单个文件：{filename}。\n\n"
        f"任务编号：{env.task_id}\n"
        f"角色：{env.role}\n"
        f"任务描述：{env.description}\n"
        f"规格引用：{env.spec_ref}\n"
        f"验收标准：{json.dumps(env.acceptance, ensure_ascii=False)}\n"
        f"上游输入：{json.dumps(env.inputs, ensure_ascii=False)}\n"
        f"{peer_note}\n"
        "严格要求：\n"
        "1. 只输出这个文件的完整内容，不要解释、前言或 markdown 代码块标记。\n"
        "2. 从第一行开始就是源码/正文，到文件末尾结束。\n"
        "3. Python 文件必须能被 Python 3 解析，实现任务描述要求的功能。\n"
        + specifics
    )


def _generate_content(
    filename: str, env: TaskEnvelope, mode: str, workspace: Optional[Path] = None
) -> tuple[str, bool, Optional[str], Optional[str]]:
    """返回 (文件内容, 是否真实调用模型, 模型名, 失败原因)。"""
    template = _content_for(filename, env, workspace)
    if mode != "live":
        return template, False, None, None

    try:
        response = _execution_client("live").call(
            _build_prompt(filename, env, workspace),
            system="你是严谨的程序员，只输出文件内容本身，不要输出解释或代码块标记。",
            temperature=0.2,
        )
    except Exception as exc:
        return template, False, None, f"模型调用失败：{exc}"

    if not response.called:
        return template, False, None, None

    content = _strip_code_fence(response.text)
    error = _validate_content(filename, content, workspace, env)
    if error:
        return template, True, response.model, f"模型生成未通过校验（{error}），已回退模板"
    return content, True, response.model, None


def _execute(env: TaskEnvelope, workspace: Path, mode: str, role: str) -> TaskResult:
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    model_generated: list[str] = []
    reasons: list[str] = []
    model_called = False
    model: Optional[str] = None
    filenames = env.outputs or [f"module_{env.task_id.lower()}.py"]

    for filename in filenames:
        content, called, used_model, error = _generate_content(filename, env, mode, workspace)
        target = workspace / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        written.append(filename)
        if called:
            model_called = True
            model = used_model
            if error is None:
                model_generated.append(filename)
        if error:
            reasons.append(f"{filename}: {error}")

    summary = f"{role} 生成 {len(written)} 个文件：" + ", ".join(written)
    if mode == "live":
        if model_generated:
            summary += f"；模型真实生成 {len(model_generated)} 个：" + ", ".join(model_generated)
        if reasons:
            summary += "；" + "；".join(reasons[:3])
        elif not model_called:
            summary += "；模型未返回响应，已用模板"

    return TaskResult(
        task_id=env.task_id,
        status="done",
        outputs=written,
        model_called=model_called,
        model=model,
        mode=mode,
        summary=summary,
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
