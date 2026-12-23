"""成员 B · 业务功能契约：把「程序能启动」和「功能真的实现」分开。

设计规格里写了要产出什么业务能力，就必须按业务能力验收：
- 已知业务（todo / wordcount）提供**真实实现模板**，并用已知输入做确定性断言；
- 识别不出的业务只能产出**骨架**，明确标记 functional_status=skeleton，
  测试阶段会判为「功能未完成」，不允许靠「文件生成 + main() 返回 0」蒙混过关。

原则：模型只提候选，功能是否完成由程序说了算。
"""

from __future__ import annotations

import functools
import json
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------- 规格识别

def load_spec(workspace: Optional[Path]) -> dict[str, Any]:
    """从工作区（或其上一级）读取本轮真实规格，读不到返回空字典。"""
    if not workspace:
        return {}
    workspace = Path(workspace)
    for p in (workspace / "input-spec.json", workspace.parent / "input-spec.json"):
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
            except (OSError, json.JSONDecodeError):
                return {}
    return {}


def detect_kind(spec: dict[str, Any]) -> str:
    """按规格的需求与验收点识别业务类型，识别不出即 skeleton。"""
    text = " ".join(
        [str(spec.get("title", "")), str(spec.get("goal", ""))]
        + [str(x) for x in (spec.get("requirements") or [])]
        + [str(x) for x in (spec.get("acceptance") or [])]
    )
    # 网页类优先识别：最终交付是可在浏览器访问的静态站点
    if re.search(r"网页|网站|页面|\bweb\b|浏览器|frontend|html|静态站点|响应式|可访问", text, re.I):
        if not re.search(r"命令行|\bcli\b|终端", text, re.I):
            return "web"
    if re.search(r"count_text|count_file|行数|词数|字符数|word\s*count", text, re.I):
        return "wordcount"
    if re.search(r"待办|todo|\badd\b.*\bdone\b|任务清单", text, re.I):
        return "todo"
    return "skeleton"


def functional_status(spec: dict[str, Any]) -> str:
    kind = detect_kind(spec)
    return "implemented" if kind in ("todo", "wordcount", "web") else "skeleton"


SKELETON_NOTICE = (
    "# ⚠️ 功能未完成：本文件仅是骨架（可启动、无业务逻辑）。\n"
    "# 规格里的业务能力尚未实现，测试阶段会判为「功能未完成」。\n"
)


# ---------------------------------------------------------------- 真实模板

WORDCOUNT_PY = '''"""命令行文本统计工具：统计行数、词数、字符数。

由作业 2 离线模板生成，但包含真实业务逻辑（不是回显骨架）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def count_text(text: str) -> dict:
    """统计一段文本的行数 / 词数 / 字符数。"""
    return {
        "lines": len(text.splitlines()),
        "words": len(text.split()),
        "chars": len(text),
    }


def count_file(path: str | Path) -> dict:
    """统计一个文本文件的行数 / 词数 / 字符数。"""
    return count_text(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="统计文本的行数、词数与字符数")
    parser.add_argument("path", nargs="?", help="待统计的文本文件；留空则读取标准输入")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(argv)
    if args.path:
        result = count_file(args.path)
    else:
        result = count_text(sys.stdin.read())
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"lines={result['lines']} words={result['words']} chars={result['chars']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

WORDCOUNT_TEST = '''"""wordcount.py 的业务测试：用已知文本断言真实统计结果。

不依赖「能启动就算通过」；每个用例都核对具体的行数 / 词数 / 字符数。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).with_name("wordcount.py")

SAMPLES = [
    ("", 0, 0, 0),
    ("hello", 1, 1, 5),
    ("aa bb\\ncc dd ee\\n", 2, 5, 15),
]


class WordCountTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.module_copy = self.dir / "wordcount.py"
        shutil.copy2(MODULE, self.module_copy)
        sys.path.insert(0, str(self.dir))
        import wordcount
        self.wordcount = wordcount

    def tearDown(self) -> None:
        sys.path.remove(str(self.dir))
        sys.modules.pop("wordcount", None)
        self.tmp.cleanup()

    def test_count_text_known_values(self) -> None:
        for text, lines, words, chars in SAMPLES:
            result = self.wordcount.count_text(text)
            self.assertEqual(result["lines"], lines, text)
            self.assertEqual(result["words"], words, text)
            self.assertEqual(result["chars"], chars, text)

    def test_count_file_and_cli_json(self) -> None:
        text = "aa bb\\ncc dd ee\\n"
        sample = self.dir / "sample.txt"
        sample.write_text(text, encoding="utf-8")
        self.assertEqual(
            self.wordcount.count_file(sample),
            {"lines": 2, "words": 5, "chars": 15},
        )
        proc = subprocess.run(
            [sys.executable, str(self.module_copy), str(sample), "--json"],
            capture_output=True, text=True, encoding="utf-8", cwd=str(self.dir),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), {"lines": 2, "words": 5, "chars": 15})


if __name__ == "__main__":
    unittest.main()
'''


# 网页产物真实模板抽到独立模块（保持 acceptance.WEB_* 兼容引用），
# 让本文件专注验收逻辑，不被大段 HTML/CSS/JS 淹没。
from web_template import (  # noqa: E402
    WEB_INDEX_HTML, WEB_STYLES_CSS, WEB_APP_JS, WEB_TEST,
)
from web_render import render_web  # noqa: E402  规格驱动的确定性网页渲染器


def template_for(filename: str, spec: dict[str, Any], env: Any = None) -> Optional[str]:
    """按规格给真实模板；识别不出的业务不造假，返回 None 让调用方标骨架。

    web 类产物由 ``web_render`` 按本轮设计规格的 ``web_app`` 业务模型确定性
    渲染——业务内容来自规格（应用名/实体/状态/示例数据），骨架统一。
    """
    kind = detect_kind(spec)
    name = Path(filename).name.lower()
    if kind == "web":
        rendered = render_web(name, spec)
        if rendered is not None:
            return rendered
        # 兜底：理论上 render_web 覆盖全部 web 文件，走到这里说明文件名异常
        if name in ("index.html", "web/index.html"):
            return WEB_INDEX_HTML
        if name in ("styles.css", "style.css", "web/styles.css"):
            return WEB_STYLES_CSS
        if name in ("app.js", "main.js", "web/app.js"):
            return WEB_APP_JS
        if name.startswith("test_") and name.endswith(".py"):
            return WEB_TEST
    if kind == "wordcount":
        if name == "wordcount.py":
            return WORDCOUNT_PY
        if name.startswith("test_") and name.endswith(".py"):
            return WORDCOUNT_TEST
    return None


# ---------------------------------------------------------------- 业务验收

def _run(cmd: list[str], cwd: Path, timeout: int = 60) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        # unittest -v 带 docstring 时 13 个用例就能超过 2600 字符，
        # 1500 字符会把前几个用例（含真实性边界测试）截掉，导致验收矩阵漏绑证据。
        return {"cmd": " ".join(cmd), "exit_code": proc.returncode,
                "stdout": proc.stdout[-20000:], "stderr": proc.stderr[-20000:]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"cmd": " ".join(cmd), "exit_code": -1, "stdout": "", "stderr": str(exc)}


def run_test_suite(project_dir: Path, timeout: int = 120) -> dict[str, Any]:
    """真实执行项目自带的 test_*.py 测试套件，返回逐用例可复验的证据。

    这是 P0-5「验收升级为真实运行」的核心：不再只靠单一硬编码探针，
    而是把项目自己的测试真跑一遍，退出码 + 原始输出都作为证据落盘。
    没有测试文件时 passed=None（未执行），由调用方决定是否判失败。
    """
    project_dir = Path(project_dir)
    tests = sorted(project_dir.glob("test_*.py"))
    if not tests:
        return {
            "name": "project-test-suite", "executed": False, "passed": None,
            "test_files": [], "cmd": "", "exit_code": None,
            "stdout": "", "stderr": "", "evidence": "项目未自带 test_*.py，无法运行测试套件",
        }
    cmd = [sys.executable, "-m", "unittest", "discover", "-p", "test_*.py", "-v"]
    proc = _run(cmd, project_dir, timeout=timeout)
    out = proc["stdout"] + "\n" + proc["stderr"]
    # 从 unittest -v 输出里抽取每个用例的 OK / FAIL / ERROR / SKIP。
    # Python 3.11+ 带 docstring 时输出是三行：
    #   test_x (mod.Class.test_x)
    #   中文测试说明 ... ok
    # 不能只匹配单行格式，否则会把真实跑过的用例误记成 0 个。
    case_results: list[dict[str, str]] = []
    current_case = ""
    current_doc = ""
    for raw_line in out.splitlines():
        line = raw_line.strip()
        start = re.match(r"^(test_[A-Za-z0-9_]+)(?:\s+\(([^)]*)\))?", line)
        if start:
            current_case = start.group(1)
            current_doc = ""
            inline = re.search(r"\.\.\.\s+(ok|FAIL|ERROR|skipped)\b", line, re.I)
            if inline:
                case_results.append({"case": current_case, "result": inline.group(1).lower(), "doc": ""})
                current_case = ""
            continue
        result = re.search(r"\.\.\.\s+(ok|FAIL|ERROR|skipped)\b", line, re.I)
        if result and current_case:
            inline_doc = line[:result.start()].strip(" .")
            case_results.append({
                "case": current_case, "result": result.group(1).lower(),
                "doc": (current_doc + " " + inline_doc).strip(),
            })
            current_case = ""
            continue
        if current_case and line and not line.startswith(("-", "=", "Ran ", "OK", "FAILED")):
            current_doc = (current_doc + " " + line).strip()
    passed = proc["exit_code"] == 0
    evidence_lines = [
        f"测试文件 {len(tests)} 个：{', '.join(p.name for p in tests)}",
        f"unittest discover 退出码 {proc['exit_code']}，"
        f"用例 {len(case_results)} 个，通过 {sum(1 for c in case_results if c['result'] == 'ok')} 个",
    ]
    failed_cases = [c["case"] for c in case_results if c["result"] in ("fail", "error")]
    if failed_cases:
        evidence_lines.append("失败用例：" + ", ".join(failed_cases))
    return {
        "name": "project-test-suite", "executed": True, "passed": passed,
        "test_files": [p.name for p in tests],
        "cmd": proc["cmd"], "exit_code": proc["exit_code"],
        "stdout": proc["stdout"], "stderr": proc["stderr"],
        "case_results": case_results, "evidence": "；".join(evidence_lines),
    }


def business_check(project_dir: Path, spec: dict[str, Any]) -> dict[str, Any]:
    """按设计规格做业务验收：用已知输入检查真实输出，而不只是检查程序能启动。"""
    project_dir = Path(project_dir)
    kind = detect_kind(spec)
    if not spec:
        return {
            "name": "business-acceptance", "passed": True, "kind": "unknown",
            "status": "未指定规格，跳过业务验收", "exit_code": 0,
            "evidence": "未提供设计规格，无法按业务能力验收；正式运行会写入 input-spec.json",
            "checks": [],
        }
    if kind == "skeleton":
        # P2：未知业务不再一律判死——改跑通用验证契约（工程层面可交付可验证）。
        # 真实现能过通用四件套就认；显式骨架标记 / 语法错 / 入口起不来仍一票否决。
        import general_verification  # 延迟导入，避免与 acceptance 循环依赖
        general = general_verification.verify(project_dir, spec)
        # 有测试套件时真跑一遍：套件失败则整体失败，与已知业务同口径。
        suite = run_test_suite(project_dir)
        suite_failed = suite["executed"] and suite["passed"] is False
        passed = bool(general["passed"]) and not suite_failed
        evidence = "规格业务未识别，按通用验证契约验收：" + general["evidence"]
        if suite["executed"]:
            evidence += f"；测试套件：{suite['evidence']}"
        return {
            "name": "business-acceptance",
            "passed": passed,
            "kind": kind,
            "status": "通用验证通过" if passed else "功能未完成",
            "exit_code": 0 if passed else 1,
            "evidence": evidence,
            "checks": [general],
            "general_verification": general,
            "suite": suite,
        }

    # P0-5：真实跑一遍项目自带的测试套件，退出码/用例/原始输出作为证据。
    # 判定规则：套件跑了且失败 → 判失败（真的有 bug 不能放过）；
    #           套件没跑（无 test_*.py）→ 靠硬编码探针兜底，兼容老项目；
    #           探针本身始终是"真实性锚点"，防止空测试蒙混过关。
    suite = run_test_suite(project_dir)
    suite_ok = suite["passed"] is not False   # None（未执行）或 True 都不阻止
    combined_ok = lambda probe: bool(probe) and suite_ok

    if kind == "web":
        return _web_business_check(project_dir, suite, combined_ok)

    if kind == "wordcount":
        entry = project_dir / "wordcount.py"
        if not entry.exists():
            return {
                "name": "business-acceptance", "passed": False, "kind": kind,
                "status": "功能未完成", "exit_code": -1,
                "evidence": "缺少 wordcount.py，规格要求的统计能力没有落地", "checks": [],
                "suite": suite,
            }
        with tempfile.TemporaryDirectory(prefix="a2-accept-") as tmp:
            sample = Path(tmp) / "sample.txt"
            sample.write_text("aa bb\ncc dd ee\n", encoding="utf-8")
            proc = _run([sys.executable, str(entry), str(sample), "--json"], project_dir)
            expected = {"lines": 2, "words": 5, "chars": 15}
            got: Any = None
            try:
                got = json.loads(proc["stdout"].strip().splitlines()[-1])
            except (ValueError, IndexError):
                pass
            ok = (
                proc["exit_code"] == 0
                and isinstance(got, dict)
                and all(got.get(k) == v for k, v in expected.items())
            )
            evidence = (
                f"输入 'aa bb\\ncc dd ee\\n'，期望 {expected}，实际 {got}"
                if isinstance(got, dict) else f"CLI 未输出可解析 JSON：{proc['stdout']!r} {proc['stderr'][:200]}"
            )
            final_ok = combined_ok(ok)
            evidence_full = evidence + f"；测试套件：{suite['evidence']}"
            return {
                "name": "business-acceptance", "passed": final_ok, "kind": kind,
                "status": "功能已完成" if final_ok else "功能未完成",
                "exit_code": 0 if final_ok else 1,
                "evidence": evidence_full,
                "checks": [{"name": "wordcount-cli-json", "passed": bool(ok), **proc}],
                "probe_passed": bool(ok), "suite": suite,
            }

    # todo：沿用真实的 add/list/done/delete 行为探针
    entry = project_dir / "todo.py"
    if not entry.exists():
        return {
            "name": "business-acceptance", "passed": False, "kind": kind,
            "status": "功能未完成", "exit_code": -1,
            "evidence": "缺少 todo.py，规格要求的增删改查没有落地", "checks": [],
            "suite": suite,
        }
    with tempfile.TemporaryDirectory(prefix="a2-accept-") as tmp:
        work = Path(tmp)
        shutil_copy = work / "todo.py"
        shutil_copy.write_text(entry.read_text(encoding="utf-8"), encoding="utf-8")
        (work / "todos.json").unlink(missing_ok=True)
        add = _run([sys.executable, str(shutil_copy), "add", "验收任务"], work)
        ls = _run([sys.executable, str(shutil_copy), "list"], work)
        ok = add["exit_code"] == 0 and ls["exit_code"] == 0 and "验收任务" in ls["stdout"]
        final_ok = combined_ok(ok)
        evidence = (
            "CLI 真跑 add → list，列表必须出现新增任务；测试套件：" + suite["evidence"]
        )
        return {
            "name": "business-acceptance", "passed": final_ok, "kind": kind,
            "status": "功能已完成" if final_ok else "功能未完成",
            "exit_code": 0 if final_ok else 1,
            "evidence": evidence,
            "checks": [{"name": "todo-cli-add-list", "passed": bool(ok), **add}, ls],
            "probe_passed": bool(ok), "suite": suite,
        }


class _QuietHandler(SimpleHTTPRequestHandler):
    """本地验收用的静态文件处理器：静默日志，避免污染证据输出。"""

    def log_message(self, fmt: str, *args: Any) -> None:
        return


def _http_get(url: str, timeout: float = 5.0) -> dict[str, Any]:
    """真发一次 HTTP GET，返回状态码/正文/内容类型；异常如实记录，不抛出。"""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return {
                "url": url, "status": resp.status,
                "content_type": resp.headers.get("Content-Type", ""),
                "body": body, "error": "",
            }
    except urllib.error.HTTPError as exc:
        return {"url": url, "status": exc.code, "content_type": "", "body": "", "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - 验收必须把任何访问失败如实记下来
        return {"url": url, "status": -1, "content_type": "", "body": "", "error": str(exc)}


def _serve_and_probe(project_dir: Path, paths: list[str]) -> dict[str, dict[str, Any]]:
    """在随机端口起一个静态服务，逐个真实请求给定的相对路径。"""
    handler = functools.partial(_QuietHandler, directory=str(project_dir))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        return {path: _http_get(f"{base}/{path}") for path in paths}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def _web_business_check(
    project_dir: Path,
    suite: dict[str, Any],
    combined_ok: Any,
) -> dict[str, Any]:
    """网页产物验收：真起 HTTP 服务请求首页与静态资源，确认浏览器可访问。

    判定包含三层：
    1. index.html 存在且 HTTP 200，正文含真实交互标记（表单/列表/脚本引用）；
    2. 首页引用的本地 CSS/JS 资源逐个 HTTP 200，JS 含事件绑定逻辑；
    3. 自带 test_*.py 套件通过（失败则整体失败，见 run_test_suite）。
    """
    index = project_dir / "index.html"
    if not index.exists():
        return {
            "name": "business-acceptance", "passed": False, "kind": "web",
            "status": "功能未完成", "exit_code": -1,
            "evidence": "缺少 index.html，规格要求的网页产物没有落地",
            "checks": [], "suite": suite,
        }

    html = index.read_text(encoding="utf-8", errors="replace")
    local_assets = [
        m for m in re.findall(r'(?:src|href)\s*=\s*["\']?([^"\'\s>]+)["\']?', html)
        if m and not re.match(r"^(https?:|//|#|data:)", m)
    ]
    # 归一化：去掉查询串与锚点，避免误判
    local_assets = [a.split("?")[0].split("#")[0] for a in local_assets]
    # 去重保序
    local_assets = list(dict.fromkeys(local_assets))

    probed = _serve_and_probe(project_dir, ["index.html"] + local_assets)
    home = probed["index.html"]
    home_ok = home["status"] == 200 and bool(re.search(r"<html[\s>]", home["body"], re.I))

    # 通用网页质量验收：视觉样式由上游设计规格（作业1 的 frontend-spec）决定，
    # B 侧不锁死任何设计 token、主题标记、看板视图或图标库。
    css_hits = [hit["body"] for path, hit in probed.items() if path.lower().endswith(".css")]
    css_text = "\n".join(css_hits)
    js_text = "\n".join(hit["body"] for path, hit in probed.items() if path.lower().endswith(".js"))
    markers = {
        "HTML 骨架": bool(re.search(r"<body[\s>]", html, re.I)),
        "样式表有内容": bool(css_text.strip()) and ("{" in css_text and ":" in css_text),
        "交互脚本有内容": bool(js_text.strip()),
        "事件绑定": bool(re.search(r"addEventListener|onclick|onchange|onsubmit", js_text, re.I)),
        "数据持久化或请求": bool(re.search(r"localStorage|sessionStorage|indexedDB|fetch\s*\(", js_text, re.I)),
    }
    # 固定模板的视觉签名仅作诊断记录，不参与通过判定
    template_markers = {
        "模板设计系统": "--accent" in css_text and "--radius" in css_text,
        "模板明暗主题": 'data-theme="dark"' in css_text,
        "模板看板三视图": all(v in html for v in ('data-view="active"', 'data-view="done"', 'data-layout="board"')),
        "模板线性图标库": "<symbol" in html and '<use href="#i-' in html,
        "模板衬线与质感": "--font-serif" in css_text and "--shadow-3" in css_text and "transition" in css_text,
    }
    marker_ok = all(markers.values())

    asset_checks: list[dict[str, Any]] = []
    assets_ok = True
    for asset in local_assets:
        hit = probed[asset]
        # CSS/JS 只要能取到 200 且非空即视为可用；JS 另外要求有事件绑定
        ok = hit["status"] == 200 and bool(hit["body"].strip())
        if asset.endswith(".js"):
            ok = ok and bool(re.search(r"addEventListener|onclick|onchange|onsubmit", hit["body"], re.I))
        assets_ok = assets_ok and ok
        asset_checks.append({
            "name": "web-asset:" + asset, "passed": ok,
            "status": hit["status"], "bytes": len(hit["body"]), "error": hit["error"],
        })

    probe_ok = home_ok and marker_ok and assets_ok
    final_ok = combined_ok(probe_ok)
    evidence_bits = [
        f"首页 HTTP {home['status']}，含 HTML 文档结构={home_ok}",
        "通用网页质量 " + ", ".join(f"{k}={'有' if v else '缺'}" for k, v in markers.items()),
        "固定模板视觉签名（仅诊断，不影响判定）"
        + ", ".join(f"{k}={'有' if v else '缺'}" for k, v in template_markers.items()),
        f"静态资源 {len(local_assets)} 个，全部可访问={assets_ok}",
        "测试套件：" + suite["evidence"],
    ]
    if home["error"]:
        evidence_bits.append("访问异常：" + home["error"])
    return {
        "name": "business-acceptance", "passed": final_ok, "kind": "web",
        "status": "功能已完成" if final_ok else "功能未完成",
        "exit_code": 0 if final_ok else 1,
        "evidence": "；".join(evidence_bits),
        "checks": [
            {"name": "web-home-http", "passed": home_ok, "status": home["status"],
             "url": home["url"], "error": home["error"]},
            *asset_checks,
            *[{"name": "web-feature:" + k, "passed": v} for k, v in markers.items()],
        ],
        "probe_passed": bool(probe_ok), "suite": suite,
        "access_url_hint": "index.html（可用任意静态服务器或双击打开）",
    }
