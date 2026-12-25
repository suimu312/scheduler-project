import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from integrator import _check_interfaces


class WebInterfaces(unittest.TestCase):
    def check_page(self, script):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'index.html').write_text('<!doctype html><html><body><script src="app.js"></script></body></html>', encoding='utf-8')
            (root / 'app.js').write_text(script, encoding='utf-8')
            return _check_interfaces(root)

    def test_dynamic_element_is_verified_in_browser(self):
        checks = self.check_page('document.body.innerHTML += `<select id="device-id"></select>`;document.querySelector("#device-id");')
        row = next(c for c in checks if c['name'] == 'dom-id:device-id')
        self.assertTrue(row['passed'])
        self.assertEqual(row['evidence'], '浏览器加载后 DOM')

    def test_missing_optional_selector_still_fails(self):
        checks = self.check_page('document.querySelector("#missing")?.focus();')
        self.assertFalse(next(c for c in checks if c['name'] == 'dom-id:missing')['passed'])

    def test_declared_but_not_mounted_element_fails(self):
        checks = self.check_page('const unused = `<div id="missing"></div>`;document.querySelector("#missing").focus();')
        self.assertFalse(next(c for c in checks if c['name'] == 'dom-id:missing')['passed'])
        self.assertFalse(next(c for c in checks if c['name'] == 'browser-runtime')['passed'])


if __name__ == '__main__':
    unittest.main()
