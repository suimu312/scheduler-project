# Reviewer Agent README

This document describes the usage and testing commands for the reviewer agent in the multi-agent project.

## Command Line Usage

The reviewer agent is invoked via the `todo.py` module, which provides a command-line interface for managing tasks:

```bash
python todo.py add "Buy groceries" --priority high
python todo.py list
python todo.py done 1
python todo.py delete 2
```

Available subcommands:
- `add <title>`: Add a new task (optional `--priority` flag: 'low', 'normal', 'high')
- `list`: List all tasks
- `done <id>`: Mark task with given ID as done
- `delete <id>`: Delete task with given ID

## Testing Commands

Run the test suite using Python's unittest framework:

```bash
python -m unittest discover -s . -p "test_T4.py"
python -m unittest discover -s . -p "test_t2.py"
```

The tests cover all core functionality including task addition, listing, marking as done, and deletion. Both `test_T4.py` and `test_t2.py` must pass to satisfy REQ-5.