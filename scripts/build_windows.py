"""Reproducible portable Windows package, including Python, Qt, Node and artwork."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def build():
    if sys.platform != 'win32':
        raise RuntimeError('Windows builds must run on Windows')
    node = shutil.which('node')
    if not node:
        raise RuntimeError('Node.js is required on the build machine')
    output, temporary = ROOT / 'dist', ROOT / 'build/windows'
    temporary.mkdir(parents=True, exist_ok=True)
    args = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed',
            '--name', 'Seraphine-AI', '--contents-directory', '.',
            '--distpath', str(output), '--workpath', str(temporary / 'work'),
            '--specpath', str(temporary / 'spec'), '--icon', str(ROOT / 'app/resource/images/logo.ico'),
            '--collect-all', 'qfluentwidgets', '--collect-all', 'qframelesswindow',
            '--hidden-import', 'scripts.update_guide_data', '--hidden-import', 'scripts.check_package',
            '--add-binary', f'{node};.']
    for folder in ('bin', 'guide', 'i18n', 'icons', 'images', 'qss', 'scripts'):
        args += ['--add-data', f'{ROOT / "app/resource" / folder};app/resource/{folder}']
    for source, target in (('integration/dist/draftgap.cjs', 'integration/dist'),
                           ('integration/demo-dataset.json', 'integration'),
                           ('LICENSE', '.'), ('THIRD_PARTY_NOTICES.md', '.'),
                           ('third_party/draftgap/LICENSE', 'licenses/draftgap')):
        args += ['--add-data', f'{ROOT / source};{target}']
    subprocess.run(args + [str(ROOT / 'main.py')], cwd=ROOT, check=True)
    folder = output / 'Seraphine-AI'
    version = json.loads((ROOT / 'package.json').read_text())['version']
    node_version = subprocess.check_output([node, '--version'], text=True).strip()
    node_license = Path(node).parent / 'LICENSE'
    if node_license.is_file():
        license_text = node_license.read_bytes()
    else:
        with urllib.request.urlopen(f'https://raw.githubusercontent.com/nodejs/node/{node_version}/LICENSE', timeout=30) as response:
            license_text = response.read(2*1024*1024)
    (folder / 'licenses').mkdir(exist_ok=True)
    (folder / 'licenses/Node-LICENSE.txt').write_bytes(license_text)
    (folder / '开始使用.txt').write_text(
        f'Seraphine AI {version}\n\n解压整个文件夹后双击 Seraphine-AI.exe。\n'
        '无需安装 Python、Node.js 或导入数据。请保留完整文件夹。\n'
        '对局助手自动跟随客户端；统计与复盘在结算后自动刷新。\n'
        '源码、问题反馈和更新：https://github.com/JC-SCAU/Seraphine-AI\n'
        '本项目与 Riot、腾讯及上游项目无官方关联。\n', encoding='utf-8')
    report = temporary / 'package-check.json'
    subprocess.run([str(folder / 'Seraphine-AI.exe'), '--self-test', str(report)], cwd=folder,
                   check=True, timeout=120)
    result = json.loads(report.read_text(encoding='utf-8'))
    if not result.get('passed'):
        raise RuntimeError(f'Packaged self-test failed: {result}')
    (folder / 'build-info.json').write_text(json.dumps({'version': version, 'node': node_version,
        'python': sys.version.split()[0], 'checks': result}, ensure_ascii=False, indent=2), encoding='utf-8')
    archive = output / 'Seraphine-AI-Windows-x64.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted(folder.rglob('*')):
            if path.is_file() and not any(part in ('log', '__pycache__', 'game') for part in path.relative_to(folder).parts):
                z.write(path, Path('Seraphine-AI') / path.relative_to(folder))
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / 'SHA256SUMS.txt').write_text(f'{checksum}  {archive.name}\n', encoding='ascii')
    print(json.dumps({'archive': str(archive), 'bytes': archive.stat().st_size, 'sha256': checksum, 'checks': result}))


if __name__ == '__main__':
    build()
