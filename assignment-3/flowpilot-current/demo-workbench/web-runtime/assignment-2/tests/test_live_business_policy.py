"""Online failures never replace a custom business project with TaskFlow."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from agents import registry
from contracts import TaskEnvelope, TaskResult
import integrator


class LiveBusinessPolicyTest(unittest.TestCase):
    def test_live_css_preserves_base_and_generates_business_extension(self):
        import hashlib
        base = ':root { --accent: blue; }\n'
        extension = '.app-shell { display: grid; }'
        spec = {'frontend_css': base, 'frontend_contract': {
            'asset_sha256': hashlib.sha256(base.encode()).hexdigest()}}
        client = Mock()
        client.call.return_value = SimpleNamespace(called=True, text=extension, model='test-model')
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(registry.acceptance, 'load_spec', return_value=spec), \
                patch.object(registry.acceptance, 'detect_kind', return_value='web'), \
                patch.object(registry, '_execution_client', return_value=client), \
                patch.object(registry, '_validate_content', return_value=None), \
                patch.object(registry, '_probe_content', return_value=None):
            content, called, model, _ = registry._generate_content(
                'styles.css', self.task('styles.css'), 'live', Path(directory))
        self.assertTrue(content.startswith(base))
        self.assertIn(extension, content)
        self.assertTrue(called)
        self.assertEqual(model, 'test-model')
        client.call.assert_called_once()

    def test_proxy_timeout_stops_without_nested_regeneration(self):
        with tempfile.TemporaryDirectory() as directory:
            client = Mock()
            client.call.side_effect = RuntimeError('HTTP 504 Codex request timeout')
            with patch.object(registry, '_execution_client', return_value=client):
                result = registry._execute(self.task(), Path(directory), 'live', 'coder')
            self.assertEqual(result.status, 'failed')
            self.assertTrue(result.fatal)
            self.assertEqual(client.call.call_count, 1)
            self.assertFalse((Path(directory) / 'index.html').exists())

    def task(self, filename='index.html', role='coder'):
        return TaskEnvelope(task_id='A3', role=role, description='实现校园活动管理', outputs=[filename])

    def test_rate_limit_returns_failure_without_template_files(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            client = Mock()
            client.call.side_effect = RuntimeError('HTTP 429 quota')
            with patch.object(registry, '_execution_client', return_value=client), \
                    patch.object(registry, '_content_for', side_effect=AssertionError('no live template')):
                result = registry._execute(self.task(), workspace, 'live', 'coder')
            self.assertEqual(result.status, 'failed')
            self.assertTrue(result.fatal)
            self.assertEqual(result.source, 'none')
            self.assertFalse((workspace / 'index.html').exists())
            self.assertEqual(client.call.call_count, 1)

    def test_invalid_model_output_is_saved_for_review_not_deployed(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / 'workspace'
            workspace.mkdir()
            client = Mock()
            client.call.return_value = SimpleNamespace(called=True, text='invalid candidate', model='test-model')
            with patch.object(registry, '_execution_client', return_value=client), \
                    patch.object(registry, '_validate_content', return_value='bad HTML'), \
                    patch.object(registry, '_regenerate_with_feedback', return_value=None):
                result = registry._execute(self.task(), workspace, 'live', 'coder')
            self.assertEqual(result.status, 'failed')
            self.assertTrue(result.model_called)
            self.assertEqual((workspace.parent / 'generation-candidates/A3/index.html').read_text(), 'invalid candidate')
            self.assertFalse((workspace / 'index.html').exists())

    def test_custom_html_does_not_require_old_downstream_dom_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / 'input-spec.json').write_text(json.dumps({'product_kind': 'web'}))
            (workspace / 'app.js').write_text("document.getElementById('old-taskflow-only')")
            html = '<!doctype html><html><body><main id="activities">校园活动管理</main></body></html>'
            self.assertIsNone(registry._validate_content('index.html', html, workspace, self.task()))

    def test_prompt_has_no_travel_or_fixed_layout_requirements(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / 'input-spec.json').write_text(json.dumps({'product_kind': 'web', 'title': '校园活动管理'}))
            prompt = registry._build_prompt('index.html', self.task(), workspace)
            self.assertNotIn('出游时间/季节适宜性', prompt)
            self.assertNotIn('必须使用该契约的类名体系', prompt)
            self.assertIn('当前设计规格', prompt)

    def test_reintegrating_single_owner_is_not_a_version_conflict(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / 'workspace'
            workspace.mkdir()
            final = root / 'final-project'
            final.mkdir()
            (workspace / 'analysis.md').write_text('new reviewed content')
            (final / 'analysis.md').write_text('old content')
            result = TaskResult(task_id='A1', status='done', outputs=['analysis.md'])
            report = integrator.integrate([result], workspace, root)
            self.assertEqual(report['conflicts'], [])
            self.assertEqual((final / 'analysis.md').read_text(), 'new reviewed content')


if __name__ == '__main__':
    unittest.main()
