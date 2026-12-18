# A 侧（作业 2 规划编排）改动与对接说明

> 日期：2026-12-18  
> 适用范围：A 侧（规格读入/评审/分解/编排）→ 可视化组（作业 3）  
> 唯一权威阶段口径：`可视化组-阶段命名契约.json`（S1–S11，本文只负责 **S1–S4**）

---

## 1. 一句话

A 侧负责 **S1–S4**：设计规格读入与校验 → 规格评审 → 任务分解 → 编排计划。  
可视化组只读 `assignment-2/outputs/<本次运行>/` 下的产物，**不读 A 侧源码**；A 侧不负责页面实现。

---

## 2. A 侧做了什么

### S1 规格读入与校验

- 新增 **设计规格模板**：`docs/design-spec-template.md`
- 机器示例：`assignment-2/samples/design-spec-template.json`
- 新增 `validate_spec_schema()`（`assignment-2/src/review.py`）并在 `pipeline.py::_s1` 调用
- 校验内容：必填字段、需求 ID 唯一、对象格式需求必须有可测 `acceptance`、任务 ID 唯一、依赖存在且无环、`spec_ref` 可追溯
- 阻断项（blocker）会让 S1 **直接失败**，不进入 S2
- 兼容旧字符串格式（仅 warning `legacy_requirement_format`）

**新增产物：**

| 文件 | 内容 |
|---|---|
| `spec-validation.json` | `{passed, schema_version, blockers[], findings[]}`，S1 模板校验结果 |
| `stages/01-intake.json` | S1 阶段状态 + `verification` 回执，`verification.passed` 已改为模板校验结果 |

`spec-validation.json` 示例：

```json
{
  "passed": true,
  "schema_version": "1.0",
  "blockers": [],
  "findings": []
}
```

`findings[]` 每项：`{code, severity, message, ref}`；`severity` 取 `blocker / warning / info`。

### S2 规格评审

- 仍然产出 `review-report.json`（字段不变）
- **新增 `review-report.md`**（`render_review_markdown()`）：结论、评分表、blocker/warning 问题清单、缺口/风险/歧义/建议、需求编号
- S2 阶段 `verification.checks` 新增 4 项：

```json
"verification": {
  "passed": true,
  "checks": [
    {"name": "结论合法", "passed": true, "detail": "conclusion=go"},
    {"name": "无 blocker 阻断项", "passed": true, "detail": "blocker 0 条"},
    {"name": "需求编号全部进入报告", "passed": true, "detail": "8 个需求编号均在报告中"},
    {"name": "评分完整且合法", "passed": true, "detail": "..."}
  ]
}
```

任一检查失败 → S2 失败（不只是看 conclusion）。

**可视化请读：**

- 长文本展示：`review-report.md`（Markdown）
- 结构化数据：`review-report.json`
  - `conclusion`（go / go-with-risks / no-go）、`summary`
  - `scores`（completeness / traceability / testability / overall）
  - `findings[]`（code / severity / message / ref）
  - `gaps`、`risks`、`ambiguities`、`non_acceptable`、`suggestions`、`requirement_ids`
  - `reviewer`、`model_called`、`model`、`mode`、`checked_at`

### S3 任务分解

- 仍然产出 `task-list.json`（字段不变）
- **新增 `task-list.md`**（`_render_task_list_markdown()`）：
  - 需求 → 任务 **覆盖矩阵**
  - 任务表（任务 / 角色 / WBS 阶段 / 产出 / 依赖 / 工作量）
  - 每个任务的描述、子步骤、验收标准
- S3 阶段 `verification.checks` 新增 5 项：

```json
"checks": [
  {"name": "任务列表非空", "passed": true, "detail": "8 个任务"},
  {"name": "任务校验通过（粒度/唯一/依赖/产出冲突）", "passed": true, "detail": "validate_tasks 无错误"},
  {"name": "每条需求被覆盖", "passed": true, "detail": "覆盖率 1.0"},
  {"name": "无孤立任务（spec_ref 均可追溯）", "passed": true, "detail": "..."},
  {"name": "每个任务都声明产出", "passed": true, "detail": "所有任务都有 outputs"}
]
```

**可视化请读：**

- 长文本/矩阵：`task-list.md`
- 结构化数据：`task-list.json`
  - `spec_id`、`source`、`task_count`
  - `tasks[]`：`task_id / role / description / outputs / depends_on / acceptance / spec_ref / phase / subtasks / estimate`
  - `coverage`：`requirements{需求编号: [任务编号]}`、`uncovered[]`、`orphan_tasks[]`、`role_distribution`、`coverage_ratio`

### S4 编排计划

- 仍然产出 `orchestration-plan.json`（字段不变）
- **新增在 pipeline 路径也写 `orchestration-plan.md`**（之前只有 main.py 路径写）
- 计划字段包含：`tasks`（含 `phase` / `subtasks`）、`dag`、`waves`、`critical_path`、`edges`、`metrics`、`policies`、`plan_version`、`phases`、`schedule`（CPM：es/ef/ls/lf/slack/total_duration/critical_tasks）

**可视化请读：**

- 人看：`orchestration-plan.md`（WBS 阶段、波次表、关键路径、mermaid 图）
- 机器读：`orchestration-plan.json`
  - `waves`：并行波次
  - `critical_path`：关键路径
  - `phases`：WBS 阶段 → 任务编号
  - `schedule.tasks[*]`：CPM 明细
  - `metrics`：任务数/波次/最大并行/并行收益/phase_count/total_duration

### 运行期 A 侧仍存在的数据（可视化已有的话保持即可）

- `run-state.json`：`tasks[*].status / attempts / model / gate_action / verify`、`counters`、`waves`、`critical_path`、`plan_version`、`resumed_tasks`
- `events.jsonl`：公共字段 `ts/run_id/seq/stage/actor/action/result/model_called/model/mode`
- A 侧没有重复造 `review` 状态：人工审查状态以 B 的 `test-report.json.review` 为准（`全组对接事项.md` 约定）

### 本轮修改文件

```
docs/design-spec-template.md                 新增（设计规格模板说明）
docs/contract.md                             更新模板、S1 校验、MD 产物说明
assignment-2/samples/design-spec-template.json 新增（模板示例）
assignment-2/src/review.py                   新增 validate_spec_schema / review_checks / render_review_markdown；write_review_report 写 MD
assignment-2/src/decomposer.py               新增 decompose_checks；write_task_list 写 MD
assignment-2/src/pipeline.py                 S1 调模板校验；S2/S3 回执带 checks；S2/S3/S4 artifacts 补 MD
assignment-2/tests/test_a_side.py             新增模板/校验/MD 测试
```

相关提交：`64083ac`（模板+S1+MD）、`e608c90`（S2/S3 checks）；之前的 `2c306c3` 修了 offline 评测偷偷联网。

---

## 3. 接下去可视化组要做什么（P0）

> 请先拉最新 `assignment-2` 分支；下面的文件都在一次运行的目录里，例如 `assignment-2/outputs/flow-web-20261218-b/`。

1. **S1 展示 `spec-validation.json`**
   - 显示 `passed`（通过/未通过）；
   - 未通过时列出 `blockers[].message`（可附 `code/ref`）；
   - 可选展示 `input-spec.json` 的 spec_id/title/需求数；
   - 缺文件时提示“本次运行未产出 S1 模板校验结果”，不要当通过。
2. **S2 用 Markdown 渲染 `review-report.md`**（老师第 1 条）
   - 不要直接把 JSON 里长字符串原样丢页面；
   - 没有 MD 时回退显示 `review-report.json` 的结构化字段（conclusion/scores/findings）；
   - 显示 `stages/02-review.json` 的 `verification.checks` 逐项 ✓/✗。
3. **S3 用 Markdown 渲染 `task-list.md` 的覆盖矩阵 + 任务表**
   - 或者用 `task-list.json` 自己画：requirement → tasks 覆盖表 + 未覆盖/孤立任务红色提示；
   - 显示 `stages/03-decompose.json` 的 `verification.checks` 逐项 ✓/✗。
4. **S4 展示编排计划**
   - 读 `orchestration-plan.json`：DAG/波次/关键路径/WBS 阶段/CPM；
   - 可选直接用 `orchestration-plan.md` 的表格/mermaid；
   - 显示 S4 的 `verification.passed/detail`。
5. **阶段命名用权威契约**
   - 用 `可视化组-阶段命名契约.json` 的 S1–S11；不要用旧的 8 阶段 `流程说明.md` / `作业2-可视化执行.html` 命名。
   - 仓库里 `assignment-2/visual/` 仍是旧 8 阶段引擎，不能当作最新 11 阶段数据的展示；请按最新 `pipeline.py` 的 outputs 读。
6. **全局**
   - `verification-report.json` 显示 11 阶段回执汇总；
   - 缺失字段按“尚未产出/尚未执行”提示，不静默当成功；
   - `passed=null` 是 N/A，不当失败。

### 验收口径

- 打开页面，能从 S1–S4 看到：规格校验结果、评审结论/评分/问题、需求覆盖矩阵/任务、WBS/波次/关键路径；
- 长文本显示为 Markdown（标题/列表/表格），不是 JSON 字符串；
- S2/S3 的 `verification.checks` 每项可见，失败项显著；
- 页面不读源码、不读 `.env`。

---

## 4. 接下去作业 1 要做什么

- 按 `docs/design-spec-template.md` 输出 `design-spec.json`：`requirements` 改为对象数组：

```json
{
  "id": "REQ-1",
  "text": "……",
  "priority": "must",
  "acceptance": ["可执行、可观察的验收断言"]
}
```

- 至少：唯一 ID、每条需求至少一条可测 acceptance、顶层 `acceptance` 保留；旧 `tasks` 可继续保留，A 侧兼容。
- 改完发给 A 侧跑：

```powershell
python assignment-2/src/pipeline.py --mode offline --spec assignment-1/outputs/design-spec.json --output-dir assignment-2/outputs/flow-a1-check
```

- 验收：S1 `spec-validation.json.passed=true` 且没有 `legacy_requirement_format` warning。

---

## 5. 接下去 B / 全组要做什么

- **B**：确认新增 `test-report.protocol / review`、`integration-report.interface_checks` 属 B 侧附加字段，不改 A→B 的 `TaskEnvelope / TaskResult / orchestration-plan.json` 契约；`review` 状态以 `test-report.json.review` 为准，不在 `run-state.json` 重复造。
- **A（你）**：
  1. 重跑最新流水线，确认 S2/S3 checks 落盘；
  2. 等作业 1 新规格 → 跑 S1 → 确认 blocker=0、无 legacy warning；
  3. 填共享 Excel 的 A 侧 7 行（S1–S4、plan 版本、run_plan、验证设计）；
  4. 不要提交运行产物（`assignment-2/outputs/flow/` 的脏改动先 `git restore`）；
  5. 组里合并 `main` 前确认 A 侧最新提交已推上 `assignment-2`。
- **全组**：演示前用最新一次运行目录做端到端检查（11 阶段 + verification 11/11），不要让可视化仍用旧 8 阶段样板。

---

## 6. 你可以先看的 A 侧产物（本次运行）

```powershell
explorer.exe "C:\Users\17763\Desktop\软件工程\assignment-2\outputs\flow-web-20261218"
```

（重跑后的新目录同理）

| 文件 | 看什么 |
|---|---|
| `spec-validation.json` | S1 模板校验 passed / blockers / findings |
| `stages/01-intake.json` | S1 验证回执 |
| `review-report.md` / `review-report.json` | S2 评审结论、评分、问题清单 |
| `stages/02-review.json` | S2 `verification.checks`（4 项） |
| `task-list.md` / `task-list.json` | S3 覆盖矩阵、任务清单、子步骤、验收 |
| `stages/03-decompose.json` | S3 `verification.checks`（5 项） |
| `orchestration-plan.md` / `.json` | S4 WBS、波次、关键路径、CPM |
| `verification-report.json` | 11 阶段验证回执汇总 |

Markdown 文件建议用 VS Code / Typora 打开；Windows 记事本只能看纯文本。
