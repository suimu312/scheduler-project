"""Portable distribution entry point; the application sources stay unchanged."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    configure = "--configure" in sys.argv[1:]
    configured = all((ROOT / path).is_file() for path in (
        "assignment-1/.env", "assignment-2/.env",
    ))
    environment = os.environ.copy()
    environment.pop("PYTHONHOME", None)
    environment.pop("PYTHONPATH", None)
    environment["PYTHONNOUSERSITE"] = "1"
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    if configure or not configured:
        code = subprocess.call([sys.executable, "-X", "utf8", str(ROOT / "assignment-3/tools/configure_online.py")],
                               cwd=ROOT, env=environment)
        if code != 0 or configure:
            return code
    # A configured portable copy uses its own .env files rather than unrelated
    # credentials inherited from another project on a teammate's computer.
    for name in tuple(environment):
        if name.startswith(("LLM_", "ARK_")) or name in {"OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL"}:
            environment.pop(name, None)
    print("正在启动 FlowPilot。请保持此窗口打开；关闭窗口将停止网站。", flush=True)
    return subprocess.call([sys.executable, "-X", "utf8", "-u",
                            str(ROOT / "assignment-3/FlowPilot-统一网站/server.py"), "--open"],
                           cwd=ROOT, env=environment)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)
