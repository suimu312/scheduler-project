# 跨组产物契约

两组之间只通过这里约定的文件对接，字段没定下来之前不要互相读对方代码。

## 作业 1 → 作业 2：设计规格

- 文件位置：`assignment-1/outputs/design-spec.json`
- 作业 2 独立演示时的样例：`assignment-2/samples/design-specs/`

### 字段（先按这个搭，缺的字段在组内商量后补到这里）

```json
{
  "spec_id": "规格编号",
  "title": "项目名称",
  "goal": "要做成什么，一句话",
  "requirements": ["需求条目"],
  "tasks": [
    {
      "task_id": "任务编号",
      "name": "任务名",
      "depends_on": ["依赖的任务编号"],
      "description": "这个任务要做什么"
    }
  ],
  "acceptance": ["验收标准"]
}
```

## 作业 2 内部：规划编排侧 → 执行交付侧

作业 2 两人之间只通过下面三个文件对接，不互相读源码。字段定义同时见 `assignment-2/src/contracts.py` 与 `assignment-2/分工文档.md` 第 5 节。

### 1. 编排计划（静态交接，唯一计划文件）

- 文件位置：`assignment-2/outputs/orchestration-plan.json`

```json
{
  "spec_id": "对应规格编号",
  "tasks": [
    {
      "task_id": "T1",
      "role": "dev",
      "description": "这个任务要做什么",
      "inputs": {},
      "outputs": ["todo.py"],
      "depends_on": [],
      "acceptance": ["验收标准"],
      "spec_ref": "REQ-1"
    }
  ],
  "dag": { "T1": [] },
  "waves": [["T1"]],
  "critical_path": ["T1"],
  "policies": { "max_retry": 2, "timeout_s": 900, "human_gates": [] }
}
```

### 2. 任务信封（运行时 A → B）

编排器按 `role` 分发到 `assignment-2/src/agents/registry.py` 注册的 handler，字段即上面 `tasks` 数组的元素。

### 3. 执行结果（运行时 B → A）

- 文件位置：`assignment-2/outputs/task-results/<task_id>.json`

```json
{
  "task_id": "T1",
  "status": "done",
  "outputs": ["todo.py"],
  "model_called": false,
  "model": null,
  "mode": "offline",
  "feedback": "",
  "summary": "执行摘要"
}
```

`status` 取 `done` / `failed` / `needs_human`；`mode` 取 `live` / `offline`。编排器据此推进状态机；没有这个文件，编排器就是空转。

### 4. 最终成果

- 位置：`assignment-2/outputs/final-project/`
- 必须可运行，并在干净环境复验一次。
- 配套：`integration-report.json`、`test-report.json`。

## 运行记录（供作业 3 展示）

- 事件流：每条记录一行 JSON，放到对应组的 `outputs/` 下，文件名组内定。
- 至少记录：时间、阶段、任务/智能体、动作、结果、是否调用了模型。

## 约定

- 文件名用小写英文加连字符，不出现中文和空格。
- 产物里不写绝对路径，引用别的组只用相对路径。
- 字段有改动，先改这份契约，再通知对接组。
