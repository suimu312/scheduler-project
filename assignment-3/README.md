# 作业3：统一网站与最终交付

作业1代码归 `../assignment-1/`，作业2代码归 `../assignment-2/`；本目录保存统一入口、模型配置、分发工具、验收示例、版本与验证记录。

本仓库仅提交源码；安装包和内置Python运行环境不上传。打包工具保留在 `release-tools/`，需要时可在本机构建。

## 从源码启动

需要Python 3.10或更新版本，无需pip安装依赖。在仓库根执行：

```powershell
python assignment-3/tools/launch.py
```

Windows也可双击本目录的 `启动统一网站.bat`。首次通过终端提示输入Key和接口地址；重新配置运行 `python assignment-3/tools/launch.py --configure` 或双击 `配置在线模型.bat`。

默认接口为火山方舟，模型由 `FlowPilot-统一网站/model-config.json` 统一指定为 `deepseek-v4-flash-ga-260731`。Key需具有该模型权限和可用额度，费用计入Key所属账号。配置仅写入本机 `assignment-1/.env` 与 `assignment-2/.env`，不会提交Git。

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
