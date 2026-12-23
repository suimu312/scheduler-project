# 交付清单与复验说明

## 交付文件列表及用途

| 文件名 | 用途 |
|--------|------|
| `analysis.md` | 需求分析文档：明确定义命令行待办工具的功能边界（add/list/done/delete）、输入格式、输出格式、JSON 持久化要求及验收口径 |
| `architecture.md` | 架构设计文档：说明模块划分（CLI入口、业务逻辑、持久化层）、数据结构（`todos.json` 格式含 `id`, `text`, `done`, `created_at` 字段）、接口约定（`todo.py` 命令行接口与内部函数契约） |
| `todo.py` | 核心可执行模块：实现 `add`, `list`, `done`, `delete` 四个子命令，读写 `todos.json` 文件，支持增量 ID 生成与 ISO 8601 时间戳记录 |
| `test_T4.py` | 自动化测试模块：覆盖完整端到端流程——添加两项任务 → 列表验证初始状态 → 完成第一项 → 列表验证完成标记 → 删除第二项 → 列表验证最终只剩一项 |
| `README.md` | 用户使用说明：包含安装依赖（无外部依赖）、运行命令（`python todo.py add "Buy milk"` 等）、测试命令（`python test_T4.py`）、交互示例与错误提示说明 |
| `DELIVERY.md` | 本交付说明：汇总全部产出、映射需求到实现、提供干净环境复验步骤 |

> 注：所有文件均位于项目根目录；`todos.json` 为运行时自动生成的持久化文件，不纳入源码交付，但其结构与行为由 `todo.py` 严格保证。

## 验收对照表

| 需求编号 | 需求描述 | 实现位置 | 验证方式 |
|----------|----------|----------|----------|
| REQ-1 | 需求分析：梳理功能边界与验收口径 | `analysis.md` | 检查文档是否明确定义四类命令行为、JSON字段语义、空列表/无效ID等边界场景处理规则 |
| REQ-2 | 架构设计：模块划分、数据持久化方案与接口约定 | `architecture.md` | 检查是否声明 `todo.py` 为单一入口、`todos.json` 为唯一持久化目标、各函数参数/返回值契约（如 `load_todos()` 返回 `List[dict]`） |
| REQ-3 | 实现核心模块：支持 add/list/done/delete 并持久化到 JSON | `todo.py` | 执行 `python todo.py add "Test"; python todo.py list`，确认 `todos.json` 新增条目且 `list` 输出匹配；重复操作验证状态变更与文件同步 |
| REQ-4 | 编写自动化测试覆盖完整流程 | `test_T4.py` | 运行 `python test_T4.py`，输出 `OK` 且无异常；检查测试代码是否调用 `todo.py` 的内部函数（如 `add_item`, `list_items`）或通过 subprocess 调用 CLI |
| REQ-5 | 编写 README 包含用法、测试命令与交互说明 | `README.md` | 检查是否含清晰命令示例（含引号转义说明）、`python test_T4.py` 执行指令、以及 `todos.json` 初始化/清理提示 |
| REQ-6 | 汇总交付清单与干净环境复验方法 | `DELIVERY.md` | 本文件本身即为 REQ-6 的直接产出，内容须完整包含交付列表、对照表、复验步骤 |

## 干净环境复验步骤

以下步骤应在**全新、未安装本项目的空白 Python 3 环境**中执行（推荐使用临时虚拟环境）：

1. **准备环境**  
   ```bash
   python3 -m venv delivery_test_env
   source delivery_test_env/bin/activate  # Linux/macOS  
   # delivery_test_env\Scripts\activate  # Windows
   ```

2. **获取交付物**  
   将本次交付的全部 6 个文件（`analysis.md`, `architecture.md`, `todo.py`, `test_T4.py`, `README.md`, `DELIVERY.md`）复制到空目录 `todo-delivery-test/` 中。

3. **验证基础功能**  
   ```bash
   cd todo-delivery-test
   python todo.py add "First task"
   python todo.py list
   # 预期输出：至少一行含 "First task" 且 "done: false"
   # 同时确认当前目录生成了 `todos.json` 文件，内容为合法 JSON 数组，含一个对象
   ```

4. **运行全量测试**  
   ```bash
   python test_T4.py
   # 预期输出：最后一行为 "OK"，无 traceback 或 AssertionError
   # （测试执行期间会自动创建/清理 `todos.json`，无需手动干预）
   ```

5. **验证文档完整性**  
   - 打开 `README.md`，确认其包含可直接复制粘贴的命令示例  
   - 打开 `analysis.md` 和 `architecture.md`，确认无占位符（如 `TODO`、`XXX`）且内容自洽  
   - 确认 `DELIVERY.md` 中的文件列表与当前目录实际文件一致  

6. **清理**  
   ```bash
   cd .. && rm -rf delivery_test_env todo-delivery-test
   ```

✅ 复验成功标志：步骤 3–4 无报错，步骤 5 文档内容完整有效，所有交付文件均可被独立验证。