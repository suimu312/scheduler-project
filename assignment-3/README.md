> **2026-12-25 当前可视化（已合并到 main）**：请从 main 下载完整仓库，并使用 [flowpilot-current/README.md](flowpilot-current/README.md) 中的启动与自有模型配置说明。

# 作业3：统一网站与最终交付

作业1代码归 `../assignment-1/`，作业2代码归 `../assignment-2/`；本目录保存统一入口、模型配置、分发工具、验收示例、版本与验证记录。

本仓库仅提交源码；安装包和内置Python运行环境不上传。打包工具保留在 `release-tools/`，需要时可在本机构建。

## 从源码启动

需要Python 3.10或更新版本，无需pip安装依赖。在仓库根执行：

```powershell
python assignment-3/tools/launch.py
```

Windows也可双击本目录的 `启动统一网站.bat`。首次通过终端提示输入Key和接口地址；重新配置运行 `python assignment-3/tools/launch.py --configure` 或双击 `配置在线模型.bat`。

默认接口为火山方舟，模型可在配置向导中填写自己的模型 ID。Key需具有该模型权限和可用额度，费用计入Key所属账号。配置仅写入本机 `runtime/assignment-1/.env` 与 `runtime/assignment-2/.env`，不会提交Git。

网站默认 http://127.0.0.1:8880/，端口占用时自动顺延。页面分别位于 `/assignment-1/` 和 `/assignment-2/`。关闭启动窗口停止服务；每个组员在自己的电脑运行。

## 交付验证

`examples/本地任务清单设计规格.json` 为最终样例；`examples/已验收项目/` 为对应交付。该样例77条真实单元测试和8项独立业务验收通过，最终5项检查通过。这些结果适用于该样例，不能保证任意新规格都自动完成。

`安装包验证记录.json` 保存解压运行、两作业启动、导入和本地接口兼容验证；安装包验证没有使用私人密钥或发起付费模型调用。`版本信息.json`保留原安装包清单；`提交文件映射.json`记录原路径、GitHub路径及哈希。源码整理只调整统一网关路径和启动配置工具，作业1、作业2的算法与前端沿用已确认最终版。

## 内容

- `FlowPilot-统一网站/`：统一入口、作业间导入和模型选择。
- `tools/`：源码启动和私有在线配置。
- `release-tools/`：生成免安装包的工具及用法。
- `examples/`：最终规格和已验收项目。
- `releases/`：本机构建输出位置，二进制安装包与校验文件不提交Git。
- `tests/`：对接回归测试（`python -m unittest discover -s assignment-3/tests -q`）。

## 队友下载

详见 [队友运行指南](队友运行指南.md)。本目录的 runtime 包含配套演示后端，不修改仓库根部的作业一、作业二。在线配置和运行产物保存在本目录。

## 从作业1 读数据（`FlowPilot-统一网站/handoff.py`）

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

- **`requirements` 兼收对象数组与字符串数组**：新产物是 `{id, text, priority, acceptance}`（作业2 S1 模板），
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
