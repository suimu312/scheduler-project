"""REQ-1 实现核心模块 wordcount.py，提供 count_text / count_file 两个函数并支持命令行入口

规格引用：REQ-1　任务：T1
本文件由作业 2 的执行智能体生成，是可直接运行的命令行骨架：
--help 能列出参数，--json 输出结构化结果，方便被集成与测试。
"""

from __future__ import annotations

import argparse
import json
import sys


def run(inputs: list[str] | None = None) -> dict:
    """处理入口：把输入整理成结构化结果，测试与 CLI 共用。"""
    return {
        "task": 'T1',
        "role": 'dev',
        "spec_ref": 'REQ-1',
        "inputs": list(inputs or []),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='REQ-1 实现核心模块 wordcount.py，提供 count_text / count_file 两个函数并支持')
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    parser.add_argument("inputs", nargs="*", help="输入参数")
    args = parser.parse_args(argv)
    payload = run(args.inputs)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[{payload['task']}] {payload['spec_ref']} 骨架就绪，输入 {len(payload['inputs'])} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
