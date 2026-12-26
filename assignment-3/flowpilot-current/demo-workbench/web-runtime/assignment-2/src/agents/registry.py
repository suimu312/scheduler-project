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
from shared.llm import get_client, load_dotenv  # noqa: E402
from runtime_env import program_env
import acceptance  # noqa: E402
import web_render  # noqa: E402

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
        return acceptance.SKELETON_NOTICE + GENERIC_TEST.format(module=_module_of_test(filename))
    if name == "readme.md":
        spec = acceptance.load_spec(workspace)
        if spec.get("product_kind") == "web":
            return (f"# {spec['title']}\n\n{spec['goal']}\n\n## 使用方式\n\n"
                    "将 index.html、styles.css 和 app.js 保存在同一目录，双击 index.html 在电脑浏览器中使用。\n"
                    "\n## 测试\n\n在项目目录运行 python -m unittest discover，测试脚本只用于检查网页。\n")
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


def _role_model_key(role: str) -> str:
    """role → 环境变量后缀：test-engineer -> TEST_ENGINEER。"""
    return re.sub(r"[^A-Z0-9]", "_", str(role).upper()).strip("_")


def _execution_client(mode: str = "live", role: str | None = None):
    """B 侧专用模型客户端：LLM_EXEC_* 优先，未配置时回退到 LLM_*。

    P1-4 角色分层选模：若配置了 LLM_EXEC_MODEL_<ROLE>（如
    LLM_EXEC_MODEL_CODER=qwen-plus、LLM_EXEC_MODEL_ANALYST=qwen-flash），
    该角色用专用模型；密钥/base_url 仍走 B 侧统一配置，避免重复填 key。
    未配置时行为与原来完全一致，保证向后兼容与离线降级。
    """
    load_dotenv()  # 先加载仓库根 .env，否则下面的 getenv 读不到 B 侧配置
    model = os.getenv("LLM_EXEC_MODEL") or None
    if role:
        role_model = os.getenv(f"LLM_EXEC_MODEL_{_role_model_key(role)}")
        if role_model and role_model.strip():
            model = role_model.strip()
    return get_client(
        mode,
        api_key=os.getenv("LLM_EXEC_API_KEY") or None,
        base_url=os.getenv("LLM_EXEC_BASE_URL") or None,
        model=model,
        # 网页三件套一次要生成上千行 HTML/CSS/JS，60s 默认超时容易在
        # 并行波次里误杀；放宽到 180s（仍可用 LLM_TIMEOUT_S 覆盖）。
        timeout=float(os.getenv("LLM_TIMEOUT_S") or 180),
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


def _behavior_probe(filename: str, content: str, workspace: Optional[Path] = None) -> Optional[str]:
    """在临时目录真实调用契约函数；返回 None 表示行为正确。"""
    probe = BEHAVIOR_PROBES.get(filename.lower())
    if not probe:
        return None
    import shutil
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory(prefix="a2-probe-") as tmp:
        tmp_path = Path(tmp)
        target = tmp_path / filename
        target.write_text(content, encoding="utf-8", newline="")
        # 生成物可能 import 同目录的辅助模块，一起带过去
        if workspace and Path(workspace).exists():
            for item in Path(workspace).glob("*.py"):
                if item.name == filename:
                    continue
                shutil.copy2(item, tmp_path / item.name)
        probe_env = {**program_env(), "PYTHONIOENCODING": "utf-8"}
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


def _test_file_probe(filename: str, content: str, workspace: Optional[Path] = None) -> Optional[str]:
    """生成的测试文件必须在当前工作区真跑一遍；跑不通说明它引用了不存在的接口。"""
    if not filename.lower().startswith("test_") or not filename.lower().endswith(".py"):
        return None
    import shutil
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory(prefix="a2-testprobe-") as tmp:
        tmp_path = Path(tmp)
        if workspace and Path(workspace).exists():
            for item in Path(workspace).iterdir():
                if item.is_file() and item.name != filename and item.suffix in {".py", ".html", ".css", ".js"}:
                    shutil.copy2(item, tmp_path / item.name)
        (tmp_path / filename).write_text(content, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", Path(filename).stem],
                env=program_env(),
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                timeout=180,
            )
        except subprocess.TimeoutExpired:
            return "测试执行超时（180s）"
        if proc.returncode == 0:
            return None
        lines = ((proc.stderr or "") + (proc.stdout or "")).strip().splitlines()
        return "测试跑不通：" + (" / ".join(lines[-4:])[:400] if lines else f"退出码 {proc.returncode}")


def _probe_content(filename: str, content: str, workspace: Optional[Path] = None) -> Optional[str]:
    """当前文件需要通过的运行时检查（代码看行为，测试看能否真跑）。"""
    return _behavior_probe(filename, content, workspace) or _test_file_probe(
        filename, content, workspace
    )



# 作业 1 固定样式契约（assets/design-system.css，玻璃拟态 glassmorphism-v1）。
# CSS 本身不由模型自由发挥，确定性取自 web_render.STYLES_CSS（与该资产逐字一致）；
# HTML 必须使用这套契约的类名体系，测试仍保持通用质量断言、不锁样式。
DESIGN_SYSTEM_CSS = web_render.STYLES_CSS
DESIGN_SYSTEM_CORE = ("app", "sidebar", "topbar", "content")
DESIGN_SYSTEM_COMPONENTS = (
    "stats", "stat", "board-head", "board", "column", "card", "btn", "btn-primary",
    "badge", "field", "list", "row", "empty", "toast", "editor", "icon-btn", "nav", "nav-item",
)


def _design_system_class_hits(html: str) -> set[str]:
    """返回 HTML 命中的作业 1 固定样式契约类名。"""
    classes: set[str] = set()
    for raw in re.findall(r"class=[\"']([^\"']+)[\"']", html or ""):
        classes.update(raw.split())
    return classes & (set(DESIGN_SYSTEM_CORE) | set(DESIGN_SYSTEM_COMPONENTS))


def _web_dom_mismatch(
    workspace: Path, html: Optional[str] = None, js: Optional[str] = None
) -> list[str]:
    """检查网页 JS 引用的 DOM id 是否都在 index.html 中存在（与集成接口检查同口径）。"""
    html_path = workspace / "index.html"
    js_path = workspace / "app.js"
    html_text = html if html is not None else (
        html_path.read_text(encoding="utf-8", errors="replace") if html_path.exists() else None
    )
    js_text = js if js is not None else (
        js_path.read_text(encoding="utf-8", errors="replace") if js_path.exists() else None
    )
    if html_text is None or js_text is None:
        return []
    html_ids = set(re.findall(r"\bid=[\"']([^\"']+)[\"']", html_text))
    js_ids = set(re.findall(r"getElementById\(['\"]([^'\"]+)", js_text))
    js_ids |= set(re.findall(r"\$\(['\"]#([A-Za-z][\w-]*)['\"]\)", js_text))
    js_ids |= set(re.findall(r"querySelector\(['\"]#([A-Za-z][\w-]*)['\"]\)", js_text))
    return sorted(js_ids - html_ids)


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
    # Cross-file DOM consistency is checked by the integrator against the
    # complete current project, including browser-created elements. An HTML
    # task must not be forced to implement IDs from an older downstream JS file.
    if name in {"index.html", "app.js"} and workspace:
        # 半成品占位文案会直接导致 R3/R5/R6/R7 验收落空，必须在生成阶段挡住并回喂重生成
        if acceptance.detect_kind(acceptance.load_spec(workspace)) == "web":
            placeholders = [
                word for word in ("待生成", "待补充", "暂未实现", "规划框架", "未获取实时预报")
                if word in content
            ]
            if placeholders:
                return "网页含占位/半成品文案：" + "、".join(placeholders) + "；请按规格补齐真实内容"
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
        # 有 main() 但没被调用，命令行跑起来什么都不会发生（退出码还是 0，很容易漏）
        if (
            "def main" in content
            and "__main__" not in content
            and not name.startswith("test_")
        ):
            return "缺少 if __name__ == \"__main__\" 调用入口，命令行执行不会生效"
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


# 用解释器自带的标准库清单，避免白名单漏掉 html / urllib / textwrap 等模块
# 把模型生成的好测试误判成「引用了不存在的本地模块」而回退成骨架。
_STDLIB = set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}


def _spec_context(workspace: Optional[Path] = None, limit: int | None = None) -> str:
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
    web_app = spec.get("web_app")
    if isinstance(web_app, dict) and web_app.get("name"):
        lines.append(f"- 应用名（网页 title / 主标题必须包含）：{web_app['name']}")
    if requirements:
        lines.append("- 需求清单：")
        lines.extend(f"  {item}" for item in requirements)
    acceptance = [str(item) for item in (spec.get("acceptance") or [])][:limit]
    if acceptance:
        lines.append("- 验收标准清单（测试文件必须逐条覆盖，不能只覆盖任务信封里的一条）：")
        lines.extend(f"  {item}" for item in acceptance)
    if isinstance(spec.get("web_app"), dict):
        lines.append("- 网页业务配置：" + json.dumps(spec["web_app"], ensure_ascii=False))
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
    is_web = bool(workspace and acceptance.detect_kind(acceptance.load_spec(workspace)) == "web")
    if is_web and workspace and name in {"app.js", "styles.css"} and (workspace / "index.html").is_file():
        peer_note += (
            "\n以下为实际生成的 HTML，优先于示例接口。复用已有的 id、字段和容器，"
            "不得凭空假设设备选择器等业务接口名称。动态创建的元素必须先挂载再访问。\n"
            + (workspace / "index.html").read_text(encoding="utf-8") + "\n"
        )
    if is_web and name in {"index.html", "styles.css", "app.js"}:
        contract = acceptance.load_spec(workspace).get("frontend_contract") or {}
        style_note = (
            "本次规格明确提供前端样式契约，styles.css 将保留基础资产并追加业务样式；按契约使用组件与 token，"
            "生成 styles.css 时只输出追加的业务 CSS，必须匹配实际 HTML 的布局和组件类名，"
            "覆盖侧栏、内容区、卡片、表单、弹窗和响应式布局，不能只重复基础 token。"
            "但实体、导航、表单、数据和业务流程必须来自当前规格，不能用通用任务看板代替。"
            if contract else "视觉布局与样式按当前设计规格生成，不强制采用固定网页模板或 TaskFlow 结构。"
        )
        specifics = (
            "4. 生成可直接打开的单页网页，引用同目录 styles.css 和 app.js；不加载外部依赖。"
            + style_note +
            "HTML 必须有真实业务内容；脚本实现事件处理与本地数据持久化。"
            "只实现本轮规格列出的业务，不加入其他项目的旅行、天气、住宿等无关功能。\n"
            "5. 每条 R 编号需求与验收条件都必须有对应的真实业务流程；禁止用占位文案、"
            "静态展示或通用待办模板冒充实现。跨实体关联、校验、状态转换与持久化必须实际工作。\n"
        )
    elif is_web and name.startswith("test_") and name.endswith(".py"):
        specifics = (
            "4. 使用标准库 unittest 测试当前网页与实际文件，不导入不存在的 Python 业务模块。"
            "逐条覆盖本次规格的 R 编号和验收条件，方法名带编号（例如 test_r1_business_flow），"
            "为方法写清楚中文说明。不得假定固定 CSS 类名、模板 DOM 或其他业务的关键词。\n"
            "5. 区分静态资源检查与行为测试。只检查文案或文件存在不能声称已验证复杂交互；"
            "需要行为验证时提供可执行方法和真实结果，未覆盖的验收条件保留缺证据。\n"
        )
    elif name == "todo.py":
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
        specifics = _doc_guidance(env.role, filename)

    return (
        f"你是代码生成智能体。请为一个多智能体项目生成单个文件：{filename}。\n"
        f"{_spec_context(workspace)}\n"
        f"任务编号：{env.task_id}\n"
        f"角色：{env.role}\n"
        f"任务描述：{env.description}\n"
        f"任务子步骤：{json.dumps(env.subtasks, ensure_ascii=False)}\n"
        f"规格引用：{env.spec_ref}\n"
        f"验收标准：{json.dumps(env.acceptance, ensure_ascii=False)}\n"
        f"上游输入：{json.dumps(env.inputs, ensure_ascii=False)}\n"
        f"{peer_note}\n"
        "严格要求：\n"
        "1. 只输出这个文件的完整内容，不要解释、前言或 markdown 代码块标记。\n"
        "2. 从第一行开始就是源码/正文，到文件末尾结束。\n"
        "3. Python 文件必须能被 Python 3 解析，实现任务描述要求的功能。\n"
        + ("交付形式固定为电脑浏览器中的单页网页。唯一入口 index.html，样式 styles.css，交互 app.js。"
           "所有业务功能留在同一页，不生成命令行应用、其他页面或独立后端。Python 仅用于测试。"
           "文档注明双击 index.html 的使用方式。\n" if is_web else "")
        + specifics
    )


class LiveGenerationError(RuntimeError):
    def __init__(self, message, *, called=False, model=None, fatal=False):
        super().__init__(message)
        self.called, self.model, self.fatal = called, model, fatal


def generation_failure(env, error, written=()):
    return TaskResult(task_id=env.task_id, status="failed", outputs=list(written),
                      mode="live", source="llm" if error.called else "none",
                      model_called=error.called, model=error.model, fatal=error.fatal,
                      summary=str(error), source_detail=str(error), functional_status="failed")


def _generate_content(filename, env, mode, workspace=None):
    """Offline examples stay available; a failed live call never substitutes a business shell."""
    is_web = bool(workspace and acceptance.detect_kind(acceptance.load_spec(workspace)) == "web")
    selected = acceptance.load_spec(workspace) if is_web else {}
    base_css = ""
    if is_web and filename.lower() == "styles.css" and selected.get("frontend_contract"):
        import hashlib
        css = selected.get("frontend_css")
        expected = selected["frontend_contract"].get("asset_sha256")
        if not css or hashlib.sha256(css.encode("utf-8")).hexdigest() != expected:
            raise LiveGenerationError("本次前端样式资产缺失或指纹不一致，已停止生成", fatal=True)
        if mode != "live":
            return css, False, None, None
        base_css = css
    if mode != "live":
        return _content_for(filename, env, workspace), False, None, None

    if is_web and not selected.get("execution_plan") and env.inputs.get("browser_modules"):
        import web_modules
        client = _execution_client("live", role=env.role)
        try:
            previous = web_modules.repair_source(workspace, selected)
            if previous and filename in ("architecture.md", "styles.css"):
                return (previous/filename).read_bytes().decode("utf-8"), False, None, None
            if filename == "architecture.md":
                return web_modules.contract(client, selected), True, client.model, None
            if filename in ("index.html", "app.js", "test_web.py"):
                plan = json.loads((workspace / "architecture.md").read_text(encoding="utf-8"))
                if filename == "index.html":
                    return web_modules.shell(plan), False, None, None
                if filename == "test_web.py":
                    return web_modules.asset_tests(plan), False, None, None
                script = web_modules.bundle(client, selected, plan, workspace)
                error = _validate_content(filename, script, workspace, env)
                if error:
                    raise ValueError(error)
                called = not previous or not json.loads(
                    (workspace.parent/"browser-generation-0.json").read_bytes())["passed"]
                return script, called, client.model if called else None, None
        except Exception as exc:
            raise LiveGenerationError(f"{filename}: {exc}", called=filename in ("architecture.md", "app.js"),
                                      model=client.model) from exc

    response = None
    for attempt in range(2):
        try:
            response = _execution_client("live", role=env.role).call(
                _build_prompt(filename, env, workspace) + (
                    "栏目动态渲染在main中，保留.flow-shell左侧栏和.flow-workspace右内容结构；样式覆盖header/nav/nav button.active/main/.grid/.card/"
                    ".actions/.primary/.muted/#notice、表单和表格。避免任何横向溢出，手机端可横滑表格。"
                    if filename == "styles.css" else ""),
                system="你是严谨的程序员，只输出文件内容本身，不要输出解释或代码块标记。",
                temperature=0.2)
            break
        except Exception as exc:
            message = f"{filename} 在线请求失败：{exc}；未替换为模板"
            limited = bool(re.search(r"HTTP (?:401|403|429|504)|额度用尽|quota|usage limit|本机 Codex 调用超时", str(exc), re.I))
            if limited or attempt == 1:
                raise LiveGenerationError(message, fatal=limited) from exc
    if response is None or not response.called:
        raise LiveGenerationError(f"{filename} 未执行真实在线生成，已停止；未替换为模板", fatal=True)
    content = _strip_code_fence(response.text)
    if base_css and not content.startswith(base_css):
        content = base_css + "\n/* Generated business layout extension */\n" + content
    error = _validate_content(filename, content, workspace, env)
    if error is None:
        error = _probe_content(filename, content, workspace)
    if error:
        fixed = _regenerate_with_feedback(filename, env, workspace, content, error)
        if fixed is not None:
            if base_css and not fixed.startswith(base_css):
                fixed = base_css + "\n/* Generated business layout extension */\n" + fixed
            if filename.lower() == "styles.css":
                import web_modules
                fixed = web_modules.ensure_responsive_guard(fixed)
            return fixed, True, response.model, None
        if workspace:
            candidate = Path(workspace).parent / "generation-candidates" / env.task_id / Path(filename).name
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_text(content, encoding="utf-8", newline="")
        raise LiveGenerationError(f"{filename} 生成内容未通过校验：{error}；候选保留供审核，未替换为模板",
                                  called=True, model=response.model)
    if filename.lower() == "styles.css" and is_web:
        import web_modules
        content = web_modules.ensure_responsive_guard(content)
    return content, True, response.model, None


def _regenerate_with_feedback(
    filename: str,
    env: TaskEnvelope,
    workspace: Optional[Path],
    previous: str,
    error: str,
) -> Optional[str]:
    """把校验/探针失败原因回灌给模型，让它自己修一次；修好返回新内容，否则 None。"""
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
    elif filename.lower().startswith("test_"):
        is_web = bool(workspace and acceptance.detect_kind(acceptance.load_spec(workspace)) == "web")
        if is_web:
            contract_hint = (
                "\n\n这是网页产物验收测试，只断言通用网页质量（HTML 骨架、本地资源存在、"
                "CSS 规则、JS 事件绑定与数据读写、业务文案来自规格），不要断言任何具体 CSS 变量、"
                "颜色、类名、图标库、主题标记或固定模板 DOM 结构，也不要导入 Python 业务模块。"
            )
        else:
            contract_hint = (
                "\n\n测试只能调用被测模块里真实存在的函数：add(title, priority='normal')、"
                "list_all()、mark_done(item_id)、delete(item_id)，不要自造 clear_todos 之类的辅助函数；"
                "每个用例开始前用唯一标题或临时工作目录隔离数据，避免用例之间互相干扰。"
            )
    prompt = (
        _build_prompt(filename, env, workspace)
        + contract_hint
        + "\n\n上一版实现没有通过程序化校验，问题如下：\n"
        + error
        + "\n\n上一版内容：\n```\n"
        + previous[:6000]
        + "\n```\n\n请修正上述问题，只输出修正后的完整文件内容，不要解释、不要代码块标记。"
    )
    try:
        response = _execution_client("live", role=env.role).call(
            prompt,
            system="你是严谨的程序员，只输出文件内容本身，不要输出解释或代码块标记。",
            temperature=0.1,
        )
    except Exception:  # noqa: BLE001 - 主调用方保留失败，不把模板当成在线结果
        return None
    if not response.called:
        return None
    candidate = _strip_code_fence(response.text)
    if _validate_content(filename, candidate, workspace, env):
        return None
    if _probe_content(filename, candidate, workspace):
        return None
    return candidate


def _execute(env: TaskEnvelope, workspace: Path, mode: str, role: str) -> TaskResult:
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    model_generated: list[str] = []
    reasons: list[str] = []
    file_sources: dict[str, str] = {}
    model_called = False
    model: Optional[str] = None
    filenames = env.outputs or [f"module_{env.task_id.lower()}.py"]
    spec = acceptance.load_spec(workspace)
    func_status = acceptance.functional_status(spec)

    for filename in filenames:
        try:
            content, called, used_model, error = _generate_content(filename, env, mode, workspace)
        except LiveGenerationError as error:
            return generation_failure(env, error, written)
        target = workspace / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="")
        written.append(filename)
        if called and error is None:
            file_sources[filename] = "llm"
            model_generated.append(filename)
        elif error:
            file_sources[filename] = "template"
            reasons.append(f"{filename}: {error}")
        else:
            # 没调模型：区分「规则生成的真实实现」和「只有骨架的模板」
            is_skeleton = content.lstrip().startswith("# ⚠️ 功能未完成")
            file_sources[filename] = "template" if is_skeleton else "rule"
        if called:
            model_called = True
            model = used_model

    # The integration stage owns cross-file validation. Never rewrite peers
    # into a generic template when a single task fails or a dependency changes.
    order = {"template": 0, "rule": 1, "human": 2, "llm": 3}
    source = max(file_sources.values(), key=lambda s: order.get(s, 0)) if file_sources else "template"
    source_label = {"llm": "大模型生成", "rule": "规则生成", "template": "模板骨架", "human": "人工修改"}
    summary = f"{role} 生成 {len(written)} 个文件：" + ", ".join(written)
    if model_generated:
        summary += f"；模型真实生成 {len(model_generated)} 个：" + ", ".join(model_generated)
    summary += f"；来源={source_label.get(source, source)}（" + ", ".join(
        f"{name}:{source_label.get(src, src)}" for name, src in file_sources.items()
    ) + "）"
    if func_status == "skeleton":
        summary += "；⚠️ 功能未完成：规格业务无法识别，离线只产出骨架"
    if reasons:
        summary += "；回退原因：" + "；".join(reasons[:3])
    elif mode == "live" and not model_called:
        summary += "；模型未返回响应，已用模板"

    return TaskResult(
        task_id=env.task_id,
        status="done",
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
