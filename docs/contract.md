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

## 运行记录（供作业 3 展示）

- 事件流：每条记录一行 JSON，放到对应组的 `outputs/` 下，文件名组内定。
- 至少记录：时间、阶段、任务/智能体、动作、结果、是否调用了模型。
- 字段名以规范文档 7.2 为准：`ts / stage / actor / action / result / model_called / model / mode`；可另加 `run_id`、`seq` 等不冲突字段。
- `stage` 取值（2026-12-10 增补）：
  - 规范 7.2 已列：`solution-gen | convergence | review | decompose | orchestrate | execute | integrate | test`
  - **作业1 新增两个内部阶段**：`requirement`（需求规格）、`design`（设计规格）。
    作业3 只认原有取值时忽略这两类即可，不影响展示主流程；要完整回放作业1 请一并接收。
  - 事件流由产生方追加写，消费方只读。

## 约定

- 文件名用小写英文加连字符，不出现中文和空格。
- 产物里不写绝对路径，引用别的组只用相对路径。
- 字段有改动，先改这份契约，再通知对接组。
