# 答辩梳理 · B 侧工作与实验室演示包对照

> 用途：答辩前 30 分钟过一遍，合上电脑能讲清楚"我做了什么、演示里点哪里、证据在哪"。
> 演示包：`C:/Users/suimu/OneDrive/26秋/软件工程/小组/FlowPilot-第十组-Windows64-v7-实验室完整演示/FlowPilot`
> 源码仓：`C:/Users/suimu/Documents/GitHub/scheduler-project`（`assignment-2`，B 侧）
> 两个关键版本：源码仓含完整 B 侧评测模块；演示包是**封存运行证据 + 展示前端**，源码裁剪过，评测报告是完整版跑出来的。

---

## 0. 一句话定位（背下来）

> 我负责的是作业 2 的 **B 侧执行与交付**：把 A 侧给的设计规格，经过多智能体分工执行，变成可运行的最终成果，并用一套三层评测 + 证据体系证明它可信、可回放、可交付。
> 我不做需求收敛，不改 A 侧的编排状态机；我只从 A 侧接 `orchestration-plan.json` 和 `TaskEnvelope`，按角色分发执行，回写 `task-results/<id>.json`。

---

## 1. 全局：三次作业是一条链

```
作业1 需求讨论 → 设计规格  ──docs/contract.md──▶  作业2 规格 → 可运行成果  ──events.jsonl + 产物──▶  作业3 可视化演示
                                                        ▲
                                                     我在这里
```

- 三组只通过契约文件对接，`shared/llm/` 是统一模型入口，每组独立可跑。
- 演示包里的三个入口正好对应：`assignment-1-check/`（作业1）、`demo-workbench/`（作业2 工作台）、`FlowPilot-统一网站/`（统一入口）。

---

## 2. 我的边界（答辩一定会问"哪部分是你做的"）

| 属于我（B 侧） | 不属于我（A 侧） |
|---|---|
| `src/agents/registry.py`、`specialists.py`（智能体执行） | 需求收敛、`review.py` 里的规格评审 |
| `src/integrator.py`（集成） | `orchestrator.py` 的编排状态机 |
| `src/tester.py`（测试） | 设计规格模板 |
| `src/evaluation.py`（三层评测 + 北极星） | |
| `src/evaluators.py` / `traces.py` / `attribution.py`（线上评测） | |
| `src/remediation.py`（处置闭环）、`evidence.py`、`verification.py` | |
| `src/delivery.py`（成果封存）、`src/web_render.py`（确定性渲染） | |
| `samples/design-specs/`（演示规格）、`outputs/final-project/`（交付物） | |

一句话记法：**从"拿到编排计划"到"交付可运行成果 + 证据"这一整段是我。**

---

## 3. 核心循环：一次任务怎么执行（这是技术含量最高的部分）

```
TaskEnvelope(role) → 选角色 handler → 生成候选内容
   → 六道校验（语法 / 契约函数 / import / 行为探针 / 测试可跑 / 接口一致）
   → 失败：把结构化错误回喂模型修一版 → 仍失败：回退确定性模板
   → 回写 task-results/<id>.json（如实记 model_called / source / 失败原因）
```

**答辩要点**：
- 失败是数据，不是异常。校验失败不会让流程崩，而是告诉模型"哪错了"让它重试。
- **网页视觉件强制走确定性渲染器**（`web_render.py`），模型只写文档类产物。原因：模型生成的简化 HTML 过不了严格版 `test_web.py`（缺设计 token、明暗主题、看板三视图、图标库），所以由渲染器按规格确定性产出，保证验收稳定。来源如实标注 `called=False`，不假装调了模型。
- 这是"编排式 Agent"：控制流全在代码里，模型不参与调度决策；ReAct 收敛在单个任务内部（生成→校验→回喂）。

---

## 4. 演示包里点哪里（对着画面讲）

启动：`START.bat` / `启动实验室工作台.bat`，浏览器自动打开。首页点"查看实验室完整演示"。

| 页面 / Tab | 展示什么 | 对应我的工作 |
|---|---|---|
| 需求讨论 | 作业1 的规格来源 | 上游（A 侧），我接它 |
| 编排执行 → 任务编排 | 任务依赖图 / 波次 / 关键路径 | 我按 `orchestration-plan.json` 执行 |
| 编排执行 → 智能体分工 | 各 role 的 handler | `agents/registry.py` |
| 编排执行 → 规格与任务 | 规格 ↔ 任务映射 | `TaskEnvelope.spec_ref` |
| 编排执行 → 产物与验收 | 每个任务的产物与测试结果 | `tester.py` + `acceptance.py` |
| 编排执行 → 成果交付 | 交付清单、ZIP、复验 | `delivery.py` |
| 编排执行 → 运行日志 | `events.jsonl` 事件流 | 可回放证据 |
| 独立页 `quality-board.html` | 三层评测 + 北极星 + 严重错误 | `evaluation.py` |
| 独立页 `workbench.html` / 实验室网页 | 设备借用/归还/记录/统计/CSV | 最终交付的业务成果 |

---

## 5. 内置那条 run 的真实数据（答辩报数字用）

`demo-workbench/backend/assignment-2/outputs/workbench/web-8bda41d0df9b/`

| 指标 | 数值 |
|---|---|
| 规格 | `SPEC-001` 实验室设备借用管理单页网页，10 条需求 |
| 编排 | 10 个任务（analyst / architect / coder×3 / test-engineer×4 / delivery） |
| 流水线 | 11 个阶段全 `done`，0 人工干预 |
| 模型 | 55 次真实调用（`gpt-6.1-sol`），643,676 token |
| 集成 | 10 个文件，缺失 0，冲突 0，接口一致性 2/2 |
| 测试 | 4 项检查全过，功能已完成 |
| 三层评测 | 技术 1.0 / 业务 1.0 / 体验 1.0，严重错误 0，北极星 1.0 excellent |
| 线上评测 | 14 条 trace → 98 次评估 → bad 0 → 归因 0 → 回归集空 |
| 交付 | 10 文件封存，ZIP SHA256 `651be2120ede…`，干净环境零模型复验通过 |
| 证据包 | `conclusion` 全绿（run/integration/test/delivery passed，grade excellent） |

> 注意：这条 run 的评测是 1.0——不是写死，是失败的运行到不了评测这步（幸存者偏差）。我做了 `tools/demo_score_sensitivity.py` 注入 11 类缺陷，北极星从 1.0 降到 0.61，档位覆盖 excellent/pass/blocked，证明判分随输入变化。

---

## 6. 我做的评测体系（这是最容易被追问的亮点）

### 6.1 三层评测 → 北极星
- **技术层（能不能）**：单测通过率、干净环境复验、内容校验、接口一致性、验收充分度
- **业务层（值不值）**：任务完成率、产物齐全度、自动化率、无返工率、规格评审质量
- **体验层（好不好用）**：产出可用率、首轮通过率、交付文档实质度
- **北极星** = 交付可信度（0~1）= 三层按阶段权重加权 − 严重错误扣分
- **严重错误闸门**：测试失败、产物缺失、接口不一致等 13 类，每个扣 0.15 且一票否决
- **档位**：≥0.90 excellent / ≥0.80 pass / ≥0.70 pass-with-risks / 有严重错误 blocked
- 全程只读产物、确定性权重，**模型不参与打分**

### 6.2 质量深度指标（我后来加的，让分数有真实差异）
根因：原 10 项达标指标全是饱和二值（跑通即满分），产物里真实存在的质量差异没进评分。
新增 3 项连续指标：验收充分度 / 规格评审质量 / 交付文档实质度，权重压低，完美交付仍满分，缺失 N/A 不参与。
历史 run 重算后分数从清一色 1.0 变成 0.92 / 0.94 / 0.98 三档。

### 6.3 线上评测闭环
`events.jsonl` → trace 采样 → 评估器族打分 → 归因 → bad case 回归集沉淀 → 上线闸门。

### 6.4 处置闭环
评测分诊出 `rerun / regenerate / human_review / block`，按预算和轮次自动处置。

---

## 7. 答辩可能被问的问题（提前准备）

**Q：分数都是 1.0，是不是写死的？**
A：不是。判分确定性且对输入敏感。失败的运行在 S06 测试阶段就停了，到不了 S09 评测，所以看到的报告天然全是满分——幸存者偏差。我做了缺陷注入实验，分数能降到 0.61。另外我加了质量深度指标，正常 run 之间也有 0.92~0.98 的真实差异。

**Q：为什么网页视觉件不让模型生成？**
A：模型生成的简化 HTML 过不了严格验收契约（设计 token、明暗主题、看板三视图、图标库）。我改成由确定性渲染器按规格产出，模型只写文档，产物来源如实标注。这是"可控性优先于炫技"的取舍。

**Q：模型调用失败怎么办？**
A：六道校验给出结构化错误 → 回喂模型修一版 → 仍失败回退模板 → 流程不中断，且如实记录 `model_called` / `source` / 回退原因。

**Q：怎么证明交付可信？**
A：三层证据链——`integration-report`（集成无缺失冲突）+ `test-report`（4 项检查）+ `delivery-report`（SHA256 封存 + 干净环境零模型复验）+ `evidence/`（逐任务来源哈希）+ `evaluation-report`（评分拆解）。全在演示包里可以点开。

**Q：和作业1、作业3怎么衔接？**
A：只通过 `docs/contract.md` 约定的文件对接。我接作业1 的规格和编排计划，产出 events 和产物给作业3 可视化。三组独立可跑。

---

## 8. 速记版（30 秒）

"我做的是作业2 的 B 侧执行与交付。拿到 A 侧的编排计划后，按任务角色分发给 9 类智能体 handler，模型生成的内容要经过六道校验，失败就带错误回喂重试，再不行回退模板。网页视觉件由确定性渲染器按规格产出，保证过严格验收。然后把各角色产物集成、跑单测和真实入口验收、封存交付物并做干净环境复验。最后用三层评测 + 北极星 + 严重错误闸门打分，再加线上评测闭环和处置闭环。演示包里那条实验室设备借用run 就是完整证据：11 阶段全过、55 次真实调用、10 文件交付、三层评测全绿、证据包齐全。"

---

## 9. 文件速查（想讲哪块打开哪个）

| 想讲的概念 | 打开文件 |
|---|---|
| 任务执行循环 / 回喂重试 | `assignment-2/src/agents/registry.py` |
| 智能体角色 | `assignment-2/src/agents/specialists.py` |
| 集成 | `assignment-2/src/integrator.py` |
| 测试验收 | `assignment-2/src/tester.py` + `acceptance.py` |
| 三层评测 / 北极星 | `assignment-2/src/evaluation.py` |
| 线上评测 | `assignment-2/src/evaluators.py` / `traces.py` / `attribution.py` |
| 处置闭环 | `assignment-2/src/remediation.py` |
| 证据包 / 交付 | `assignment-2/src/evidence.py` / `delivery.py` |
| 确定性渲染 | `assignment-2/src/web_render.py` |
| 演示数据 | 演示包 `demo-workbench/backend/assignment-2/outputs/workbench/web-8bda41d0df9b/` |
