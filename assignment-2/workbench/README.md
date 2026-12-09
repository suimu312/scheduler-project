# 作业 2 编排工作台

浏览器里跑完整作业 2 流程：设计规格 → 评审 → 任务分解 → 编排计划 → 多智能体执行（可人工介入）→ 集成 → 测试 → 成果。

工作台**不是第二套业务逻辑**：它起子进程执行 `assignment-2/src/main.py`，人工门通过 stdin 写 `y / n / r`，
调度、重试、状态机仍然只在 `src/orchestrator.py` 里。

## 启动

在仓库根目录：

```bash
python assignment-2/workbench/server.py --open
# 或指定端口
python assignment-2/workbench/server.py --port 9000 --open
```

Windows 也可以双击 `assignment-2/workbench/start.bat`。

- 默认地址：<http://127.0.0.1:8766/>
- 零依赖：只用 Python 标准库，不需要 npm / pip 安装任何东西
- 每次运行的产物：`assignment-2/outputs/workbench/<运行号>/`（已 gitignore）

## 回看已有运行（含 B 侧 pipeline / visual 产物）

左侧「已有运行（只读）」下拉会扫描 `assignment-2/outputs/*/orchestration-plan.json`，
包括 B 侧 `pipeline.py` / `visual` 跑出来的目录（如 `flow-live`）。选一个点「加载查看」：

- 顶部八阶段按 `pipeline-report.json` 的真实状态显示；
- 「编排图」按波次画 DAG，节点显示 **6 类专职角色**（analyst / architect / coder / test-engineer / reviewer / delivery）
  和每个任务的 **模型名**（如 qwen-plus）；
- 只读模式不能执行、不能开人工门，但可以看计划、任务、测试报告和 `final-project/` 源码；\n- 编排图工具栏的「排布」按钮按 波次 → 角色 → WBS 阶段 循环：按角色看 6 类专职角色的模型调用分布，按阶段看 需求分析 → 架构设计 → 实现 → 集成 → 测试 → 评审 → 交付 的推进。

## 页面

| 区域 | 内容 |
|---|---|
| 左侧 | 选规格、模式（auto / offline / live）、人工确认点、只生成计划（dry-run）、历史运行、**已有运行（只读）** |
| 顶部流水线 | 八步状态：规格读入 → 评审 → 分解 → 编排 → 执行 → 集成 → 测试 → 成果 |
| 概览 | 评审结论/评分/风险、任务/波次/并行收益、测试结果 |
| 任务分解 | 需求 → 任务覆盖矩阵、最终任务表（规格引用/依赖/产出/工作量） |
| 编排图 | 可拖拽的任务 DAG：拖节点改布局、点节点改任务、勾选改依赖、增删任务；关键路径高亮、人工门标记、失败重试虚线 |
| 执行状态 | 每个任务的状态/尝试次数/耗时；人工门弹窗可 通过 / 驳回返工 / 重跑，还能选中产物文件改完再批准 |
| 最终成果 | `final-project/` 文件浏览、测试明细与退出码、复现命令 |
| 运行日志 | 与命令行完全一致的输出 |

## 编排图怎么改、怎么跑

1. 勾「只生成计划（dry-run）」→ 开始运行，得到一份计划（不执行）；
2. 切到「编排图」：拖动节点、点节点编辑角色/产出/验收/工作量/依赖，或增删任务；
3. 点「校验计划」：走后端同一套八条任务校验 + 计划校验（不是前端自己判断）；
4. 点「按此计划运行」：工作台把计划写成 `edited-plan.json`，用
   `python assignment-2/src/main.py --plan <计划文件>` 执行——跳过重新评审和分解，跑的就是你手工调整的编排。

## 接口（给作业 3 / 其他同学）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/specs` | 可用设计规格（自带样例 + 作业 1 产物，如果存在） |
| POST | `/api/run` | `{spec, mode, gates, dry_run, tasks?}` 启动一次运行；带 `tasks` 表示按人工调整后的计划跑 |
| GET | `/api/run/<id>` | 快照：日志、流水线阶段、评审、任务清单、计划、运行状态、测试、成果文件 |
| POST | `/api/run/<id>/gate` | `{action: approve|reject|retry, feedback}` 人工门决定 |
| POST | `/api/run/<id>/stop` | 停止当前运行 |
| GET | `/api/run/<id>/file?path=` | 读 `final-project/` 下的文件 |
| POST | `/api/plan/validate` | `{spec, tasks}` 校验一份人工调整后的计划 |

页面数据全部来自 `outputs/` 下的 JSON，作业 3 可以直接复用，不需要抓页面。

## 协作提醒

- 工作台产物目录已 gitignore，不要提交 `outputs/workbench/`；
- `.env` 只在本地，未入库；没配 key 时选 `offline` 即可完整体验；
- 改前端只需要动 `index.html` / `app.js` / `style.css`，改后端接口动 `server.py`，
  业务逻辑仍然在 `src/` 里，不要在 `workbench/` 里重写编排。
