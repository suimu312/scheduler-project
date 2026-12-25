"""The selected contract, rather than a global fallback, owns CSS provenance."""
import hashlib
from pathlib import Path
import sys
import unittest
import tempfile
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from web_controls import with_frontend  # noqa: E402


class FrontendHandoffTest(unittest.TestCase):
    def test_applied_css_is_checked_separately_from_handoff_asset(self):
        import visual_reports
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            folder = root / 'outputs/run'
            project = folder / 'deliverables'
            project.mkdir(parents=True)
            original = 'body{color:red}\n'
            contract = self.bundle(original)['spec']
            (folder / 'frontend-spec.json').write_text(json.dumps(contract), encoding='utf-8')
            (folder / 'frontend-style.css').write_bytes(original.encode())
            (project / 'styles.css').write_bytes(b'body{color:blue}\n')
            data = {}
            visual_reports.attach(data, root, folder)
            self.assertTrue(data['frontend']['verified'])
            self.assertFalse(data['frontend']['applied_matches'])
            (project / 'styles.css').write_bytes(original.encode())
            visual_reports.attach(data, root, folder)
            self.assertTrue(data['frontend']['applied_matches'])

    def bundle(self, css):
        return {'spec': {'id': 'selected-contract', 'asset_sha256': hashlib.sha256(css.encode()).hexdigest()},
                'css': css}

    def test_keeps_exact_bytes_and_does_not_mutate_original_spec(self):
        spec = {'spec_id': 'source'}
        css = ':root { color: red; }\n'
        prepared = with_frontend(spec, self.bundle(css))
        self.assertEqual(prepared['frontend_css'], css)
        self.assertNotIn('frontend_css', spec)

    def test_rejects_replaced_or_newline_normalized_css(self):
        bundle = self.bundle('a\nb\n')
        bundle['css'] = 'a\r\nb\r\n'
        with self.assertRaisesRegex(ValueError, '指纹'):
            with_frontend({}, bundle)

    def test_absent_contract_does_not_borrow_another_run(self):
        self.assertEqual(with_frontend({'spec_id': 'old-run'}, None), {'spec_id': 'old-run'})


if __name__ == '__main__':
    unittest.main()
