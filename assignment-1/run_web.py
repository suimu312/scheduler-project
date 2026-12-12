"""启动作业1 可视化界面：python assignment-1/run_web.py"""

import argparse
import pathlib
import sys

SRC = pathlib.Path(__file__).resolve().parent / "src"
sys.path.insert(0, str(SRC))

import web  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="启动作业1 可视化界面")
    parser.add_argument("--port", type=int, default=8765, help="端口，默认 8765，被占用时自动顺延")
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()
    web.serve(port=args.port, open_browser=not args.no_open)


if __name__ == "__main__":
    main()
