from typing import List, Dict, Any, Optional, Tuple, Union
import copy


class TaskModel:
    """内存中的任务集合模型。

    维护全部任务（含名称、完成状态、创建顺序、id），提供添加、状态双向切换、
    按 id 删除三类变更操作，变更后返回新的完整集合供持久化。

    统计口径固定为内存中全部任务集合，与任何筛选视图无关。
    id 为唯一正整数，按创建顺序递增，写入存储文件，重启后稳定。
    启动时由存储层读取结果初始化集合；读取结果为损坏时集合初始化为空，
    并保留损坏标记供界面提示。
    """

    def __init__(self, tasks: Optional[List[Dict[str, Any]]] = None,
                 corrupt: bool = False,
                 corrupt_message: Optional[str] = None):
        """初始化任务模型。

        Args:
            tasks: 初始任务列表（来自存储层读取结果）。若为 None 则视为空列表。
                   若存储层返回损坏标记（CORRUPT），调用方应传入空列表并设置 corrupt=True。
            corrupt: 是否为损坏状态（存储文件损坏时初始化）。
            corrupt_message: 损坏时的提示信息。
        """
        self._tasks: List[Dict[str, Any]] = []
        self._next_id: int = 1
        self._corrupt: bool = corrupt
        self._corrupt_message: Optional[str] = corrupt_message

        if tasks is not None:
            # 只接受合法任务列表；若传入损坏标记字符串，忽略并视为空
            if isinstance(tasks, list):
                self._tasks = copy.deepcopy(tasks)
                self._rebuild_next_id()

    # ------------------------------------------------------------------
    # 属性访问
    # ------------------------------------------------------------------
    @property
    def corrupt(self) -> bool:
        """是否为损坏状态（存储文件损坏时初始化）。"""
        return self._corrupt

    @property
    def corrupt_message(self) -> Optional[str]:
        """损坏时的提示信息。"""
        return self._corrupt_message

    @property
    def tasks(self) -> List[Dict[str, Any]]:
        """返回全部任务列表的副本（按创建顺序）。"""
        return copy.deepcopy(self._tasks)

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    def _rebuild_next_id(self) -> None:
        """根据现有任务重建下一个可用 id（最大 id + 1）。"""
        if not self._tasks:
            self._next_id = 1
            return
        max_id = max(task.get('id', 0) for task in self._tasks)
        self._next_id = max_id + 1

    def _find_index(self, task_id: int) -> Optional[int]:
        """按 id 查找任务索引，不存在返回 None。"""
        for i, task in enumerate(self._tasks):
            if task.get('id') == task_id:
                return i
        return None

    # ------------------------------------------------------------------
    # 变更操作
    # ------------------------------------------------------------------
    def add(self, name: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """添加新任务。

        去除名称首尾空白；空白名称或超过 100 字符时拒绝且不写盘。

        Args:
            name: 任务名称。

        Returns:
            (task, error) 元组：
                - 成功时返回 (新任务 dict, None)
                - 失败时返回 (None, 错误信息字符串)
        """
        if not isinstance(name, str):
            return None, "任务名称必须是字符串"

        stripped = name.strip()
        if not stripped:
            return None, "任务名称不能为空"

        if len(stripped) > 100:
            return None, "任务名称长度不能超过 100 字符"

        task = {
            'id': self._next_id,
            'name': stripped,
            'done': False,
        }
        self._tasks.append(task)
        self._next_id += 1
        return copy.deepcopy(task), None

    def toggle(self, task_id: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """切换任务的完成状态（完成 <-> 未完成）。

        名称与创建顺序不变。

        Args:
            task_id: 任务 id。

        Returns:
            (task, error) 元组：
                - 成功时返回 (切换后的任务 dict, None)
                - 失败时返回 (None, 错误信息字符串)
        """
        idx = self._find_index(task_id)
        if idx is None:
            return None, f"任务 id={task_id} 不存在"

        self._tasks[idx]['done'] = not self._tasks[idx]['done']
        return copy.deepcopy(self._tasks[idx]), None

    def delete(self, task_id: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """按 id 删除任务。

        Args:
            task_id: 任务 id。

        Returns:
            (task, error) 元组：
                - 成功时返回 (被删除的任务 dict, None)
                - 失败时返回 (None, 错误信息字符串)
        """
        idx = self._find_index(task_id)
        if idx is None:
            return None, f"任务 id={task_id} 不存在"

        removed = self._tasks.pop(idx)
        return copy.deepcopy(removed), None

    # ------------------------------------------------------------------
    # 查询操作
    # ------------------------------------------------------------------
    def list_all(self) -> List[Dict[str, Any]]:
        """返回全部任务（按创建顺序）。"""
        return copy.deepcopy(self._tasks)

    def list_undone(self) -> List[Dict[str, Any]]:
        """返回未完成任务（按创建顺序）。"""
        return [copy.deepcopy(t) for t in self._tasks if not t.get('done', False)]

    def stats(self) -> Dict[str, int]:
        """返回统计信息：total（总数）与 undone（未完成数）。

        统计口径为内存中全部任务集合，与任何筛选视图无关。
        """
        total = len(self._tasks)
        undone = sum(1 for t in self._tasks if not t.get('done', False))
        return {'total': total, 'undone': undone}

    # ------------------------------------------------------------------
    # 序列化辅助（供存储层使用）
    # ------------------------------------------------------------------
    def to_list(self) -> List[Dict[str, Any]]:
        """返回可持久化的任务列表（深拷贝，按创建顺序）。"""
        return copy.deepcopy(self._tasks)

    @classmethod
    def from_list(cls, tasks: List[Dict[str, Any]]) -> 'TaskModel':
        """从任务列表构造 TaskModel 实例。"""
        return cls(tasks=tasks)

    @classmethod
    def from_corrupt(cls, message: str) -> 'TaskModel':
        """从损坏状态构造 TaskModel 实例（空任务集合 + 损坏标记）。"""
        return cls(tasks=[], corrupt=True, corrupt_message=message)

    @classmethod
    def from_storage_result(
        cls,
        result: Union[List[Dict[str, Any]], str],
        message: Optional[str] = None
    ) -> 'TaskModel':
        """从存储层 load_tasks 的返回值构造 TaskModel。

        Args:
            result: load_tasks 返回的第一个值（任务列表或 CORRUPT 标记）。
            message: load_tasks 返回的第二个值（错误信息，仅损坏时有值）。

        Returns:
            TaskModel 实例。
        """
        if result == 'corrupt':
            return cls.from_corrupt(message or "存储文件损坏")
        if isinstance(result, list):
            return cls(tasks=result)
        # 未知类型，保守处理为空
        return cls(tasks=[])

    def __len__(self) -> int:
        return len(self._tasks)

    def __repr__(self) -> str:
        return f"TaskModel(tasks={self._tasks!r}, corrupt={self._corrupt!r})"