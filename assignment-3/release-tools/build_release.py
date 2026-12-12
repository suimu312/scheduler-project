"""Build a Windows portable ZIP from the repository's assignment directories.

Only the Python standard library is used. No dependency or runtime is downloaded.
The output intentionally retains the established portable distribution layout.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

TOOLS = Path(__file__).resolve().parent
A3 = TOOLS.parent
REPO = A3.parent
EXCLUDED = {"__pycache__", ".git", "node_modules", "site-packages", ".venv", "venv",
            "outputs", "runs", "diagnostics", "release-build", "release-check"}
CODE = {".py", ".json", ".md", ".txt"}
WEB = {".html", ".js", ".css", ".json", ".svg", ".ico", ".woff", ".woff2"}


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def is_link(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def walk_files(root: Path, excluded: set[str]):
    if not root.is_dir():
        raise ValueError(f"Required directory is missing: {root}")
    for current, directories, files in os.walk(root, followlinks=False):
        current_path = Path(current)
        kept = []
        for name in sorted(directories):
            if name in excluded:
                continue
            child = current_path / name
            if is_link(child):
                raise ValueError(f"Unexpected directory link: {child}")
            kept.append(name)
        directories[:] = kept
        for name in sorted(files):
            path = current_path / name
            if is_link(path):
                raise ValueError(f"Unexpected file link: {path}")
            yield path


def build(args: argparse.Namespace) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", args.version):
        raise ValueError("Version must contain only letters, digits, dots, underscores or hyphens.")
    runtime = args.python_runtime.expanduser().resolve()
    if not (runtime / "python.exe").is_file() or not list(runtime.glob("python3*.dll")):
        raise ValueError("--python-runtime must name a complete Windows Python runtime directory.")
    if not all((runtime / name).is_dir() for name in ("Lib", "DLLs", "tcl")):
        raise ValueError("The Python runtime must include Lib, DLLs and tcl directories.")
    releases = A3 / "releases"
    releases.mkdir(exist_ok=True)
    destination = releases / f"FlowPilot-Windows64-{args.version}.zip"
    checksum_file = destination.with_suffix(".zip.sha256")
    if destination.exists() or checksum_file.exists():
        raise FileExistsError(f"Refusing to replace an existing release: {destination}")
    model = json.loads((A3 / "FlowPilot-统一网站/model-config.json").read_text(encoding="utf-8"))["model"]
    if not isinstance(model, str) or not model or any(c in model for c in "\r\n"):
        raise ValueError("model-config.json has an invalid model value.")
    build_parent = A3 / "release-build"
    build_parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="portable-", dir=build_parent) as temporary:
        stage = Path(temporary) / "FlowPilot"
        stage.mkdir()
        source_hashes: dict[str, str] = {}

        def copy_file(source: Path, relative: Path | str, *, core: bool = True) -> None:
            if not source.is_file() or is_link(source):
                raise ValueError(f"Required source file is missing or is a link: {source}")
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            if core:
                source_hashes[Path(relative).as_posix()] = digest(source)

        def tree(source: Path, relative: Path | str, suffixes: set[str], *, core: bool = True) -> None:
            for source_file in walk_files(source, EXCLUDED):
                if source_file.name.lower().startswith(".env") or source_file.suffix.lower() not in suffixes:
                    continue
                if source_file.suffix.lower() in {".pyc", ".pyo", ".log"}:
                    continue
                copy_file(source_file, Path(relative) / source_file.relative_to(source), core=core)

        a1 = REPO / "assignment-1"
        a1_target = Path("assignment-1-check/assignment-1")
        for name in ("src", "samples", "docs", "tests"):
            tree(a1 / name, a1_target / name, CODE)
        tree(a1 / "web", a1_target / "web", WEB)
        for name in ("config.json", "README.md", "run_web.py"):
            copy_file(a1 / name, a1_target / name)
        a2 = REPO / "assignment-2"
        a2_target = Path("demo-workbench")
        for name in ("server.py", "README.md"):
            copy_file(a2 / name, a2_target / name)
        tree(a2 / "dist", a2_target / "dist", WEB)
        for name in ("src", "samples", "workbench", "tests"):
            tree(a2 / "backend/assignment-2" / name, a2_target / "backend/assignment-2" / name, CODE | WEB)
        for name in ("shared", "docs"):
            tree(a2 / "backend" / name, a2_target / "backend" / name, CODE)
        for name in ("server.py", "handoff.py", "model-config.json", "README.md"):
            copy_file(A3 / "FlowPilot-统一网站" / name, Path("FlowPilot-统一网站") / name)
        tree(A3 / "examples", "examples", CODE, core=False)

        for name in ("python.exe", "pythonw.exe", "LICENSE.txt"):
            copy_file(runtime / name, Path("runtime") / name, core=False)
        for path in sorted(runtime.glob("*.dll")):
            copy_file(path, Path("runtime") / path.name, core=False)
        runtime_excluded = {"site-packages", "__pycache__", "test", "tests", "ensurepip", "idlelib"}
        for name in ("Lib", "DLLs", "tcl"):
            for path in walk_files(runtime / name, runtime_excluded):
                if path.suffix.lower() in {".pyc", ".pyo", ".log"} or path.name.lower().startswith(".env"):
                    continue
                if name == "DLLs" and path.name.startswith(("_test", "_ctypes_test")):
                    continue
                # Keep codex-rejected-cas.pem when present: some local Python
                # builds load this public CA distrust list from Lib/ssl.py.
                copy_file(path, Path("runtime") / path.relative_to(runtime), core=False)
        copy_file(TOOLS / "portable-launch.py", "tools/launch.py", core=False)
        copy_file(TOOLS / "portable-configure_online.py", "tools/configure_online.py", core=False)

        batch = ('@echo off\r\nchcp 65001 >nul\r\nsetlocal\r\ncd /d "%~dp0"\r\n'
                 'set "PYTHONHOME="\r\nset "PYTHONPATH="\r\nset "PYTHONNOUSERSITE=1"\r\n'
                 'set "PYTHONUTF8=1"\r\n"%~dp0runtime\\python.exe" -X utf8 -u "%~dp0tools\\launch.py"{argument}\r\n'
                 'if errorlevel 1 echo FlowPilot stopped. Check the message above.\r\npause\r\n')
        for name, argument in (("START.bat", ""), ("启动FlowPilot.bat", ""), ("配置在线模型.bat", " --configure")):
            (stage / name).write_bytes(batch.replace("{argument}", argument).encode("utf-8"))
        template = ("# 双击根目录的 配置在线模型.bat 自动配置两个作业；请勿提交真实密钥。\n"
                    "LLM_API_KEY=\nLLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3\n"
                    f"LLM_MODEL={model}\nLLM_EXEC_API_KEY=\n"
                    "LLM_EXEC_BASE_URL=https://ark.cn-beijing.volces.com/api/v3\n"
                    f"LLM_EXEC_MODEL={model}\n")
        for relative in (a1_target / ".env.example", a2_target / ".env.example"):
            (stage / relative).write_text(template, encoding="utf-8")
        guide = (TOOLS / "portable-使用说明.txt").read_text(encoding="utf-8")
        (stage / "开始使用.txt").write_text(guide, encoding="utf-8-sig")
        (stage / "README.md").write_text(guide, encoding="utf-8")

        environment = {key: value for key, value in os.environ.items()
                       if key not in {"PYTHONHOME", "PYTHONPATH"}}
        check = subprocess.run(
            [str(stage / "runtime/python.exe"), "-I", "-c",
             "import ctypes,json,pathlib,sqlite3,ssl,sys,tkinter,unittest,zipfile; "
             "ssl.create_default_context(); "
             "assert pathlib.Path(sys.prefix).resolve() == pathlib.Path(sys.argv[1]).resolve(); "
             "assert sys.maxsize > 2**32; "
             "print(json.dumps({'version':sys.version.split()[0],'bits':64}))",
             str(stage / "runtime")], cwd=stage, env=environment, check=True,
            capture_output=True, text=True, encoding="utf-8", timeout=60)
        python_info = json.loads(check.stdout.strip())
        version = {"release": args.version, "platform": "Windows x64", "python": python_info["version"],
                   "model": model, "layout": "portable-compatibility", "core_source_sha256": source_hashes,
                   "build_checks": ["relocated Python imports", "TLS context", "64-bit runtime"],
                   "application_acceptance": "Not rerun by this build script; verify the new archive separately."}
        (stage / "版本信息.json").write_text(json.dumps(version, ensure_ascii=False, indent=2), encoding="utf-8")
        for path in stage.rglob("*"):
            if path.is_file() and ((path.name.lower().startswith(".env") and path.name != ".env.example")
                                   or path.suffix.lower() in {".log", ".pyc", ".pyo", ".zip"}):
                raise ValueError(f"Unexpected private or generated file: {path}")
        # Exclusive creation ensures the already verified release is never overwritten.
        with zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    archive.write(path, "FlowPilot/" + path.relative_to(stage).as_posix())
        with zipfile.ZipFile(destination) as archive:
            broken = archive.testzip()
            if broken:
                raise ValueError(f"ZIP integrity verification failed: {broken}")
        checksum = digest(destination)
        with checksum_file.open("x", encoding="utf-8") as output:
            output.write(checksum + "  " + destination.name + "\n")
    print(json.dumps({"archive": str(destination), "bytes": destination.stat().st_size,
                      "core_files": len(source_hashes), "sha256": checksum}, ensure_ascii=False))
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-runtime", type=Path, default=Path(sys.executable).resolve().parent,
                        help="Directory containing Windows python.exe, Lib, DLLs and tcl (default: current Python).")
    parser.add_argument("--version", default=datetime.now().strftime("%Y%m%d-%H%M%S"),
                        help="Unique release suffix; an existing archive is never replaced.")
    build(parser.parse_args())


if __name__ == "__main__":
    main()
