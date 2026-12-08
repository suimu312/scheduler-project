# Todo List Manager — Multi-Agent Reviewer Guide

This README serves as the usage guide for the `todo` command-line tool, designed and reviewed under multi-agent collaboration (Task T3, Role: reviewer). It satisfies requirement **REQ-3**, providing clear instructions for installation, usage, and verification.

---

## Installation

Ensure Python 3.8+ is installed. No external dependencies are required.

```bash
# Clone or copy the project directory containing:
#   - todo.py        (main module)
#   - todos.json     (persistent storage, auto-created on first use)
#   - test_t2.py     (unit tests)
```

---

## Command-Line Usage

The `todo` tool supports four subcommands via its `main()` entry point:

```bash
python todo.py add "Buy milk" --priority high
python todo.py list
python todo.py done 1
python todo.py delete 2
```

### Subcommand Reference

| Command | Arguments | Description |
|---------|-----------|-------------|
| `add` | `<title>` `--priority <low|normal|high>` (default: `normal`) | Adds a new todo item; returns JSON object with `id`, `title`, `priority`, `done`. |
| `list` | *(none)* | Lists all todos as JSON array of objects (includes `id`, `title`, `priority`, `done`). |
| `done` | `<id>` | Marks todo with given numeric `id` as done; returns updated object or error if not found. |
| `delete` | `<id>` | Deletes todo with given numeric `id`; returns `true` on success, `false` otherwise. |

> 💡 All IDs are 1-based indices corresponding to insertion order (not array index).

---

## Testing

Run the official test suite to verify correctness:

```bash
python -m unittest discover -s . -p "test_t2.py" -v
```

This executes `test_t2.py`, which imports and exercises the `todo` module covering:
- Adding items with varied priorities  
- Listing all items  
- Marking an item as done  
- Deleting an item  

All tests must pass to satisfy REQ-3.

---

## Data Persistence

Todos are stored in `todos.json` in the same directory as `todo.py`. The file is created automatically on first `add`, and updated atomically on each operation.

---

## Compliance Note

This documentation fulfills **REQ-3** ("Write usage README.md with CLI syntax and test command") and aligns with upstream spec `A2-DEMO-TODO`. It references only existing modules: `todo` (main) and `test_t2` (tests).