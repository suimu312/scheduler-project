"""Build a portable source bundle, excluding secrets and local run outputs."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT.parent / "FlowPilot-演示包.zip"
ROOT_FILES = {"server.py", "visual_reports.py", "web_controls.py", "web_review.py", "web_plan.py",
              "start-demo.bat", "启动演示.bat", "README.md", ".env.example", ".gitignore"}
SAMPLES = {"web-premium", "交付样例-网页"}
files = []
for path in ROOT.rglob("*"):
    if not path.is_file():
        continue
    rel = path.relative_to(ROOT)
    if any(part in {"__pycache__", "node_modules", ".git"} for part in rel.parts):
        continue
    sample = (rel.parts[:3] == ("backend", "assignment-2", "outputs")
              and len(rel.parts) >= 5 and rel.parts[3] in SAMPLES)
    if "outputs" in rel.parts and not sample:
        continue
    if path.name.startswith(".env") and path.name != ".env.example":
        continue
    if path.suffix == ".pyc" or (path.suffix == ".zip" and not (
            sample and len(rel.parts) == 5 and path.name == "deliverables.zip")):
        continue
    include = str(rel) in ROOT_FILES or rel.parts[0] in {"dist", "backend", "web-runtime"}
    if include:
        files.append((path, rel))
with zipfile.ZipFile(DEST, "w", zipfile.ZIP_DEFLATED) as archive:
    for path, rel in sorted(files):
        archive.write(path, "FlowPilot/" + rel.as_posix())
print(f"Packaged {len(files)} files: {DEST} ({DEST.stat().st_size:,} bytes)")
