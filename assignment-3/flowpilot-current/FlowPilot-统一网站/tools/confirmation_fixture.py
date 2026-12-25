"""Serve actual A1 UI/API against an isolated temporary copy of a saved run."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from urllib.parse import urlparse


WORKSPACE = Path(__file__).resolve().parents[2]
A1 = WORKSPACE / "assignment-1-check" / "assignment-1"
sys.path.insert(0, str(A1 / "src"))
import web  # noqa: E402
import web_history  # noqa: E402
import runner  # noqa: E402


def main():
    source = A1 / "runs" / "web" / "a1-20261211-142411-f992a1"
    if not source.is_dir():
        raise SystemExit("The saved todo example is required for this integration check.")
    with tempfile.TemporaryDirectory(prefix="flowpilot-confirmation-qa-") as temporary:
        root = Path(temporary).resolve()
        # TemporaryDirectory only removes this freshly created, verified root.
        if not root.is_relative_to(Path(tempfile.gettempdir()).resolve()):
            raise RuntimeError("Unexpected temporary fixture location")
        target = root / "runs" / "web" / source.name
        target.mkdir(parents=True)
        copied = []
        for name in runner.ARTIFACTS:
            original = source / name
            if original.is_file() and original.resolve().parent == source.resolve():
                shutil.copy2(original, target / name)
                copied.append(name)
        web.ROOT = root
        # WEB_DIR and SAMPLE_PATH deliberately retain the real application files.
        actual_handler = web.Handler

        class FixtureHandler(actual_handler):
            def do_POST(self):
                if urlparse(self.path).path != "/api/confirmations":
                    self._send_json(403, {"error": "Execution disabled in isolated confirmation QA"})
                    return
                super().do_POST()

        web.Handler = FixtureHandler

        def disabled_execution(*args, **kwargs):
            raise AssertionError("Model or workflow execution is forbidden in this fixture")

        runner.run_from_dict = disabled_execution
        snapshot = web_history.snapshot(root, target)
        web._state(running=False, status=snapshot["status"], run_id=snapshot["run_id"],
                   out_dir=str(target), title=snapshot["title"], events=snapshot["events"],
                   mode=snapshot["mode"], files=snapshot["files"], raw_input=snapshot["raw_input"])
        server = web.create_server(port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        print(json.dumps({"url": "http://127.0.0.1:" + str(server.server_address[1]),
                          "root": str(root), "history_id": snapshot["history_id"],
                          "copied": copied,
                          "source_hashes": {name: hashlib.sha256((target / name).read_bytes()).hexdigest()
                                            for name in copied}}, ensure_ascii=False), flush=True)
        try:
            for line in sys.stdin:
                if line.strip() == "stop":
                    break
        finally:
            server.shutdown()
            worker.join(timeout=5)
            server.server_close()


if __name__ == "__main__":
    main()
