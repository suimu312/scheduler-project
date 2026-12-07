# E 交回问题单：真实链路卡在 P3 的三处跨模块缺口

> 背景：`runs/REALD2`（已入库 `examples/results/REALD`）是 qwen-max 的真实调用运行，50 次 `model.call`，P2 一次分类通过，P3 跑满 4 轮，停在 P3 人工闸门。
> 本单只写**不归 E 的职责**——都在 A/B/C/D 的模块里。每条给复现命令与实测证据。
> 其中**问题单 2 已于 12-07 由 E 侧代改并补测试**（演示会当场踩到，等不及排期），标了「待 A 复核」；问题单 1、3 仍按分工等 A/B、C 处理。

## 一句话结论

P4 进不去，不是因为模型输出格式不对，也不是因为预算算错，而是三件独立的事：
**(1)** 人工裁决后回到 P3 这条路没有预算可走；**(2)** P3 的人工闸门「批准」会跳到 P6（**已修**，见问题单 2 的状态段）；
**(3)** P4 的 `solution_gen` 在仓库里是空包，`--provider real` 根本解析不到模块。

---

## 问题单 1（A/B｜阻断"带约束重谈"）HG→P3 回边没有预算

**现象**：在 P3 人工闸门执行 `adjudicate`（裁决理由写进 `state.constraints`）后 `resume`，P3 只发出 4 条陈述 + 1 条质询共 **5 次调用**，随即 3 条 `E_BUDGET_LIMIT`、`run.blocked`。

**实测**（本次 REALD2 的现场，P3 预算 54，前四轮已用 49）：

```
stage.enter P3 → model.call ×5 → agent.statement ×4 → agent.query ×1
guard.signal E_BUDGET_LIMIT ×3 → run.blocked need_human
```

**原因**：`agents_bridge.run()` 每次进 P3 都从第 1 轮重跑（旧 `discussion_minutes` 被过滤掉），而一次"重谈"要重新满足 `min_rounds=3`，即至少 36 次。回边只剩 5 次，连一轮都跑不完。架构 §5.4 写的是 `HG --> P3: 人工裁决 / 补充约束`，但 B 的预算口径（`docs/B多轮讨论交付.md`）只按"一次讨论"算钱，两条各自成立、合起来不可执行。

**建议（二选一，都需要 A/B 拍板）**：

1. **给回边独立配额**：`adjudicate` 时给 P3 追加一次讨论的额度（36），全局同步加 36；语义清楚，但全局预算从 66 涨到 102。
2. **把"重谈"实现成续轮而不是重跑**：带既有 `rounds` 进第 N+1 轮，只花 12 次。省预算，但要动 `agents_bridge` 的轮次循环与 `convergence` 的 `summaries` 口径（回边后 `min_rounds=3` 是按"累计轮次"还是"本次会话轮次"算，得 D 定）。

E 侧已经把**约束注入**做完（见下），所以方案 1 或 2 一旦落地，重谈就是真的"带着人的裁决重谈"，不会再原样重跑。

**E 已做**：`StageContext.constraints → prepare_context → render_prompt.user.constraints`，四个角色在 statement/query/vote 三步都能看到裁决原文；`tests/src.agents.tests.test_agents.ConstraintInjectionTest` 三条用例钉住。

---

## 问题单 2（A｜阻断"人工放行"）P3 的「批准」落到 P6 兜底

**现象**：`resolve_after_decision()` 里 `approve` 取 `pending["to"]`；P3 的人工闸门 `to` 是 `HUMAN_GATE`（控制相位），命中了 `else "P6"` 兜底，于是**从 P3 批准会直接跳到 P6，跳过 P4、P5**。

**复现**（纯函数，不跑模型）：

```python
from src.scheduler.context import RunState, RunConfig
from src.scheduler.human_gate import resolve_after_decision
s = RunState(run_id="X", phase="HUMAN_GATE", status="waiting_human",
             pending={"from": "P3", "to": "HUMAN_GATE", "gate_id": "G_P3_CONV_HUMAN", "reason": "r"})
s.human_decisions.append({"action": "approve", "reason": ""})
resolve_after_decision(s, RunConfig(run_id="X", idea_text="x"))
print(s.phase)   # 实测 P6；期望 P4
```

实测三档：`P3→P6`（应 P4）、`P5→P6`（正确，纯属巧合）、`P6→P6`（应 P7）。

**影响**：mock 路径从不给 P3 闸门喂 `approve`，所以 147 条用例全绿也测不出来；真实链路里它意味着"人看完 P3 说就这样吧"这条路不存在——只能重谈（见问题单 1，也没预算）或跳级。

**建议**：`approve` 的目标应当是 `flow.next_stage(pending["from"])`，而不是写死的 `"P6"`；同时给 P3/P6 各补一条用例。

### 状态：已修（E 侧代改，待 A 复核）

- **改法**：`src/scheduler/human_gate.py` 新增 `approve_target(phase, config)`，从 `gate_rule.yaml` 读**正向边**（目标阶段比当前靠后、`priority: 10`）作为落点，不写死映射；P7 批准落终态 `BASELINE_FROZEN`，不退回 P3。`pending.to` 不再参与落点计算，只在 `effect.blocked_from` 里留痕。
- **附带修掉更隐蔽的一条**：守卫信号停点是自环（`to == from`，本次 `CFL-REAL` 就是 `P3→P3`），修复前批准会**原地重跑 P3**，点一次跑一次。
- **用例**：`tests/test_human_gate.py` 12 条（此前该函数零覆盖，这也是缺陷能活到现在的原因）。P3/P5/P6/P7、自环、未知阶段、reject/abort/sign 全覆盖。
- **复验**：上面那段复现代码现在打印 **P4**；mock 端到端 `--scenario p3_escalate` → 停闸门 → approve → `P4→P5→P6→P7`（修复前 P3 直接跳 P6）。
- **回归**：`tests` 167 / `src/agents/tests` 68 / selfcheck 21，全绿。未改 `flow.yaml`、`gate_rule.yaml`、`CONFIG`。
- **请 A 确认**：`approve` 的语义我按「放行到这道闸门原本的目的地」实现；如果 A 认为 P3 批准后应该先回 P3 重判一次再放行（而不是直接进 P4），改 `approve_target` 一处即可。

---

## 问题单 3（C｜阻断 P4）`solution_gen` 是空包

**现象**：`src/solution_gen/__init__.py` 是 0 字节，没有 `run(ctx)`。`modules._import_real("solution_gen")` 抛 `ModuleError: 模块 solution_gen 不可用`。

**复现**：

```bash
PYTHONPATH=.:src python -c "from src.scheduler.modules import resolve; resolve('solution_gen','real')"
# ModuleError: 模块 solution_gen 不可用：No module named 'solution_gen'
```

**影响**：即使 P3 收敛、`G_P3_P4` 放行，`--provider real` 也会在 P4 的第一步中止。mock 路径有 `mocks.run_solution_gen`，所以离线演示一直是绿的，掩盖了这个空洞。

**这也是本次"争取 P4"的真实天花板**：本次到 P3 为止，仍然不是最后一次改参数能解决的事。

---

## 附：本次真实运行的数字（可复核）

| 项 | 值 |
|---|---|
| 运行 | `runs/REALD2` / 入库 `examples/results/REALD` |
| `model.call` | 50（P2 1 + P3 49） |
| P3 轮次 | 4，每轮 4 陈述 + 4 投票，`complete=true` |
| 立场 | 稳定 3:1（A1/A2/A3 FOR，A4 AGAINST），翻转 0 |
| 条款重合度 | 0.478 / 0.478 / 0.478 / 0.511（阈值 0.6） |
| D 判定 | `continue` → 预算不足转人工（`G_P3_HUMAN`） |

第 4 轮的重合度从 0.478 抬到 0.511，说明"把 D 的反馈放进下一轮"确实在起作用，只是 0.511 还没到 0.6。
