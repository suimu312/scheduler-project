"""Verify the ZIP can serve and execute without the original verification repo."""
from pathlib import Path
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

archive = Path(__file__).resolve().parents[2] / "FlowPilot-演示包.zip"
with tempfile.TemporaryDirectory(prefix="flowpilot-portable-") as tmp:
    folder = Path(tmp)
    with zipfile.ZipFile(archive) as z:
        assert all(not n.endswith("/.env") for n in z.namelist())
        assert all("/outputs/workbench/" not in n for n in z.namelist())
        for sample in ("web-premium", "交付样例-网页"):
            assert f"FlowPilot/backend/assignment-2/outputs/{sample}/deliverables.zip" in z.namelist()
        z.extractall(folder)
    root = folder / "FlowPilot"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    process = subprocess.Popen([sys.executable, "server.py", "--port", str(port), "--no-seed"], cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    def request(path, body=None):
        payload = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.load(response)
    try:
        for _ in range(50):
            try:
                data = request("/api/demo/bootstrap")
                break
            except OSError:
                time.sleep(.1)
        else:
            raise AssertionError("Portable server did not start")
        assert data["backend"]["connected"]
        with urllib.request.urlopen(base) as response:
            assert "FlowPilot" in response.read().decode()
        spec = json.loads((root / "backend/assignment-2/samples/design-specs/wordcount-cli.json").read_text(encoding="utf-8"))
        run = request("/api/run", {"spec_json":spec,"mode":"offline","pace_seconds":0})
        for _ in range(100):
            snapshot = request("/api/run/" + run["id"])
            if snapshot["status"] not in {"running", "starting"}:
                break
            time.sleep(.1)
        assert snapshot["status"] == "done", snapshot.get("logs")
        assert snapshot["test"]["passed"], snapshot["test"]
        print("PASS portable ZIP: standalone server, static page, real wordcount run and business acceptance")
        run = request("/api/run/web-premium", {"mode": "offline", "reference": True})
        url = "/api/run/" + run["id"]
        approved = False
        for _ in range(250):
            snapshot = request(url)
            gate = snapshot.get("gate") or {}
            if gate.get("ready") and not approved:
                assert gate["stage"] == "test" and snapshot["test"]["passed"]
                request(url + "/gate", {"gate_id": gate["task_id"], "action": "approve"})
                approved = True
            if snapshot["status"] not in {"running", "starting"}:
                break
            time.sleep(.1)
        assert approved and snapshot["status"] == "done", snapshot.get("logs")
        assert len(snapshot["pipeline"]["stages"]) == 11 and snapshot["usage"]["calls"] == 0
        assert snapshot["preview_url"] and snapshot["has_archive"]
        print("PASS portable ZIP: offline web pipeline, S6 approval, 11 stages and delivery")
    finally:
        process.terminate()
        process.wait(timeout=5)
