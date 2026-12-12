"""The delivery runtime supported by the local execution and verification chain.

This module only describes interfaces and checks declared requirements. It does
not implement generated applications or treat a supported runtime as acceptance.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any, Iterable

_APPENDIX = "【人工确认优先规则】"
_RUNTIME_KEYS = {
    "language", "runtime", "framework", "stack", "tech_stack", "technology_stack",
    "implementation_language", "programming_language", "技术栈", "编程语言", "运行时",
}
_UNSUPPORTED = re.compile(
    r"\b(?:javascript|typescript|node(?:\.js)?|react|vue(?:\.js)?|angular|electron|"
    r"java|go|golang|rust|kotlin|swift|flutter|ruby|php|scala|haskell|clojure|"
    r"django|flask|fastapi|pytest)\b|C\+\+|C#|\.NET",
    re.IGNORECASE,
)
_UNSUPPORTED_SOURCE_EXTENSIONS = {
    "js", "mjs", "cjs", "ts", "tsx", "jsx", "html", "css", "vue", "svelte",
    "java", "go", "rs", "c", "h", "cpp", "cc", "cxx", "hpp", "cs", "kt",
    "kts", "swift", "m", "mm", "rb", "php", "ps1", "sh", "bash", "bat",
    "cmd", "dart", "ex", "exs", "fs", "fsx", "hs", "clj", "cljs", "lua",
    "pl", "r", "scala", "groovy", "vb", "vbs", "pyx", "ipynb",
}
_SOURCE = re.compile(
    r"[\w./\\-]+\.(?:" + "|".join(sorted(_UNSUPPORTED_SOURCE_EXTENSIONS, key=len, reverse=True))
    + r")\b", re.I,
)
_CLAUSE_SEPARATOR = re.compile(r"[\n。；;，,]|但(?:是)?|然而|\bbut\b|\bhowever\b", re.I)
_NEGATION = re.compile(r"(?:不(?:得|要|需|使用|采用|引入|依赖)|禁止|无需|without|no\s+)", re.I)


def _strings(value: Any, path: tuple[str, ...] = ()) -> Iterable[tuple[tuple[str, ...], str]]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(item, (*path, str(key).lower()))
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item, path)
    elif isinstance(value, str):
        yield path, value


def local_task_list(spec: dict[str, Any]) -> bool:
    """Match the richer local list specification, without hijacking todo samples."""
    text = "\n".join(
        str(value).split(_APPENDIX, 1)[0]
        for key in ("title", "goal", "requirements")
        for value in (spec.get(key) if isinstance(spec.get(key), list) else [spec.get(key, "")])
    )
    return all(word in text for word in ("任务清单", "仅看未完成", "删除", "本地"))


def runtime_errors(spec: dict[str, Any]) -> list[str]:
    """Reject explicitly required unsupported stacks before spending model calls.

    A flexible 'local executable or local single page app' requirement permits the
    Python CLI. A required source filename or explicit language is a real runtime
    requirement and must not be silently translated to another language.
    """
    found: set[str] = set()
    for path, value in _strings(spec):
        explicit_field = any(key in _RUNTIME_KEYS for key in path)
        if explicit_field and value.strip() and not _UNSUPPORTED.search(value):
            allowed = re.search(
                r"python(?:\s*3)?|标准库|standard.?library|stdlib|unittest|argparse|"
                r"json|\bcli\b|命令行|本地|离线|\b(?:none|null|windows|linux|macos)\b|^无$",
                value, re.I,
            )
            if not allowed:
                found.add(value.strip())
        for sentence in _CLAUSE_SEPARATOR.split(value):
            matches = list(_UNSUPPORTED.finditer(sentence))
            files = list(_SOURCE.finditer(sentence))
            if not matches and not files:
                continue
            # Constraints that explicitly rule out another runtime are compatible.
            if _NEGATION.search(sentence) and not explicit_field:
                continue
            # Alternatives which include Python can be fulfilled by this engine.
            if re.search(r"\bpython\b", sentence, re.I) and re.search(r"或|可选|任选|\bor\b", sentence, re.I):
                continue
            required = explicit_field or bool(files) or bool(re.search(
                r"必须|要求|采用|使用|基于|实现|编写|开发|选择|\b(?:must|require|use|implement)\b", sentence, re.I,
            ))
            if required:
                found.update(match.group(0) for match in matches + files)
    if not found:
        return []
    return [
        "unsupported runtime：规格明确要求 " + ", ".join(sorted(found))
        + "；当前执行与复验仅支持 Python 3 标准库本地 CLI 和 unittest。"
        "请调整规格或先实现对应运行时，不能生成后再当作 Python 项目验收。"
    ]


def ensure_supported_runtime(spec: dict[str, Any]) -> None:
    errors = runtime_errors(spec)
    if errors:
        raise ValueError("任务规划前运行时校验未通过：\n- " + "\n- ".join(errors))


def output_runtime_errors(outputs: Iterable[str]) -> list[str]:
    # Inspect the final extension directly: source paths can contain spaces or
    # punctuation which the free-text filename scanner deliberately omits.
    unsupported = sorted({str(name) for name in outputs
                          if PurePosixPath(str(name).replace("\\", "/")).suffix.lower().lstrip(".")
                          in _UNSUPPORTED_SOURCE_EXTENSIONS})
    if not unsupported:
        return []
    return ["unsupported runtime：候选计划产出 " + ", ".join(unsupported)
            + "；源码必须为 Python 3 标准库 .py，测试必须为 unittest 的 test_*.py。"]


def contract_prompt(spec: dict[str, Any]) -> str:
    prompt = """【执行与交付运行时契约】
当前执行器仅支持 Python 3 标准库、本地命令行程序和 unittest；源码产出使用 .py，自动化测试使用 test_*.py，说明使用 README.md。不能自行选择 JavaScript/TypeScript/Node/浏览器框架或第三方 Python 依赖。规格可选本地可执行程序或单页应用时，选本地 Python CLI。保留内置 todo.py、wordcount.py 规格已明确约定的文件名与接口。
源文件导入必须无交互、无写盘副作用；用 if __name__ == '__main__' 保护入口。main(argv=None) 返回退出码，--help 不能等待输入。数据路径必须能显式指定，测试使用临时目录。执行 python -m unittest discover -p test_*.py 时应发现并执行真实业务断言，不能只有 import、占位或无条件成功断言。
测试必须验证原规格规定的行为，不得自造未约定的文件命名、目录、文件数量或提示文案要求。允许并要求纠正这类错误假设，但必须替换成等效或更强的真实业务验证；禁止删除用例、跳过失败或放宽规格要求。
一个文件只有一个产出任务。各业务模块公开 API 与数据字段先统一，集成任务只能调用依赖产物实际存在的函数和字段，不得猜测。程序可运行与业务验收通过分别判断；不匹配的业务不能声称验收通过。"""
    if local_task_list(spec):
        prompt += """
【本地学习任务清单的外部 CLI 契约】
选择本地可执行 CLI 形态，最终入口 app.py，须由独立的最终集成任务唯一产出；该任务依赖全部业务开发模块。测试依赖入口集成，README 依赖集成和测试，不得让添加交互任务提前独占 app.py。
命令格式：python app.py --data-file PATH --json COMMAND；COMMAND 为 add NAME / list [--all] / toggle ID / delete ID [--confirm] / stats。--data-file 与 --json 是全局参数，置于子命令前。
--json 模式 stdout 必须且只能输出一个 JSON 对象，不得混入提示或交互输入。每次命令均返回 {"ok": bool, "tasks": [{"id": int, "name": str, "done": bool}], "stats": {"total": int, "undone": int}, "message": str}，可增加 error/warning 等字段；错误、警告、取消时 message 必须是非空文本。ID 必须为唯一正整数并持久化，重启后稳定。
add/toggle/delete 的 tasks 返回变更后的全部任务；list 默认只返回未完成任务，list --all 返回全部；stats 的 tasks 返回全部。stats 始终按全部任务计算，total 为总数、undone 为未完成数，不能随筛选改变。toggle 必须支持完成与取消完成双向切换。新增任务按创建顺序追加，名称去除首尾空白，空白名称或超过 100 字符时拒绝且不得写盘。
delete ID 无 --confirm 时返回 ok=false、明确确认/取消 message 且保持 tasks/stats 与数据原样，不得删除、写盘或阻塞输入；只有 delete ID --confirm 才执行删除。未知 ID 返回 ok=false 及明确错误，数据不变。成功命令退出码 0，业务变更失败退出非 0；无确认删除允许退出 0 或非 0，两者均合法，测试必须检查拒绝结果和数据不变，不能固定要求取消时退出 0。
PATH 缺失时以空集合运行；内容损坏/读取失败时 list 仍返回 JSON，ok=false、message 非空、tasks=[]、stats={"total": 0, "undone": 0}，可非 0 退出但不得阻塞，保留原文件字节；损坏时通过标准库 shutil.copyfile 或 shutil.copy2 实际复制到独立且不覆盖已有备份的路径，备份失败仍提示并启动，禁止写入原路径。
备份文件的目录、前缀、后缀及精确数量不是外部契约，允许放在子目录。测试应递归检查真实备份文件字节与损坏原文件一致，并检查原文件保留、已有备份未被覆盖；不得猜测 tasks.json.corrupt.*、*.bak 等命名或固定要求只生成一份。同一损坏内容可以复用已有相同备份；不同损坏内容必须保留各自备份。不能为了匹配测试自造的命名去修改正确的生产备份逻辑。
所有变更都用临时文件 + os.replace 原子替换；写入失败必须 ok=false、非 0 退出并保留变更前 tasks/stats 与原文件，添加/切换/删除都需覆盖。进程重启读取同一 PATH 后任务、ID、完成状态与顺序完整还原。"""
    return prompt
