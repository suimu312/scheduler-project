"""网页交付护栏回归：避免通用模板壳冒充业务成果，避免单次超时毁掉整份产物。"""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import evaluation
from agents import registry
from contracts import TaskEnvelope


class WebDeliveryGuard(unittest.TestCase):
    def _signals(self, spec, html):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'input-spec.json').write_text(__import__('json').dumps(spec, ensure_ascii=False), encoding='utf-8')
            look = root / 'final-project'
            look.mkdir()
            (look / 'index.html').write_text(html, encoding='utf-8')
            return evaluation.collect_signals(root)

    def test_generic_shell_is_blocked_for_non_todo_business(self):
        spec = {'title': '旅行攻略生成器设计规格', 'goal': '生成旅行手册', 'requirements': ['城市选择']}
        html = '<!doctype html><html><body><strong>TaskFlow</strong><div>这里还没有任务</div></body></html>'
        sig = self._signals(spec, html)
        self.assertTrue(sig['web_shell'])
        codes = {item['code'] for item in evaluation.detect_severe_errors(sig)}
        self.assertIn('GENERIC_TEMPLATE_SHELL', codes)

    def test_todo_business_with_taskflow_is_not_false_positive(self):
        spec = {'title': '待办清单设计规格', 'goal': '任务管理', 'requirements': ['新建任务']}
        html = '<!doctype html><html><body><strong>TaskFlow</strong><div>这里还没有任务</div></body></html>'
        sig = self._signals(spec, html)
        self.assertFalse(sig['web_shell'])
        codes = {item['code'] for item in evaluation.detect_severe_errors(sig)}
        self.assertNotIn('GENERIC_TEMPLATE_SHELL', codes)

    def test_model_timeout_retries_once_before_fallback(self):
        calls = []

        class FlakyClient:
            def call(self, *args, **kwargs):
                calls.append(1)
                if len(calls) == 1:
                    raise TimeoutError('The read operation timed out')
                return SimpleNamespace(called=True, text='<h1>旅行攻略</h1>', model='qwen-plus')

        env = TaskEnvelope(task_id='A3', role='coder', description='生成首页',
                           outputs=['index.html'])
        with mock.patch.object(registry, '_execution_client', return_value=FlakyClient()):
            content, called, model, error = registry._generate_content('index.html', env, 'live')
        self.assertEqual(len(calls), 2)
        self.assertTrue(called)
        self.assertEqual(model, 'qwen-plus')
        self.assertIsNone(error)
        self.assertIn('旅行攻略', content)


if __name__ == '__main__':
    unittest.main()
