# 命令行待办清单需求规格说明（analysis.md）

## 功能点清单与边界定义

本项目为命令行待办清单工具，严格限定于单机、无网络、无GUI的终端环境。所有功能均通过 `python todo.py <command> [args]` 调用，数据持久化至本地 `todos.json` 文件。不涉及用户账户、同步、加密、Web API 或外部依赖。

### REQ-1：需求分析（本文件）
- **输入**：无运行时输入；仅需依据本规格文档完成分析
- **输出**：本 `analysis.md` 文件，内容须完整覆盖全部 REQ 条目（REQ-1 至 REQ-6）
- **边界**：
  - 不定义实现细节（如函数名、类结构），仅明确“做什么”与“如何验证”
  - 不引入任何未在规格中列出的文件或命令（如禁止出现 `config.yaml`、`server.py`、`--verbose` 等）
- **验收口径**：
  1. 打开 `analysis.md` 文件
  2. 检查文档标题为 `# 命令行待办清单需求规格说明（analysis.md）`
  3. 检查文档包含“功能点清单与边界定义”二级标题
  4. 检查每个 REQ 条目（REQ-1 至 REQ-6）均有独立小节，且每节含“输入/输出/边界”三部分
  5. 检查 REQ-3 小节中明确写出 `todo.py` 支持 `add`/`list`/`done`/`delete` 四个子命令
  6. 检查 REQ-4 小节中明确写出测试文件名为 `test_T2.py`
  7. 检查 REQ-5 小节中明确写出文档名为 `README.md`
  8. 检查 REQ-6 小节中明确写出交付文档名为 `DELIVERY.md`
  9. 检查全文未出现 `todos.json` 以外的持久化文件名（如 `data.db`、`store.txt`）
  10. 检查全文未出现任何未在规格中声明的命令（如 `edit`、`search`、`import`）

### REQ-2：架构设计（architecture.md）
- **输入**：本 `analysis.md` 文档；`todos.json` 的 JSON Schema 约束（见下文）
- **输出**：`architecture.md` 文件，内容须包含：
  - 模块划分：`todo.py` 为唯一可执行入口；无其他 Python 模块
  - 数据持久化方案：纯文本 JSON 文件 `todos.json`，UTF-8 编码，无 BOM；格式为 todo 对象数组
  - 接口约定：`todo.py` 命令行接口必须严格支持以下四种子命令及参数：
    - `python todo.py add "Buy milk"` → 新增待办，返回 ID（整数）
    - `python todo.py list` → 输出全部待办（ID、文本、完成状态），按添加顺序
    - `python todo.py done 3` → 将 ID=3 的待办标记为完成
    - `python todo.py delete 5` → 删除 ID=5 的待办
- **边界**：
  - `todos.json` 初始为空数组 `[]`；首次运行 `add` 后生成
  - ID 为插入顺序索引（从 1 开始），删除后不重排，后续新增 ID 续编
  - 不支持批量操作、过滤、排序、ID 范围删除等扩展功能
- **验收口径**：
  1. 创建空目录，cd 进入
  2. 运行 `python todo.py add "Test"` → 应成功创建 `todos.json`，内容为 `[{"id":1,"text":"Test","done":false}]`
  3. 运行 `python todo.py list` → 应输出 `1. Test [ ]`
  4. 运行 `python todo.py done 1` → `todos.json` 中 `"done"` 变为 `true`
  5. 运行 `python todo.py list` → 应输出 `1. Test [x]`
  6. 运行 `python todo.py delete 1` → `todos.json` 变为 `[]`
  7. 运行 `python todo.py list` → 应输出空行（无待办时无输出）

### REQ-3：实现核心模块（todo.py）
- **输入**：命令行参数（`sys.argv[1:]`），`todos.json` 文件（若存在）
- **输出**：
  - 标准输出：命令执行结果（如添加成功 ID、列表项、完成/删除提示）
  - 文件系统：读写 `todos.json`
- **边界**：
  - `todo.py` 必须是单一 Python 文件，无 import 其他本地 `.py` 模块
  - `todos.json` 路径为当前工作目录下的同名文件（硬编码，不可配置）
  - ID 类型为 `int`，文本为 `str`，完成状态为 `bool`
  - 不处理 `todos.json` 格式错误（如损坏 JSON）——直接抛出 Python 异常即可
- **验收口径**：
  1. 在干净目录中，`touch todo.py` 创建空文件
  2. 运行 `python todo.py add "A"` → 应创建 `todos.json`，内容含 `"id":1`
  3. 运行 `python todo.py add "B"` → `todos.json` 应含两个对象，`"id":1` 和 `"id":2`
  4. 运行 `python todo.py list` → 应输出两行：`1. A [ ]` 和 `2. B [ ]`
  5. 运行 `python todo.py done 1` → ID=1 的 `"done"` 变为 `true`
  6. 运行 `python todo.py delete 2` → `todos.json` 仅剩 ID=1 的对象
  7. 运行 `python todo.py list` → 应只输出 `1. A [x]`

### REQ-4：测试验收（test_T2.py）
- **输入**：无命令行参数；自动读写当前目录下 `todos.json`
- **输出**：`pytest` 或 `unittest` 标准测试结果（PASS/FAIL）
- **边界**：
  - 测试文件名为 `test_T2.py`（固定，非 `test_todo.py`）
  - 测试必须覆盖全部四个命令的正向流程：添加→列表→完成→删除→列表验证
  - 测试前自动清理 `todos.json`（确保每次从空状态开始）
  - 不 mock `todo.py` 内部函数；必须通过 `subprocess.run(["python", "todo.py", ...])` 调用真实 CLI
- **验收口径**：
  1. 在干净目录中，`touch test_T2.py`
  2. 运行 `python -m pytest test_T2.py -v`（或 `python -m unittest test_T2.py`）
  3. 应显示 4 个测试用例（test_add, test_list, test_done, test_delete）全部 PASS
  4. 每个测试用例执行后，`todos.json` 状态符合预期（如 test_add 后含 1 条；test_delete 后为空）
  5. `test_T2.py` 中不得出现 `import todo`（禁止直接导入模块测试）

### REQ-5：使用说明（README.md）
- **输入**：无；仅需编写静态文档
- **输出**：`README.md` 文件，含三部分：命令行用法、测试命令、交互说明
- **边界**：
  - 命令行用法必须列出全部四条命令的精确调用示例（含引号、空格）
  - 测试命令必须写为 `python -m pytest test_T2.py` 或等效 `unittest` 命令
  - 交互说明须注明：`todos.json` 是唯一持久化文件，用户可手动编辑（但需保证 JSON 合法）
- **验收口径**：
  1. `cat README.md | grep -q "python todo.py add"`
  2. `cat README.md | grep -q "python todo.py list"`
  3. `cat README.md | grep -q "python todo.py done"`
  4. `cat README.md | grep -q "python todo.py delete"`
  5. `cat README.md | grep -q "python -m pytest test_T2.py"`
  6. `cat README.md | grep -q "todos.json"`

### REQ-6：交付与验收（DELIVERY.md）
- **输入**：无；仅需编写静态文档
- **输出**：`DELIVERY.md` 文件，含交付清单与复验方法
- **边界**：
  - 交付清单必须精确列出 6 个文件：`analysis.md`, `architecture.md`, `todo.py`, `test_T2.py`, `README.md`, `DELIVERY.md`
  - 复验方法必须为“干净环境”步骤：新建目录 → 复制全部 6 个文件 → 逐条执行 REQ-3 和 REQ-4 验收口径
- **验收口径**：
  1. `cat DELIVERY.md | grep -A5 "交付清单" | grep -q "analysis.md"`
  2. `cat DELIVERY.md | grep -A5 "交付清单" | grep -q "architecture.md"`
  3. `cat DELIVERY.md | grep -A5 "交付清单" | grep -q "todo.py"`
  4. `cat DELIVERY.md | grep -A5 "交付清单" | grep -q "test_T2.py"`
  5. `cat DELIVERY.md | grep -A5 "交付清单" | grep -q "README.md"`
  6. `cat DELIVERY.md | grep -A5 "交付清单" | grep -q "DELIVERY.md"`
  7. `cat DELIVERY.md | grep -A10 "复验方法" | grep -q "新建空目录"`
  8. `cat DELIVERY.md | grep -A10 "复验方法" | grep -q "python todo.py add"`
  9. `cat DELIVERY.md | grep -A10 "复验方法" | grep -q "python -m pytest test_T2.py"`