#!/usr/bin/env python3
"""app.py - 本地极简学习任务清单 CLI 入口。

用法：
    python app.py --data-file PATH --json add NAME
    python app.py --data-file PATH --json list [--all]
    python app.py --data-file PATH --json toggle ID
    python app.py --data-file PATH --json delete ID [--confirm]
    python app.py --data-file PATH --json stats

--json 模式 stdout 只输出一个 JSON 对象，不混入其他文本。
"""

import argparse
import json
import sys
from typing import Any, Dict, List, Optional

from add_command import add_task
from delete_command import delete_task
from list_command import list_tasks
from startup import initialize
from stats_command import get_stats
from toggle_command import toggle_task
import storage as storage_module


def _build_response(
    ok: bool,
    tasks: List[Dict[str, Any]],
    stats: Dict[str, int],
    message: str,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """构造统一的 JSON 响应字典。"""
    response: Dict[str, Any] = {
        "ok": ok,
        "tasks": tasks,
        "stats": stats,
        "message": message,
    }
    if extra:
        response.update(extra)
    return response


def _run_command(
    args: argparse.Namespace,
    data_file: str,
    model: Any,
    warning: Optional[str],
) -> Dict[str, Any]:
    """根据子命令分发并返回 JSON 响应字典。"""
    command = args.command

    if command == "add":
        if model.corrupt:
            return _build_response(
                False,
                [],
                {"total": 0, "undone": 0},
                model.corrupt_message or "数据文件损坏或读取失败，禁止写入原文件。",
                {"warning": model.corrupt_message or "数据文件损坏或读取失败，禁止写入原文件。"},
            )
        result = add_task(model, data_file, args.name)
        response = _build_response(
            result.get("ok", False),
            result.get("tasks", []),
            result.get("stats", {"total": 0, "undone": 0}),
            result.get("message", ""),
        )
        if warning:
            response["warning"] = warning
        return response

    if command == "list":
        if model.corrupt:
            response = _build_response(
                False,
                [],
                {"total": 0, "undone": 0},
                model.corrupt_message or "数据文件损坏或读取失败。",
            )
        else:
            result = list_tasks(model, all_flag=args.all)
            response = _build_response(
                result.get("ok", True),
                result.get("tasks", []),
                result.get("stats", {"total": 0, "undone": 0}),
                result.get("message", ""),
            )
        if warning:
            response["warning"] = warning
        return response

    if command == "toggle":
        if model.corrupt:
            return _build_response(
                False,
                [],
                {"total": 0, "undone": 0},
                model.corrupt_message or "数据文件损坏或读取失败，禁止写入原文件。",
                {"warning": model.corrupt_message or "数据文件损坏或读取失败，禁止写入原文件。"},
            )
        result = toggle_task(model, storage_module, args.id)
        response = _build_response(
            result.get("ok", False),
            result.get("tasks", []),
            result.get("stats", {"total": 0, "undone": 0}),
            result.get("message", ""),
        )
        if warning:
            response["warning"] = warning
        return response

    if command == "delete":
        if model.corrupt:
            return _build_response(
                False,
                [],
                {"total": 0, "undone": 0},
                model.corrupt_message or "数据文件损坏或读取失败，禁止写入原文件。",
                {"warning": model.corrupt_message or "数据文件损坏或读取失败，禁止写入原文件。"},
            )
        # 在调用 delete_task 前保存完整任务快照，用于写失败时强制回滚内存模型
        tasks_before_delete = model.to_list()
        result = delete_task(model, data_file, args.id, confirm=args.confirm)
        # 写失败时 delete_command 的回滚可能不完整（依赖 add 重建，可能丢失任务或顺序错乱），
        # 这里基于写失败前的完整快照强制回滚模型，确保内存状态与返回的 tasks/stats 完全一致。
        if not result.get("ok") and result.get("message", "") and "写入存储文件时出错" in result.get("message", ""):
            from task_model import TaskModel
            rebuilt = TaskModel.from_list(tasks_before_delete)
            model._tasks = rebuilt._tasks
            model._next_id = rebuilt._next_id
            model._corrupt = rebuilt._corrupt
            model._corrupt_message = rebuilt._corrupt_message
            # 重新构造 result，确保 tasks/stats 与回滚后的模型一致
            result = {
                "ok": False,
                "tasks": model.to_list(),
                "stats": model.stats(),
                "message": result.get("message", "删除失败：写入存储文件时出错。任务已恢复原状。"),
            }
        response = _build_response(
            result.get("ok", False),
            result.get("tasks", []),
            result.get("stats", {"total": 0, "undone": 0}),
            result.get("message", ""),
        )
        if warning:
            response["warning"] = warning
        return response

    if command == "stats":
        stats = get_stats(model)
        response = _build_response(
            True,
            model.list_all(),
            stats,
            "ok",
        )
        if warning:
            response["warning"] = warning
        return response

    # 未知命令（argparse 已拦截，理论不可达）
    return _build_response(
        False,
        [],
        {"total": 0, "undone": 0},
        f"未知命令: {command}",
    )


def main(argv: Optional[List[str]] = None) -> int:
    """CLI 入口。

    Args:
        argv: 命令行参数列表，None 时使用 sys.argv[1:]。

    Returns:
        退出码：0 表示成功，非 0 表示业务失败。
    """
    parser = argparse.ArgumentParser(
        prog="app.py",
        description="本地极简学习任务清单",
    )
    parser.add_argument(
        "--data-file",
        required=True,
        help="本地存储文件路径",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="以 JSON 模式输出（stdout 只输出一个 JSON 对象）",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # add 子命令
    add_parser = subparsers.add_parser("add", help="添加任务")
    add_parser.add_argument("name", help="任务名称")

    # list 子命令
    list_parser = subparsers.add_parser("list", help="列出任务")
    list_parser.add_argument(
        "--all",
        action="store_true",
        help="查看全部任务（默认仅看未完成）",
    )

    # toggle 子命令
    toggle_parser = subparsers.add_parser("toggle", help="切换任务完成状态")
    toggle_parser.add_argument("id", type=int, help="任务 ID")

    # delete 子命令
    delete_parser = subparsers.add_parser("delete", help="删除任务")
    delete_parser.add_argument("id", type=int, help="任务 ID")
    delete_parser.add_argument(
        "--confirm",
        action="store_true",
        help="确认删除（未带此参数时不会删除）",
    )

    # stats 子命令
    subparsers.add_parser("stats", help="查看统计信息")

    args = parser.parse_args(argv)

    if not args.json:
        # 非 JSON 模式：输出友好提示并返回 0
        print("请使用 --json 模式调用。")
        return 0

    # 初始化模型（文件缺失返回空模型，损坏时备份并返回警告）
    model, warning = initialize(args.data_file)

    # 将存储路径绑定到模型，供 toggle_command.storage_path(model) 获取真实路径
    model._path = args.data_file

    # 执行命令并构造响应
    response = _run_command(args, args.data_file, model, warning)

    # 输出 JSON（只输出一个 JSON 对象）
    print(json.dumps(response, ensure_ascii=False))

    # 退出码：业务变更失败返回非 0；无确认删除等非变更失败返回 0
    if response.get("ok"):
        return 0
    # 无确认删除：返回 0（不删除、不写盘）
    if args.command == "delete" and not args.confirm:
        return 0
    # 其他失败（添加/切换/删除失败、损坏启动等）：返回非 0
    return 1


if __name__ == "__main__":
    sys.exit(main())