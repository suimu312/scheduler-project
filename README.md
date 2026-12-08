# 多智能体任务分解与编排系统（第 10 组）

> 课堂作业 2：**设计规格（design spec）→ PM Agent 开发任务分解 → 编排器生成任务编排 → 可视化**。
> 系统做成一套通用可定制的 SE 工作流：换一份设计规格（"我要做微信"或"我要做小红书"），同一套引擎重新跑出另一份任务清单与排期，具体产品只作为测试案例。

## 这条流程做什么

1. **P1 设计规格进场**：人给一份 `design_spec`（产品、范围、功能点、约束、模块），P1 只做规范化与校验，缺字段退回，不由模型猜。
2. **P2–P5 把口径吵清楚**：模块划分 → 分解口径讨论与裁决 → 三套分解方案（按模块 / 按里程碑 / 按风险）→ 对抗式评审。
3. **P6 WBS 定稿**：PM Agent 产出开发任务清单 `dev_task_list.json`，每张卡八项字段（任务号、模块、标题、依赖、工时、负责人、验收口径、来源引用）。
4. **P7 排期与冻结**：编排器纯代码排期——查环、分层定波次、算关键路径、处理同一负责人在同一波的资源冲突，产出 `schedule.json`；人签字后基线冻结。
5. **可视化**：七视图（时间轴 / 讨论 / 冲突 / 门禁预算 / 依赖甘特 / 覆盖矩阵 / 重放）导出静态页，断网可看。

## 模块划分与状态

状态只用三态（W2 口径，F 维护）：

- **已实现**：代码/设计文档在库内，自检或单测通过；证据挂源码、用例或文档路径。
- **已跑通**：`examples/results/` 下有该模块的真实运行产物；证据挂具体 JSON 路径。
- **已交付**：产物已合入 `main`、对应门验收通过且可从事件流与产物文件追溯；证据挂门验收事件与实际产物。

没有产物的一律降级，不写无法核对的模糊状态词。

| 阶段 | 负责 | 代码 | 设计文档 | 状态 | 产物路径 / 证据 |
|---|---|---|---|---|---|
| P1 规格规范化 / P2–P7 编排 / 排期 | A | `src/scheduler/` | `docs/architecture.md` | 已跑通 | `examples/results/REAL/artifacts/schedule.json` |
| P2 分类召集 / P3 三段式讨论与防趋同 | B | `src/agents/` | `docs/role-discussion.md` | 已跑通 | `examples/results/REAL/artifacts/discussion_minutes.json` |
| P4 三套方案生成与对比 | C | `src/solution_gen/`（main 上 `__init__.py` 为空，仅 `mocks.run_solution_gen` 可用） | `docs/multi-solution.md` | 未跑通 | 实现在 `origin/feature/C-solution-gen`（25 笔）；`--provider real` 现在解析不到 `run(ctx)` |
| P5 冲突裁决与五维打分 | D | `src/conflict_review/` | `docs/review-conflict.md` | 已跑通 | `examples/results/REAL/artifacts/review_sheet.json` |
| P6 任务卡、需求条目与覆盖矩阵 | E | `src/req_builder/` | `docs/require-model.md` | 已跑通 | `examples/results/REAL/artifacts/dev_task_list.json` |
| 执行可视化（七视图） | E | `src/req_builder/viz/` | `docs/visualization.md` | 已交付 | `docs/index.html`（七视图 + P7 产物抽屉，100813 字节）；`examples/results/compare.html`（8 组跨 run 对比） |
| P7 确认单、基线与变更 | F | `src/baseline_mgr/` | `docs/baseline-change.md` | 已跑通 | `examples/results/REAL/artifacts/baseline.json` |

### 交付物验收状态（W1–W7 / O1–O3）

| 编号 | 交付物 | 主责 | 状态 | 产物路径 / 证据 | 缺口 |
|---|---|---|---|---|---|
| W1 | 产物入库 | A | 已交付 | `examples/results/DEMO-WX/artifacts/`（15 份 JSON） | clone 后子目录口径数得出 15 份，已确认 |
| W2 | README 状态表重写 | F | 已交付 | 本文件（三态表）+ `examples/results/DEMO-WX/artifacts/baseline.json` | 已合入 `main` |
| W3 | P4 真实现 | C | 已实现（未合入 main） | `origin/feature/C-solution-gen:src/solution_gen/`（generator / models / comparison，25 笔） | 两处硬依赖 main 没有：`src.scheduler.model_provider.get_llm_model`、`pydantic`；改走 `llm_gateway` 的 `register_provider` 即可被 `--provider real` 解析 |
| W4 | P3 真实产出 | B | 已交付 | `examples/results/OPIN-D/artifacts/discussion_minutes.json`、`conflict_register.json` | B 三轮一致样例未验证分歧收敛；见 [口径修订](docs/B口径修订-20261207.md) |
| W5 | P7 编排结果补全 | A | 已交付 | `examples/results/DEMO-WX/artifacts/schedule.json` | 波次、关键路径、资源冲突、总工期字段齐备 |
| W6 | 真实链路一次跑通 | A | 已交付 | `examples/results/REALD/events.jsonl`（130 事件，50 次 `model.call`）、`spans.jsonl`（58 条） | qwen-max 真实调用跑到 P3 人工闸门；`ark` 是 Chat Completions 适配器名，本次 base_url 指向阿里云百炼 compatible-mode |
| W7 | 演示页 V3 | E | 已交付 | `docs/index.html`（七视图总览 + 阶段产物抽屉 + G1–G7 闸门灯 + 预算条）、`src/req_builder/viz/drawer.py`、`hydrate.py` | 已合入 `main`；fork 对比页见 `examples/results/compare-fork.html` |
| O1 | 观测埋点与数据模型 | A + C | 已交付 | `examples/results/DEMO-WX/spans.jsonl`、`src/scheduler/obs.py` | 三类视图校验所需 spans 已落盘 |
| O2 | 三视图 + 三动作 | E + A | 已交付 | `src/scheduler/commands.py`、`examples/results/DEMO-WX/events.jsonl` | pause/comment/retry 与 fork 命令链路已实现；新增 `edit_artifact`，产物修改走 fork，父运行不回写 |
| O3 | 判据与检出表 | D | 已交付 | `src/observability/signals.yaml`、`tests/fault_injection/` | 故障注入检出表已合入 main |

设计总览见 [`docs/README-设计总览.md`](docs/README-设计总览.md)。

## 目录

```
src/
  scheduler/       编排引擎：状态机、闸门、预算、排期、CLI（A）
  agents/          角色与讨论（B）
  solution_gen/    三套分解与比选（C）
  conflict_review/ 评审、打分、裁决（D）
  req_builder/     任务卡、覆盖矩阵、可视化渲染（E）
  baseline_mgr/    确认单、基线、变更（F）
docs/                各模块设计文档
examples/            设计规格示例 + results/ 基线运行产物（入库，clone 可见）
  results/DEMO/      mock 全流程产物
  results/REAL/      real 全流程产物（含 F 的确认单、意见处理表、基线）
  results/compare.html  跨 run 对比页（F，自包含、断网可看）
tests/               用例
runs/                临时运行产物，不进版本库
```

## 快速开始

先安装依赖（Python 3.10+）：

```bash
python -m pip install -r requirements.txt
```

### 1. mock 全流程（不调模型，验状态机与闸门）

```bash
python -m src.scheduler.cli --run-root examples/results start --run-id DEMO --design-spec examples/design_spec_wechat.json
python -m src.scheduler.cli --run-root examples/results run --run-id DEMO
python -m src.scheduler.cli --run-root examples/results human --run-id DEMO --action sign --reason "任务分解与排期可接受（DEMO 基线）"
python -m src.scheduler.cli --run-root examples/results resume --run-id DEMO
python -m src.scheduler.cli selfcheck
```

### 2. real 全流程（真实 B/C/D/E/F + 真实模型）

```bash
python -m src.scheduler.cli --run-root examples/results start --run-id REALD --design-spec examples/design_spec_wechat.json \
  --provider real --llm-provider ark
python -m src.scheduler.cli --run-root examples/results run --run-id REALD
python -m src.scheduler.cli --run-root examples/results human --run-id REALD --action sign --reason "任务分解与排期可接受（REAL 基线）"
python -m src.scheduler.cli --run-root examples/results resume --run-id REALD
python tools/probe.py REALD
PYTHONPATH=.:src python -m req_builder.viz --run-dir examples/results/REALD --out examples/results/REALD/viz/index.html
python -m src.baseline_mgr.compare --run-root examples/results --out examples/results/compare.html
```

`ark` 走真实模型（需配置 `ARK_API_KEY` / `ARK_MODEL`，见下方「接真实模型」）；离线不调模型时用 `--llm-provider offline` 或默认。路线、闸门、冲突裁决、覆盖矩阵与排期仍由各组真实代码计算。

### 3. 多组数据单页切换

先用不同 `--run-id` 跑出多组结果，再生成一个带运行选择器的总页面：

```bash
export PYTHONPATH=.:src

# 指定若干运行实例
python -m req_builder.viz --run-root runs --run-ids REAL,VIZREAL

# 或自动扫描 runs/ 下所有含 events.jsonl 的运行目录
python -m req_builder.viz --run-root runs --all-runs

# 4. 自检（21 条验收用例）
python -m src.scheduler.selfcheck

# 5. 服务端命令：pause 暂停 / comment 批注 / retry_task 单卡重试 / edit_artifact 修改产物
#    后两者都 fork 出新运行并排对比，父运行不回写
python -m src.scheduler.cli command --run-id DEMO --action pause --note "先停在这里核对"
python -m src.scheduler.cli command --run-id DEMO --action retry_task --task DEV-001 --note "这张卡重做"
python -m src.scheduler.cli command --run-id DEMO --action edit_artifact --target requirement_spec --file new.json --note "改一条验收口径"

# 6. 验收探针：核对越过 P2、model.call 事件与产物、spans 追踪链、命令成对与 fork 血缘
python tools/probe.py DEMO
python -m unittest tests.test_command_edit_artifact -v   # 产物修改：只改 fork，父运行不变
```

离线 happy flow 的固化快照在 `examples/results/DEMO-WX/`：克隆后不用跑命令即可数出 15 个阶段产物 JSON；重新生成快照用 `python tools/export_results.py`。

各模块与可视化：

```bash
export PYTHONPATH=.:src
python -m req_builder.demo                         # E：任务卡 + 七视图样例
python -m conflict_review.test_rules                # D：12 条规则用例
python -m unittest discover -s src/agents/tests -v  # B：37 条用例
python -m unittest discover -s tests -v             # E 与真实模块集成用例
python -m src.scheduler.cli selfcheck               # A：21 条编排器用例
```

Windows PowerShell：先 `$env:PYTHONPATH=".;src"; $env:PYTHONIOENCODING="utf-8"`，命令同上。

依赖：Python 3.10+、PyYAML（编排器读取 `flow.yaml` / `gate_rule.yaml` 用）。

### 接真实模型

离线桩默认不联网；接真实模型先配置环境变量（二选一）：`ARK_API_KEY` / `ARK_MODEL`（可选 `ARK_BASE_URL`），或 `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`，然后：

```bash
python -m src.scheduler.cli start --run-id REALD --design-spec examples/design_spec_wechat.json --provider real --llm-provider ark
python -m src.scheduler.cli run --run-id REALD
python tools/probe.py REALD   # 核对越过 P2、model.call 事件与对应产物
```

## 协作约定

- `main` 受保护，特性分支命名 `feature/<组员代号>-<模块名>`，PR 需一名组员评审；
- 临时运行产物 `runs/` 不进版本库；基线产物放 `examples/results/<run_id>/`，按要求入库供 clone 后直接核对；
- 产物统一走 `{meta, data, extensions}` 信封，`stage` 与 `produced_by` 由生产模块填写；
- 五个模块一律在 `src/<模块>/__init__.py` 暴露 `run(ctx) -> StageResult`，供编排器加载。

## 文档

- 设计总览（入口）：[`docs/README-设计总览.md`](docs/README-设计总览.md)
- 架构与数据契约：[`docs/architecture.md`](docs/architecture.md)
- 其余模块文档：`docs/role-discussion.md`、`docs/multi-solution.md`、`docs/review-conflict.md`、`docs/require-model.md`、`docs/visualization.md`、`docs/baseline-change.md`
- F 的项目内产物：[`examples/results/compare.html`](examples/results/compare.html)（跨 run 对比页）、`src/baseline_mgr/compare.py`（生成器）。答辩一页纸、3 分钟录屏、现场命令卡随演示材料单独交付，仓库内只保留可复现的产物与脚本。
- 跨模块待办：[`docs/E-交回问题单-跨模块三处.md`](docs/E-交回问题单-跨模块三处.md)——P4 空包、HG→P3 回边无预算两条仍开放；**P3 approve 落 P6 已于 12-07 修复**（`src/scheduler/human_gate.py` 新增 `approve_target`，按 `gate_rule.yaml` 正向边落点，补 `tests/test_human_gate.py` 12 条），待 A 复核。
- 冲突升级证据：[`docs/证据-P3冲突升级-真实运行.md`](docs/证据-P3冲突升级-真实运行.md)——`examples/results/CFL-REAL`，qwen-max 真实调用 13 次、45 秒，2:2 平票加权 0.0 判 `L3_escalate` 挂起交人。
