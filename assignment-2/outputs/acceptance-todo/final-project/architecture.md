# 架构说明

## 模块/文件划分

- `todo.py`：主程序模块，实现 CLI 入口与命令分发，封装 `add`/`list`/`done`/`delete` 四个核心操作
- `todos.json`：持久化存储文件，UTF-8 编码，单文件扁平结构，无嵌套目录
- `analysis.md`、`architecture.md`、`README.md`、`DELIVERY.md`：文档模块，纯文本交付物，不参与运行时逻辑
- `test_T2.py`：独立测试模块，通过 `subprocess` 调用 `todo.py` CLI 或直接导入函数验证行为

## 数据结构（`todos.json`）

```json
[
  {
    "id": 1,
    "text": "买牛奶",
    "done": false,
    "created_at": "2024-06-01T09:30:00Z"
  }
]
```

- `id`: integer，严格递增正整数，首次添加为 1，删除后不复用
- `text`: string，非空、去首尾空白、长度 ≤ 200 字符
- `done`: boolean，仅允许 `true`/`false`
- `created_at`: string，ISO 8601 UTC 格式（`%Y-%m-%dT%H:%M:%SZ`），不可修改

## 函数接口签名（`todo.py` 导出）

```python
def add(text: str) -> int:
    """添加新待办，返回分配的 id；text 空或超长时抛 ValueError"""

def list_all() -> list[dict]:
    """返回全部待办列表（按 id 升序），每项含 id/text/done/created_at 字段"""

def mark_done(id_: int) -> bool:
    """标记指定 id 为完成；id 不存在时返回 False，否则 True"""

def delete(id_: int) -> bool:
    """删除指定 id；id 不存在时返回 False，否则 True"""
```

## 异常与边界处理

- 所有 I/O 错误（如 `todos.json` 权限不足、磁盘满）统一抛 `OSError`
- `add()` 对空字符串或 `len(text.strip()) == 0` 抛 `ValueError("text cannot be empty")`
- `add()` 对 `len(text) > 200` 抛 `ValueError("text too long")`
- `mark_done()` 与 `delete()` 对不存在的 `id_` 安静失败，返回 `False`
- `list_all()` 始终返回 `list`，空文件时返回 `[]`，不抛异常
- `todos.json` 不存在时，首次读取视为合法空状态（`[]`），写入时自动创建