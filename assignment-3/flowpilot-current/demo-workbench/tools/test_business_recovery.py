"""Recovery reuses proven planning/documents and never changes original evidence."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web_recovery import recover


class BusinessRecoveryTest(unittest.TestCase):
    def test_clean_attempt_keeps_only_proven_docs_and_contract_css(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            source = base / 'web-123456789abc'
            for area in ('workspace', 'task-results', 'stages', 'final-project'):
                (source / area).mkdir(parents=True, exist_ok=True)
            def write(path, data):
                path.write_text(json.dumps(data), encoding='utf-8')
            tasks = [{'task_id': 'A1', 'role': 'analyst', 'outputs': ['analysis.md']},
                     {'task_id': 'A3', 'role': 'coder', 'outputs': ['index.html']},
                     {'task_id': 'A4', 'role': 'coder', 'outputs': ['styles.css']}]
            write(source / 'input-spec.json', {'title': '校园活动'})
            write(source / 'orchestration-plan.json', {'tasks': tasks})
            css = b':root{--accent:blue}\n'
            write(source / 'frontend-spec.json', {'asset_sha256': hashlib.sha256(css).hexdigest()})
            (source / 'frontend-style.css').write_bytes(css)
            (source / 'workspace/styles.css').write_bytes(css)
            (source / 'workspace/analysis.md').write_text('actual model analysis')
            (source / 'workspace/index.html').write_text('TaskFlow fallback')
            (source / 'final-project/index.html').write_text('old delivery')
            saved = {}
            for task in tasks:
                tid = task['task_id']
                saved[tid] = {**task, 'status': 'done', 'source': 'llm' if tid == 'A1' else 'template'}
                write(source / 'task-results' / (tid + '.json'), saved[tid])
            write(source / 'run-state.json', {'mode': 'live', 'status': 'done', 'tasks': saved})
            for i, key in enumerate(('intake','review','decompose','orchestrate'),1):
                write(source / 'stages' / f'{i:02d}-{key}.json', {'status':'done'})
            before = {str(p.relative_to(source)):p.read_bytes() for p in source.rglob('*') if p.is_file()}
            engine = SimpleNamespace(OUT_BASE=base, RUNS={}, RUNS_LOCK=threading.Lock(),
                                     _read_json=lambda p:json.loads(p.read_text()) if p.is_file() else {})
            run = SimpleNamespace(start=Mock())
            result = recover(source.name, engine, lambda *args:run)
            new = base / result['id']
            self.assertEqual(result['kept_tasks'], ['A1','A4'])
            self.assertFalse((new / 'workspace/index.html').exists())
            self.assertFalse((new / 'final-project').exists())
            self.assertFalse((new / 'review-decisions.jsonl').exists())
            self.assertEqual((new / 'workspace/analysis.md').read_text(), 'actual model analysis')
            self.assertEqual(before, {str(p.relative_to(source)):p.read_bytes() for p in source.rglob('*') if p.is_file()})
            run.start.assert_called_once()


if __name__ == '__main__':
    unittest.main()
