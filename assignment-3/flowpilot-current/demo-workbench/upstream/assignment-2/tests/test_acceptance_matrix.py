"""P1 验收断言矩阵测试。

判据（老师反馈）：把模糊标准变成可靠、自动化的验证体系；
每条验收标准绑定到真实执行证据；无证据标 unverifiable 不当通过；
不造假 REQ 关联；诊断结论不改机械退出码。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
SAMPLES = HERE.parent / "samples" / "design-specs"
for candidate in (str(SRC), str(HERE.parent), str(SRC.parent.parent)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import pipeline as flow  # noqa: E402
from acceptance_matrix import (  # noqa: E402
    classify, build_acceptance_matrix, write_acceptance_matrix, main as am_main,
    _parse_unittest_cases,
)
from review import review_spec, _is_verifiable  # noqa: E402


def _fixture_report(passed: bool = True) -> dict:
    return {
        "passed": passed,
        "checks": [
            {"name": "unit-test", "cmd": "python -m unittest discover", "exit_code": 0 if passed else 1},
            {"name": "run-project", "cmd": "python todo.py list", "exit_code": 0},
            {"name": "business-acceptance", "passed": passed, "kind": "todo",
             "checks": [
                 {"name": "todo-cli-add-list", "passed": passed,
                  "cmd": "python todo.py add X", "exit_code": 0, "stdout": "[{\"id\": 1}]"},
             ]},
        ],
    }


class ClassifyTest(unittest.TestCase):
    def test_classifies_concrete_assertions(self) -> None:
        self.assertEqual(classify("python todo.py add 写报告 能添加一条待办"), "cli-command")
        self.assertEqual(classify("python -m unittest discover 全部通过"), "unit-test")
        self.assertEqual(classify("python todo.py delete 999 退出码为 0"), "exit-code")
        self.assertEqual(classify("复制项目到干净目录后仍可运行"), "file-artifact")
        self.assertEqual(classify("列表输出是合法 JSON"), "output-match")

    def test_vague_text_is_unverifiable(self) -> None:
        self.assertEqual(classify("尽可能做得更好"), "unverifiable")
        self.assertEqual(classify("功能要完善"), "unverifiable")

    def test_classifies_web_acceptance_criteria(self) -> None:
        self.assertEqual(classify("在电脑浏览器以 index.html 为唯一入口，所有操作均在同一页面完成"), "web-entry")
        self.assertEqual(classify("目的地列表、输入和随机选择满足确认的支持范围"), "web-destination")
        self.assertEqual(classify("手册覆盖时间、季节、人流、交通、每日景点与小贴士"), "web-handbook")
        self.assertEqual(classify("每个推荐景点、住宿和饮食均有可查看配图及推荐理由"), "web-media")
        self.assertEqual(classify("一般参考、估算价格及已核实信息的性质清楚，不编造推荐事实"), "web-truth")
        self.assertEqual(classify("R1 至 R7 的验收场景均有可追溯的通过记录"), "web-trace")

    def test_review_verifiable_upgraded_but_compatible(self) -> None:
        self.assertTrue(_is_verifiable("python todo.py list 能列出待办"))
        self.assertFalse(_is_verifiable("尽可能做得更好"))
        # 老口径里「能运行」算可验收，新口径归不出具体断言 → 不可验收
        self.assertFalse(_is_verifiable("能运行"))


    def test_parses_unittest_verbose_with_docstrings(self) -> None:
        output = (
            "test_r1_destination (test_web.T.test_r1_destination)\n"
            "检查城市列表和随机选择 ... ok\n"
            "test_r3_timing (test_web.T.test_r3_timing)\n"
            "检查季节与人流提示 ... FAIL\n"
            "----------------------------------------------------------------------\n"
            "Ran 2 tests in 0.01s\n"
        )
        cases = _parse_unittest_cases(output)
        self.assertEqual([c["case"] for c in cases], ["test_r1_destination", "test_r3_timing"])
        self.assertEqual([c["result"] for c in cases], ["ok", "fail"])
        self.assertIn("随机选择", cases[0]["doc"])


class MatrixBuildTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-matrix-")
        self.root = Path(self._tmp.name)
        self.spec = {
            "spec_id": "T1",
            "requirements": [
                "REQ-1 实现 add 命令",
                "REQ-2 实现 list 命令",
                "REQ-3 写 README.md",
            ],
            "acceptance": [
                "python todo.py add X 能添加待办",
                "python -m unittest discover 全部通过",
                "复制项目到干净目录后仍可运行",
            ],
        }

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write_task_evidence(self) -> None:
        """补最小任务证据：无 task-list/task-results 时需求覆盖应为 0，这是正确行为。"""
        (self.root / "task-list.json").write_text(json.dumps({
            "coverage": {"requirements": {
                "REQ-1": ["T1"], "REQ-2": ["T2"], "REQ-3": ["T3"],
            }},
        }, ensure_ascii=False), encoding="utf-8")
        results = self.root / "task-results"
        results.mkdir(exist_ok=True)
        for i in (1, 2, 3):
            (results / f"T{i}.json").write_text(
                json.dumps({"status": "done"}), encoding="utf-8")

    def test_binds_real_evidence_and_counts(self) -> None:
        (self.root / "test-report.json").write_text(
            json.dumps(_fixture_report(True), ensure_ascii=False), encoding="utf-8")
        self._write_task_evidence()
        matrix = build_acceptance_matrix(self.spec, self.root)
        self.assertEqual(matrix["coverage"]["acceptance_total"], 3)
        self.assertEqual(matrix["coverage"]["passed"], 3)
        self.assertEqual(matrix["coverage"]["unverifiable"], 0)
        self.assertEqual(matrix["verdict"], "ready")
        kinds = [a["kind"] for a in matrix["assertions"]]
        self.assertEqual(kinds, ["cli-command", "unit-test", "file-artifact"])
        # unit-test 必须绑到真实单测 check，不是笼统的 business-acceptance
        unit = next(a for a in matrix["assertions"] if a["id"] == "AC-2")
        self.assertEqual(unit["evidence"]["check"], "unit-test")
        self.assertEqual(unit["evidence"]["source"], "test-report.json")

    def test_failed_check_makes_assertion_failed(self) -> None:
        (self.root / "test-report.json").write_text(
            json.dumps(_fixture_report(False), ensure_ascii=False), encoding="utf-8")
        matrix = build_acceptance_matrix(self.spec, self.root)
        self.assertGreater(matrix["coverage"]["failed"], 0)
        self.assertEqual(matrix["verdict"], "hold")

    def test_no_evidence_is_unverifiable_not_passed(self) -> None:
        # 没有 test-report / delivery-report，断言全部标 unverifiable
        matrix = build_acceptance_matrix(self.spec, self.root)
        self.assertEqual(matrix["coverage"]["unverifiable"], 3)
        self.assertEqual(matrix["coverage"]["passed"], 0)
        self.assertEqual(matrix["verdict"], "hold")
        for assertion in matrix["assertions"]:
            self.assertEqual(assertion["status"], "unverifiable")

    def test_no_fake_req_linking(self) -> None:
        (self.root / "test-report.json").write_text(
            json.dumps(_fixture_report(True), ensure_ascii=False), encoding="utf-8")
        matrix = build_acceptance_matrix(self.spec, self.root)
        # 验收文本没写 REQ 编号 → 留空，不按序号硬对齐
        self.assertTrue(all(a["req_ref"] == "" for a in matrix["assertions"]))

    def test_explicit_req_id_is_linked(self) -> None:
        spec = dict(self.spec)
        spec["acceptance"] = ["REQ-2 python todo.py list 能列出待办"]
        (self.root / "test-report.json").write_text(
            json.dumps(_fixture_report(True), ensure_ascii=False), encoding="utf-8")
        matrix = build_acceptance_matrix(spec, self.root)
        self.assertEqual(matrix["assertions"][0]["req_ref"], "REQ-2")

    def test_write_and_cli(self) -> None:
        (self.root / "test-report.json").write_text(
            json.dumps(_fixture_report(True), ensure_ascii=False), encoding="utf-8")
        matrix = build_acceptance_matrix(self.spec, self.root)
        path = write_acceptance_matrix(matrix, self.root)
        self.assertEqual(path.name, "acceptance-matrix.json")
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(loaded["verdict"], matrix["verdict"])

        spec_path = self.root / "spec.json"
        spec_path.write_text(json.dumps(self.spec, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(am_main(["--spec", str(spec_path), "--output-dir", str(self.root)]), 0)


class FullFlowMatrixTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="a2-flow-matrix-")
        self.output = Path(self._tmp.name) / "flow"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_pipeline_emits_matrix_with_real_evidence(self) -> None:
        code = flow.run_pipeline([
            "--spec", str(SAMPLES / "todo-cli-full.json"),
            "--output-dir", str(self.output), "--mode", "offline",
        ])
        self.assertEqual(code, 0)

        matrix = json.loads((self.output / "acceptance-matrix.json").read_text(encoding="utf-8"))
        self.assertEqual(matrix["verdict"], "ready")
        self.assertEqual(matrix["coverage"]["acceptance_ratio"], 1.0)
        self.assertEqual(matrix["coverage"]["requirement_ratio"], 1.0)
        self.assertEqual(len(matrix["requirements"]), 6)

        # S8 回执的 outputs 必须引用矩阵，且证据包收录其 SHA
        vreport = json.loads((self.output / "verification-report.json").read_text(encoding="utf-8"))
        s8 = next(s for s in vreport["stages"] if s["key"] == "output")
        self.assertIn("acceptance-matrix.json", s8["outputs"])
        evidence = json.loads((self.output / "evidence" / "evidence-report.json").read_text(encoding="utf-8"))
        paths = [a["path"] for a in evidence["artifacts"]]
        self.assertIn("acceptance-matrix.json", paths)

        # 矩阵是诊断产物：机械状态仍是 done，退出码仍是 0
        self.assertEqual(s8["stage_status"], "done")

    def test_vague_acceptance_gets_no_fake_pass(self) -> None:
        """不可测的验收标准在评审阶段就被标出，不会混进 1.0 分。"""
        spec = {
            "spec_id": "V1", "title": "t", "goal": "g",
            "requirements": ["REQ-1 实现核心模块"],
            "acceptance": ["尽可能做得更好"],
        }
        report = review_spec(spec)
        self.assertLess(report["scores"]["testability"], 1.0)
        self.assertTrue(any(f["code"] == "acceptance_not_checkable"
                            for f in report["findings"]))


if __name__ == "__main__":
    unittest.main()
