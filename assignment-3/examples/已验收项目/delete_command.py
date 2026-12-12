"""删除命令模块：实现删除二次确认与落盘。

对外提供 delete_task 函数，供集成层调用。
"""

from typing import Any, Dict, List, Optional

from task_model import TaskModel
from storage import save_tasks


def delete_task(
    model: TaskModel,
    storage_path: str,
    task_id: int,
    confirm: bool = False,
) -> Dict[str, Any]:
    """按 id 删除任务，带二次确认。

    未带 confirm 时返回 ok=false、明确确认/取消 message，
    保持 tasks/stats 与数据原样，不删除、不写盘、不阻塞输入。
    带 confirm 且 id 存在时删除任务并立即写盘；
    写失败时恢复原状态并返回 ok=false。
    未知 id 返回 ok=false、message 明确错误，数据不变。

    Args:
        model: TaskModel 实例（内存中的任务集合）。
        storage_path: 本地存储文件路径。
        task_id: 要删除的任务 id。
        confirm: 是否已确认删除。

    Returns:
        结果字典，包含 ok、tasks、stats、message 字段。
    """
    # 未确认：不删除、不写盘，返回确认提示
    if not confirm:
        return _build_result(
            ok=False,
            model=model,
            message="确认删除该任务吗？请使用 --confirm 参数确认删除。",
        )

    # 确认后：先尝试删除，失败则数据不变
    deleted_task, error = model.delete(task_id)
    if error is not None:
        return _build_result(
            ok=False,
            model=model,
            message=error,
        )

    # 删除成功：尝试写盘，失败则回滚并返回错误
    try:
        save_tasks(storage_path, model.to_list())
    except Exception as e:
        # 写盘失败：回滚删除，恢复原状态
        model.add(deleted_task["name"])
        # 恢复 id 与 done 状态（add 会生成新 id，需手动修正）
        restored = model.tasks[-1]
        restored["id"] = deleted_task["id"]
        restored["done"] = deleted_task["done"]
        return _build_result(
            ok=False,
            model=model,
            message=f"删除失败：写入存储文件时出错（{e}）。任务已恢复原状。",
        )

    return _build_result(
        ok=True,
        model=model,
        message="任务已删除。",
    )


def _build_result(
    ok: bool,
    model: TaskModel,
    message: str,
) -> Dict[str, Any]:
    """构造统一的返回结果字典。"""
    return {
        "ok": ok,
        "tasks": model.list_all(),
        "stats": model.stats(),
        "message": message,
    }