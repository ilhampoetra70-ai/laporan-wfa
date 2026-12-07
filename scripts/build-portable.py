"""Build Windows x64 in an isolated environment; never replace an existing release/data."""
import argparse
from datetime import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_generate_version_info():
    spec = importlib.util.spec_from_file_location("wfa_version_info", ROOT / "packaging" / "version_info.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module.generate_version_info


from app_version import PORTABLE_EXE_NAME
from portable import NETFX_EXE_CONFIG_XML

generate_version_info = _load_generate_version_info()

ENV = ROOT / '.build' / 'portable-env'
PYTHON = ENV / 'Scripts' / 'python.exe'


def copy_licenses(destination):
    # Called inside the build environment so package metadata matches the frozen payload.
    destination.mkdir(parents=True, exist_ok=True)
    versions = {}
    for distribution in importlib.metadata.distributions():
        name = distribution.metadata['Name']
        versions[name] = distribution.version
        for entry in distribution.files or []:
            if not any(token in str(entry).lower() for token in ('license', 'licence', 'notice', 'copying')):
                continue
            source = Path(distribution.locate_file(entry)).resolve()
            if source.is_file():
                relative = Path(*[p for p in entry.parts if p not in ('..', '.')])
                target = destination / name / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    for filename in ('LICENSE.txt', 'LICENSE'):
        source = Path(sys.base_prefix) / filename
        if source.is_file():
            shutil.copy2(source, destination / 'Python-LICENSE.txt')
    return versions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--no-install', action='store_true', help='Use the prepared build environment.')
    parser.add_argument('--licenses-only', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.licenses_only:
        versions = copy_licenses(args.licenses_only)
        print(json.dumps(versions, indent=2))
        return
    if os.name != 'nt' or platform.architecture()[0] != '64bit':
        raise RuntimeError('Build ini memerlukan Python Windows 64-bit.')
    if not PYTHON.exists():
        venv.EnvBuilder(with_pip=True).create(ENV)
    if not args.no_install:
        subprocess.run([str(PYTHON), '-m', 'pip', 'install', '-r', str(ROOT / 'requirements-build.txt')], check=True)
    build = ROOT / '.build' / ('portable-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
    build.mkdir(parents=True)
    log_path = build / 'build.log'
    from PIL import Image, ImageDraw
    icon = Image.new('RGBA', (256, 256), '#b42332')
    draw = ImageDraw.Draw(icon)
    draw.line([(58, 77), (90, 186), (128, 109), (167, 186), (199, 77)], fill='white', width=19, joint='curve')
    icon_path = build / 'wfa.ico'
    icon.save(icon_path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    version_file = generate_version_info(build / 'version_info.txt')
    command = [str(PYTHON), '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--onedir',
               '--name', 'Laporan WFA', '--icon', str(icon_path), '--version-file', str(version_file),
               '--distpath', str(build / 'dist'), '--workpath', str(build / 'work'), '--specpath', str(build),
               '--paths', str(ROOT)]
    for source, target in [('web', 'web'), ('scripts/word-export.ps1', 'scripts'), ('radar pemilu.png', '.'), ('CHANGELOG.md', '.'), ('PORTABLE.md', '.')]:
        command += ['--add-data', str(ROOT / source) + os.pathsep + target]
    # Evergreen is the chosen renderer. Other GUI backends and developer tools are not app features.
    for module in ('PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'cefpython3', 'tkinter', 'numpy', 'pytest', 'pdfplumber'):
        command += ['--exclude-module', module]
    command.append(str(ROOT / 'portable.py'))
    print('BUILD', build, flush=True)
    print('FREEZING; log:', log_path, flush=True)
    with log_path.open('w', encoding='utf-8') as log:
        result = subprocess.run(command, cwd=build, stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        print(log_path.read_text(encoding='utf-8')[-8000:])
        raise RuntimeError('Build gagal; lihat ' + str(log_path))
    app = build / 'dist' / 'Laporan WFA'
    result = subprocess.run([str(PYTHON), str(Path(__file__)), '--licenses-only', str(app / 'third-party-licenses')],
                            capture_output=True, text=True, encoding='utf-8', check=True)
    versions = json.loads(result.stdout)
    (app / 'build-info.json').write_text(json.dumps({'python': sys.version, 'architecture': 'windows-x64', 'renderer': 'WebView2 Evergreen', 'packages': versions}, indent=2), encoding='utf-8')
    (app / (PORTABLE_EXE_NAME + '.config')).write_text(NETFX_EXE_CONFIG_XML, encoding='utf-8')
    shutil.copy2(ROOT / 'PORTABLE.md', app / 'PORTABLE.md')
    files = {str(p.relative_to(app)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest() for p in app.rglob('*') if p.is_file()}
    (app / 'manifest.json').write_text(json.dumps({'files': files}, indent=2), encoding='utf-8')
    size = sum(p.stat().st_size for p in app.rglob('*') if p.is_file())
    info = {'build': str(build), 'app': str(app), 'program_bytes': size, 'file_count': len(files) + 1}
    (ROOT / '.build' / 'last-portable-build.json').write_text(json.dumps(info, indent=2), encoding='utf-8')
    print('BUILD_OK', json.dumps(info), flush=True)


if __name__ == '__main__':
    main()
