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

from travel_tests import render_acceptance_tests, _requirement_ids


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
