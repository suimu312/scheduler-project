# B 多轮讨论与 D 收敛判据接入说明

更新：2026-12-07。正式代码目录为 scheduler-project；本说明替代此前两轮/三轮固定放行及 B 自行按票型稳定判收敛的描述。

12 月 7 日修正：B 已合入 main（a5587cc）。真实运行暴露了条款引用不足和多轮验收强制每轮出现冲突的问题。新增公共逐条规格材料及 statement.clause_refs，要求所选条款由本次引用的可见材料支持；rounds[].statements[].clauses 只记录明确采用的条款，旧格式继续兼容。请求快照保存材料 ID 到条款 ID 的映射，不保存私有原文；只读复验检查条款与摘要、快照一致。无冲突的完整多轮讨论允许通过，有冲突时双方原话仍须完整。以下“验证结果与范围”保留 12 月 1 日交付时的历史记录，不能作为新版真实验收结论。

12 月 7 日真实复验：修复版本 d7c3d55 使用真实模型运行仓库虚构 conflict 议题，run_id=`B-REAL-20261207-085151-347814`，24 次真实尝试、0 次离线调用、0 次接口错误，完成三轮，D 判 converge。各轮一致率 1.0、条款重合度 1.0，无未决冲突。第 1 轮已全体一致，因最少 3 轮限制到第 3 轮才得到 converge；本样例未验证分歧逐步收敛。导出包、只读复验、D 契约检查和 P3→P4 闸门函数检查均通过；闸门放行 ≠ 进入 P4，未执行 P4 模块，结果位于 `examples/results/B-MAIN-REAL-20261207-03/`，`runtime-audit.json` 保存源码提交、文件摘要与闸门判定。本次没有产生冲突，不声称执行了冲突追溯分支；该分支另由既有真实冲突证据及原话篡改回归测试覆盖。B 测试 64/64、项目测试 137/137、整体自检 21/21 通过。本次仅证明 B P3 与出口闸门，不代表 P4–P7 全流程已通过。

## 唯一收敛判据

`src/conflict_review/convergence.py` 从 origin/main 原样引入，文件内容与远端一致。B 每轮输出原始 rounds，调用 D 的 `evaluate(rounds, min_rounds=3, max_rounds=5)`；不再自行按票型稳定判断收敛。模型不决定是否放行。

D 默认要求一致率至少75%、相邻轮无立场翻转、无新增冲突，以及条款重合度至少0.6或发言相似度至少0.85。缺证据不补。状态机在 D 判 converge 后还检查未解决冲突为0，重新计算原始 rounds，不信任缓存的成功标记。

设计上 D 返回 continue 时继续，converge 且无未解决冲突才允许转向 P4，escalate 时转人工。闸门放行 ≠ 进入 P4；实际进入仍依赖 A 的路由和 C 的模块入口，不能由 B 的函数检查推断。步骤不完整、材料/契约错误或预算不足也转人工；此时保留 D 原始决策和独立的人工移交原因，不把预算耗尽说成已经达到 D 的五轮上限。

## 默认轮次与预算

最少3轮、最多5轮；P3总预算54次，全局66次。完整且含四次质询的一轮最多12次，三轮36次，剩余18次中拿出12次留给「D 第一次给出反馈后的那一轮」，其余6次供补发言或重试；不承诺预算内完成五轮。剩余预算不足下一轮最低8次陈述和投票时提前转人工。阶段和全局预算始终共用，不为凑轮数突破上限。

（2026-12-07 修订）原值 42 与「3 轮下限」自相矛盾：三轮用掉 36，剩 6，而剩余不足 8 次即转人工，所以第 3 轮结束时必然停机——D 的收敛判据恰恰在第 3 轮才第一次拿到可比较的三轮数据，反馈却永远没有下一轮可以施加，实际效果是把 3 轮下限当成了 3 轮上限。54 = 36 + 12 + 6，只买「一次带 D 反馈的重谈」，不承诺五轮；全局 66 不变，P2 1 + P3 48 + P4 6 = 55 仍在全局之内。

旧运行保存的显式预算不自动改写。新配置在 agent_config.yaml、scheduler/flow.yaml、RunConfig 默认预算及证据导出器中同步。

回边预算尚未解决：REALD 的 P3 已用 49/54，余 5；完整一轮最多 12 次，当前桥接重新从第 1 轮开始，不能承诺一次续轮即可恢复。B 建议采用独立重谈额度：保持原始账本，A 在人工裁决后显式追加 P3 和全局额度，按新会话至少三轮准备 36 次（另明确重试余量），并保留审计记录及回退次数限制。该方案待 A/B 共同确认和 A 接入，当前不修改运行配置或旧证据，不标记为已修复。详见 [口径修订](B口径修订-20261207.md)。

## B 给 A/D/E 的输入输出

正式入口：`src.scheduler.agents_bridge.run(ctx, gateway=None) -> StageResult`。ctx 使用 A 的 StageContext，读取 design_spec/material_catalog 或 P2 convocation_table.extensions.b_context 的材料。A 统一落盘、计费和分配事件序号。

每轮摘要位于 `discussion_minutes.data.rounds[]`：

- round_index：从1递增。
- statements：角色不重复；每项含 agent_id、stance、clauses。
- stance：accept/revise/reject。旧FOR映射accept，AGAINST映射reject；模型也可明确返回stance=revise且position=FOR。中立不自动映射为修改后接受，不合法映射会报错转人工。
- clauses：放在每条statement中，优先使用经可见引用校验的 clause_refs；旧输出从实际引用材料的 design_spec:CON-* / FEA-* 来源解析。显式空数组保留为空，整份规格的 SPEC-* 引用不冒充共同条款。
- conflicts：本轮仍未解决的冲突号，没有则为[]。
- similarity：可选；未接入真实语义均值时不伪造此字段。原有字面降级相似度报告继续保留。

`discussion_minutes.data.convergence` 保存 D 的完整 evaluate 结果：逐轮指标、decision、curve、limits，以及达到上限时的 report。

`discussion_history.data.rounds[]` 保存逐轮完整产物及宿主信号。顶层 convergence 中 D_decision 是 D 原始结论，decision 是加入预算和完整性保护后的实际动作，reason 说明原因，decision_owner 固定为 D.convergence.evaluate。

`discussion_unconverged` 保存人工移交报告，包含分歧、卡住问题、已尝试的过程与移交原因。`conflict_register.data.conflicts[].extensions.original_quotes` 保存原始双方陈述、角色、立场、statement_ref 与 source_refs；不将后续票理由当成原话。

第一轮陈述互不可见；从第二轮起，previous_public 只广播上一轮公开主张、问答、票型、未解决冲突号及 D 的公开指标。本轮尚未公开的陈述仍互不可见。previous_public 不包含他人私有材料全文或证据引用。请求快照记录此前公开轮次和陈述ID，供复核。

## 接入与自测

从 scheduler-project 目录执行（Windows使用-X utf8，避免官方脚本的勾号触发GBK编码错误）：

```powershell
& ./.venv/Scripts/python.exe -m unittest discover -s src/agents/tests -q
& ./.venv/Scripts/python.exe -m unittest discover -s tests -q
& ./.venv/Scripts/python.exe -X utf8 tests/contracts/check_rounds.py examples/results/B-D-CONSENSUS-OFFLINE-20261201/discussion_minutes.json
& ./.venv/Scripts/python.exe -m src.agents.evidence --verify --output examples/results/B-D-CONSENSUS-OFFLINE-20261201
```

CLI导出默认多轮；--single-round仅用于旧W4协议复验。Python run_package 保留旧调用兼容，必须显式 multiround=True 才导出门2多轮包。固定2:2脚本默认不会收敛，因此 CLI 的失败验收包及退出码1是保留未收敛证据，不应改票或伪造通过。

## 验证结果与范围

58项B测试、43项项目测试（包含D官方13条契约测试）通过；20项整体模拟自检通过。新增测试覆盖2:2稳定但不收敛、五轮转人工、预算不足、公开前轮反馈隔离、篡改缓存不能骗过闸门、正式Runtime与D判据一致。

- examples/results/B-D-CONSENSUS-OFFLINE-20261201/：明确构造的3:1固定脚本，引用共同已有规格条款，三轮36次模拟调用；官方脚本判converge，B复验通过。fixture-note.txt说明样例性质。
- examples/results/B-D-DEADLOCK-OFFLINE-20261201/：2:2固定脚本，三轮后剩6次不足再开一轮，D仍判continue，宿主转人工；acceptance为failed表示没有证明收敛，不代表故障被忽略。
- runs/B-D-UNIFIED-AUDIT-20261201/runtime-check.json：P2到P3正式Runtime验证，收敛样例进入P4，僵局样例进入HUMAN_GATE。

上述全部离线，真实模型尝试为0；不冒充新版真实模型验收或P1–P7正式模块全流程完成。旧B单独规则生成的passed包只作历史记录，不代表满足当前D规则。本次更新提交到 feature/B-agents；是否合并 main 以 GitHub PR 状态为准。
