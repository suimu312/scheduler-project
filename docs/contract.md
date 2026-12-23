# 跨组产物契约

两组之间只通过这里约定的文件对接，字段没定下来之前不要互相读对方代码。

## 作业 1 → 作业 2：设计规格

- 文件位置：`assignment-1/outputs/design-spec.json`
- 作业 2 独立演示时的样例：`assignment-2/samples/design-specs/`
- **标准模板（v1.0）**：`docs/design-spec-template.md`，机器示例：`assignment-2/samples/design-spec-template.json`
- 新规格推荐使用对象格式的 `requirements`（`id / text / acceptance[]`）；旧的字符串数组仍兼容（S1 会记 warning）。  
  S1 会校验必填字段、需求编号唯一、每条需求有可测 acceptance、任务依赖存在且无环、`spec_ref` 可追溯；阻断项会让 S1 失败，不进入评审。

### 字段（先按这个搭，缺的字段在组内商量后补到这里）

```json
{
  "spec_id": "规格编号",
  "title": "项目名称",
  "goal": "要做成什么，一句话",
  "requirements": [
    {
      "id": "需求编号",
      "text": "需求正文（EARS）",
      "priority": "must | should | may",
      "acceptance": ["GIVEN ... WHEN ... THEN ..."]
    }
  ],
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

### 作业 2 读这份规格时的校验口径（作业 1 对一下，能少踩坑）

- `requirements` 每条建议带 **REQ 编号**（`REQ-1` / `FR-1` / `US-1` 都认）。没有编号不阻塞，但作业 2 只能按位置造号，追溯性会打折，评审报告里会记 warning。
- `acceptance` 每条要能被「跑一下 / 看一眼」验证（如「`python xxx.py --json` 输出三个字段」），太短或缺动词会被标不可验收。
- `tasks` 可空（作业 2 自己拆），也可以给草案：给了就按草案的 `task_id / depends_on` 接着拆，依赖不存在的任务会被评审拦下。
- 作业 2 会额外检查「每条需求至少被一个任务覆盖」，覆盖不到的会直接报错，不静默往下跑。
- 新增 S1 产物 `spec-validation.json`（模板校验结果）；S2 同时输出 `review-report.json` / `review-report.md`；S3 同时输出 `task-list.json` / `task-list.md`（长文本用 Markdown 展示）。
- S2 / S3 的阶段 `verification` 现在额外带 `checks[]`：S2 检查结论合法、无 blocker、需求编号全部入报告、评分完整；S3 检查任务非空、validate_tasks 通过、每条需求覆盖、无孤立任务、每个任务有产出。任一检查失败该阶段即失败。

## 作业 2 内部：规划编排侧 → 执行交付侧

作业 2 两人之间只通过下面三个文件对接，不互相读源码。字段定义同时见 `assignment-2/src/contracts.py` 与 `assignment-2/分工文档.md` 第 5 节。

### 1. 编排计划（静态交接，唯一计划文件）

- 文件位置：`assignment-2/outputs/orchestration-plan.json`

```json
{
  "spec_id": "对应规格编号",
  "run_id": "20261208-160304-todo-cli",
  "plan_version": 2,
  "tasks": [
    {
      "task_id": "T1",
      "role": "dev",
      "description": "这个任务要做什么",
      "inputs": {},
      "outputs": ["todo.py"],
      "depends_on": [],
      "acceptance": ["验收标准"],
      "spec_ref": "REQ-1",
      "estimate": 3,
      "phase": "实现"
    }
  ],
  "dag": { "T1": [] },
  "waves": [["T1"]],
  "critical_path": ["T1"],
  "edges": [{"from": "T1", "to": "T2"}],
  "phases": [{"name": "实现", "tasks": ["T1"]}, {"name": "测试", "tasks": ["T2"]}],
  "schedule": {
    "method": "CPM",
    "total_duration": 5,
    "critical_tasks": ["T1", "T2"],
    "layers": [{"layer": 1, "tasks": ["T1"]}],
    "tasks": {"T1": {"phase": "实现", "duration": 3, "es": 0, "ef": 3, "ls": 0, "lf": 3, "slack": 0}}
  },
  "metrics": { "task_count": 3, "wave_count": 2, "max_parallel": 2, "parallel_gain": 1.2, "phase_count": 3, "total_duration": 5 },
  "policies": {
    "max_retry": 1, "retry_backoff_s": 0, "retry_backoff_max_s": 60, "timeout_s": 900,
    "max_parallel": 4, "on_failure": "continue",
    "human_gates": [], "final_gate": false
  }
}
```

同目录还有 `orchestration-plan.md`（波次表 + mermaid 图）和 `run-state.json`（运行期状态机快照），
前者给人看，后者给作业 3 看，字段都不是新的契约，属于附加产物。

> 人工调整过计划之后，可以用 `python assignment-2/src/main.py --plan <计划文件>` 直接执行，
> 跳过重新评审和分解；计划字段仍然是上面这一份，没有新增契约。

`run-state.json` 里每个任务额外有一份产物校验记录（附加字段，不改变上面计划契约）：

```json
"tasks": {
  "T1": {
    "status": "done",
    "verify": {
      "passed": true,
      "checks": [{"name": "产出存在：todo.py", "passed": true}],
      "detail": "全部产出存在"
    }
  }
}
```

`verify.passed=false` 时任务会被编排器判为失败；作业 3 可以直接用这个字段画「校验通过？」菱形。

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
  "summary": "执行摘要",
  "attempts": 1,
  "duration_s": 0.42,
  "fatal": false
}
```

`status` 取 `done` / `failed` / `needs_human`；`mode` 取 `live` / `offline`。编排器据此推进状态机；没有这个文件，编排器就是空转。
`attempts` / `duration_s` 由编排器回填；`fatal=true` 表示重试也没用的失败（预算、鉴权），编排器不会重试。

### 4. 最终成果

- 位置：`assignment-2/outputs/final-project/`
- 必须可运行，并在干净环境复验一次。
- 配套：`integration-report.json`、`test-report.json`。

> **`requirements` 的口径（2026-12-19 变更，作业2 S1 模板）**：从「字符串数组」改成
> **对象数组**，每条带 `id / text / priority / acceptance`，需求编号沿用 `requirement-spec.json` 的编号。
> 这么改是因为作业2 要靠 `id` 把设计任务回指到需求，靠 `acceptance` 判断这条需求能不能判定。
>
> **历史产物仍是字符串数组**（2026-12-19 之前跑的那份就是）。消费方（作业2 的 S1 校验、
> 作业3 的 `handoff.py`）**两种都要收**，否则旧运行记录会从列表里凭空消失——
> 这类"校验口径漂移"不抛异常，只让产物消失，最难查。

## 作业 1 → 作业 3：前端样式与提示词结构（可选产物，不改上面的 6 字段契约）

作业1 新增三个**可选**产物。它们是「多给的东西」，不接也不影响作业2、作业3 的既有流程；
但接了就能解决「不同实现者、不同电脑、不同次数跑出来，界面长得不一样」的问题。

- 文件位置：`assignment-1/outputs/`（或 `runs/web/<run_id>/`）
- **不改动 `design-spec.json`**：顶层仍然严格是 `spec_id / title / goal / requirements / tasks / acceptance` 六个字段，
  作业2 的 S1 校验与作业3 的 handoff 校验都不受影响。

| 文件 | 给谁看 | 关键内容 |
|---|---|---|
| `frontend-spec.json` | 作业3 的前端输入 | `id` `name` `version` `asset` `asset_sha256` `fingerprint` `principles` `tokens{light,dark}` `components[]` `layout` `rules[]` `a11y[]` |
| `frontend-style.css` | 作业3 直接引用 | 一份写死的样式表，贴进实现即可，不改一个字 |
| `prompt-spec.json` | 作业3 展示「想法怎么被理解的」 | `brief_id` `intent` `actors` `scenarios` `capabilities[]` `constraints` `out_of_scope` `ambiguities` `questions` `structured_prompt` |

三条使用约定：

1. **样式是固定的不是生成的**：`frontend-spec.json` 的 `fingerprint` 是这份契约的指纹，同一份设计系统永远是同一个指纹；
   两次运行的产物可以逐字比对。下游只允许引用里面的 token 与组件配方，**不许自己发明色值、圆角与阴影**。
2. **照抄 `frontend-style.css`**：不要重新生成一份「差不多的」样式，那正是成果随机的原因。
3. **可选**：作业3 不读这三个文件也能照常工作；读了就能把前端样式对齐到同一副样子。

### 作业3 读前端契约的约定

- `frontend-style.css` 与 `assignment-1/assets/design-system.css` **是同一份内容、同一份字节**，
  `frontend-spec.json` 的 `asset_sha256` 就是它的 sha256（`6d2198a3…`）——作业3 可以直接比对，不用问作业1 要。
  两份文件统一用 **LF 行尾**，所以哈希对原始字节成立，不存在「换行符不同导致哈希对不上」的问题。
- `design-spec.trace.json` 里也带一份 `frontend` 段（同一份契约，嵌在设计规格内部），
  作业3 只想读一个文件时从那里取即可。
- 指纹算法：作业1 的 `src/frontend_spec.py` 从 token 与硬性规则算出 sha256，
  作业3 **不要自己重算**，直接读 `fingerprint` 字段做比对。

## 运行记录（供作业 3 展示）

- 事件流：每条记录一行 JSON，放到对应组的 `outputs/` 下，文件名组内定。
- 至少记录：时间、阶段、任务/智能体、动作、结果、是否调用了模型。
- 字段名以规范文档 7.2 为准：`ts / stage / actor / action / result / model_called / model / mode`；可另加 `run_id`、`seq` 等不冲突字段。
- `stage` 取值（2026-12-10 增补）：
  - 规范 7.2 已列：`solution-gen | convergence | review | decompose | orchestrate | execute | integrate | test`
  - **作业1 新增两个内部阶段**：`requirement`（需求规格）、`design`（设计规格）。
    作业3 只认原有取值时忽略这两类即可，不影响展示主流程；要完整回放作业1 请一并接收。
  - 事件流由产生方追加写，消费方只读。
- 作业 2 额外提供 `outputs/run-state.json`（运行期状态机快照）和 `outputs/orchestration-plan.json`
  （计划 DAG / 波次 / 关键路径），作业 3 画编排图和任务状态时直接读这两个文件，不用解析源码。

## 约定

- 文件名用小写英文加连字符，不出现中文和空格。
- 产物里不写绝对路径，引用别的组只用相对路径。
- 字段有改动，先改这份契约，再通知对接组。
