"""toggle_command.py - 完成状态勾选/取消勾选命令模块。

提供 toggle_task(model, storage, id) 函数，对指定 id 的任务执行
「未完成」与「已完成」之间的双向切换，保持任务名称与创建顺序不变，
切换成功后立即写入本地存储。写盘失败时回滚到切换前状态并返回错误。
"""

from typing import Any, Dict, Optional


def toggle_task(model, storage, task_id: int) -> Dict[str, Any]:
    """对指定 id 的任务执行完成状态切换。

    Args:
        model: TaskModel 实例，提供任务数据操作。
        storage: 存储模块，提供 save_tasks 函数用于持久化。
        task_id: 要切换状态的任务 id。

    Returns:
        结果字典，包含 ok、tasks、stats、message 字段。
        成功时 ok=True，tasks 为变更后的全部任务，stats 正确更新。
        失败时 ok=False，message 为非空错误信息，tasks/stats 保持切换前状态。
    """
    # 获取切换前的完整任务列表快照，用于失败回滚
    before_tasks = model.to_list()

    # 执行状态切换
    toggled_task, error = model.toggle(task_id)

    if error is not None:
        return {
            "ok": False,
            "tasks": before_tasks,
            "stats": _stats_from_tasks(before_tasks),
            "message": error,
        }

    # 切换成功，立即写入存储
    try:
        storage.save_tasks(storage_path(model), model.to_list())
    except Exception as exc:
        # 写盘失败：回滚到切换前状态
        _rollback_model(model, before_tasks)
        return {
            "ok": False,
            "tasks": before_tasks,
            "stats": _stats_from_tasks(before_tasks),
            "message": f"写入存储失败，状态已回滚：{exc}",
        }

    # 成功返回
    return {
        "ok": True,
        "tasks": model.to_list(),
        "stats": model.stats(),
        "message": f"任务 {task_id} 状态已切换为 {'已完成' if toggled_task['done'] else '未完成'}",
    }


def _stats_from_tasks(tasks: list) -> Dict[str, int]:
    """根据任务列表计算统计信息。"""
    total = len(tasks)
    undone = sum(1 for t in tasks if not t["done"])
    return {"total": total, "undone": undone}


def _rollback_model(model, tasks: list) -> None:
    """将模型回滚到指定任务列表状态。"""
    # 通过重新构造模型实例来恢复状态
    new_model = model.__class__.from_list(tasks)
    # 将原模型的内部状态替换为新模型的状态
    model.__dict__.update(new_model.__dict__)


def storage_path(model) -> str:
    """从模型或存储对象获取存储路径。"""
    # 优先从模型获取路径属性（如果有）
    path = getattr(model, "_path", None)
    if path:
        return path
    # 从存储对象获取路径
    path = getattr(model, "path", None)
    if path:
        return path
    # 尝试从存储模块获取默认路径
    path = getattr(storage_path, "_default_path", None)
    if path:
        return path
    raise ValueError("无法确定存储路径")