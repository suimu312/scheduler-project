"""The latest A1 artifacts remain intact across Windows writes and revisions."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import threading
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

import _support  # noqa: F401
import runner
import requirement_service


class LatestIntegrationTest(unittest.TestCase):
    def test_human_confirmation_supports_latest_object_requirements(self):
        from test_human_confirmation import fixture
        from human_confirmation import apply, catalog
        docs = fixture(1)
        contract = docs['json']['design-spec.json']
        contract['requirements'] = [{'id': 'R1', 'text': '新增任务',
                                     'acceptance': ['GIVEN 空列表 WHEN 新增任务 THEN 列表包含任务']}]
        choices = catalog(docs)
        result = apply(docs, [{'id': row['id'], 'action': 'accept'} for row in choices['items']],
                       choices['version'], revision_id='object-confirmation', parent_run_id='source')
        value = result['artifacts']['json']['design-spec.json']['requirements'][0]
        self.assertIsInstance(value, dict)
        self.assertEqual(value['id'], 'R1')
        self.assertIn('人工确认优先规则', value['text'])
        self.assertEqual(contract['requirements'][0]['text'], '新增任务')

    def test_resume_api_translates_history_token_to_saved_run_directory(self):
        import web
        import web_history
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            resolve = lambda run_id: root / 'runs/web' / run_id
            with patch.object(runner, 'default_out_dir', side_effect=resolve), patch.object(web, 'ROOT', root), \
                    patch.object(web, '_STATE', {**web._STATE, 'running': False, 'confirming': False}):
                with patch.object(runner.pipeline.design_mod, 'build_design_spec', side_effect=RuntimeError('interrupted')):
                    with self.assertRaises(RuntimeError):
                        runner.run_from_dict({'title': '待办清单', 'raw_requirements': ['新增任务', '完成任务', '删除任务']},
                                             overrides={'run_mode': 'offline'})
                target = next((root / 'runs/web').iterdir())
                token = web_history.run_id(root, target)
                self.assertEqual(web._resume_id(target), token)
                server = ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    request = Request(f'http://127.0.0.1:{server.server_port}/api/resume',
                                      data=json.dumps({'run_id': token}).encode(),
                                      headers={'Content-Type': 'application/json'})
                    with urlopen(request, timeout=10) as response:
                        result = json.load(response)
                    self.assertEqual(result['summary']['status'], 'finished')
                    self.assertEqual(Path(result['out_dir']), target)
                    self.assertEqual(len(list((root / 'runs/web').iterdir())), 1)
                finally:
                    server.shutdown()
                    server.server_close()

    def test_css_bytes_and_requirement_revision_keep_contract_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / 'runs/web/source'
            runner.run_from_dict({'title': '待办清单', 'raw_requirements': ['新增任务', '完成任务', '删除任务']},
                                 out_dir=target, overrides={'run_mode': 'offline'})
            css = (target / 'frontend-style.css').read_bytes()
            contract = json.loads((target / 'frontend-spec.json').read_text(encoding='utf-8'))
            self.assertEqual(hashlib.sha256(css).hexdigest(), contract['asset_sha256'])
            import web_history
            token = web_history.run_id(root, target)
            catalog = requirement_service.catalog(root, token)
            item = next(r for r in catalog['items'] if r.get('editable') is not False)
            revised = requirement_service.save(root, token, catalog['version'], {
                'edits': [{'id': item['id'], 'title': item['title'] + '（修订）'}]})
            revised_dir = Path(revised['snapshot']['out_dir'])
            self.assertEqual((revised_dir / 'frontend-style.css').read_bytes(), css)
            self.assertEqual((target / 'frontend-style.css').read_bytes(), css)

    def test_resume_retains_discussion_and_structured_prompt(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            resolve = lambda run_id: base / run_id
            with patch.object(runner, 'default_out_dir', side_effect=resolve):
                with patch.object(runner.pipeline.design_mod, 'build_design_spec', side_effect=RuntimeError('interrupted')):
                    with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                        runner.run_from_dict({'title': '待办清单', 'raw_requirements': ['新增任务', '完成任务', '删除任务']},
                                             overrides={'run_mode': 'offline'})
                target = next(base.iterdir())
                brief = (target / 'prompt-spec.json').read_bytes()
                discussion = (target / 'discussion-history.json').read_bytes()
                with patch.object(runner.pipeline.prompt_structuring, 'structure', side_effect=AssertionError('must reuse brief')):
                    summary = runner.run_from_dict({}, resume_run_id=target.name)
                self.assertEqual(summary['status'], 'finished')
                self.assertEqual((target / 'prompt-spec.json').read_bytes(), brief)
                self.assertEqual(json.loads((target / 'discussion-history.json').read_text(encoding='utf-8')),
                                 json.loads(discussion.decode('utf-8')))
                self.assertTrue((target / 'frontend-style.css').is_file())


if __name__ == '__main__':
    unittest.main()
