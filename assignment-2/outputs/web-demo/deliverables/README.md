# 命令行待办清单（多智能体演示项目）

一个轻量、可复验的命令行待办工具，基于多智能体协作流程开发，支持增删改查与 JSON 持久化。

---

## ✅ 环境要求

- Python 3.8 或更高版本  
- 无第三方依赖（纯标准库）

---

## 📦 安装步骤

1. 克隆或下载本项目仓库  
2. 确保当前目录下存在以下文件（由多智能体流程交付）：
   - `todo.py`（核心实现）
   - `test_T4.py`（自动化测试脚本）
   - `todos.json`（首次运行时自动创建，无需手动准备）

> ✅ 无需 `pip install` 或构建步骤 —— 开箱即用。

---

## 🚀 命令行用法

所有操作均通过 `python todo.py <command> [args]` 执行。

### `add <task>`  
添加新待办事项  
**示例：**  
```bash
python todo.py add "买牛奶"
```

### `list`  
列出全部待办事项（含完成状态）  
**示例：**  
```bash
python todo.py list
```
**输出示例：**  
```
1. [ ] 买牛奶  
2. [x] 整理代码  
```

### `done <id>`  
标记指定 ID 的任务为「已完成」（ID 从 1 开始，见 `list` 输出）  
**示例：**  
```bash
python todo.py done 1
```

### `delete <id>`  
删除指定 ID 的任务  
**示例：**  
```bash
python todo.py delete 2
```

> 💡 所有操作实时写入 `todos.json`，关闭终端后数据不丢失。

---

## ▶️ 运行测试

执行完整端到端验收测试（覆盖 REQ-4）：  
```bash
python test_T4.py
```

✅ 预期输出：  
```
........
----------------------------------------------------------------------
Ran 8 tests in ...s

OK
```

> 🔍 测试脚本会自动创建临时 `todos.json`，运行后自动清理，不影响你的日常数据。

---

## ❓ 常见问题

**Q：`todos.json` 文件不存在，会报错吗？**  
A：不会。首次运行任意命令（如 `python todo.py list`）时自动创建空文件。

**Q：ID 编号会重排吗？**  
A：会。`delete` 后剩余任务 ID 按当前列表顺序从 1 重新编号（`list` 命令始终显示最新 ID）。

**Q：能否查看原始 JSON 数据？**  
A：可以。直接打开 `todos.json`，格式为：  
```json
[
  {"id": 1, "text": "买牛奶", "done": false},
  {"id": 2, "text": "整理代码", "done": true}
]
```

---

## 📄 交付清单（见 `DELIVERY.md`）

本 README 对应 REQ-5；完整交付物包括：  
- `analysis.md`（REQ-1）  
- `architecture.md`（REQ-2）  
- `todo.py`（REQ-3）  
- `test_T4.py`（REQ-4）  
- `README.md`（本文件，REQ-5）  
- `DELIVERY.md`（REQ-6）  

所有文件均可在干净环境（全新 Python 3.8+ 安装）中直接复验。