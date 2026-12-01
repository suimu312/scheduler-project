import json
import yaml
from pathlib import Path
from .models import SolutionResult
from .comparison import validate_compare_table
from src.scheduler.context import RunEvent, now_iso
from src.scheduler.model_provider import get_llm_model


PROMPT_TPL = """
你是方案拆解专家。基于下面需求和任务类型约束，输出3套分解方案+对比选型表。
对比维度固定：实现难度、成本、风险、交付周期、推荐优先级。
每套方案包含多个功能任务，每个任务必须标注类型：{task_type_names}。
严格输出JSON，不要额外文字、不要解释。
{{
  "plans": [
    {{"plan_name": "", "desc": "", "tasks": [
      {{"task_name": "", "type": "", "estimate_days": 0, "dependencies": []}}
    ]}},
    {{"plan_name": "", "desc": "", "tasks": []}},
    {{"plan_name": "", "desc": "", "tasks": []}}
  ],
  "compare_table": [
    {{"dim": "实现难度", "plan1": "", "plan2": "", "plan3": ""}},
    {{"dim": "成本", "plan1": "", "plan2": "", "plan3": ""}},
    {{"dim": "风险", "plan1": "", "plan2": "", "plan3": ""}},
    {{"dim": "交付周期", "plan1": "", "plan2": "", "plan3": ""}},
    {{"dim": "推荐优先级", "plan1": "", "plan2": "", "plan3": ""}}
  ]
}}
需求：{requirement}
任务类型约束：{task_type_names}
"""


def load_task_kinds() -> dict:
    """读取同目录的任务类型配置文件"""
    config_path = Path(__file__).parent / "task_kinds.yaml"
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


async def generate_solution(ctx, requirement: str):
    events = []
    run_id = ctx.run_id
    stage = ctx.stage

    # 1. 加载配置埋点
    events.append(RunEvent(
        event_id="",
        run_id=run_id,
        ts=now_iso(),
        stage=stage,
        event_type="p4.step.load_config",
        actor="solution_gen",
        payload_ref="load_task_kinds_yaml",
        budget_used=0
    ))
    task_config = load_task_kinds()
    task_type_names = [v["name"] for v in task_config["task_types"].values()]

    # 2. 生成开始埋点
    events.append(RunEvent(
        event_id="",
        run_id=run_id,
        ts=now_iso(),
        stage=stage,
        event_type="p4.step.gen_start",
        actor="solution_gen",
        payload_ref=f"task_types:{','.join(task_type_names)}",
        budget_used=0
    ))

    # 3. 修正：用统一模型入口调用（解决问题1）
    llm_model = get_llm_model(ctx)
    prompt = PROMPT_TPL.format(
        requirement=requirement,
        task_type_names="、".join(task_type_names)
    )
    raw = await llm_model.call(prompt)
    data = json.loads(raw)
    result = SolutionResult(**data)

    # 校验对比表维度
    if not validate_compare_table(result):
        raise ValueError("返回的对比表维度不全")

    # 4. 生成完成埋点
    total_tasks = sum(len(getattr(p, "tasks", [])) for p in result.plans)
    events.append(RunEvent(
        event_id="",
        run_id=run_id,
        ts=now_iso(),
        stage=stage,
        event_type="p4.step.gen_done",
        actor="solution_gen",
        payload_ref=f"plan_count:{len(result.plans)},total_tasks:{total_tasks}",
        budget_used=1
    ))

    return result, events


async def solution_gen_entry(ctx, requirement: str):
    return await generate_solution(ctx, requirement)
