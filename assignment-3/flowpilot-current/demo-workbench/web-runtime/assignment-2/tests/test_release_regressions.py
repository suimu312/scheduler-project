"""Regressions for portable entry points and evidence-bound browser acceptance."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(SRC))
import evaluators
import release_guard
import web_modules


class ReleaseRegressionTest(unittest.TestCase):
    def verdict(self, value):
        ev = type('Evaluator', (), dict(name='probe', kind='llm_judge', type='task_success'))()
        return evaluators._result({}, ev, score=0, passed=value, reason='probe')

    def test_string_false_is_failure_not_truthy_text(self):
        for value in ['false', ' FALSE ', False]:
            result = self.verdict(value)
            self.assertIs(result['passed'], False)
            self.assertIs(result['bad'], True)
        self.assertIs(self.verdict('true')['passed'], True)
        for value in ['unknown', 'yes', 1, [], {}]:
            self.assertIsNone(self.verdict(value)['passed'])

    def fixture(self, out):
        for directory in ['workspace', 'final-project', 'deliverables']:
            (out / directory).mkdir()
            for name in release_guard.WEB_ASSETS:
                (out / directory / name).write_text(name, encoding='utf-8')
        (out / 'browser-required').touch()
        hashes = release_guard.asset_hashes(out / 'final-project')
        for name, report in {
            'test-report.json': {'passed': True, 'artifact_hashes': hashes},
            'browser-report.json': {'passed': True, 'hashes': hashes},
            'online-eval-report.json': {'verdict': 'ready', 'artifact_hashes': hashes},
        }.items():
            (out / name).write_text(json.dumps(report), encoding='utf-8')

    def test_fresh_evidence_and_every_modified_copy(self):
        for copy in ['workspace', 'final-project', 'deliverables']:
            with self.subTest(copy=copy), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                self.fixture(out)
                self.assertTrue(release_guard.evidence_status(out)['passed'])
                (out / copy / 'app.js').write_text('changed', encoding='utf-8')
                self.assertFalse(release_guard.evidence_status(out)['passed'])

    def test_old_or_missing_reports_never_pass(self):
        for name in ['browser-report.json', 'test-report.json', 'online-eval-report.json']:
            with self.subTest(report=name), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                self.fixture(out)
                (out / name).write_text('{"passed": true, "verdict": "ready"}', encoding='utf-8')
                self.assertFalse(release_guard.evidence_status(out)['passed'])

    def test_two_design_palettes_preserve_the_selected_base(self):
        red = ':root{--accent:#b91c1c;--fg:#111827;--bg:#fff}'
        blue = ':root{--accent:#1d4ed8;--fg:#111827;--bg:#fff}'
        self.assertTrue(web_modules.ensure_responsive_guard(red).startswith(red))
        self.assertTrue(web_modules.ensure_responsive_guard(blue).startswith(blue))
        self.assertNotEqual(web_modules.ensure_responsive_guard(red), web_modules.ensure_responsive_guard(blue))
        self.assertEqual(web_modules.ensure_responsive_guard(red), web_modules.ensure_responsive_guard(web_modules.ensure_responsive_guard(red)))

    def test_stable_shell_keeps_navigation_and_main_selectors(self):
        html = web_modules.shell({'title': '阅读记录', 'pages': [{'name': '书架'}], 'writePage': 0})
        self.assertIn('flow-sidebar', html)
        self.assertIn('id="view"', html)
        self.assertIn('data-page="0"', html)
        self.assertIn('FLOWPILOT_WRITE_REQUIRED', html)

    def test_static_page_cannot_pass_a_required_write_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'index.html').write_text(web_modules.shell({'title': '书架', 'pages': [{'name': '书架'}], 'writePage': 0}), encoding='utf-8')
            (folder / 'styles.css').write_text('body{color:black;background:white}', encoding='utf-8')
            js = "(()=>{const seed={};const pages=[function(root){root.innerHTML='<h2>书架</h2>'}];" + web_modules.RUNTIME
            result = web_modules.probe(folder, js)
            self.assertFalse(result['passed'])
            self.assertTrue(any('核心写入' in str(e) for e in result['errors']))

    def test_white_text_on_white_background_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'index.html').write_text(web_modules.shell({'title': '书架', 'pages': [{'name': '书架'}]}), encoding='utf-8')
            (folder / 'styles.css').write_text('body{color:white;background:white}', encoding='utf-8')
            js = "(()=>{const seed={};const pages=[function(root){root.innerHTML='<h2>看不见的标题</h2>'}];" + web_modules.RUNTIME
            result = web_modules.probe(folder, js)
            self.assertFalse(result['passed'])
            self.assertTrue(any('对比度不足' in str(e) for e in result['errors']))

    def test_reload_data_loss_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'index.html').write_text(web_modules.shell({'title': '书架', 'pages': [{'name': '书架'}], 'writePage': 0}), encoding='utf-8')
            (folder / 'styles.css').write_text('body{color:black;background:white}', encoding='utf-8')
            flow = {'page': 0, 'steps': [['fill', 'main input', '@sample'], ['click', 'main button']]}
            js = '// FLOW_TEST ' + json.dumps(flow) + '\n' + """(()=>{localStorage.clear();const seed={};const pages=[function(root,db,save,go,toast,esc){
root.innerHTML='<input><button>保存</button><p>'+esc(db.name)+'</p>';
root.querySelector('button').onclick=()=>{db.name=root.querySelector('input').value;save()};
}];""" + web_modules.RUNTIME
            result = web_modules.probe(folder, js)
            self.assertFalse(result['passed'])
            self.assertTrue(any('刷新' in str(e) for e in result['errors']), result)


if __name__ == '__main__':
    unittest.main()
