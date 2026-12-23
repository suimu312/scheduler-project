"""成员 B · P3：可执行验证的统一超时与临时目录隔离。

问题背景：通用验证契约会真跑未知业务的入口脚本，若直接在原产物目录执行，
入口可能写文件、改数据、留下副作用，污染交付产物；各处 ``subprocess.run``
的超时也各自为政（30/60/120 秒不一）。本模块收敛为单一策略：

- 统一默认超时（可用常量或参数覆盖，上限封顶，防止恶意/死循环入口拖垮流程）；
- 每次执行把产物复制到临时目录的副本里跑，原目录零写入；
- 用 copytree 的 ignore 跳过缓存与版本控制目录；
- 返回带 ``sandbox`` 元数据的结果，证据里如实标注是否在隔离环境执行。

原则：这是工程验证的护栏，不改变判定口径；调用方拿到的 exit_code / stdout
语义与原地执行一致，只是副作用被关在临时目录里。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Optional

DEFAULT_TIMEOUT = 30       # 单次入口执行默认超时
MAX_TIMEOUT = 120          # 超时上限，防止调用方传入过大值
IGNORE_NAMES = {"__pycache__", ".git", ".venv", "node_modules", "*.pyc"}


def _ignore(_dir: Any, names: list[str]) -> set[str]:
    """copytree 的 ignore 回调：跳过缓存/版本控制/依赖目录。"""
    return {n for n in names if n in IGNORE_NAMES}


def run_isolated(
    project_dir: Path,
    argv_builder: Callable[[Path], list[str]],
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """在临时目录副本里执行一次命令，返回与原执行同构的结果 + 隔离元数据。

    ``argv_builder`` 接收副本目录，返回完整 argv（调用方需把脚本路径指向副本）。
    """
    project_dir = Path(project_dir)
    timeout = max(1, min(int(timeout), MAX_TIMEOUT))
    with tempfile.TemporaryDirectory(prefix="a2-sandbox-") as tmp:
        sandbox_root = Path(tmp)
        target = sandbox_root / "project"
        shutil.copytree(project_dir, target, ignore=_ignore)
        cmd = argv_builder(target)
        try:
            proc = subprocess.run(
                cmd, cwd=str(target), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
            )
            result = {
                "cmd": " ".join(cmd), "exit_code": proc.returncode,
                "stdout": proc.stdout[-1500:], "stderr": proc.stderr[-1500:],
            }
        except subprocess.TimeoutExpired:
            result = {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "",
                      "stderr": f"隔离执行超时（>{timeout}s）"}
        except OSError as exc:
            result = {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "",
                      "stderr": str(exc)}
        result["sandbox"] = {"isolated": True, "timeout_s": timeout,
                              "original_dir": str(project_dir)}
        return result


def run_in_temp_copy(
    project_dir: Path,
    entry_rel: str,
    args: Optional[list[str]] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """便捷封装：在隔离副本里跑 ``<entry> <args>``。"""
    args = list(args or [])
    return run_isolated(
        project_dir,
        lambda copy: [sys.executable, str(copy / entry_rel), *args],
        timeout=timeout,
    )
