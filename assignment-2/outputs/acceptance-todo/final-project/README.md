# 命令行待办清单（多智能体流程演示）

一个基于多智能体协作开发的轻量级命令行待办工具，支持增删改查与 JSON 持久化。

---

## 环境要求

- Python 3.8 或更高版本
- 无第三方依赖（标准库即可）

---

## 安装步骤

1. 克隆或下载本项目仓库  
2. 确保当前目录下存在以下文件：
   - `todo.py`（主程序）
   - `todos.json`（首次运行时自动创建，用于持久化存储）

> ✅ 无需安装、编译或配置——开箱即用。

---

## 命令行用法

所有操作均通过 `python todo.py <command> [args]` 执行：

| 命令 | 说明 | 示例 |
|------|------|------|
| `add <text>` | 添加新待办事项 | `python todo.py add "买牛奶"` |
| `list` | 列出全部待办事项（含 ID、内容、完成状态） | `python todo.py list` |
| `done <id>` | 将指定 ID 的事项标记为已完成 | `python todo.py done 1` |
| `delete <id>` | 删除指定 ID 的事项 | `python todo.py delete 2` |

### 示例交互流程

```bash
$ python todo.py add "整理代码"
Added: #1 整理代码 [pending]

$ python todo.py add "写 README"
Added: #2 写 README [pending]

$ python todo.py list
#1 整理代码 [pending]
#2 写 README [pending]

$ python todo.py done 1
Marked as done: #1 整理代码

$ python todo.py list
#1 整理代码 [done]
#2 写 README [pending]

$ python todo.py delete 2
Deleted: #2 写 README

$ python todo.py list
#1 整理代码 [done]
```

> 💡 所有数据自动保存至 `todos.json`，关闭终端后不丢失。

---

## 如何运行测试

执行自动化验收测试（覆盖添加、列表、完成、删除全流程）：

```bash
python test_T2.py
```

预期输出：
```
... (三个点表示三个测试用例通过)
----------------------------------------------------------------------
Ran 3 tests in X.XXXs

OK
```

> ✅ 测试文件 `test_T2.py` 已随项目交付，无需额外准备。

---

## 常见问题

**Q：首次运行 `todo.py` 报错找不到 `todos.json`？**  
A：正常。程序会自动创建空文件，无需手动初始化。

**Q：ID 是从 1 开始连续编号吗？**  
A：是。每次 `add` 后自增；`delete` 后 ID 不重排，避免误操作；`done` 不影响 ID。

**Q：`todos.json` 文件格式是什么？**  
A：标准 JSON 数组，每个元素形如：  
```json
{"id": 1, "text": "买牛奶", "done": false}
```

**Q：能否在非项目根目录运行 `todo.py`？**  
A：可以，但 `todos.json` 始终生成/读取于当前工作目录。

---

## 交付验证（复验指南）

按以下步骤可在**干净环境**中完整复验：

1. 新建空目录，进入该目录  
2. 复制 `todo.py` 和 `test_T2.py` 到该目录  
3. 运行 `python todo.py add "test"` → 观察生成 `todos.json`  
4. 运行 `python test_T2.py` → 应全部通过  
5. 查看 `todos.json` 内容是否符合预期结构  

✅ 全流程可复现，符合 `DELIVERY.md` 中定义的交付口径。