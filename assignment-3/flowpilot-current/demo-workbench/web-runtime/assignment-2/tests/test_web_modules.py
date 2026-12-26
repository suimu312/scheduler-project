import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import web_modules
from decompose_extended import decompose_extended



class WebModulesTest(unittest.TestCase):
    def test_repair_is_explicit_and_spec_scoped(self):
        from unittest.mock import patch
        import os
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp).resolve()/"web-012345abcdef"
            run.mkdir()
            (run/"input-spec.json").write_text('{"goal":"reading"}')
            workspace = run.parent/"new"/"workspace"
            with patch.dict(os.environ, FLOWPILOT_REPAIR_RUN=run.name):
                self.assertEqual(web_modules.repair_source(workspace, {"goal":"reading"}), run/"deliverables")
                self.assertIsNone(web_modules.repair_source(workspace, {"goal":"sports"}))
            with patch.dict(os.environ, FLOWPILOT_REPAIR_RUN=""):
                self.assertIsNone(web_modules.repair_source(workspace, {"goal":"reading"}))

    def test_function_body(self):
        fn = "function(root, db,save,go,toast,esc,uid,today){root.textContent='ok'}"
        self.assertEqual(web_modules.function_body(fn), "root.textContent='ok'")
        nested = "function draw(){return 3}"
        self.assertEqual(web_modules.function_body(nested), nested)

    def test_large_and_small_specs(self):
        for n in (1, 3, 4, 35):
            spec = dict(product_kind="web", spec_id="LIB", title="图书借阅", requirements=[
                {"id": f"B{i}", "text": f"图书查询条件{i}"} for i in range(n)])
            tasks = decompose_extended(spec, mode="live")
            self.assertLessEqual(len(tasks), 8)
            self.assertEqual(sum(t.role=="test-engineer" for t in tasks), 1)
            script = next(t for t in tasks if "app.js" in t.outputs)
            self.assertEqual(len(script.inputs["requirement_refs"]), n)
            self.assertEqual(len(script.acceptance), n)
            self.assertIn("architecture.md", [name for t in tasks for name in t.outputs])

    def test_real_browser_rejects_dead_button(self):
        plan = {"title": "阅读清单", "pages": [{"name":"书架","refs":["B1"]}], "state":{}}
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d/"index.html").write_text(web_modules.shell(plan), encoding="utf-8")
            (d/"styles.css").write_text("body{color:black}")
            js = """(()=>{const seed={};const pages=[function(root){
              root.innerHTML='<button>借阅</button>';
              root.firstChild.onclick=()=>root.textContent='已借';
            }];""" + web_modules.RUNTIME
            self.assertTrue(web_modules.probe(d, js)["passed"])
            self.assertFalse(web_modules.probe(d, js.replace("onclick","inactive"))["passed"])


    def test_real_save_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            plan = {"title": "书目", "pages": [{"name": "书架"}]}
            (d/"index.html").write_text(web_modules.shell(plan), encoding="utf-8")
            (d/"styles.css").write_text("body{color:black}")
            flow = {"page":0, "steps":[["fill","input","@sample"],["click","main button"]]}
            js = "// FLOW_TEST "+json.dumps(flow)+"\n"+"""(()=>{const seed={};const pages=[function(root,db,save,go,toast,esc){
                root.innerHTML='<input><button>保存</button>'+esc(db.name);
                root.querySelector('button').onclick=()=>{
                    db.name=root.querySelector('input').value||'无名';
                    save();
                };
            }];""" + web_modules.RUNTIME
            self.assertTrue(web_modules.probe(d, js)["passed"])
            broken = js.replace("save();", "toast('未写入');")
            self.assertFalse(web_modules.probe(d, broken)["passed"])


    def test_contract_requires_persistent_write_for_any_domain(self):
        for reqs in (
            [{"id": "R1", "text": "新增书籍并保存，刷新后可见"}],
            [{"id": "R1", "text": "登记客户预约并记录，刷新页面后数据仍在"}],
        ):
            spec = {"spec_id": "S", "requirements": reqs}
            self.assertTrue(web_modules._needs_write(spec))

        class FakeClient:
            def __init__(self):
                self.prompts = []

            def call(self, prompt, **kwargs):
                self.prompts.append(prompt)
                plan = {
                    "title": "清单", "pages": [{"name": "主栏目", "refs": ["R1"], "scope": "全部"}],
                    "state": {"items": []}, "schema": "共享数据",
                    "writePage": None if len(self.prompts) == 1 else 0,
                }
                from types import SimpleNamespace
                return SimpleNamespace(called=True, text=json.dumps(plan, ensure_ascii=False))

        client = FakeClient()
        spec = {"spec_id": "S", "requirements": [
            {"id": "R1", "text": "新增记录并保存，刷新后仍可见"}]}
        plan = json.loads(web_modules.contract(client, spec))
        self.assertEqual(plan["writePage"], 0)
        # 即使模型漏填 writePage，也应由契约自动定位到核心写入页，且不写死业务名
        self.assertTrue(web_modules._needs_write(spec))

    def test_contract_normalizes_missing_refs_for_large_specs(self):
        class FakeClient:
            def call(self, prompt, **kwargs):
                from types import SimpleNamespace
                plan = {
                    "title": "大规格", "pages": [{"name": "主栏目", "refs": ["R1"], "scope": "新增"}],
                    "state": {"items": []}, "schema": "共享", "writePage": None,
                }
                return SimpleNamespace(called=True, text=json.dumps(plan, ensure_ascii=False))
        spec = {"spec_id": "S", "requirements": [
            {"id": f"R{i}", "text": f"需求{i}：新增并保存记录"} for i in range(1, 25)]}
        plan = json.loads(web_modules.contract(FakeClient(), spec))
        covered = {r for p in plan["pages"] for r in p["refs"]}
        self.assertEqual(covered, {f"R{i}" for i in range(1, 25)})
        self.assertEqual(plan["writePage"], 0)

    def test_repair_flow_uses_observed_dom(self):
        flow = {"page": 0, "steps": [["click", "[data-action='open']"],
                                     ["fill", "[name='name']", "@sample"],
                                     ["click", "[data-action='save']"]]}
        body = "// FLOW_TEST " + json.dumps(flow) + "\nroot.textContent='ok'"
        report = {"errors": [{"page": 0, "flow_step": 1, "flow_op": "fill", "flow_css": "[name='name']"}],
                  "dom": {"0": [{"tag": "input", "type": "text", "name": "title", "id": "",
                                 "placeholder": "标题", "text": "", "options": []},
                                {"tag": "button", "type": "submit", "name": "", "id": "",
                                 "placeholder": "", "text": "保存", "options": []}]}}
        fixed = web_modules.repair_flow(body, report)
        got = web_modules.workflow(fixed, 0)
        self.assertEqual(got["steps"][1], ["fill", '[name="title"]', "@sample"])
        self.assertEqual(got["steps"][0], flow["steps"][0])

    def test_repair_hint_is_generic_and_actionable(self):
        errors = [
            {"page": 1, "message": "点击后无可观察结果 ◀ 上月"},
            {"page": 1, "message": "InvalidStateError: valueAsDate"},
            {"page": 2, "message": "点击后无可观察结果 删除"},
        ]
        hint = web_modules._repair_hint(errors, 1)
        self.assertIn("无可观察结果".split("无")[0] + "任何变化", hint)
        self.assertIn("toast", hint)
        self.assertIn("valueAsDate", hint)
        self.assertNotIn("删除", hint)
        self.assertEqual(web_modules._repair_hint(errors, 9), "")


class DataFlowTest(unittest.TestCase):
    def test_stages_report_rejects_skipped(self):
        from stages import StageState, StageRunner
        import tempfile
        runner = StageRunner(Path(tempfile.mkdtemp()), None)
        runner.history = [StageState(1, "test", "测试", "B", status="skipped")]
        self.assertFalse(runner.report()["passed"])
        runner.history = [StageState(1, "test", "测试", "B", status="done")]
        self.assertTrue(runner.report()["passed"])

    def test_collect_traces_uses_task_result_files(self):
        from traces import collect_traces
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "task-results").mkdir()
            (out / "task-results" / "A5.json").write_text(json.dumps({
                "task_id": "A5", "status": "done", "attempts": 2, "model_called": True,
                "model": "qwen-plus", "functional_status": "done", "feedback": "重试后成功",
            }), encoding="utf-8")
            (out / "events.jsonl").write_text(json.dumps({
                "seq": 1, "stage": "execute", "actor": "A5", "task_id": "A5", "action": "生成",
                "result": "第一次失败", "model_called": True,
            }) + "\n", encoding="utf-8")
            traces = collect_traces(out)
            self.assertEqual(traces[0]["signals"]["status"], "done")
            self.assertEqual(traces[0]["signals"]["attempts"], 2)

    def test_small_model_judges_final_outcome_not_transient_retry(self):
        from evaluators import SmallModelEvaluator
        from types import SimpleNamespace
        calls = []
        def judge(prompt, **options):
            case = json.loads(prompt)["case"]
            calls.append(case)
            return SimpleNamespace(model="fixture", usage={}, text=json.dumps({
                "passed": case.get("test_passed") is True and case.get("final_status") == "done",
                "reason": "independent test evidence"
            }))
        ev = SmallModelEvaluator("small-tool-gate", "tool_selection",
                                 client=SimpleNamespace(mode="live", call=judge))
        ok = ev.evaluate({"case_id": "task:A5", "final_status": "done",
                          "test_passed": True, "attempts": 2, "answer": "第一次失败后重试成功"})
        self.assertTrue(ok["passed"])
        self.assertEqual(ok["mode"], "live:fixture")
        missing = ev.evaluate({"case_id": "task:A6", "final_status": "done"})
        self.assertFalse(missing["passed"])
        self.assertEqual(len(calls), 2)
        bad = ev.evaluate({"case_id": "task:A8", "final_status": "failed",
                           "task_feedback": "语法错误", "test_passed": False})
        self.assertFalse(bad["passed"])
        self.assertEqual(bad["mode"], "final-outcome")

    def test_repair_after_automatic_required_fields(self):
        steps = [["fill", "input", "@sample"], ["click", "#wrong"]]
        body = "// FLOW_TEST " + json.dumps({"page": 0, "steps": steps})
        report = {"errors": [{"flow_step": 2, "flow_op": "click", "dom": [
            {"tag": "button", "action": "save", "type": "submit", "text": "保存"}
        ]}]}
        fixed = web_modules.workflow(web_modules.repair_flow(body, report), 0)["steps"]
        self.assertEqual(fixed[1], ["fill_required"])
        self.assertEqual(fixed[2], ["click", '[data-action="save"]'])
        self.assertEqual(web_modules.browser_steps(fixed), fixed)

    def test_repair_flow_uses_step_snapshots_and_open_button(self):
        flow = {"page": 0, "steps": [["click", "[data-action='wrong']"],
                                     ["fill", "[name='nope']", "@sample"],
                                     ["click", "[data-action='save']"]]}
        body = "// FLOW_TEST " + json.dumps(flow) + "\nroot.textContent='ok'"
        initial = [{"tag": "button", "type": "button", "name": "", "id": "",
                    "action": "open-form", "field": "", "placeholder": "",
                    "text": "新增记录", "options": []}]
        opened = [{"tag": "input", "type": "text", "name": "", "id": "",
                   "action": "", "field": "title", "placeholder": "标题",
                   "text": "", "options": []},
                  {"tag": "button", "type": "submit", "name": "", "id": "",
                   "action": "save", "field": "", "placeholder": "",
                   "text": "保存", "options": []}]
        report = {"errors": [{"page": 0, "flow_step": 0, "flow_op": "click",
                              "flow_css": "[data-action='wrong']",
                              "snapshots": [initial, opened]}]}
        fixed = web_modules.repair_flow(body, report)
        steps = web_modules.workflow(fixed, 0)["steps"]
        self.assertEqual(steps[0], ["click", '[data-action="open-form"]'])
        self.assertEqual(steps[1], ["fill", "[name='nope']", "@sample"])

    def test_repair_flow_inserts_form_open_click_before_fill(self):
        flow = {"page": 0, "steps": [["fill", "[name='missing']", "@sample"],
                                     ["click", "[data-action='save']"]]}
        body = "// FLOW_TEST " + json.dumps(flow) + "\nroot.textContent='ok'"
        initial = [{"tag": "button", "type": "button", "name": "", "id": "",
                    "action": "add", "field": "", "placeholder": "",
                    "text": "新增", "options": []}]
        report = {"errors": [{"page": 0, "flow_step": 0, "flow_op": "fill",
                              "flow_css": "[name='missing']", "snapshots": [initial]}]}
        fixed = web_modules.repair_flow(body, report)
        steps = web_modules.workflow(fixed, 0)["steps"]
        self.assertEqual(steps[0], ["click", '[data-action="add"]'])
        self.assertEqual(steps[1], ["fill", "[name='missing']", "@sample"])

    def test_fill_required_recovers_missing_mandatory_field(self):
        plan = {"title": "支出登记", "pages": [{"name": "登记", "refs": ["B1"]}], "state": {}}
        flow = {"page": 0, "steps": [["click", "[data-action='open']"],
                                     ["fill", "[name='name']", "@sample"],
                                     ["fill_required"], ["click", "[data-action='save']"]]}
        body = """(()=>{'use strict';const seed={};const pages=[function(root,db,save,go,toast,esc,uid,today){
          root.innerHTML='<button data-action="open">新增</button><div id="f"></div><div id="list">'
            +(db.items||[]).map(x=>esc(x.name)).join(',')+'</div>';
          root.querySelector('[data-action="open"]').onclick=()=>{
            root.querySelector('#f').innerHTML='<form novalidate><label>名称 *</label><input name="name">'
              +'<label>实际支出 *</label><input name="cost" type="number"><button data-action="save">保存</button></form>';
            root.querySelector('[data-action="save"]').onclick=()=>{
              const n=root.querySelector('[name=name]').value,c=root.querySelector('[name=cost]').value;
              if(!n||!c){toast('缺少必填项');return}
              db.items=db.items||[];db.items.push({name:n,cost:c});save();toast('已保存 '+n);
            };
          };
        }];\n""" + web_modules.RUNTIME
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "index.html").write_text(web_modules.shell(plan), encoding="utf-8")
            (d / "styles.css").write_text("body{}", encoding="utf-8")
            report = web_modules.probe(d, "// FLOW_TEST " + json.dumps(flow) + "\n" + body)
            self.assertTrue(report["passed"], report["errors"][:2])

    def test_browser_evidence_hash_matches_delivered_bytes(self):
        import hashlib
        plan = {"title": "哈希一致性", "pages": [{"name": "首页", "refs": ["B1"]}], "state": {}}
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "index.html").write_text(web_modules.shell(plan), encoding="utf-8", newline="")
            (d / "styles.css").write_text("body{}", encoding="utf-8", newline="")
            script = "(()=>{'use strict';const seed={};const pages=[function(root){root.textContent='ok'}];\n" + web_modules.RUNTIME
            (d / "app.js").write_bytes(script.encode("utf-8"))
            result = web_modules.verify(d, d)
            self.assertTrue(result["passed"], result["errors"][:2])
            for name in ("index.html", "styles.css", "app.js"):
                self.assertEqual(result["hashes"][name],
                                 hashlib.sha256((d / name).read_bytes()).hexdigest())

    def test_form_input_named_id_does_not_shadow_form_id(self):
        plan = {"title": "表单 ID", "pages": [{"name": "首页", "refs": ["B1"]}], "state": {}}
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "index.html").write_text(web_modules.shell(plan), encoding="utf-8", newline="")
            (d / "styles.css").write_text("body{}", encoding="utf-8", newline="")
            script = ("(()=>{'use strict';const seed={};const pages=[function(root){"
                      "root.innerHTML='<form id=\"task-form\"><input name=\"id\"></form>'}];\n"
                      + web_modules.RUNTIME)
            (d / "app.js").write_bytes(script.encode("utf-8"))
            result = web_modules.probe(d, script)
            self.assertIn("task-form", result["ids"])
            self.assertNotIn("ref: <Node>", result["ids"])

    def test_app_js_allows_multi_page_size_but_still_caps_runaway_output(self):
        from agents import registry
        self.assertIsNone(registry._validate_content("app.js", "x" * 250_000))
        self.assertEqual(registry._validate_content("app.js", "x" * 1_000_001), "内容超长")

    def test_contract_and_api_guide_compact_multi_page_layout(self):
        from unittest.mock import patch
        prompts = []
        plan = {"title": "紧凑示例", "pages": [{"name": "首页", "refs": ["R1"]}],
                "state": {"items": []}, "writePage": None, "minimumCounts": {}}
        def fake_ask(client, prompt, json_mode=False):
            prompts.append(prompt)
            return plan
        spec = {"requirements": [{"id": "R1", "text": "查看列表"}], "acceptance": [], "source_requirements": []}
        with patch.object(web_modules, "ask", side_effect=fake_ask):
            web_modules.contract(object(), spec)
        self.assertTrue(any("3至6个栏目" in p for p in prompts))
        self.assertIn("代码保持紧凑", web_modules.API)


if __name__ == "__main__":
    unittest.main()
