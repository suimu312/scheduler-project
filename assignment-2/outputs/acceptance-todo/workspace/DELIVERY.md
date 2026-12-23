# 交付清单（DELIVERY.md）

## 一、交付文件列表及用途

| 文件名 | 用途 |
|--------|------|
| `analysis.md` | 需求分析文档：明确定义命令行待办工具的功能边界（add/list/done/delete）、输入格式、输出格式、JSON 持久化要求及验收口径 |
| `architecture.md` | 架构设计文档：说明模块划分（CLI入口、业务逻辑、持久层）、数据结构（`todos.json` 格式含 `id`, `text`, `done`, `created_at` 字段）、接口约定（`todo.py` 命令行接口与函数级API） |
| `todo.py` | 核心可执行模块：实现 `add`/`list`/`done`/`delete` 四个子命令，读写 `todos.json` 文件，支持增量ID、ISO时间戳、状态切换与安全删除 |
| `test_T4.py` | 自动化测试模块：覆盖完整CRUD流程（添加→列表→完成→列表→删除→列表），断言JSON文件内容与stdout输出，使用 `unittest` 框架，不依赖全局状态 |
| `README.md` | 用户使用说明：包含安装依赖（无）、运行命令（`python todo.py add "Buy milk"` 等）、测试命令（`python test_T4.py`）、交互示例与错误处理提示 |
| `DELIVERY.md` | 本交付清单：汇总全部产出、映射需求、说明复验方法 |

> 注：所有文件均位于项目根目录；`todos.json` 为运行时自动生成的持久化文件，不纳入源码交付，但其结构与行为由 `todo.py` 严格保证。

## 二、验收对照表

| 需求编号 | 需求描述 | 实现位置 | 验证方式 |
|----------|----------|----------|----------|
| REQ-1 | 需求分析：梳理功能边界与验收口径 | `analysis.md` | 检查文档是否明确定义四命令语义、JSON字段约束、空列表/无效ID等边界场景处理规则 |
| REQ-2 | 架构设计：模块划分、持久化方案、接口约定 | `architecture.md` | 检查是否说明 `todo.py` 作为单一入口、`todos.json` 文件格式、各命令对应函数签名（如 `add(text: str)`） |
| REQ-3 | 实现核心模块：支持四命令并持久化到 JSON | `todo.py` | 执行 `python todo.py add "Test"; python todo.py list`，确认 `todos.json` 新增条目且 `done` 字段为 `false`，`created_at` 为有效ISO时间 |
| REQ-4 | 编写自动化测试：覆盖添加/列表/完成/删除全流程 | `test_T4.py` | 运行 `python test_T4.py`，确认全部测试用例通过（`test_add_then_list`, `test_done_then_list`, `test_delete_then_list`） |
| REQ-5 | 使用说明：包含命令行用法、测试命令与交互说明 | `README.md` | 检查是否提供完整命令示例、`test_T4.py` 运行方式、以及 `todos.json` 位置说明 |
| REQ-6 | 交付与验收：汇总清单、说明干净环境复验方法 | `DELIVERY.md` | 本文件本身即为 REQ-6 的直接实现，内容符合“交付清单+复验步骤”双重要求 |

## 三、干净环境复验步骤

请在**全新、未安装本项目的空白 Python 环境**中执行以下步骤（推荐使用临时目录或 Docker 容器）：

1. **准备环境**  
   ```bash
   mkdir /tmp/todo-test && cd /tmp/todo-test
   python3 --version  # 确保 ≥ 3.7
   ```

2. **获取交付文件**  
   将以下 6 个文件复制到当前目录：  
   `analysis.md`, `architecture.md`, `todo.py`, `test_T4.py`, `README.md`, `DELIVERY.md`

3. **验证核心功能**  
   ```bash
   # 1. 添加待办事项
   python todo.py add "Write report"
   python todo.py add "Send email"
   
   # 2. 查看列表（应输出两条，id 为 1 和 2）
   python todo.py list
   
   # 3. 完成第一条
   python todo.py done 1
   
   # 4. 再次查看列表（id=1 的 done 应为 true）
   python todo.py list
   
   # 5. 删除第二条
   python todo.py delete 2
   
   # 6. 最终列表应仅剩一条（id=1，done=true）
   python todo.py list
   ```

4. **验证持久化**  
   检查生成的 `todos.json` 文件内容是否匹配上述操作结果：
   ```bash
   cat todos.json  # 应为合法JSON数组，含1个对象，`done`: true, `id`: 1, `text`: "Write report"
   ```

5. **运行自动化测试**  
   ```bash
   python test_T4.py  # 应输出 "OK"，无失败或错误
   ```

6. **检查文档完整性**  
   确认 `README.md` 中的命令与步骤 3 完全一致，且 `analysis.md` / `architecture.md` 内容逻辑自洽、无占位符。

✅ 全部步骤成功完成，即视为通过 REQ-6 验收。