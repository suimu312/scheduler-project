# 作业2：多智能体任务分解、编排与执行

本目录为2026-12-12确认的最终实现，包含完整前端和真实Python引擎。仅依赖Python 3.10+标准库。

在仓库根独立启动：`python assignment-2/server.py --open`，默认地址为 http://127.0.0.1:8877/。

统一启动与在线配置见 [作业3说明](../assignment-3/README.md)。页面选择在线模式后才调用模型。独立服务从 `assignment-2/.env` 读取私人密钥，示例见 `.env.example`。

- `server.py`、`dist/`：工作台页面及真实引擎适配。
- `backend/assignment-2/src/`：任务分解、编排、执行、集成、测试与自动返工。
- `backend/assignment-2/workbench/`：运行状态、命令和子进程管理。
- `backend/shared/`：本作业实际使用的模型客户端、事件与测试证据工具。
- `backend/assignment-2/outputs/`：本地运行时生成，不提交个人历史。

独立CLI：`python assignment-2/backend/assignment-2/src/main.py --mode offline`。

在线任务失败后，系统在策略允许的轮次内自动返工；超过上限、账户权限错误、人工暂停或需要人工确认时停止。界面显示真实测试结果，不保证任意新规格均可自动完成。
