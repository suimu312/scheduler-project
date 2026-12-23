import json
import sys
import os
from typing import List, Dict, Optional, Any

TODOS_FILE = "todos.json"

def load_todos() -> List[Dict[str, Any]]:
    if os.path.exists(TODOS_FILE):
        try:
            with open(TODOS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return []
    return []

def save_todos(todos: List[Dict[str, Any]]) -> None:
    try:
        with open(TODOS_FILE, "w", encoding="utf-8") as f:
            json.dump(todos, f, indent=2, ensure_ascii=False)
    except IOError:
        pass

def add(title: str, priority: str = 'normal') -> Dict[str, Any]:
    todos = load_todos()
    new_id = max([item.get("id", 0) for item in todos], default=0) + 1
    item = {
        "id": new_id,
        "title": title.strip(),
        "priority": priority.strip(),
        "done": False
    }
    todos.append(item)
    save_todos(todos)
    return item

def list_all() -> List[Dict[str, Any]]:
    return load_todos()

def mark_done(item_id) -> Optional[Dict[str, Any]]:
    todos = load_todos()
    for item in todos:
        if item.get("id") == item_id:
            item["done"] = True
            save_todos(todos)
            return item
    return None

def delete(item_id) -> bool:
    todos = load_todos()
    original_len = len(todos)
    todos[:] = [item for item in todos if item.get("id") != item_id]
    if len(todos) < original_len:
        save_todos(todos)
        return True
    return False

def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python todo.py <command> [args...]")
        print("Commands: add <title> [priority], list, done <id>, delete <id>")
        return 1

    command = sys.argv[1]
    try:
        if command == "add":
            if len(sys.argv) < 3:
                print("Error: add requires a title")
                return 1
            title = sys.argv[2]
            priority = sys.argv[3] if len(sys.argv) > 3 else "normal"
            item = add(title, priority)
            print(f"Added: {item['id']}. {item['title']} [{item['priority']}]")
        elif command == "list":
            todos = list_all()
            if not todos:
                print("No todos.")
            else:
                for item in sorted(todos, key=lambda x: x["id"]):
                    status = "✓" if item["done"] else "○"
                    print(f"{item['id']}. {status} {item['title']} [{item['priority']}]")
        elif command == "done":
            if len(sys.argv) < 3:
                print("Error: done requires an id")
                return 1
            item_id = int(sys.argv[2])
            item = mark_done(item_id)
            if item:
                print(f"Marked done: {item['id']}. {item['title']}")
            else:
                print(f"Todo with id {item_id} not found.")
        elif command == "delete":
            if len(sys.argv) < 3:
                print("Error: delete requires an id")
                return 1
            item_id = int(sys.argv[2])
            if delete(item_id):
                print(f"Deleted todo {item_id}")
            else:
                print(f"Todo with id {item_id} not found.")
        else:
            print(f"Unknown command: {command}")
            return 1
    except ValueError:
        print("Error: id must be an integer")
        return 1
    except Exception as e:
        print(f"Error: {e}")
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())