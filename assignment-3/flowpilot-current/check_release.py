"""Verify source-release completeness, allowing personal settings and Windows line endings."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / 'release-manifest.json'
TEXT = {'.py','.js','.cjs','.css','.html','.json','.md','.txt','.bat','.toml'}


def checksum(path):
    data = path.read_bytes()
    if path.suffix.lower() in TEXT or path.name == '.gitignore':
        data = data.replace(b'\r\n', b'\n')
    return hashlib.sha256(data).hexdigest()


def source_files():
    for path in ROOT.rglob('*'):
        relative = path.relative_to(ROOT)
        if not path.is_file() or path.is_symlink():
            continue
        if any(part in ('node_modules','__pycache__','runs','edited-files','.git') for part in relative.parts):
            continue
        if 'outputs' in relative.parts and relative.as_posix() != 'demo-workbench/backend/assignment-2/outputs/web-premium/input-spec.json':
            continue
        if path.name in ('release-manifest.json','release-validation.json','model-config.json') or path.name.startswith('.env'):
            continue
        if path.suffix.lower() not in TEXT and path.name != '.gitignore':
            continue
        yield relative.as_posix(), path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--write', action='store_true', help='维护者生成发布清单')
    args = parser.parse_args()
    if args.write:
        files = {name: checksum(path) for name,path in sorted(source_files())}
        MANIFEST.write_text(json.dumps({'version': '2026.12.26.2', 'text_line_endings': 'LF-normalized', 'files': files}, ensure_ascii=False, indent=2), encoding='utf-8')
        print('已生成源码清单：' + str(len(files)) + ' 个文件')
        return 0
    data = json.loads(MANIFEST.read_text(encoding='utf-8'))
    errors = []
    for name,expected in data['files'].items():
        path = (ROOT / name).resolve()
        if ROOT.resolve() not in path.parents or not path.is_file() or checksum(path) != expected:
            errors.append(name)
    if errors:
        print('源码缺失或不同于发布清单：\n'+'\n'.join(errors))
        return 1
    print('源码完整性通过：'+data['version']+'，'+str(len(data['files']))+' 个文件。个人模型配置不参与校验。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
