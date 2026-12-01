# src/solution_gen/models.py
from pydantic import BaseModel
from typing import List


class TaskItem(BaseModel):
    """单条任务的标准结构"""
    task_name: str
    type: str
    estimate_days: int
    dependencies: List[str]


class PlanItem(BaseModel):
    plan_name: str
    desc: str
    tasks: List[TaskItem] = []  # 新增：每套方案包含的任务清单


class CompareRow(BaseModel):
    dim: str
    plan1: str
    plan2: str
    plan3: str


class SolutionResult(BaseModel):
    plans: List[PlanItem]
    compare_table: List[CompareRow]
