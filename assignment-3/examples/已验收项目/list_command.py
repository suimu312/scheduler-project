"""list_command.py - 视图切换与列表过滤渲染模块。

提供 list_tasks 函数，支持「仅看未完成」与「查看全部」两个视图。
默认视图为「仅看未完成」。切换仅影响列表渲染的过滤结果，
不修改任何任务数据、不触发写盘、不改变统计口径。
"""

from typing import Any, Dict, List, Optional


def list_tasks(model, all_flag: bool = False) -> Dict[str, Any]:
    """返回任务列表的视图结果字典。

    根据 all_flag 决定返回全部任务还是仅未完成任务。
    不修改任务数据、不触发写盘、不改变统计口径。

    Args:
        model: TaskModel 实例，提供 list_all / list_undone / stats 方法。
        all_flag: 若为 True 返回全部任务；否则仅返回未完成任务。

    Returns:
        结果字典，包含:
            ok: 是否成功
            tasks: 任务列表（按创建顺序，包含 id/name/done 字段）
            stats: 统计信息（total/undone，始终按全部任务计算）
            message: 提示信息
    """
    if model is None:
        return {
            "ok": False,
            "tasks": [],
            "stats": {"total": 0, "undone": 0},
            "message": "任务模型为空",
        }

    if all_flag:
        tasks = model.list_all()
    else:
        tasks = model.list_undone()

    stats = model.stats()

    return {
        "ok": True,
        "tasks": tasks,
        "stats": stats,
        "message": "ok",
    }