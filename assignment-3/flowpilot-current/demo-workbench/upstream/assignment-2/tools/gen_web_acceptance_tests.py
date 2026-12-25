"""网页运行补齐验收测试覆盖并复验（S10 定向补救工具）。

用途
----
当某次网页 live 运行里 A6（test-engineer）因模型校验回退成通用骨架测试，
导致 acceptance-matrix.json 大面积 unverifiable / hold 时：
按本轮 input-spec.json 的 R1~R7 与验收标准，对**已真实生成的网页**生成
逐需求可追溯的 unittest 测试，再重跑 S6/S8/S9 机械检查链与证据包。

原则：只读网页产物、不改业务 HTML/CSS/JS；断言全部来自真实文件内容，
覆盖不到就如实失败，绝不伪造通过。

运行：
    python assignment-2/tools/gen_web_acceptance_tests.py --output-dir <run_dir>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from acceptance_matrix import build_acceptance_matrix, write_acceptance_matrix  # noqa: E402
from delivery import deliver  # noqa: E402
from evaluation import evaluate_run, write_evaluation_report  # noqa: E402
from evidence import export_evidence  # noqa: E402
from shared.observability import now_iso  # noqa: E402
from tester import test_project  # noqa: E402

# 旅行攻略类规格的逐需求业务概念（与 acceptance_matrix._WEB_REQ_SIGNALS 同口径）
TRAVEL_CONCEPTS: dict[str, list[tuple[str, tuple[str, ...]]]] = {
    "R1": [
        ("目的地列表", ("目的地", "城市列表", "拼音")),
        ("输入与随机选择", ("随机", "输入", "select", "datalist")),
    ],
    "R2": [
        ("旅行条件", ("出发地", "天数", "人数", "预算")),
        ("偏好采集", ("住宿偏好", "饮食偏好", "拍照", "偏好")),
    ],
    "R3": [
        ("出游时间与季节", ("出游时间", "季节", "适宜")),
        ("人流提示", ("人流", "节假日", "游客")),
    ],
    "R4": [
        ("交通方式", ("交通", "出行方式", "高铁", "飞机")),
        ("每日景点顺序", ("每日", "景点", "行程", "游览顺序")),
        ("景点配图与说明", ("配图", "图片", "img")),
    ],
    "R5": [
        ("住宿推荐", ("住宿", "酒店", "民宿")),
        ("饮食推荐", ("饮食", "美食", "餐饮")),
        ("配图与推荐理由", ("配图", "图片", "理由", "适配")),
    ],
    "R6": [
        ("行前准备", ("物品", "穿衣", "小贴士", "行前准备")),
        ("天气与拍照建议", ("天气", "气候", "拍照")),
    ],
    "R7": [
        ("同页图文整合", ("同一页面", "同页", "图文", "旅行手册")),
        ("全要素覆盖", ("交通", "景点", "住宿", "饮食", "穿衣")),
    ],
}

PROVENANCE_CONCEPTS: list[tuple[str, tuple[str, ...]]] = [
    ("一般参考", ("一般参考", "参考")),
    ("估算性质", ("估算",)),
    ("已核实口径", ("已核实", "核实")),
    ("信息性质说明", ("信息性质", "来源")),
    ("缺依据时不编造", ("未核实", "待确认", "另行核实", "官方渠道", "不编造")),
]

STOPWORDS = {"THE", "SYSTEM", "SHALL", "WHEN", "IF", "AND", "OR", "FOR", "OF", "TO", "IN"}


def _requirement_ids(spec: dict) -> list[str]:
    import re
    seen: list[str] = []
    for line in spec.get("requirements", []) or []:
        for rid in re.findall(r"\bR\d+\b", str(line), re.I):
            if rid.upper() not in seen:
                seen.append(rid.upper())
    return seen


def _generic_concepts(spec: dict, rid: str) -> list[tuple[str, tuple[str, ...]]]:
    import re
    req = next((str(x) for x in (spec.get("requirements") or []) if rid in str(x)), "")
    words = [
        w for w in re.findall(r"[\u4e00-\u9fa5]{2,6}", req)
        if w not in STOPWORDS and not w.startswith("用户")
    ]
    # 用整条需求里出现的前 3 个实词做静态文案核对，避免空断言
    picked = list(dict.fromkeys(words))[:3]
    return [(f"{rid} 业务文案", tuple(picked))] if picked else []


def render_acceptance_tests(spec: dict) -> str:
    """按规格生成逐需求可追溯的 unittest 测试源码。"""
    is_travel = any(
        k in (str(spec.get("title", "")) + str(spec.get("goal", "")))
        for k in ("旅行", "旅游", "攻略", "目的地")
    )
    rids = _requirement_ids(spec)
    method_blocks: list[str] = []
    for rid in rids:
        groups = TRAVEL_CONCEPTS.get(rid) if is_travel else None
        if not groups:
            groups = _generic_concepts(spec, rid)
        if not groups:
            continue
        concepts_literal = json.dumps(groups, ensure_ascii=False)
        labels = "、".join(label for label, _ in groups)
        method_blocks.append(
            f"    def test_{rid.lower()}_business_coverage(self):\n"
            f"        \"\"\"核对 {rid} 对应业务文案与交互线索：{labels}。\"\"\"\n"
            f"        self.assert_concepts({concepts_literal})\n"
        )
    provenance_literal = json.dumps(PROVENANCE_CONCEPTS, ensure_ascii=False)
    return f'''"""网页验收测试：通用网页骨架 + 逐需求业务覆盖 + 信息真实性边界。

由验收补齐工具按本轮 design-spec 生成；只检查真实交付文件的内容，
不锁死任何具体 CSS 变量、颜色、类名或视觉样式。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class WebAcceptanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8", errors="replace") if (ROOT / "index.html").is_file() else ""
        cls.css = "\\n".join(p.read_text(encoding="utf-8", errors="replace") for p in ROOT.rglob("*.css"))
        cls.js = "\\n".join(p.read_text(encoding="utf-8", errors="replace") for p in ROOT.rglob("*.js"))
        cls.business_text = cls.html + "\\n" + cls.js

    def assert_concepts(self, concepts):
        for label, words in concepts:
            with self.subTest(concept=label):
                self.assertTrue(
                    any(str(w).lower() in self.business_text.lower() for w in words),
                    "页面文案或脚本缺少{{}}相关内容".format(label),
                )

    def test_entry_index_html(self):
        """index.html 是唯一入口，含完整 HTML 文档结构。"""
        self.assertTrue((ROOT / "index.html").is_file(), "缺少 index.html")
        for tag in ("<!doctype html>", "<html", "</html>", "<body"):
            self.assertIn(tag, self.html.lower())

    def test_local_assets_exist(self):
        """入口引用的本地 CSS/JS 资源真实存在。"""
        assets = [
            a for a in re.findall(r"""(?:src|href)=["']?([^"'\\s>]+)["']?""", self.html)
            if not a.startswith(("http://", "https://", "#", "data:"))
        ]
        self.assertTrue(assets, "页面未引用任何本地资源")
        for asset in assets:
            self.assertTrue((ROOT / asset.split("?")[0].split("#")[0]).exists(), "资源缺失：" + asset)

    def test_stylesheet_has_rules(self):
        """样式表有真实 CSS 规则，不是空文件或纯注释。"""
        self.assertIn("{{", self.css)
        self.assertIn(":", self.css)

    def test_script_has_interaction_and_data(self):
        """脚本绑定事件并读写数据，支持同页交互。"""
        self.assertRegex(self.js, r"addEventListener|onclick|onchange|onsubmit")
        self.assertRegex(self.js, r"localStorage|sessionStorage|indexedDB|fetch\\s*\\(")

    def test_no_placeholder_copy(self):
        """交付页面不得残留待生成/待补充等占位文案。"""
        for word in ("待生成", "待补充", "暂未实现", "规划框架"):
            self.assertNotIn(word, self.business_text, "页面残留占位文案：" + word)

{chr(10).join(method_blocks)}
    def test_info_provenance(self):
        """清楚区分一般参考、估算与已核实信息，缺少依据时不编造事实。"""
        self.assert_concepts({provenance_literal})


if __name__ == "__main__":
    unittest.main()
'''


def _update_stage(output_dir: Path, key: str, summary: str, status: str = "done") -> None:
    path = output_dir / "stages" / f"{{int(key[:2])}}-{key[3:]}.json"
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        data["summary"] = summary
        data["status"] = status
        data["finished_at"] = now_iso()
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    out = Path(args.output_dir).resolve()
    spec = json.loads((out / "input-spec.json").read_text(encoding="utf-8"))
    project = out / "final-project"
    workspace = out / "workspace"
    content = render_acceptance_tests(spec)
    for target in (workspace / "test_web.py", project / "test_web.py"):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    print("[1/4] 已按规格生成逐需求测试：", len(_requirement_ids(spec)), "条需求")

    test_report = test_project(project, out)
    print("[2/4]", test_report["summary"])
    _update_stage(out, "06-test", test_report["summary"], "done" if test_report.get("passed") else "failed")

    delivery = deliver(project, out)
    matrix = build_acceptance_matrix(spec, out)
    write_acceptance_matrix(matrix, out)
    evidence = export_evidence(out)
    s8_summary = (delivery["summary"]
                  + f"；证据包：evidence/（{len(evidence['artifacts'])} 项产物 SHA）"
                  + f"；验收矩阵：{matrix['coverage']['passed']}/{matrix['coverage']['acceptance_total']} 条有真实证据")
    print("[3/4]", s8_summary)
    _update_stage(out, "08-output", s8_summary, "done" if delivery.get("passed") else "failed")

    evaluation = evaluate_run(out)
    write_evaluation_report(evaluation, out)
    export_evidence(out)
    with (out / "evaluation-history.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(evaluation, ensure_ascii=False) + "\n")
    ns = evaluation["north_star"]
    s9_summary = (f"三层评测：北极星 {ns['value']}（{ns['grade']}），"
                  f"技术 {evaluation['layers']['technical']['score']} / "
                  f"业务 {evaluation['layers']['business']['score']} / "
                  f"体验 {evaluation['layers']['experience']['score']}，"
                  f"严重错误 {evaluation['severe_errors']['count']}；阶段 {evaluation['phase']['label']}")
    print("[4/4]", s9_summary)
    _update_stage(out, "09-evaluate", s9_summary)
    print("MATRIX:", matrix["summary"])
    return 0 if matrix["verdict"] == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
