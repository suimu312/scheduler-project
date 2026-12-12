# Windows 免安装包构建

本仓库仅上传源码，不包含最终 ZIP、SHA-256 或 Python 运行环境。源码启动见 [作业3说明](../README.md)；本目录用于需要时在本机构建 Windows 免安装包。

本目录用于以后从仓库重新生成新的 Windows 64 位便携包，不下载运行环境，不读取或复制任何 `.env` 私有配置。

## 构建

在仓库根目录使用 Python 运行：

```powershell
python assignment-3/release-tools/build_release.py --python-runtime "C:\Python312" --version "20261212-rebuild-01"
```

`--python-runtime` 应指向一个完整的 Windows 64 位 Python 安装目录，包含 `python.exe`、`pythonw.exe`、`LICENSE.txt`、Python DLL，以及 `Lib`、`DLLs`、`tcl` 子目录。省略该参数时使用当前解释器所在目录；虚拟环境或精简运行环境可能缺少必需文件，不适合直接打包。建议使用 Python 3.12。运行环境和公开 CA 文件随包复制，Python 许可证也保留在包中。

`--version` 省略时自动使用当前日期和时间。产物保存在 `assignment-3/releases/FlowPilot-Windows64-<版本>.zip` 及其 `.zip.sha256` 文件中；已存在的同名文件会导致构建停止，不会覆盖任何已有同名文件。生成的 ZIP 与校验文件由 Git 忽略，不会随源码提交。临时构建目录位于 `assignment-3/release-build/`，完成后自动清理。

## 仓库与便携包布局

| 仓库来源 | 便携包中的位置 |
| --- | --- |
| `assignment-1/` | `FlowPilot/assignment-1-check/assignment-1/` |
| `assignment-2/` 的运行代码、前端和内嵌后端 | `FlowPilot/demo-workbench/` |
| `assignment-3/FlowPilot-统一网站/` | `FlowPilot/FlowPilot-统一网站/` |
| `assignment-3/examples/` | `FlowPilot/examples/` |
| 本目录 `portable-launch.py` | `FlowPilot/tools/launch.py` |
| 本目录 `portable-configure_online.py` | `FlowPilot/tools/configure_online.py` |
| 指定的 Python 运行环境 | `FlowPilot/runtime/` |

`portable-*.py` 保留安装包的既有相对路径；`assignment-3/tools/` 则用于直接运行本仓库，两者用途不同。网关同时兼容这两种目录布局。

只从明确列出的应用目录和文件类型复制源码与静态资源。个人 `.env`、运行历史、日志、输出目录、缓存、第三方 site-packages 和旧压缩包不进入新包。`.env.example` 从统一模型配置重新生成，不读取真实密钥。模型取自 `assignment-3/FlowPilot-统一网站/model-config.json`。

## 验证范围

构建会检查复制后的 Python 能独立导入所需标准库、创建 TLS 上下文、确认为 64 位运行环境，并校验 ZIP 完整性。包内 `版本信息.json` 记录该次源码 SHA-256 和构建检查。

这些检查不会请求模型服务，也不会自动重跑应用验收。新构建的 ZIP 不能直接沿用原安装包的验收结论；发布前应在新的可写目录解压，验证启动、作业一到作业二的规格导入和示例测试，再按需使用有权限与额度的 API Key 验证在线运行。不要把测试产生的 `.env`、输出和日志重新装进包。

保留的验收记录仅用于说明此前验证范围；本目录不复制只适用于作者本机旧目录的验证脚本。
