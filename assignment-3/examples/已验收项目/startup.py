"""startup.py - 启动加载与降级处理模块。

本模块负责程序启动时的初始化流程：
- 调用 storage.load_tasks 读取本地存储文件。
- 文件缺失时以空任务列表进入可用会话。
- 内容损坏时先备份原文件（复制到独立路径且不覆盖已有备份），
  再以空列表降级启动，并向用户显示可见异常提示。
- 备份失败时仍以空列表启动并提示，禁止写入原路径。
- 启动全程不发起任何网络请求、不依赖外部服务，异常不得阻塞启动。
"""

from typing import Any, Dict, List, Optional, Tuple, Union

from storage import CORRUPT, load_tasks
from task_model import TaskModel


def initialize(data_file: str) -> Tuple[TaskModel, Optional[str]]:
    """初始化任务模型。

    从指定路径读取任务列表并构造 TaskModel 实例。
    文件缺失时返回空模型且无警告；
    内容损坏时先备份原文件再返回空模型并给出非空警告。

    Args:
        data_file: 本地存储文件路径。

    Returns:
        (model, warning) 元组：
            - model: TaskModel 实例，始终可用（空列表或正常数据）。
            - warning: 可选警告信息。正常启动时为 None；
                       内容损坏或备份失败时为非空字符串。
    """
    # 文件缺失时 load_tasks 返回 ([], None)，不创建文件、不报错。
    # 内容损坏时 load_tasks 返回 (CORRUPT, message)，并已尝试备份。
    result, message = load_tasks(data_file)

    if result == CORRUPT:
        # 损坏状态：备份已在 storage.load_tasks 内部尝试完成。
        # 这里构造损坏模型（空任务集合 + 损坏标记 + 提示信息）。
        model = TaskModel.from_corrupt(message or "存储文件内容损坏，已备份并降级启动。")
        warning = model.corrupt_message
        return model, warning

    # 正常读取（含文件缺失返回空列表）：
    # 直接构造模型。message 在正常路径下为 None。
    model = TaskModel.from_storage_result(result, message)
    return model, None