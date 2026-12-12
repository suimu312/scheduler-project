"""统计数字常驻展示与实时刷新模块。

提供 get_stats(model) 函数，返回统计字典。
统计始终按内存中全部任务集合计算，不受任何筛选视图影响。
"""

from typing import Any, Dict


def get_stats(model: Any) -> Dict[str, int]:
    """获取任务统计信息。

    统计口径为内存中的全部任务集合，与当前筛选视图无关。
    无论调用方处于「仅看未完成」还是「查看全部」视图，
    返回的 total 均为任务总数、undone 均为未完成任务数。

    Args:
        model: TaskModel 实例，需提供 stats() 方法。

    Returns:
        stats 字典，包含：
            total: 任务总数
            undone: 未完成任务数
    """
    return model.stats()