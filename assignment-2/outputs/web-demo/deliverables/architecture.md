# 架构说明

## 模块/文件划分

- `todo.py`：主程序模块，实现命令行接口与核心业务逻辑（add/list/done/delete）
- `todos.json`：持久化存储文件，UTF-8 编码，保存待办事项列表
- `analysis.md`、`architecture.md`、`README.md`、`DELIVERY.md`：文档交付物（非运行时依赖）
- `test_T2.py`：独立测试模块，不导入 `todo.py` 的 CLI 入口，仅通过函数接口或文件 I/O 验证行为

## 数据结构

`todos.json` 为 JSON 数组，每个待办项为对象，字段定义如下：

```json
[
  {
    "id": 1,
    "text": "买牛奶",
    "done": false,
    "created_at": "2024-01-01T09:30:00Z"
  }
]
```

- `id`: integer，严格递增正整数，由系统分配（首次为 1，后续 +1）
- `text`: string，非空、去首尾空白后长度 ≥ 1
- `done`: boolean，初始为 `false`
- `created_at`: string，ISO 8601 UTC 格式（如 `"2024-01-01T09:30:00Z"`）

空文件或非法 JSON 视为初始化状态，加载时返回空列表。

## 函数接口签名

`todo.py` 导出以下纯函数（无副作用），供测试与复用：

- `load_todos(filepath: str) -> List[Dict]`: 读取并解析 `filepath`，失败时返回 `[]`
- `save_todos(filepath: str, todos: List[Dict]) -> None`: 覆写保存，确保原子写入（先写临时文件再 rename）
- `add_todo(todos: List[Dict], text: str) -> List[Dict]`: 追加新待办，自动分配 `id` 和 `created_at`
- `list_todos(todos: List[Dict]) -> List[Dict]`: 返回全部待办（按 `id` 升序）
- `done_todo(todos: List[Dict], tid: int) -> bool`: 找到 `id == tid` 的项设 `done = true`，成功返回 `True`
- `delete_todo(todos: List[Dict], tid: int) -> bool`: 删除 `id == tid` 的项，成功返回 `True`

## 异常与边界处理

- `add_todo` 对空 `text` 抛 `ValueError("text cannot be empty")`
- `done_todo` / `delete_todo` 对不存在的 `tid` 返回 `False`，不抛异常
- 所有文件 I/O 操作捕获 `OSError` 并透传（由 CLI 层统一处理为用户提示）
- `id` 冲突检测：`add_todo` 基于当前列表最大 `id` 计算，若列表为空则 `id = 1`