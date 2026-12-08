# 作业 2：设计规格 → 编排执行 → 项目成果

> **组内分工定稿：[分工文档.md](./分工文档.md)** —— 规划编排 / 执行交付两段切分、编排计划对接、接口字段骨架、双路径验收都在这里。
>
> **完整演示流程：[流程说明.md](./流程说明.md)** —— 8 个独立阶段、6 类智能体、每阶段可观测可交互，入口 `src/pipeline.py`（原来的 `src/main.py` 精简入口保持不动）。
>
> **可视化执行界面：[visual/](./visual/)** —— 真正在浏览器里驱动后端逐步执行，节点实时变色、人工门可决策、测试脚本可编辑重跑，不是静态看板。

## 流程（从设计规格跑到最终成果，可独立运行）

输入设计规格 → 规格评审 → 任务分解 → 编排器编排 → 各智能体分工执行（可交互）→ 集成 → 测试 → 执行项目 → 输出最终成果。

## 独立性要求

- **不依赖作业 1 也能跑**：`samples/design-specs/` 里自带一份成品设计规格，用它能从分解一路跑到出成果，演示时单独展示这一段。
- **也能接作业 1 的产物**：作业 1 产出的 `outputs/design-spec.json` 放到约定位置后，本组直接读取接着跑。
- 两种输入走同一个入口（`--spec <path>`），不写两套逻辑；换一份符合契约的别的成品规格，同样能跑出成果。

## 分工思路：控制面 / 执行面分离

**编排器是独立模块**，任务分解只让模型提候选计划、由程序做确定性校验，模型只是被调度的节点。两人按这条线切，一人管控制流，一人管执行流，中间用约定的任务信封对接，可并行开发。

### 成员 A：控制面 —— 规格评审、任务分解、编排器

负责文件：`src/main.py`、`src/review.py`、`src/decomposer.py`、`src/orchestrator.py`、`src/events.py`（`src/contracts.py` 两人共定）

- **统一入口**：`src/main.py`，`--spec <path>` 指定输入规格；自带样例与作业 1 产物走同一条通路，字段缺失明确报错。
- **规格评审**：`review.py` 按契约校验字段和验收点覆盖，产出 `outputs/review-report.json`；评审不通过就停下报错，不硬跑。
- **任务分解**：`decomposer.py` 里模型只提候选任务，程序做确定性校验（uid 唯一、依赖存在、无环、需求全覆盖）；任务含 id、role、description、inputs、outputs、depends_on、acceptance、估算。
- **编排器（本组重点交付物）**：`orchestrator.py` 真实实现 DAG 构建、拓扑分层与波次、状态机、并发闸门、超时重试、人工交互点（confirm / reject / retry）；编排结果落成 `outputs/orchestration-plan.json`。
- **事件流**：`events.py` 追加写 `outputs/events.jsonl`，供作业 3 展示；交互反馈由编排器接收，执行侧收到反馈后重做。
- **边界**：不写任何具体智能体的业务代码，不做集成测试，不改执行器。

### 成员 B：执行面 —— 智能体执行、集成、测试、成果输出

负责文件：`src/agents/`（`registry.py` + 各角色 handler）、`src/integrator.py`、`src/tester.py`、`samples/design-specs/`、`outputs/final-project/`

- **角色执行器**：按角色注册 dev / qa / reviewer 等 handler，接收 A 下发的任务信封，调本地大模型生成真实项目代码到工作区。
- **集成**：`integrator.py` 合并各智能体产出、对齐接口、处理冲突，产出 `outputs/integration-report.json`。
- **测试**：`tester.py` 跑项目自带测试（pytest / unittest / node test），只看退出码，产出 `outputs/test-report.json`。
- **成果输出**：可运行的项目 + 产物清单 + 测试报告，放 `outputs/final-project/`；并在 `samples/design-specs/` 准备一份自带成品规格用于独立演示。
- **边界**：不改编排器状态机，只实现 A 定义的执行接口。

## 对接契约（两人先一起定 `src/contracts.py`）

1. **TaskEnvelope**：`{task_id, role, description, inputs, outputs, depends_on, acceptance, estimate}`
2. **A → B**：编排器按 role 调用 `src/agents/registry.py` 里注册的 handler，传入任务信封。
3. **B → A**：执行完写 `outputs/task-results/<task_id>.json`（状态、产出文件、模型调用记录），编排器据此推进状态。
4. **事件**：双方都按规范追加写 `outputs/events.jsonl`；交互点由 A 提供 confirm / reject / retry，B 收到反馈后重做。
5. 输入规格字段以 `../docs/contract.md` 为准。

## 大模型接入

两侧**可以接不同的模型**，都走 `shared/llm/` 同一个入口，只是配置不同：

- **A 侧**（规格评审 / 任务分解）：读 `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`。
- **B 侧**（智能体执行 / 代码生成）：优先读 `LLM_EXEC_API_KEY` / `LLM_EXEC_BASE_URL` / `LLM_EXEC_MODEL`；没配则回退到 `LLM_*`，方便单人演示。

千问（阿里云百炼）示例，写进仓库根 `.env`（已被 gitignore）：

```env
LLM_EXEC_API_KEY=sk-你的key
LLM_EXEC_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_EXEC_MODEL=qwen-plus
```

**两侧模式独立判定**：各自有 key 才走 live，互不当挡路。只有 B 侧 key 时，`--mode live` 会显示 `A侧规划=offline B侧执行=live`，照样能跑出真实生成的成果。

live 模式下 B 侧由模型按任务信封**真实生成项目文件**。生成内容经过四道校验，任一不过就回退模板，保证集成后测试一定通过：

1. Python 语法解析（`ast.parse`）；
2. 契约函数齐全（`todo.py` 必须有 `add` / `list_all` / `mark_done` / `delete` / `main`，测试按这些名字调用）；
3. 测试文件只能 import 真实存在的本地模块（`unittest.mock` 等标准库子模块放行），防止模型臆造模块名；
4. 下游生成时把上游真实模块名写进提示词，减少接口漂移。

`task-results/*.json` 记录 `model_called` / `model` / 是否回退，事件流同步留痕。所有 key 只从环境变量读取，不入库。

## 推进顺序

1. 两人先一起定 `src/contracts.py`：任务信封、执行结果、事件三个结构；
2. A 写 review / decomposer / orchestrator / events，B 写 registry / 执行器 / integrator / tester，各自用 mock 对方模块自测；
3. 联调跑通自带样例全链路；
4. 换一份外部符合契约的规格再跑一次（独立性验收）；
5. 补 README、`tests/` 和样例规格。

## 怎么跑

在仓库根目录执行：

```bash
# 独立跑：用自带样例规格
python assignment-2/src/main.py

# 联合跑：读作业 1 产物
python assignment-2/src/main.py --spec assignment-1/outputs/design-spec.json

# 真实模型：B 侧配 LLM_EXEC_* 即可，A 侧无 key 会自动离线，不挡路
python assignment-2/src/main.py --mode live
```

- 自带样例规格：`samples/design-specs/todo-cli.json`
- 产物输出：`outputs/`（评审报告、编排计划、任务结果、集成报告、测试报告，以及可运行的 `final-project/`）

### 可视化执行界面（真正跑起来给人看）

```bash
python assignment-2/visual/server.py --port 8765
```

浏览器打开 `http://127.0.0.1:8765`。这个界面不是把跑完的结果贴上去，而是**在页面上点「运行」后由后端真实驱动 `src/` 里的模块逐步执行**：

- **流程图实时推进**：8 个阶段节点按 `pending → running → done` 变色，任务按波次逐个亮起，能看到 `running` 中间态；
- **每步可观测**：点节点看产物、耗时、决策、模型调用；事件流按类型过滤和搜索；
- **每步可交互**：人工门支持批准 / 驳回 / 重试 / 跳过，还能单步执行；
- **规格可编辑**：选样例或直接改 JSON，应用配置后按新规格跑；
- **测试环节可改可重跑**：在页面里直接编辑测试脚本，保存后重跑测试并留痕；
- **模式切换**：`offline` 用确定性模板，`live` 调 B 侧配置的模型真实生成项目代码。

产物默认写到 `assignment-2/outputs/web-demo/`，可用 `--output-dir` 改。每次「应用配置」会清理上一轮残留，避免连续演示时把旧文件误判成集成冲突。

## 测试

```bash
python -m unittest discover -s assignment-2/tests -p "test_*.py" -v
```

覆盖契约、评审、分解、编排、B 侧执行器（真实生成 / 代码块清洗 / 契约函数校验 / 接口漂移回退 / import 校验 / 配置独立）、A/B 模式独立判定，以及三条端到端路径：自带样例独立跑、外部规格跑、作业 1 产物联合跑。

## 验收标准

- 用自带样例能独立跑出完整、可运行的项目成果；
- 换一份符合契约的其他设计规格，同样能跑出成果；
- 编排计划可查看，任务依赖与顺序在代码和产物中都能体现；
- 智能体执行流程完整可交互，集成与测试有报告；
- 最终成果是能真实执行的项目，不只是一份说明文档。

## 说明

- 编排器是本组重点：任务怎么分解、谁先谁后、依赖怎么接，要在代码里体现出来，不能只写在文档里。
- 本组不读作业 1、作业 3 的源码；组间只通过契约文件对接。
