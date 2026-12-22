# 作业 3：可视化界面与演示

## 做什么

- 把作业 1、作业 2 跑出来的过程和成果展示出来，做到可观测、可交互更改；
- 负责最终演示页面；
- 界面代码优先用 ChatGPT 生成，本组负责接数据、调通和演示。

## 本组分工（两人）

| 成员 | 负责部分 | 是否本地接大模型 |
|---|---|---|
| （待填） | 界面视图、交互 | （是 / 否） |
| （待填） | 接运行数据、演示流程 | （是 / 否） |

> 两人里至少一人本地接好大模型（含调 ChatGPT 生成界面）。

## 目录

- `ui/`：界面代码（ChatGPT 生成的部分放在这里）
- `views/`：各个展示视图
- `outputs/`：演示用产物、截图
- `FlowPilot-统一网站/handoff.py`：读作业1 产物的入口（设计契约 + 前端样式契约）
- `tests/`：对接回归测试（`python -m pytest assignment-3/tests -q`）

## 怎么跑

- 入口：（待填，页面启动方式）
- 数据来源：读作业 1、作业 2 在 `outputs/` 留下的运行记录和产物，格式按 `../docs/contract.md`。

## 从作业1 读数据（`handoff.py`）

作业3 不直接读作业1 的源码，只通过 `handoff.py` 这一个入口取数据。
所有文件路径都由它自己按「入库的 `outputs/` + 每次 web 运行目录」去找，
**不接受外部传入的文件路径**，也不做任何归一化或改写。

```python
from pathlib import Path
import handoff

workspace = Path("..").resolve()

# 1) 列出作业1 可导入的设计规格（最新的在前）
rows = handoff.list_specs(workspace)

# 2) 按 id 取回设计规格（六字段契约原样返回）
loaded = handoff.load_spec(workspace, rows[0]["id"])
spec = loaded["spec"]          # spec_id/title/goal/requirements/tasks/acceptance

# 3) 取前端样式契约与样式表（作业1 的可选产物，缺了界面退回默认样式）
if handoff.frontend_available(workspace):
    frontend = handoff.load_frontend(workspace)
    spec = frontend["spec"]         # token / 组件配方 / 硬性规则 / fingerprint
    css = frontend["css"]           # 与 assets/design-system.css 逐字节相同，直接贴
```

### 两条要注意的口径

- **`requirements` 是对象数组**：`{id, text, priority, acceptance}`（作业2 S1 模板）。
  历史产物（2026-12-19 之前）是字符串数组，**两种都要收**——
  只收一种会让旧运行记录从导入列表里凭空消失，而且不报错，最难查。
- **前端样式是照抄不是再生成**：`frontend-style.css` 与作业1 的 `assets/design-system.css`
  逐字节相同，`frontend-spec.json` 的 `asset_sha256` 就是它的 sha256。
  **不要自己再写一份「差不多的」**，那正是「每次跑出来界面都不一样」的根源。

## 说明

- 本组只展示前两组的结果，不改前两组的逻辑；数据对不上时先反馈给对应组，不在界面里硬凑。
- **产物发现不了先查校验口径**：数据不显示但没有报错，通常是消费方的字段校验比生产方的契约旧了，
  不是产物坏了。`assignment-3/tests/test_handoff_contract.py` 直接拿仓库里真实入库的产物做断言，
  就是为了在这种情况下当场发现。
