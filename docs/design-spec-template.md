# 设计规格模板（v1.0）

> 作业 1 产出、作业 2 S1 读入的标准设计规格。  
> 机器可用的示例：`assignment-2/samples/design-spec-template.json`。  
> 旧格式（`requirements` 为字符串数组）仍兼容，但新规格建议使用本模板的对象格式。

## 1. 字段说明

| 字段 | 必填 | 类型 | 说明 |
|---|---|---|---|
| `schema_version` | 推荐 | string | 模板版本，当前 `1.0` |
| `spec_id` | 是 | string | 稳定唯一编号 |
| `title` | 是 | string | 项目名称 |
| `version` | 推荐 | string | 规格版本，如 `v1` |
| `goal` | 是 | string | 一句话目标 |
| `scope.in` / `scope.out` | 推荐 | string[] | 做什么 / 不做什么 |
| `requirements` | 是 | object[] | 标准需求条目（见下） |
| `requirements[].id` | 是 | string | 唯一编号，如 `REQ-1` |
| `requirements[].text` | 是 | string | 需求原文 |
| `requirements[].priority` | 可选 | string | `must` / `should` / `could` |
| `requirements[].acceptance` | 是 | string[] | 至少一条可执行、可观察的验收断言 |
| `execution_plan` | 可选 | object[] | 显式任务计划；不写则由作业 2 分解 |
| `execution_plan[].task_id` | 是 | string | 任务编号，唯一 |
| `execution_plan[].role` | 是 | string | analyst / architect / coder / test-engineer / reviewer / delivery 等 |
| `execution_plan[].phase` | 推荐 | string | 需求分析 / 架构设计 / 实现 / 集成 / 测试 / 评审 / 交付 |
| `execution_plan[].description` | 是 | string | 任务说明 |
| `execution_plan[].outputs` | 是 | string[] | 预期产出文件（唯一归属） |
| `execution_plan[].depends_on` | 可选 | string[] | 前置任务编号，必须存在且无环 |
| `execution_plan[].subtasks` | 推荐 | string[] | 任务内子步骤 |
| `execution_plan[].acceptance` | 推荐 | string[] | 任务验收条件 |
| `execution_plan[].spec_ref` | 是 | string | 对应需求编号，必须在 `requirements[].id` 中 |
| `execution_plan[].estimate` | 可选 | int | 工作量点数（用于 CPM） |
| `acceptance` | 是 | string[] | 整体验收标准 |
| `constraints` | 推荐 | string[] | 非功能约束 |

## 2. S1 会拦什么（blocker）

`validate_spec_schema` 在 S1 执行，以下情况直接判 S1 失败，不进入评审：

- 缺少 `spec_id / title / goal / requirements / acceptance`；
- 需求缺少 ID 或 ID 重复；
- 对象格式的需求缺少 `acceptance`；
- `execution_plan/tasks` 的 `task_id` 重复、缺少 `task_id`；
- 依赖了不存在的任务，或依赖成环；
- `spec_ref` 不在需求编号中。

仅 warning（不阻断）的情况：`requirements` 仍是旧字符串格式、验收文案看不出验证方式、`acceptance` 文案过短。

## 3. 示例

```json
{
  "schema_version": "1.0",
  "spec_id": "TEMPLATE-WEB-TODO",
  "title": "网页版待办清单",
  "goal": "……",
  "requirements": [
    {
      "id": "REQ-1",
      "text": "实现 index.html ……",
      "priority": "must",
      "acceptance": ["在浏览器打开 index.html 能看到添加输入框和任务列表"]
    }
  ],
  "execution_plan": [
    {
      "task_id": "A1",
      "role": "coder",
      "phase": "实现",
      "description": "实现 index.html",
      "outputs": ["index.html"],
      "depends_on": [],
      "subtasks": ["搭建表单", "搭建列表"],
      "acceptance": ["页面有 form 和列表容器"],
      "spec_ref": "REQ-1",
      "estimate": 3
    }
  ],
  "acceptance": ["浏览器打开 index.html 后可以添加一条待办，刷新后仍存在"]
}
```

## 4. 旧格式兼容

`requirements` 仍允许写成字符串数组：

```json
"requirements": ["REQ-1 实现核心模块 todo.py ..."]
```

S1 会给出 `legacy_requirement_format` warning，但不阻断；新规格请迁移到对象格式。

## 5. 输出

- `input-spec.json`：读入的规格（统一供后续阶段读取）
- `spec-validation.json`：S1 模板校验结果（`passed` / `blockers` / `findings`）
- S2 之后：`review-report.json` + `review-report.md`
- S3 之后：`task-list.json` + `task-list.md`
- S4 之后：`orchestration-plan.json` + `orchestration-plan.md`
