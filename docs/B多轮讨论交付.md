# B 多轮讨论交付（2026-11-26）

正式集成目录为 `scheduler-project`；外层 B 独立演示目录保留旧版本。

P3 集成入口 `src.scheduler.agents_bridge.run` 现执行至少两轮独立陈述、冲突登记、质询与投票。每轮清空上轮讨论输入，保留完整产物到 `discussion_history.data.rounds`；首轮陈述仍互不可见，记录 ID 带轮次，质询的 round 字段也随轮次更新。D 的登记、票重和裁决公式保持原实现。

收敛信号位于 `discussion_history.data.convergence`：步骤完整、四张有效票、达到最低轮数、相邻两轮各角色票型一致、D 登记的冲突全部 resolved，全部满足才收敛。这是 B 的稳定性信号，不证明观点正确，也不替代 P5 的四维评审。

`agent_config.yaml` 的 discussion 支持 min_rounds、max_rounds、max_rewrites、semantic_threshold、lexical_threshold、rewrite_threshold。StageContext.config.agents 可覆盖轮次上下限；上限必须不小于下限，下限至少 2。

预算跨轮共用，累计调用计入同一个 StageResult。2026-12-01 默认配置更新为 P3 共 30 次、全局共 54 次（各阶段预算之和），flow 中 P3 的 max_llm_calls 同步设为 30。默认至少两轮、最多三轮：含四次质询的两轮共 24 次，余下 6 次供补发言或重试；第三轮仅在未收敛且还有预算时尝试，预算不足就转人工，不承诺预算内完成三轮。已有运行保存的显式预算不会被自动覆盖，新建运行采用新默认值。

达到上限仍不收敛、步骤失败或 D 要求升级时输出 requires_human。状态机在 P3 通过 G_P3_HUMAN 提前转人工并阻止进入 P4/P6；handoff_gate 同步标识 G_P3_HUMAN。P5 的 G_P5_HUMAN 仍由 D/A 原规则处理。

2026-12-01 修复门2导出遗漏：CLI 默认调用多轮入口，30 次调用上限；只有显式 --single-round 才导出旧 W4 单轮包。Python run_package 的旧调用默认保持单轮兼容，门2调用须传 multiround=True。复验器根据 acceptance.multiround 逐轮检查隔离证据、冲突原话、票型稳定、最终产物与历史一致性。原真实单轮包保留，不改成 round=2。

冲突条目 extensions.original_quotes 直接保存双方原始陈述、角色、立场、statement_ref 和 source_refs，复验逐条对照本轮纪要。flow.yaml 顶层 max_rounds 现可被多轮入口读取；config.agents.max_rounds 可显式覆盖。

新离线验收包：examples/results/B-MULTIROUND-GATE2-OFFLINE-20261201/。顶层纪要 round=2，discussion_history 保存两轮，24 次固定脚本调用，actual_model_attempts=0；生成和只读复验均通过。真实多轮验收仍未执行。

```powershell
& ./.venv/Scripts/python.exe -m src.agents.evidence --mode offline --output examples/results/B-MULTIROUND-new
& ./.venv/Scripts/python.exe -m src.agents.evidence --verify --output examples/results/B-MULTIROUND-GATE2-OFFLINE-20261201
```

验证命令（从 scheduler-project 运行）：

```powershell
& ./.venv/Scripts/python.exe -m unittest discover -s src/agents/tests -q
& ./.venv/Scripts/python.exe -m unittest discover -s tests -q
```

51 项 B 测试及 30 项项目测试通过。新增用例覆盖两轮收敛、逐轮隔离与原话追溯、预算不足、持续冲突转人工及四轮配置。离线产物在 `examples/results/B-MULTIROUND-OFFLINE-20261126/discussion_history.json`，含两轮完整证据，实际模型调用为 0；本次没有执行付费 API，不能当作新版真实模型验收。
