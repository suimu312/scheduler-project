from typing import Any, Dict, Optional, Tuple

from storage import MAX_NAME_LENGTH, save_tasks
from task_model import TaskModel


def add_task(model: TaskModel, storage_path: str, name: str) -> Dict[str, Any]:
    """Add a task to the model and persist to storage.

    Args:
        model: The TaskModel instance to add the task to.
        storage_path: Path to the storage file for persistence.
        name: The task name to add.

    Returns:
        A result dictionary with keys:
            ok: bool
            task: Optional[Dict] - the added task on success, None on failure
            tasks: List[Dict] - full task list after the operation (or unchanged on failure)
            stats: Dict[str, int] - statistics after the operation (or unchanged on failure)
            message: str - non-empty message on failure; empty on success
    """
    # Validate name through the model's add method (which handles trimming and length checks)
    task, error = model.add(name)
    if error is not None:
        return {
            "ok": False,
            "task": None,
            "tasks": model.to_list(),
            "stats": model.stats(),
            "message": error,
        }

    # Persist the updated task list to storage
    try:
        save_tasks(storage_path, model.to_list())
    except Exception as exc:
        # Roll back the in-memory change to keep state consistent with storage.
        # TaskModel.tasks / corrupt / corrupt_message are read-only properties,
        # so we rebuild the model and write back the internal state directly.
        tasks_before = model.to_list()
        if tasks_before and tasks_before[-1].get("id") == task.get("id"):
            tasks_before.pop()
        rolled_back_model = TaskModel.from_list(tasks_before)
        if model.corrupt:
            rolled_back_model = TaskModel.from_corrupt(model.corrupt_message or "存储文件损坏")
        model._tasks = rolled_back_model._tasks
        model._next_id = rolled_back_model._next_id
        model._corrupt = rolled_back_model._corrupt
        model._corrupt_message = rolled_back_model._corrupt_message
        return {
            "ok": False,
            "task": None,
            "tasks": model.to_list(),
            "stats": model.stats(),
            "message": f"写入存储失败，任务未添加：{exc}",
        }

    return {
        "ok": True,
        "task": task,
        "tasks": model.to_list(),
        "stats": model.stats(),
        "message": "",
    }