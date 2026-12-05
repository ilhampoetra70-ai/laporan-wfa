"""Assemble a new release from verified program files and a stable project-data copy."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / '.impeccable/review/portable'
sys.path.insert(0, str(ROOT))
from app_version import APP_VERSION as VERSION


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def project_snapshot():
    selected = [ROOT / 'data/settings.json', ROOT / 'data/lembur-rules.json']
    for name in ('workspaces', 'lembur', 'documentation', 'backups'):
        folder = ROOT / 'data' / name
        if folder.is_dir():
            selected.extend(path for path in folder.rglob('*') if path.is_file() and not path.name.endswith('.lock'))
    if (ROOT / 'exports').is_dir():
        selected.extend(path for path in (ROOT / 'exports').rglob('*') if path.is_file())
    return {str(path.relative_to(ROOT)).replace('\\', '/'): path.read_bytes() for path in selected if path.is_file()}


def main():
    parser = argparse.ArgumentParser(description='Kemas build portable menjadi folder rilis dan ZIP distribusi.')
    parser.add_argument('--skip-checks', action='store_true', help='Kemas tanpa verifikasi acceptance dan export parity.')
    parser.add_argument('--skip-ui-acceptance', action='store_true', help='Kemas tanpa uji jendela UI desktop, tetap verifikasi export parity EXE.')
    args = parser.parse_args()

    REVIEW.mkdir(parents=True, exist_ok=True)
    build = json.loads((ROOT / '.build/last-portable-build.json').read_text(encoding='utf-8'))
    source = Path(build['app'])
    acceptance_path_str = None
    parity_path_str = None
    if not args.skip_checks and not args.skip_ui_acceptance:
        acceptance = Path((REVIEW / 'acceptance-path.txt').read_text(encoding='utf-8'))
        accepted = json.loads((acceptance / 'results.json').read_text(encoding='utf-8'))
        assert accepted['passed'] >= 21 and not accepted['errors'] and Path(accepted['program']).resolve() == source.resolve()
        acceptance_path_str = str(acceptance / 'results.json')
    if not args.skip_checks:
        parity = Path((REVIEW / 'frozen-exports-path.txt').read_text(encoding='utf-8'))
        checks = json.loads((parity / 'checks.json').read_text(encoding='utf-8'))
        assert set(checks) == {'normal', 'multiline-and-image', 'overflow', 'paraf'}
        assert all(result['preview_pdf_pixel_differences'] == result['word_pdf_pixel_differences'] == 0 for result in checks.values())
        parity_path_str = str(parity / 'checks.json')

    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    release = ROOT / 'dist' / ('Laporan-WFA-Portable-' + stamp)
    release.mkdir(parents=True)
    manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    for name, digest in manifest['files'].items():
        original = source / name
        assert sha(original.read_bytes()) == digest, name
        target = release / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, target)
    # Only this user guide is overlaid; the tested frozen executable/resources stay identical.
    shutil.copy2(ROOT / 'PORTABLE.md', release / 'PORTABLE.md')
    program = {str(path.relative_to(release)).replace('\\', '/'): sha(path.read_bytes()) for path in release.rglob('*') if path.is_file()}
    (release / 'manifest.json').write_text(json.dumps({'files': program}, indent=2), encoding='utf-8')
    program_bytes = sum(path.stat().st_size for path in release.rglob('*') if path.is_file())
    snapshot = project_snapshot()
    assert {name: sha(raw) for name, raw in snapshot.items()} == {name: sha(raw) for name, raw in project_snapshot().items()}, 'Project data changed during the copy; run packaging again.'
    for name, raw in snapshot.items():
        target = release / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    (release / 'exports').mkdir(exist_ok=True)
    info = {'version': VERSION, 'created': datetime.now().isoformat(timespec='seconds'),
            'tested_build': build, 'program_bytes': program_bytes,
            'project_data_bytes': sum(len(raw) for raw in snapshot.values()),
            'snapshot_files': {name: sha(raw) for name, raw in snapshot.items()},
            'periods': sorted(p.stem for p in (ROOT / 'data/workspaces').glob('*.json')) if (ROOT / 'data/workspaces').is_dir() else [],
            'lembur_periods': sorted(p.stem for p in (ROOT / 'data/lembur').glob('*.json')) if (ROOT / 'data/lembur').is_dir() else [],
            'checks_skipped': bool(args.skip_checks),
            'ui_acceptance_skipped': bool(args.skip_checks or args.skip_ui_acceptance),
            'acceptance_results': acceptance_path_str, 'export_parity_results': parity_path_str,
            'mutable_directories': ['data', 'exports'], 'runtime_bundled': False}
    (release / 'release-info.json').write_text(json.dumps(info, indent=2), encoding='utf-8')
    archive = release.with_suffix('.zip')
    files = [path for path in release.rglob('*') if path.is_file()]
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as output:
        for path in files:
            output.write(path, str(Path(release.name) / path.relative_to(release)))
    with zipfile.ZipFile(archive) as packed:
        assert packed.testzip() is None
        assert len(packed.namelist()) == len(files)
        for name, digest in {**program, **info['snapshot_files']}.items():
            assert sha(packed.read(release.name + '/' + name)) == digest, name
    report = {**info, 'folder': str(release), 'zip': str(archive),
              'folder_bytes': sum(path.stat().st_size for path in files),
              'zip_bytes': archive.stat().st_size, 'zip_sha256': sha(archive.read_bytes()), 'file_count': len(files)}
    (REVIEW / 'release.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    (archive.parent / (archive.name + '.sha256')).write_text(report['zip_sha256'] + '  ' + archive.name + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2), flush=True)


if __name__ == '__main__':
    main()
