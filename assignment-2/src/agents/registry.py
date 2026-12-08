"""成员 B · 步骤 1：角色执行器注册表。

编排器按 role 分发到这里注册的 handler；handler 接收 TaskEnvelope，
在工作区生成真实文件，回写 TaskResult（含 model_called / mode）。

offline 模式用确定性模板产出，保证没有 key 也能跑通；
live 模式额外调一次模型做产出评审，真实调用并在事件流留痕。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Callable, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contracts import TaskEnvelope, TaskResult  # noqa: E402
from shared.llm import get_client  # noqa: E402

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


def _content_for(filename: str, env: TaskEnvelope) -> str:
    name = filename.lower()
    if name.startswith("test_") and name.endswith(".py"):
        return TEST_PY
    if name == "todo.py":
        return TODO_PY
    if name == "readme.md":
        return README_MD
    return (
        '"""由智能体生成的模块。"""\n\n'
        f"TASK_ID = {json.dumps(env.task_id)}\n"
        f"ROLE = {json.dumps(env.role)}\n"
        f"SPEC_REF = {json.dumps(env.spec_ref)}\n\n"
        "def run():\n"
        f"    return {json.dumps(env.description)}\n"
    )


def _execute(env: TaskEnvelope, workspace: Path, mode: str, role: str) -> TaskResult:
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    filenames = env.outputs or [f"module_{env.task_id.lower()}.py"]

    for filename in filenames:
        target = workspace / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_content_for(filename, env), encoding="utf-8")
        written.append(filename)

    summary = f"{role} 生成 {len(written)} 个文件：" + ", ".join(written)
    model_called = False
    model: Optional[str] = None

    if mode == "live":
        try:
            response = get_client("live").call(
                f"请用一句话说明这个任务产出的用途：{env.description}",
                system="你是代码评审助手，回答不超过 80 字。",
            )
            model_called = response.called
            model = response.model
            if response.called:
                summary += f"；模型评审：{response.text[:120]}"
        except Exception as exc:  # 模型失败不影响已生成的确定性产出
            summary += f"；模型评审失败（已用模板产出）：{exc}"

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
