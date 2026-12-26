"""Bind release evidence to the exact assets that were tested; no model calls."""
import hashlib
import json
from pathlib import Path

WEB_ASSETS = ('index.html', 'styles.css', 'app.js')


def asset_hashes(folder):
    folder = Path(folder)
    if any(not (folder / name).is_file() or (folder / name).is_symlink() for name in WEB_ASSETS):
        return {}
    return {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in WEB_ASSETS}


def read(path):
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def evidence_status(output):
    output = Path(output)
    if not (output / 'browser-required').exists():
        return {'passed': True, 'required': False, 'checks': {}}
    current = asset_hashes(output / 'final-project')
    workspace = asset_hashes(output / 'workspace')
    delivered = asset_hashes(output / 'deliverables')
    test = read(output / 'test-report.json')
    browser = read(output / 'browser-report.json')
    online = read(output / 'online-eval-report.json')
    checks = {
        'assets_exist': bool(current),
        'workspace_matches': bool(current) and workspace == current,
        'delivery_matches': bool(current) and delivered == current,
        'test_current': test.get('passed') is True and bool(current) and test.get('artifact_hashes') == current,
        'browser_current': browser.get('passed') is True and bool(current) and browser.get('hashes') == current,
        'online_current': online.get('verdict') == 'ready' and bool(current) and online.get('artifact_hashes') == current,
    }
    return {'passed': all(checks.values()), 'required': True, 'checks': checks,
            'artifact_hashes': current}
