# 作业 2：设计规格 → 编排执行 → 项目成果

> 组内分工定稿：[分工文档.md](./分工文档.md)　｜　跨组字段：[../docs/contract.md](../docs/contract.md)
> **验收反馈逐条回应**：[验收反馈回应.md](./验收反馈回应.md)　｜　真实模型证据：[真实模型验收报告.md](./真实模型验收报告.md)
>
> 本组重点：**编排器真实实现**（DAG / 波次 / 关键路径 / 状态机 / 重试 / 超时 / 人工门），
> 模型只提候选，调度决策全部由代码做。
>
> **单文件可视化演示：[作业2-可视化执行.html](./作业2-可视化执行.html)** —— 双击即开、零依赖，
> 浏览器内真实跑完整八阶段：规格可编辑切换、评审/分解/DAG 编排/多智能体并行/测试（可改可重跑）/集成/交付。
> 点流程节点或阶段卡片可展开该阶段详情（状态 / 耗时 / 决策 / 真实产物 / 事件）；点智能体卡片可查看它生成的文件并可重跑；
> 支持单步执行与「上一步」逐级回退。三份内置规格均实测通过，换规格生成不同项目。
> `可视化看板.html` 与它是同一份内容（`tools/build_visualization.py` 负责同步），打开任一即可。
>
> 这两个自检脚本用来证明页面真的能跑，而不是只有一张图：
>
> ```bash
> python assignment-2/tools/check_html.py    # 静态自检：零外部依赖 / JS 语法 / DOM 引用 / 关键交互 / 八阶段完整性
> node   assignment-2/tools/verify_html.js   # 黑盒自检：Node + mini DOM 真实点按钮，46 项断言
> ```
>
> 黑盒自检覆盖：跑通八阶段到 8/8、单步执行与「上一步」逐级回退、节点与阶段卡片展开真实产物、
> 智能体卡片查看生成的 md/代码并重跑、DAG 视图切换、把测试脚本改错后测试真实变红再改回变绿。

## 一条命令跑完

```bash
# 独立跑：自带成品设计规格 → 最终可运行项目
python assignment-2/src/main.py

# 只看前半段（评审 → 分解 → 编排计划），不执行任务
python assignment-2/src/main.py --dry-run

# 换一份别的设计规格（独立性验收）
python assignment-2/src/main.py --spec assignment-2/samples/design-specs/wordcount-cli.json

# 联合跑：接作业 1 的产物
python assignment-2/src/main.py --spec assignment-1/outputs/design-spec.json

# 演示人工门：T1 完成后停下来问 通过 / 驳回返工 / 重跑
python assignment-2/src/main.py --interactive --gates T1
```

产物全部落在 `assignment-2/outputs/`，用 `--output-dir` 可以指到别处（多次运行互不覆盖）。

## 可视化工作台（演示主入口）

```bash
python assignment-2/workbench/server.py --open      # 默认 http://127.0.0.1:8766
python assignment-2/workbench/server.py --port 9000
```

浏览器里能做的事：

- 选设计规格（自带样例 / 作业 1 产出的 `design-spec.json`，有就自动出现在下拉框）→ 选 `auto / offline / live` → 填人工确认点 → 开始运行；
- 顶部八步流水线实时变绿：规格读入 → 评审 → 任务分解 → 编排计划 → 智能体执行 → 集成 → 测试 → 成果；
- **任务分解页**：需求 → 任务的覆盖矩阵、任务表（角色 / WBS 阶段 / 规格引用 / 依赖 / 产出 / 工作量）、候选来源（`llm` 还是 `rule`）；
- **自定义规格**：左侧「自定义设计规格」可以直接粘贴 JSON 或上传文件，点「使用这份规格」后本次运行走 `--spec`，不再受下拉框限制；
- **编排图页**：按波次画的 DAG，关键路径红框；节点可拖动改布局，点节点可改角色/产出/验收/依赖，增删任务；改完点「校验计划」再点「按此计划运行」，会用 `--plan` 直接执行调整后的计划（不重新分解）；
- **执行页**：每个任务的状态 / 尝试次数 / 耗时 / 人工门结果；人工门弹出时可以直接 通过 / 驳回返工 / 重跑；
- **成果页**：最终文件列表（点开看源码）、测试明细与退出码、现场复现命令；
- **日志页**：和命令行完全一致的输出；
- **已有运行（只读）**：左侧下拉可直接加载 `outputs/flow-live` 这类 B 侧 pipeline 产物，
  八阶段 + 6 类专职角色 + 每个节点的模型名都会画进编排图；工具栏可切换「按波次 / 按角色」两种排法，按角色时就是 6 条角色泳道。

> 工作台只是 `src/main.py` 的壳：它起子进程跑同一条命令，按钮通过 stdin 写回 `y / n / r`，
> 调度、重试、状态机仍然只在 `orchestrator.py` 里。页面上所有数据都来自 `outputs/workbench/<run_id>/` 的 JSON，
> 作业 3 可以直接复用，不需要抓页面。

### 另一个执行界面：`visual/`（测试脚本可编辑重跑）

```bash
python assignment-2/visual/server.py --port 8765
```

浏览器打开 `http://127.0.0.1:8765`（工作台默认 8766，两者可以同时开）。
这是另一套可视化入口，直接驱动 `src/pipeline.py` 的八阶段引擎，
侧重点和上面的工作台不同：

- 流程图按 `pending → running → done` 实时变色，任务逐波次亮起，能看到 `running` 中间态；
- 每个阶段有人工门，可批准 / 驳回 / 重试 / 跳过，也能单步执行；
- 设计规格可直接在页面里切换或修改 JSON；
- **测试环节可改可重跑**：页面里编辑测试脚本，保存后重跑并留痕；
- 产物默认落 `outputs/web-demo/`，可用 `--output-dir` 改；每次「应用配置」会清理上一轮残留，避免连续演示误判集成冲突。

两套界面并存，演示时任选一套即可；详细流程见 [流程说明.md](./流程说明.md)。

## 独立性要求（演示重点）

- **默认产物是网页**：不传 `--spec` 时按 `todo-web.json` 跑，交付可在浏览器打开的静态站点（`index.html` + `styles.css` + `app.js`）；`reading-web.json` 是第二份网页样例；
- **不依赖作业 1**：`samples/design-specs/todo-web.json` 是一份完整成品规格，从评审一路跑到最终网页；
- **CLI 是显式可选能力**：`todo-cli.json` / `wordcount-cli.json` 仅在显式 `--spec` 时验证命令行产物，不是默认交付物；同一入口、同一套代码跑到底；
- **也能接作业 1**：`--spec assignment-1/outputs/design-spec.json`，只是输入路径不同，没有第二条代码路径；
- 组间只读契约文件，不读对方源码。

---

## 一、流程与产物

| # | 阶段 | 负责 | 代码 | 产物 |
|---|---|---|---|---|
| 1 | 读入规格 + 校验字段 | A | `src/review.py` `load_spec` | —— |
| 2 | 规格评审（规则 + 模型） | A | `src/review.py` | `outputs/review-report.json` |
| 3 | 任务分解（候选 + 确定性校验） | A | `src/decomposer.py` | `outputs/task-list.json` |
| 4 | 编排（DAG / 波次 / 关键路径 / 策略） | A | `src/orchestrator.py` | `outputs/orchestration-plan.json` `.md` |
| 5 | 按计划派发 + 状态机 + 人工门 | A 调度 / B 执行 | `src/orchestrator.py` `src/agents/` | `outputs/task-results/*.json`、`run-state.json`、`events.jsonl` |
| 6 | 集成 | B | `src/integrator.py` | `outputs/integration-report.json` |
| 7 | 测试 + 干净环境复验 | B | `src/tester.py` | `outputs/test-report.json` |
| 8 | 最终成果 | B | —— | `outputs/final-project/` |

事件流 `outputs/events.jsonl` 每一行都带 `run_id` / `seq` / `task_id` / `wave` / `attempt` / `status`，
作业 3 可以直接按 run 回放。

---

## 二、A 侧怎么实现的

### 1. 规格评审 `src/review.py`

两道评审叠在一起，**规则负责门禁、模型负责发现问题**：

- **规则评审（永远执行）**：必填字段、REQ 编号唯一且可追溯、验收标准是否可验证、
  规格自带任务的依赖是否合法（成环会报出具体环路径）。评分 = 完整性 0.4 + 可追溯 0.3 + 可验收 0.3。
- **模型评审（live 模式）**：让模型以评审员身份输出 `{conclusion, gaps, ambiguities, non_acceptable, suggestions}`，
  和规则发现合并；模型输出不合法就只保留规则评审，不阻塞流程。

结论分三档：

| 结论 | 触发条件 | main 的行为 |
|---|---|---|
| `no-go` | 规则发现硬缺口（缺字段、编号重复、依赖非法…） | 打印缺口，返回 2 停下 |
| `go-with-risks` | 规则通过，但模型提了风险 | 继续跑，风险写进报告和事件流 |
| `go` | 两边都没意见 | 继续跑 |

> 为什么默认不让模型的 no-go 直接拦流程：**门禁必须确定性、可复现**，模型只负责「发现问题」，
> 全部意见记在 `risks` / `findings` 里供人判断。想按模型意见严格拦截就加 `--strict-review`。
> 实测千问会把「没写细、建议加字段」也归到 gaps，所以提示词里还专门区分了「阻塞项」和「建议」。

`review-report.json` 字段：`conclusion`、`model_conclusion`、`risks`、`gaps`、`scores`、
`findings[{code,severity,message,ref}]`，作业 3 可以直接画评分和问题清单。

### 2. 任务分解 `src/decomposer.py`

**模型只提候选，程序做裁决。** live 模式让模型出 `{"tasks":[...]}`，
解析失败或校验不过就把错误回喂给模型改一版（最多两版），还不行就退回规则分解。

确定性校验（`validate_tasks`）八条，任何一条不过都不允许进编排器：

1. 任务号唯一；
2. **任务粒度合理**：不超过 `max(4, 2×需求条数)`，一条需求最多拆两个任务；
3. **产出文件不冲突**：两个任务不能写同一个文件（否则集成阶段互相覆盖）；
4. 依赖的任务必须存在；
5. 依赖不能成环，报错要给具体环路径（如 `T3→T5→T3`）；
6. 每个任务有 `spec_ref` 且能追溯到规格里的需求条目；
7. **每条需求至少被一个任务覆盖**（覆盖矩阵见 `task-list.json`）；
8. 任务有描述、有角色、有产出文件，数量在 `[1, 15]` 内。

**显式计划优先**：如果设计规格里已经写了 `tasks`（作业 1 的产物可能带），规则分解先按它拆，缺的需求再自动补任务，覆盖矩阵仍然完整。

规则分解的依赖不是简单串行：dev 任务并行排在第一波，qa / reviewer 依赖全部 dev 任务收口，
所以 3 条需求的样例会排出 `W1: T1` / `W2: T2 ∥ T3` 两波，而不是三波串行——并行度是排出来的，不是写死的。
live 模式提示词里也明确要求「只写真实依赖，qa/reviewer 依赖 dev 即可，不要串成一条链」。
每个任务还会按角色归到 **WBS 阶段**（需求分析 / 架构设计 / 实现 / 集成 / 测试 / 评审 / 交付），
参考组 1 的「阶段 → 任务 → 依赖」模型。

### 3. 编排器 `src/orchestrator.py`（本组重点）

**规划期**（`build_plan`）：

- `depends_on` → DAG → Kahn 拓扑分层 → 波次（同波可并行）；
- 按 `estimate` 加权算**关键路径**，并给出 `max_parallel`、`parallel_gain = 总工作量 / 关键路径`；
- **WBS 两级**：任务按 `phase` 归到阶段（`plan.phases`），阶段顺序固定且必须与依赖一致；
- **CPM 调度明细**：正推 `ES/EF`、逆推 `LS/LF`、算 `slack`，输出 `plan.schedule`（`total_duration / layers / critical_tasks`），
  等价于组 1 的「分层编排 + CPM 关键路径」；
- 策略可配置：`max_retry / retry_backoff_s / timeout_s / max_parallel / on_failure / human_gates / final_gate`；
- 落盘 `orchestration-plan.json`（机器读）+ `orchestration-plan.md`（人看：波次表 + mermaid 图）；
- **计划版本**：每次校验通过另存一份 `plan-vN.json` 不可变快照，`plan_version` 写进计划、事件流和 `run-state.json`，能追溯「这次跑的是哪一版计划」。

`validate_plan` 再查一遍：任务号唯一、依赖存在、无环、波次覆盖且不违反依赖、
阶段覆盖且阶段顺序不违反依赖、关键路径每一步都真的是一条依赖边。计划不合格 main 返回 3。

**运行期**（`run_plan`）：

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> ready: 依赖全部 done
    ready --> running: 派发给执行器
    running --> done: done
    running --> failed: failed / 异常 / 超时
    failed --> retrying: attempts ≤ max_retry
    retrying --> running: 带 feedback 重跑
    done --> needs_human: 命中 human_gates
    needs_human --> done: 通过
    needs_human --> rejected: 驳回
    rejected --> running: 返工（默认 1 次）
    rejected --> blocked: 返工次数用尽
    pending --> skipped: 上游失败
```

- **并发**：同一波次按 `max_parallel` 分组并发执行，用 daemon 线程，超时不会拖住进程退出；
- **超时**：单任务 `timeout_s` 到点标记失败并进入重试；
- **重试**：`max_retry` 次，失败原因写进下一次的 `TaskEnvelope.inputs.feedback`；两次之间按 `retry_backoff_s` 指数退避（上限 `retry_backoff_max_s`）；执行侧标记 `fatal=True` 的失败（预算/鉴权这类，重试也没用）直接不重试；
- **失败传播**：`on_failure=continue` 时只把依赖它的下游任务标 `skipped`；`abort` 时整轮中止；
- **人工门**：`human_gates` 命中任务号 / `role:qa` / `all` 时停下等人，
  支持 `approve / reject（返工一次后再问）/ retry`；工作台里还能**先把产物改掉再通过**
  （改的是 workspace 里的真实文件，集成时会带进最终成果）；`--interactive` 走终端交互，`--auto` 自动通过并留痕；
- **证据判定**：执行侧声称 `done` 时，编排器检查声明的产出文件是否真的存在（`verify_outputs`，默认开），缺失就判失败；每个任务的校验结果写进 `run-state.json` 的 `tasks[*].verify`（`passed / checks / detail`），编排图上画成任务卡后的菱形校验节点；
- **断点续跑**：`--resume` 读 `run-state.json`，已完成的任务直接沿用结果，只跑没完成的；
- **断点状态**：每次状态变化都原子写 `run-state.json`（任务状态、尝试次数、耗时、门结果、计数、计划版本），
  作业 3 可以直接渲染进度；进程被杀掉后状态仍在，能看出卡在哪个任务。

### 4. 事件流 `src/events.py`

在 `shared/observability/EventLog` 上加 `run_id`、`seq` 和结构化扩展字段，
仍然是 JSON Lines、只追加不覆盖，旧事件（没有 run_id）也能正常读。

---

## 三、B 侧（执行与交付）

- `src/agents/registry.py`：按 role 注册 analyst / architect / coder / test-engineer / reviewer / delivery handler，
  接 `TaskEnvelope` 产出真实文件；live 模式由模型按信封生成，**六道校验**：
  ① Python 语法（`ast.parse`）② 契约函数齐全 ③ import 的本地模块真实存在 ④ 上游模块名透传
  ⑤ **行为探针**：在临时目录里真的调一遍 `add → list_all → mark_done → delete`，确认 `delete` 之后列表真的为空
  ⑥ **测试可跑**：生成的 `test_*.py` 必须当场跑通，跑不通说明它引用了不存在的接口。
  任何一道不过 → 把报错原文回喂给模型让它自己修一版 → 仍不过才回退模板，并在任务摘要里写清原因。
  探针的意义：静态检查看不出「delete 只标记不删除」这类逻辑错，只有真跑才知道。
- `src/integrator.py`：合并产出、记录缺失与冲突；
- `src/tester.py`：跑 `unittest discover`、真实执行入口、复制到临时目录做干净环境复验，只看退出码；
- `src/evaluation.py`：**三层评测体系**（流水线 S9 / 一键入口都会跑）：技术层（能不能）/ 业务层（值不值）/ 体验层（好不好用）三层打分，
  北极星指标「交付可信度」自上而下拆成指标树，严重错误单独加权一票否决，阶段切换由「数据达标 + 连续次数」量化触发。
  产出 `evaluation-report.json` + `evaluation-report.md`，证据包会自动收录。
- `src/remediation.py`：**评测后处置闭环**（流水线 S10）：对评测不通过的结果分诊（rerun/regenerate/human_review/block），
  沿升级链逐级处理并复评，产出 `remediation-report.json` + `remediation-report.md`。执行器由流水线注入，内核零依赖可单测。
- `src/evaluators.py`：**评估器族**（流水线 S11）：规则 / LLM-as-Judge / 小模型快评三种评估方式，9 类评估器（多轮记忆、忠实度防幻觉、工具选择、计划、反思、观察和回答相关性等），`EvalPack` 把多个评估器组合成评测包；离线降级为确定性启发式并如实标注，不伪称调用模型。
- `src/traces.py`：**trace 采集与筛选**：从事件流还原行为轨迹并转成多轮 `history` 输入，确定性分层采样（小数据全量、大数据 5%–10%，严重错误/失败/低分高价值案例强制保留）。
- `src/attribution.py`：**出错归因 + 回归沉淀**：bad case 归因到工具/记忆/计划/反思/观察/内容/环境，沉淀 `regression/cases.jsonl`（内容指纹去重），回归门禁按「原判坏的评估器必须转好」验收。

> 提示词里会带本轮设计规格的标题 / 目标 / 需求清单（读 `outputs/<run>/input-spec.json`），
> 否则模型容易凭空想象业务——比如把「命令行待办工具」写成一套带 API 网关和 PostgreSQL 的微服务架构。

B 侧细节以 `src/agents/registry.py` 文件头注释为准。

### 三层评测体系 `src/evaluation.py`（答辩重点：评测怎么搭）

评测不再只看「测试过没过」，而是立体分三层，把「能不能 / 值不值 / 好不好用」分开看：

| 层 | 三级指标 | 数据来源 |
|---|---|---|
| 技术层 · 能不能 | 单测通过率、干净环境复验、生成内容校验、接口一致性、**验收充分度** | `test-report.json` / `integration-report.json` / `task-results/` / `acceptance-matrix.json` |
| 业务层 · 值不值 | 任务完成率、产物齐全度、自动化率（省人工）、无返工率、**规格评审质量** | `run-state.json` / `task-results/` / `delivery-report.json` / `review-report.json` |
| 体验层 · 好不好用 | 产出可用率、首轮通过率、**交付文档实质度**（NPS 对内部工具标 N/A） | `test-report.json` business-acceptance / `final-project/*.md` |

- **达标型 vs 深度型指标**：前 10 项是「达标型」饱和二值（跑通即 1.0），另加 3 项「深度型」连续指标让同样跑通的运行也能分高低——
  验收充分度 = 验收标准绑定证据比例（`acceptance_ratio`，实测 0.667~1.0）、
  规格评审质量 = `review.scores.overall`（实测 0.9~0.94）、
  交付文档实质度 = 交付 `.md` 字符数 / 2000 封顶（模板占位 0.34 vs 真实模型生成 1.0）。
  深度指标权重压得低（每层 17%~26%），完美交付仍满分，只有真实质量缺口才扣分；
  数据缺失一律 N/A 不参与，绝不臆造。历史 run 重算后分数从清一色 1.0 变为 0.92 / 0.94 / 0.98 三档。
- **北极星指标**：交付可信度 = 三层按阶段权重加权 − 严重错误扣分；`metric_tree` 字段给出「北极星 → 三层 → 15 项三级指标」的完整拆解。
- **严重错误一票否决**：测试失败 / 用例 FAIL / 产物缺失 / 功能仅骨架 / 主模块与测试脚本对不上 / 接口不一致 / 评审 no-go 等单独标记，权重 0.15/个且触发 `gate_passed=false`、档位 `blocked`，**不与普通小瑕疵平均**。评测刻意不改 CLI 机械通过契约——它是诊断层，作业 3 读报告展示。
- **动态阶段切换（可量化，回答「什么时候切」）**：

  | 切换 | 条件 | 连续次数 |
  |---|---|---|
  | 离线模板链路 → 接入模型 | 技术层 ≥ 0.90 且严重错误 = 0 | 2 次 |
  | 接入模型 → 全流程复测 | 业务层 ≥ 0.85 且任务完成率 = 100% 且严重错误 = 0 | 2 次 |
  | 全流程 → 常态化 | 北极星 ≥ 0.90 且严重错误 = 0 且返工率 ≤ 10% | 3 次 |

  触发类型写死为「数据达标 + 连续次数（非时间驱动）」，历史存 `evaluation-history.jsonl`，避免拍脑袋。

- 复现：`python src/pipeline.py --mode offline --output-dir outputs/eval-demo`，看 `evaluation-report.json/.md`；
  单跑评测 `python src/evaluation.py --output-dir <dir> --history <history.jsonl>`。
  权重/阈值可配：`evaluate_run(..., layer_weights=..., metric_weights=...)` 与模块级 `PHASES`。

- **为什么报告里都是 1.0 / 怎么让分数有真实差异？**（答辩高频质疑：分数是不是写死的）
  两条原因，都已解决：
  1. *幸存者偏差*：流水线 S06 测试不过就停下，只有全绿的运行才会走到 S09 评测并落盘。
     判分对输入敏感——`python tools/demo_score_sensitivity.py` 用同一份全绿产物注入 11 类缺陷，
     北极星从 1.0 一路降到 0.61、档位覆盖 excellent/pass/blocked，证据在 `outputs/score-sensitivity-demo/`。
  2. *指标饱和*：原 10 项达标指标跑通即满分，无梯度。已加 3 项质量深度指标（见上），
     历史 run 重算后分数从清一色 1.0 变为 0.92 / 0.94 / 0.98 三档，差异全部来自真实产物。
  两种验证都落在 `outputs/`：缺陷注入看 `score-sensitivity-demo/`，真实质量差异看各 run 的
  `evaluation-report.md`（三级指标明细里能看到 3 个深度指标的值）。
  单场景核对：`python src/evaluation.py --output-dir <dir>`。

### 评测后处置闭环 `src/remediation.py`（答辩重点：评测不通过之后怎么办）

评测只说"好不好"，处置闭环决定"不好之后怎么办"。答案不是笼统重跑、也不是一刀切转人工，而是**分诊 + 升级 + 复评**：

- **5 种处置**：`accept` 放行 / `rerun` 原样重跑 / `regenerate` 错误回喂重生 / `human_review` 人工审核 / `block` 终止。
- **分诊规则**：14 种严重错误码各有初始处置（`SEVERE_ROUTE`）——执行/环境类 → rerun，内容/产物质量类 → regenerate，需求/规格类（no-go）→ human_review；多个错误取最重动作；无严重错误但低分按最低维度分流；数据不足 → human_review。未知错误保守按 regenerate，绝不误放行。
- **升级链**：`rerun`（预算 2）→ `regenerate`（1）→ `human_review` → `block`。每轮执行后重新评测，**量化判改善**（严重错误↓ 或 档位↑ 或 北极星 +0.02），改善则同级重试、连续停滞或预算耗尽则升级；最大 8 轮护栏。预算/阈值/分诊表全部可配。
- **真实接入**：`pipeline.py` 的 **S10** 是执行器——rerun 真重跑测试→集成→交付，regenerate 真重派智能体，human_review 接人工门；S9 改为纯诊断不阻断。每轮发 `remediation-*` 事件，作业 3 可回放。`main.py` 一键入口出处置计划。
- **可独立测试**：内核只做决策与记账、动作由调用方注入（`executor`），`executor=None` 时 dry-run 只出计划。
- 复现：`python src/pipeline.py --mode offline --output-dir outputs/remediate-demo` 看 `remediation-report.json/.md`；单看分诊 `python src/remediation.py --report <evaluation-report.json>`；调预算 `--remediation-rerun 3`。

### 线上评测完整流程 `src/evaluators.py` + `src/traces.py` + `src/attribution.py`（流水线 S11）

Agent 评测夹在软件工程（CI/CD、单测、回归）和模型训练（benchmark、训练/测试集）之间，评测器是核心。三层评测（S9）和处置（S10）解决"离线产物好不好 / 不好怎么办"，S11 补齐"线上评测怎么跑"的 7 步闭环：

1. **采集 traces**：从 `events.jsonl` 还原行为轨迹，事件转成多轮 `history`[{role,content,ts}] 输入格式；
2. **筛选 traces**：≤20 条全量纳入，量大按 5%–10% 抽样（`--trace-rate`），严重错误/失败/低分/闸门驳回/模型调用的高价值案例**强制保留**，稳定哈希 + seed 可复现；
3. **评测任务**：`EvalPack` 把多个评估器组合成一套评测包，支持三种评估方式——
   - 规则：写死判定，复杂场景可挂 sandbox 回调（规则评估的拓展）；
   - LLM-as-Judge：判多轮记忆、工具选择、忠实度这类规则不好覆盖的，走 `shared/llm` 统一客户端；
   - 小模型快评：用便宜的小 model（`LLM_SMALL_MODEL`）快速二值预判，降本；
4. **收 bad case**：好 case 影响不大，重点收 bad case；缺基准信号判 N/A、不当成功；
5. **归因**：按评估器类型 + 错误码 + 理由关键词确定性打分，定位工具/记忆/计划/反思/观察/内容/环境，给主因 + 次因 + 证据 + 置信度；
6. **沉淀回归**：bad case 连同归因写入 `regression/cases.jsonl`，内容指纹去重、带版本号；
7. **回归门禁**：按「当初判坏的那个评估器必须转好」验收（堵住"别的评估器通过就算修复"的假阳性），通过才 `verdict=ready` 上线。

- **离线诚实降级**：`--mode offline` 时 LLM-as-Judge / 小模型都降级为确定性启发式，`mode` 如实写 `offline-heuristic`，绝不把 mock 当成模型评判；live 才真调模型并记 usage。
- 复现：`python src/pipeline.py --mode offline --output-dir outputs/online-eval-demo` → 看 `online-eval-report.md`；调采样 `--trace-rate 0.1 --trace-seed 7`；单跑 `python src/evaluators.py --case <case.json>` / `python src/traces.py --output-dir <dir>`。

### 节点验证回执 `src/verification.py`（P0：让每个节点可交付、可验证）

课程反馈的核心判据：编排本身不是壁垒，**把模糊标准变成可靠的自动验证体系**才是；真实流程里每个节点都应可交付、可验证。本模块把「验证」从 summary 文字变成节点的一等数据：

- **每阶段交回执**：`checker / inputs(SHA256) / outputs(SHA256) / passed / evidence / detail`，落进 `stages/NN-key.json` 的 `verification` 字段；**没交回执就标 `unverified`**，异常阶段写明原因，绝不默认为成功。
- **哈希复验**：收尾时把回执哈希刷新到最终态（`hash_scope: final`），`verification-report.json` 汇总 verified/unverified/passed/failed；产物事后被改，`recheck()` 会点名，防止回执自证清白。
- **诊断与机械分层**：S9/S10 的 `passed` 只证明「评测/处置跑完落盘」，闸门结论写进 detail；`verification`/`evaluation` 的未通过都不改 CLI 退出码。
- 逐节点检查器见 `节点可验证性-差距与改造方案.md`（P1 验收矩阵 / P2 通用契约 / P3 成本隔离均已实现）。
- 复现：`python src/pipeline.py --mode offline --output-dir outputs/flow` → `verification-report.json`；单测 `python -m unittest discover -s tests -p "test_verification.py"`。

### 验收断言矩阵 `src/acceptance_matrix.py`（P1：把模糊标准变成可执行断言）

老师反馈的落点：验收标准不再靠「能/可/通过」关键词判可验收，而是翻译成可执行断言并绑定真实运行结果：

- **静态判定**（S2 `review._is_verifiable`）：文本能归类成具体断言（CLI / 单测 / 退出码 / 产物 / 输出）才算可验收；
- **动态绑定**（S8 封存后）：每条断言按类型找 `test-report.json` / `delivery-report.json` 里的真实 check（含嵌套 CLI 探针），记录命令、退出码、通过状态；无证据标 `unverifiable` 不当通过；
- **`acceptance-matrix.json`**：验收断言表 + 需求覆盖表（用任务真实执行状态判定），`verdict=hold` 表示有失败/无证据断言或需求未全验证；不放宽机械退出码；
- 不造假关联：验收文本没写 REQ 编号就留空，不按序号硬对齐。
- 复现：`python src/acceptance_matrix.py --spec samples/design-specs/todo-web.json --output-dir outputs/flow`；单测 `python -m unittest discover -s tests -p "test_acceptance_matrix.py"`。

### 通用验证契约 `src/general_verification.py`（P2：未知业务也能验证）

老师反馈的落点：`detect_kind` 认不出的业务不再一律判死，改跑与业务无关的通用验证契约（接入 `acceptance.business_check` 的 skeleton 分支）：

- **四件套**：语法可编译 / 入口能启动 / 声明产物齐全 / 输出结构自洽；倡导 JSON 但不强制，避免把 todo 口径套到所有业务；
- **一票否决**：显式骨架头、语法错、入口起不来、自带测试套件红；空目录因无可验证证据判未通过；
- **N/A 不当失败**：规格没声明产物就不查齐全度；`detect_kind` 语义不变，机械退出码不变。
- 复现：`python src/general_verification.py --project-dir <dir> --spec <spec.json> --output <report>`；单测 `python -m unittest discover -s tests -p "test_general_verification.py"`。

### 用量汇总与执行隔离 `src/usage_ledger.py` / `src/execution_sandbox.py`（P3）

- **用量**：`shared.llm` 的调用钩子默认关闭，流水线开跑挂上、结束清除；汇总调用次数 / 按模型 token 到 `usage-report.json` 和 `pipeline-report.json` 的 `usage` 字段；offline 也如实记账，缺 usage 记 0 不猜；
- **隔离**：通用验证的入口在临时目录副本里执行（副作用不污染产物），统一超时默认 30s、封顶 120s；
- 复现：流水线跑完看 `usage-report.json`；单测 `python -m unittest discover -s tests -p "test_usage_and_isolation.py"`。


---

## 四、接口契约（A ↔ B）

字段定义在 `src/contracts.py`，双方只认这里：

| 结构 | 方向 | 关键字段 |
|---|---|---|
| `TaskEnvelope` | A → B | `task_id / role / description / inputs / outputs / depends_on / acceptance / spec_ref / estimate` |
| `TaskResult` | B → A | `task_id / status(done,failed,needs_human) / outputs / model_called / model / mode / feedback / summary / fatal` |
| `OrchestrationPlan` | A → 所有人 | `tasks / dag / waves / critical_path / policies / edges / metrics / run_id` |
| `run-state.json` | A 落盘 | 每个任务的 `status / attempts / duration_s / gate_action` + 全局 `counters` |

`TaskEnvelope.inputs.feedback` 是驳回/重试时传给执行侧的人类反馈，B 侧不用改接口就能收到。

---

## 五、大模型接入

分工文档第 6 节要求「至少一人接，推荐两人都接」：**A 接规划/评审模型，B 接执行/编码模型**。
两侧都走 `shared/llm/` 同一个封装，只是环境变量不同：

| 侧 | 用途 | 环境变量 | 没配时 |
|---|---|---|---|
| A | 规格评审、任务分解 | `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` | 自动 `offline`，走规则评审 + 规则分解 |
| B | 智能体执行、代码生成 | `LLM_EXEC_API_KEY` / `LLM_EXEC_BASE_URL` / `LLM_EXEC_MODEL` | 回退到 `LLM_*`，仍然没有就 `offline` 用模板 |

### 接千问（阿里云百炼）三步

1. 打开 [百炼控制台](https://bailian.console.aliyun.com/) → 开通 → 「API-KEY」页创建一个 key；
2. 在仓库根目录新建 `.env`（已被 `.gitignore` 排除，**不要提交**），内容：

```env
# A 侧：规格评审 / 任务分解
LLM_API_KEY=sk-你的key
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen-plus

# B 侧：代码生成（与 A 用不同模型也可以，比如 qwen-turbo）
LLM_EXEC_API_KEY=sk-你的key
LLM_EXEC_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_EXEC_MODEL=qwen-plus
```

3. 自检（不装第三方包，只看配置和连通性）：

```bash
python assignment-2/tools/check_llm.py          # 两侧都测
python assignment-2/tools/check_llm.py --json   # 顺带测 JSON 模式（评审/分解要用）
```

> 免费额度：百炼新用户按模型发放免费 token（常见是每个模型 100 万，**有效期 90 天**，
> 从开通/模型发布起算），具体以控制台「模型用量 → 免费额度」为准。
> 我们一次全链路大约几千 token，演练几十次也用不完。

### 怎么确认「真的调到了模型」

跑 `python assignment-2/src/main.py --mode live`，看三个地方：

1. 终端第一行：`A侧规划=live  B侧执行=live`；
2. `outputs/review-report.json`：`reviewer` 变成 `rules+llm`、`model_called: true`、`model` 是真实模型名；
3. `outputs/task-list.json`：`source` 是 `llm`（不是 `rule`），`outputs/task-results/*.json` 里 `model_called: true`。

### 模型不给力时会怎样（答辩要能说清）

- 评审模型输出不是合法 JSON / 调用失败 → `review-report.json` 里 `mode` 会老实写 `offline`，
  `findings` 里有一条 `llm_unavailable`，流程退回规则评审继续；
- 分解模型连续两版没通过六条校验 → `task-list.json` 的 `source` 写成 `rule（模型连续两版未通过校验，回退规则分解）`，
  不会把坏计划塞进编排器；
- 也就是说：**模型是增强项，不是单点故障**。这也是分工文档「至少一人接」能成立的原因。


---

## 六、命令清单

| 命令 | 用途 |
|---|---|
| `python assignment-2/src/main.py` | 自带样例全链路（默认 `--mode auto`） |
| `--spec <path>` | 指定规格（作业 1 产物 / 外部团队的规格） |
| `--plan <path>` | 跳过评审/分解，直接执行一份（人工调整过的）编排计划 |
| `--dry-run` | 只跑评审 + 分解 + 编排，产出计划就停 |
| `--resume` | 断点续跑：读 `outputs/run-state.json`，已完成任务跳过 |
| `--mode live\|offline\|auto` | 模型模式，两侧独立判定 |
| `--interactive` | 人工门改终端交互（演示用） |
| `--strict-review` | 模型判 no-go 时也拦流程（默认模型意见只记风险） |
| `--gates T1,role:qa,all` | 配置人工确认点 |
| `--final-gate` | 全部任务完成后、集成之前再加一道验收门 |
| `--max-retry N` / `--max-parallel N` / `--timeout S` / `--retry-backoff S` | 覆盖调度策略（退避按指数增长，上限 `retry_backoff_max_s`） |
| `--policy policy.json` | 策略文件（字段同 `policies`） |
| `--fresh` | 清空**本次运行**的产物再跑（同级的历史 run 目录保留，演示证据不会丢） |
| `--debug-task "T1=fail:1,T2=fail:always,T3=slow:3"` | 仅演示/自测：注入失败或延迟，用来稳定复现重试 / 跳过 / 超时 |
| `python assignment-2/tools/demo_score_sensitivity.py` | 评分敏感性实验：注入 11 类缺陷，证明分数随输入变化、非写死 |

> ⚠️ `--fresh` 会删掉目标目录里上次运行的 `final-project`、`test-report.json` 等产物（命令行会打印清理清单）。
> 演示 live 时请用 `--output-dir outputs/run-live`，**不要对默认的 `outputs/` 加 `--fresh`**，
> 否则标准离线产物会被清空、只剩一份 dry-run 结果。

---

## 七、演示脚本（约 5 分钟）

1. **看计划**：`--dry-run`，投屏 `orchestration-plan.md` 的波次表和 mermaid 图，说明 3 个任务排成 2 波、关键路径 T1→T2；
2. **跑全链路**：`python assignment-2/src/main.py`，展示评审 go → 分解 → 执行 → 集成 → 测试 → `final-project`；
3. **人工门**：`--interactive --gates T1`，故意驳回一次再通过，展示 `run-state.json` 里 `attempts=2`、`gate_action=approve`；
4. **失败与重试**：`--debug-task "T1=fail:always"`，展示 T2/T3 被标 `skipped`、进程返回 4 而不是静默成功；
5. **换规格**：`--spec samples/design-specs/wordcount-cli.json --output-dir outputs/run-wordcount`，证明入口不认死规格；
6. **真实模型（可选）**：`--mode live --output-dir outputs/run-live --fresh`，对比 `outputs/run-live/` 与离线 `outputs/`：
   `review-report.json` 的 `reviewer=rules+llm`、`model_called=true`、`risks` 非空，
   `task-list.json` 的 `source=llm`——模型提的任务和规则拆的不一样，但都过同一套校验。

---

## 八、测试

```bash
python -m unittest discover -s assignment-2/tests -p "test_*.py" -v
```

86 个用例，覆盖：

- 契约结构往返；
- 评审：go / go-with-risks / no-go、REQ 编号缺失 / 重复、模型意见默认只记风险、`--strict-review` 时才拦、
  模型没响应时回退规则并如实标 offline；
- 分解：规则依赖与波次、产出文件从需求文本提取、覆盖矩阵、未覆盖需求报错、粒度上限与产出冲突、
  模型输出不合法回退规则；
- 编排计划：拓扑波次、加权关键路径、边与指标、波次违反依赖、成环路径、任务号重复；
- 运行期：失败重试后成功、失败跳过下游、超时标记失败、人工门驳回返工后再通过、needs_human 自动放行、run-state 落盘；
- 入口：`--dry-run` 不执行、no-go 退出码 2、第二份规格端到端跑通；
- B 侧：真实生成 / 代码块清洗 / 契约函数校验 / import 校验 / 配置独立 /
  行为探针（delete 只标记不删除会被拦下）/ 探针失败后带反馈重生成 / 两版都坏才回退模板 /
  缺 `__main__` 守卫被拦下 / 生成的测试当场跑不通会被退回；
- 功能验收：wordcount 真实模板用已知文本核对行数/词数/字符数、回显桩被判「功能未完成」、无法识别规格只给骨架；
- 暂停续跑：暂停后不启动后续任务、`rerun` 重跑指定任务、`human_edited` 文件不被覆盖且来源标 human；
- 三条端到端路径：自带样例、换规格、作业 1 产物。

---

## 九、验收对照

| 规范要求 | 本组实现 |
|---|---|
| 一条命令从规格跑到成果 | `src/main.py` 唯一入口 |
| 换一份别的规格也能跑 | `wordcount-cli.json` + 同一入口 |
| 编排产物可查看，依赖与顺序在代码和产物里都有 | DAG / waves / critical_path / edges / metrics + `orchestration-plan.md` |
| 智能体流程完整可交互 | 状态机 + `--interactive` 人工门（通过 / 驳回返工 / 重跑） |
| 失败重试、超时、人工确认点可配置 | `policies` + `--policy` / 命令行覆盖 |
| 集成与测试有报告 | `integration-report.json` / `test-report.json` |
| 最终成果能真实执行 | `final-project/`（unittest + 真实执行 + 干净环境复验） |
| 运行记录可被作业 3 展示 | `events.jsonl`（run_id/seq/结构化字段）+ `run-state.json` |

---

## 十、已知限制（答辩时主动说，比被问出来好）

1. **离线模式是确定性骨架**：没有 key 时，非待办项目由模板生成可运行骨架（`--help`、`--json`、冒烟测试都能过），
   但业务逻辑要等 live 模式由模型真实生成；离线模式的价值是让全链路可复现、可答辩、不依赖网络。
2. **超时是「标记失败」而不是「杀掉线程」**：Python 线程杀不掉，超时后任务线程可能还在后台收尾；
   真实工程里应该用子进程或可中断的执行器，这里为了不引入额外依赖做了简化。
3. **关键路径用 estimate 近似**：不是真实耗时，规划期还没有历史数据，用工作量点数代替。
4. **并发收益在离线模式下看不出来**：任务都是毫秒级，`--debug-task T1=slow:2` 可以人工放大差异。

---

## 十一、后续迭代参考（老师课堂建议，不强制）

老师在课上看过其他组的实现后给了两点建议，记录在这里供后续扩展：

| 建议 | 本组现状 | 处理 |
|---|---|---|
| WBS 分解 + 分层编排，产出质量压在验证充分度上 | `decomposer.py` 按需求拆任务；A 侧规划 / B 侧执行分层；测试可改可重跑，业务验收用已知输入核对实际输出 | 已有，继续保留 |
| 集成再拆接口测试 / e2e / review 三节点，回退统一收口到 review | 目前集成一步（合并 + 接口对齐 + 干净环境复验），人工门在阶段层统一收口 | 轻量 CLI 暂不拆，大型项目再展开 |
| 多层组织，区块之间加主 DEV 对接与编排 | 当前扁平波次派发；编排图支持按角色排与任务级人工确认点 | 先做轻量版，不为演示硬加层级 |
| 大型项目警惕上下文爆炸、报告洪水 | 事件流限量、产物分工作区 / 集成 / 交付三档，页面只展示摘要与当前阶段详情 | 已有，后续继续控制日志与中间报告体积 |

老师也说明这只是借鉴、不作迭代依据，主流程保持八阶段、能跑通、演示清楚。
