"""Install the exact browser driver from the committed lock; no npm or install scripts."""
import base64
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import urllib.request
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def main():
    node = shutil.which('node')
    if not node:
        raise RuntimeError('请先安装 Node.js 20+ 并加入 PATH，再运行此程序。')
    version = subprocess.check_output([node, '--version'], text=True).strip()
    if int(version.lstrip('v').split('.')[0]) < 20:
        raise RuntimeError('需要 Node.js 20+，当前版本为 ' + version)
    lock = json.loads((ROOT / 'package-lock.json').read_text(encoding='utf-8'))
    package = lock['packages']['node_modules/playwright-core']
    url = package['resolved']
    if urlsplit(url).scheme != 'https' or urlsplit(url).hostname != 'registry.npmjs.org':
        raise RuntimeError('依赖地址不是锁文件预期的 npm 官方 HTTPS 地址')
    with urllib.request.urlopen(url, timeout=30) as response:
        archive = response.read(25 * 1024 * 1024)
    expected = package['integrity']
    actual = 'sha512-' + base64.b64encode(hashlib.sha512(archive).digest()).decode()
    if expected != actual:
        raise RuntimeError('依赖完整性校验失败，未安装')
    target = ROOT / 'node_modules/playwright-core'
    with tarfile.open(fileobj=io.BytesIO(archive), mode='r:gz') as tar:
        for entry in tar.getmembers():
            parts = PurePosixPath(entry.name).parts
            if not parts or parts[0] != 'package' or any(x in ('..', '') or '\\' in x or ':' in x for x in parts):
                raise RuntimeError('依赖压缩包路径不安全')
            path = target.joinpath(*parts[1:])
            if entry.issym() or entry.islnk():
                raise RuntimeError('依赖包含不支持的链接')
            if entry.isdir():
                path.mkdir(parents=True, exist_ok=True)
            elif entry.isfile():
                path.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(entry) as source, path.open('wb') as dest:
                    shutil.copyfileobj(source, dest)
    subprocess.run([node, '-e', "require('playwright-core');console.log('浏览器驱动已安装并通过加载检查')"], cwd=ROOT, check=True)
    print('版本：' + package['version'] + '。使用本机 Microsoft Edge，无需下载 Chromium。')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('依赖安装未完成：' + str(exc))
        raise SystemExit(1)
