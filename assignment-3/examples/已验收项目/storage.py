"""本地存储模块：负责从单一 JSON 文件读取/写入任务集合。

读取时区分三种结果：
- 文件缺失：返回空列表，不创建文件、不报错。
- 内容损坏：返回损坏标记，并尝试复制原文件到独立备份路径（不覆盖已有备份）。
- 正常读取：返回任务列表。

写入采用「写临时文件 -> os.replace 重命名覆盖目标文件」的原子替换策略。
写失败时抛出异常，不产生部分写入。
"""

import json
import os
import shutil
import tempfile
from typing import Any, Dict, List, Optional, Tuple, Union

# 任务名称长度上限，供交互层统一引用
MAX_NAME_LENGTH = 100

# 数据文件损坏时的返回标记
CORRUPT = "corrupt"


def load_tasks(path: str) -> Tuple[Union[List[Dict[str, Any]], str], Optional[str]]:
    """从指定路径读取任务列表。

    返回值约定：
    - 文件缺失：返回 ([], None)，不创建文件、不报错。
    - 内容损坏：返回 (CORRUPT, message)，其中 message 为面向用户的提示文本，
      同时尝试将原文件备份到独立路径；备份失败时 message 会包含备份失败提示。
    - 正常读取：返回 (tasks, None)，tasks 为任务字典列表。

    tasks 中每个任务为 dict，字段：
        id: int  唯一正整数，持久化，重启后稳定
        name: str  任务名称（去除首尾空白后）
        done: bool  完成状态
    """
    if not os.path.exists(path):
        return [], None

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
        # 内容损坏或读取失败：尝试备份原文件，不覆盖原路径
        message = f"数据文件损坏或读取失败：{exc}。原文件已保留，未做覆盖。"
        backup_msg = _backup_corrupt_file(path)
        if backup_msg:
            message += " " + backup_msg
        return CORRUPT, message

    # 校验顶层结构必须为列表
    if not isinstance(data, list):
        message = "数据文件内容不是有效的任务列表（顶层应为 JSON 数组）。原文件已保留，未做覆盖。"
        backup_msg = _backup_corrupt_file(path)
        if backup_msg:
            message += " " + backup_msg
        return CORRUPT, message

    # 逐项校验任务结构
    tasks: List[Dict[str, Any]] = []
    for idx, item in enumerate(data):
        if not isinstance(item, dict):
            message = f"数据文件第 {idx + 1} 项不是对象。原文件已保留，未做覆盖。"
            backup_msg = _backup_corrupt_file(path)
            if backup_msg:
                message += " " + backup_msg
            return CORRUPT, message

        # 校验必要字段
        if "id" not in item or "name" not in item or "done" not in item:
            message = f"数据文件第 {idx + 1} 项缺少必要字段（id/name/done）。原文件已保留，未做覆盖。"
            backup_msg = _backup_corrupt_file(path)
            if backup_msg:
                message += " " + backup_msg
            return CORRUPT, message

        try:
            task_id = int(item["id"])
        except (TypeError, ValueError):
            message = f"数据文件第 {idx + 1} 项 id 不是整数。原文件已保留，未做覆盖。"
            backup_msg = _backup_corrupt_file(path)
            if backup_msg:
                message += " " + backup_msg
            return CORRUPT, message

        name = item["name"]
        if not isinstance(name, str):
            message = f"数据文件第 {idx + 1} 项 name 不是字符串。原文件已保留，未做覆盖。"
            backup_msg = _backup_corrupt_file(path)
            if backup_msg:
                message += " " + backup_msg
            return CORRUPT, message

        done = item["done"]
        if not isinstance(done, bool):
            message = f"数据文件第 {idx + 1} 项 done 不是布尔值。原文件已保留，未做覆盖。"
            backup_msg = _backup_corrupt_file(path)
            if backup_msg:
                message += " " + backup_msg
            return CORRUPT, message

        tasks.append({
            "id": task_id,
            "name": name,
            "done": done,
        })

    return tasks, None


def save_tasks(path: str, tasks: List[Dict[str, Any]]) -> None:
    """将任务列表整文件原子写入指定路径。

    采用「写临时文件 -> os.replace 重命名覆盖目标文件」策略。
    写失败时抛出异常，不产生部分写入。

    参数：
        path: 目标文件路径
        tasks: 任务列表，元素为 dict，包含 id/name/done 字段

    异常：
        OSError / json.JSONEncodeError 等，调用方需捕获处理。
    """
    # 存储层兜底校验：任务名称长度上限
    for task in tasks:
        name = task.get("name", "")
        if not isinstance(name, str) or len(name) > MAX_NAME_LENGTH:
            raise ValueError(
                f"任务名称长度超过上限（{MAX_NAME_LENGTH}字符）：{name!r}"
            )

    # 确保目标目录存在
    target_dir = os.path.dirname(os.path.abspath(path))
    os.makedirs(target_dir, exist_ok=True)

    # 写入临时文件
    fd, tmp_path = tempfile.mkstemp(
        dir=target_dir,
        prefix=".tasks_",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(tasks, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        # 原子替换
        os.replace(tmp_path, path)
    except Exception:
        # 清理临时文件，避免残留
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _backup_corrupt_file(path: str) -> Optional[str]:
    """将损坏的原文件复制到独立备份路径，不覆盖已有备份。

    返回备份失败时的提示文本；备份成功返回 None。
    """
    if not os.path.exists(path):
        return None

    backup_dir = os.path.join(os.path.dirname(os.path.abspath(path)), "backups")
    try:
        os.makedirs(backup_dir, exist_ok=True)
    except OSError as exc:
        return f"备份目录创建失败：{exc}"

    base_name = os.path.basename(path)
    stem, ext = os.path.splitext(base_name)
    counter = 1
    while True:
        backup_path = os.path.join(backup_dir, f"{stem}.corrupt.{counter}{ext}")
        if not os.path.exists(backup_path):
            break
        counter += 1

    try:
        shutil.copyfile(path, backup_path)
        return None
    except OSError as exc:
        return f"备份原文件失败（{backup_path}）：{exc}。原文件仍保留在原路径。"