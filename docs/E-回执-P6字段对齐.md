# 回执：P6 任务卡字段对齐（C 的联调请求）

> 请求方：C（P4 任务生成 / `solution_gen`）
> 处理方：E（P6 任务分解，`src/req_builder`）
> 状态：**已完成并推 main `c9d499d`**；另有 1 条需 A 调整校验口径，未擅自改 A 的代码。

## 一、核实结果：比请求里说的更严重

C 说「P6 会丢 `kind`、`feature_refs`，且输出 `module_id` 而 A 要 `module`」。实测确认，并且不止两处：

拿 E 的 demo 产物（8 张卡）直接喂 A 的 `taskgraph.validate_tasks()`，**报 16 条 `E_TASK_FIELD`**——每张卡各缺 `module` 与 `feature_refs` 一条。也就是说真实链路一旦接上，P6→P7 闸门必然全量拦截，不是偶发。

| 字段 | 改动前 | A 的 `REQUIRED_FIELDS` 要求 |
|---|---|---|
| `module` | 只输出 `module_id` | `module` |
| `feature_refs` | 完全没有（只有 `source_refs`，且是 `"产物名:ID"` 字符串） | 纯 ID 数组，非空 |
| `kind` | 没有该字段 | 不在必填里，但 `task_kinds.yaml` 校验按它判定 |

## 二、改了什么（`c9d499d`）

`src/req_builder/models.py`：

1. **`DevTask` 增两个字段**：`kind: str = ""`、`feature_refs: list[str] = []`。
2. **`from_dict` 保留上游传入值**，未传时从 `source_refs` 派生（挑 `kind == "feature"` 的 `ref_id`）。
   - 派生是必需的：本模块自己造卡只填 `source_refs`，只认入参的话 E 产出的卡永远为空。
   - 显式传入的 `feature_refs` 优先，不由派生值覆盖。
3. **`to_dict` 输出 `module`**（与 `module_id` **同值双写**）、`feature_refs`、`kind`。
   - 双写而不是改名：A 读 `module`、E 自己的覆盖统计与可视化读 `module_id`，两边都不用动。
   - `feature_refs` 是**纯 ID**（`FEA-001`），不带 `solution_comparison:` 前缀——A 的 `uncovered_features()` 是拿它跟 `features_of()` 返回的 `FEA-001` 直接做字符串比对，带前缀会全部判成未覆盖。
4. **去重保序**：同一功能点被两条来源引用时只计一次，避免覆盖口径虚高。

`kind` 只做透传，P6 不推断类型。空串时 A 的 `task_kinds.yaml` 校验会自动跳过这张卡（`if kind and kind not in allowed`），不会误报。

## 三、连带修的一处（不改会破坏演示页）

`src/req_builder/viz/views/v6_coverage.py` 原本优先「用任务卡现算」覆盖矩阵。`feature_refs` 一旦有值，现算就会盖掉 `task_coverage` 产物，而现算只认功能点——热图从 **8 行退化为 5 行**（丢掉 2 条约束 + 1 条冲突），覆盖率分母跟着缩水。

改为**产物优先、现算兜底**：视图标题写的是「行 = 规格来源」，规格来源本来就包含约束与冲突。改后 V6 仍是 8 行 / 覆盖率 100% / 空缺 0。

## 四、实测

```
A 的 validate_tasks 报错：16 → 1
```

剩余 1 条：

```
E_TASK_FIELD | DEV-006 | DEV-006 缺 feature_refs
```

`DEV-006「对接学校统一身份认证」` 的 `source_refs` 只有 `design_spec:CON-001`（约束「必须复用学校统一身份认证」）。它是**纯技术约束卡**，不交付任何功能点——真实项目里这类卡很常见（SSO、合规改造、性能优化、基础设施）。给它编一个 `FEA` 会让覆盖热图虚高、追溯链失真，所以**不填假数据**。

→ **建议 A 调整校验**（二选一）：

- `REQUIRED_FIELDS` 的 `feature_refs` 改为「允许空数组，但 `source_refs` 必须非空」；或
- 保留必填，但接受「`feature_refs` 或 constraint/conflict 类 `source_refs` 二者其一非空」。

E 侧不做的事：不为了过校验给纯约束卡挂无关功能点。

## 五、给 C 的回复（可直接粘贴）

> 已改，推 main `c9d499d`。
>
> `DevTask` 加了 `kind` 和 `feature_refs` 两个字段，`from_dict` 保留上游传入值，`to_dict` 输出 `module`（与 `module_id` 同值双写）、`feature_refs`、`kind`。`feature_refs` 未传时会从 `source_refs` 里挑 `kind=feature` 自动派生，所以你那边只要按现格式传 `source_refs` 也能通。
>
> 实测：拿 8 张卡喂 A 的 `validate_tasks`，报错从 16 条降到 1 条。剩下那条是 `DEV-006`（纯约束卡，只挂 `CON-001`，不承接功能点），`feature_refs` 为空是实情——建议 A 把该校验放宽成「`feature_refs` 或 constraint 类 `source_refs` 其一非空」，已同步给 A。
>
> 你准备的 `task_kinds.yaml` 可以直接用：`kind` 现在是透传的，空值会跳过校验，不空则按清单比对。P6 侧不需要你再改接口。

## 六、复现

```powershell
$env:PYTHONPATH=".;src"; $env:PYTHONIOENCODING="utf-8"
python -m req_builder.demo --out runs\E2P6

# 看产物里的三个字段
python -c "import json;d=json.load(open('runs/E2P6/R0001/artifacts/dev_task_list.json',encoding='utf-8'))['data'];t=d['tasks'][0];print({k:t.get(k) for k in ('module','module_id','kind','feature_refs')})"

# 喂给 A 的校验器，看报错条数
python -c "import json;from scheduler import taskgraph;d=json.load(open('runs/E2P6/R0001/artifacts/dev_task_list.json',encoding='utf-8'))['data'];e=taskgraph.validate_tasks(taskgraph.tasks_of(d));print(len(e),e)"
```

回归：`tests` 173 条（新增 `DevTaskInteropTest` 6 条）、`src/agents/tests` 68 条、`selfcheck` 21 条，全绿。
