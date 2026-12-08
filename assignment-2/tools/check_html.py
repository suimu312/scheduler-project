"""单文件可视化页自检：JS 语法、DOM id 引用、外部依赖、关键交互钩子、八阶段完整性。

用法：python assignment-2/tools/check_html.py
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "assignment-2" / "作业2-可视化执行.html"

FAIL: list[str] = []
WARN: list[str] = []


def check_script_syntax(js: str) -> None:
    node = shutil.which("node")
    if not node:
        WARN.append("未找到 node，跳过 JS 语法校验")
        return
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "inline.js"
        f.write_text(js, encoding="utf-8")
        proc = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
        if proc.returncode != 0:
            FAIL.append("JS 语法错误：\n" + (proc.stderr or "").strip()[:800])


def main() -> int:
    if not TARGET.exists():
        print(f"[失败] 找不到 {TARGET}")
        return 2
    html = TARGET.read_text(encoding="utf-8")

    # 1) 零外部依赖
    for m in re.finditer(r'(?:src|href)\s*=\s*["\'](?!#|data:)([^"\']+)["\']', html):
        url = m.group(1).strip()
        if url.startswith(("http://", "https://", "//")):
            FAIL.append(f"存在外部资源引用：{url}")

    # 2) 内嵌 JS 语法
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
    if not scripts:
        FAIL.append("没有内嵌 <script>")
    for js in scripts:
        check_script_syntax(js)

    # 3) DOM id 引用完整性（跳过 '#tab-'+x 这类动态拼接）
    defined = set(re.findall(r"""id\s*=\s*["']([A-Za-z0-9_-]+)["']""", html))
    used: set[str] = set()
    for m in re.finditer(r"""\$\$?\(\s*['"]#([A-Za-z0-9_-]+)['"]\s*\)""", html):
        used.add(m.group(1))
    for m in re.finditer(r"""querySelector(?:All)?\(\s*['"]#([A-Za-z0-9_-]+)['"]\s*\)""", html):
        used.add(m.group(1))
    missing = sorted(used - defined)
    if missing:
        FAIL.append("引用了不存在的 id：" + ", ".join(missing))

    # 4) 关键交互钩子
    hooks = {
        "上一步回退": r'id="backBtn"',
        "单步执行": r'id="stepBtn"',
        "运行全流程": r'id="runBtn"',
        "重置": r'id="resetBtn"',
        "波次/DAG 切换": r'data-v="dag"',
        "阶段详情抽屉": r"function renderStageDrawer",
        "智能体产物弹窗": r"function openAgentModal",
        "智能体重跑": r"function rerunAgent|id=\"mRerun\"",
        "测试可编辑重跑": r'id="runTestBtn"',
        "规格可换": r'id="applySpec"',
        "人工门": r'id="gApprove"',
        "事件流": r'id="events"',
        "成果下载": r'id="dlAll"',
    }
    for name, pat in hooks.items():
        if not re.search(pat, html):
            FAIL.append(f"缺少关键交互：{name}（{pat}）")

    # 5) 八阶段
    stages = re.findall(r"\{key:'([a-z]+)',name:'([^']+)'", html)
    if len(stages) != 8:
        FAIL.append(f"阶段数应为 8，实际解析到 {len(stages)} 个")
    else:
        sides = re.findall(r"\{key:'[a-z]+',name:'[^']+',side:'([AB])'", html)
        if sides.count("A") != 4 or sides.count("B") != 4:
            WARN.append(f"A/B 侧阶段分布为 A={sides.count('A')} B={sides.count('B')}")

    size_kb = len(html.encode("utf-8")) / 1024
    print(f"文件：{TARGET.name}　{size_kb:.1f} KB　内嵌脚本 {len(scripts)} 段　DOM id {len(defined)} 个")
    if stages:
        print("阶段链：" + " → ".join(f"{n}({s})" for (k, n), s in zip(stages, re.findall(r"side:'([AB])'", html))))
    for w in WARN:
        print(f"[提示] {w}")
    if FAIL:
        for f in FAIL:
            print(f"[失败] {f}")
        return 1
    print("[结果] 单文件可视化页自检通过：零外部依赖、JS 语法正常、DOM 引用齐全、关键交互齐全、八阶段完整")
    return 0


if __name__ == "__main__":
    sys.exit(main())
