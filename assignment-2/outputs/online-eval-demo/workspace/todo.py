"""命令行待办清单：支持 add / list / done / delete，JSON 文件持久化。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

STORE = Path(__file__).with_name("todos.json")


def load() -> list[dict]:
    if not STORE.exists():
        return []
    return json.loads(STORE.read_text(encoding="utf-8"))


def save(items: list[dict]) -> None:
    STORE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def add(title: str, priority: str = "normal") -> dict:
    items = load()
    item = {"id": len(items) + 1, "title": title, "priority": priority, "done": False}
    items.append(item)
    save(items)
    return item


def list_all() -> list[dict]:
    return load()


def mark_done(item_id: int) -> dict | None:
    items = load()
    for item in items:
        if item["id"] == int(item_id):
            item["done"] = True
            save(items)
            return item
    return None


def delete(item_id: int) -> bool:
    items = load()
    kept = [item for item in items if item["id"] != int(item_id)]
    save(kept)
    return len(kept) != len(items)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("用法: todo.py add <标题> | list | done <id> | delete <id>")
        return 0
    command, *rest = argv
    if command == "add":
        if len(rest) >= 2:
            title, priority = " ".join(rest[:-1]), rest[-1]
        else:
            title, priority = " ".join(rest), "normal"
        print(json.dumps(add(title, priority), ensure_ascii=False))
    elif command == "list":
        print(json.dumps(list_all(), ensure_ascii=False, indent=2))
    elif command == "done":
        result = mark_done(rest[0])
        print(json.dumps(result, ensure_ascii=False) if result else "未找到")
    elif command == "delete":
        print("已删除" if delete(rest[0]) else "未找到")
    else:
        print(f"未知命令：{command}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
