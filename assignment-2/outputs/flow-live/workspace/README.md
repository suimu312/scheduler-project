# Todo List Multi-Agent System — Reviewer Guide

This README is for the **reviewer** agent in the multi-agent todo list system (Task A5). It documents usage and testing procedures aligned with specification `REQ-5`.

## Command-Line Usage

The core todo tool is implemented in `todo.py` and supports the following subcommands:

```bash
python todo.py add "Buy groceries" --priority high
python todo.py list
python todo.py done 1
python todo.py delete 2
```

All operations persist data to `todos.json` in the current directory.

## Testing

Run unit tests for the todo module using:

```bash
python -m unittest discover -s . -p "test_t2.py" -v
```

> ✅ Note: The test file is named `test_t2.py`, not `test_T4`. `test_T4` is an upstream module used by other agents but is *not* the test suite for `todo.py`.

The test suite validates:
- Adding items with optional priority
- Listing all todos
- Marking an item as done
- Deleting an item by ID

No additional dependencies are required beyond standard Python 3.