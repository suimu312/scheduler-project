"""Single source-release entry point. Uses the invoking Python, never a bundled personal runtime."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def command(configure=False, port=8895, open_browser=True):
    if configure:
        return [sys.executable, '-X', 'utf8', str(ROOT / 'configure_model.py')]
    args = [sys.executable, '-X', 'utf8', '-u', str(ROOT / 'FlowPilot-统一网站/server.py'), '--port', str(port)]
    return args + (['--open'] if open_browser else [])


def main():
    if sys.version_info < (3, 10):
        print('需要 Python 3.10 或更高版本。')
        return 1
    parser = argparse.ArgumentParser()
    parser.add_argument('--configure', action='store_true')
    parser.add_argument('--port', type=int, default=8895)
    parser.add_argument('--no-open', action='store_true')
    args = parser.parse_args()
    env = os.environ.copy()
    for key in ('PYTHONHOME', 'PYTHONPATH'):
        env.pop(key, None)
    env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    print('工作台目录：' + str(ROOT), flush=True)
    if not args.configure:
        try:
            check = subprocess.run(['node', '-e', "require('playwright-core');console.log('浏览器验收依赖正常')"],
                                   cwd=ROOT, env=env, capture_output=True, text=True, timeout=10)
            if check.returncode:
                print('在线网页验收依赖未安装：请在此目录运行 npm ci --ignore-scripts。', flush=True)
            else:
                print(check.stdout.strip(), flush=True)
        except (OSError, subprocess.TimeoutExpired):
            print('未找到 Node.js。在线生成前请安装 Node.js 20+，再运行 npm ci --ignore-scripts。', flush=True)
    return subprocess.call(command(args.configure, args.port, not args.no_open), cwd=ROOT, env=env)


if __name__ == '__main__':
    raise SystemExit(main())
