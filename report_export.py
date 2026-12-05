"""One Word layout feeds editable DOCX, PDF, preview, ZIP and local exports."""
from collections import OrderedDict
from datetime import datetime, timezone
from functools import wraps
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile

import pypdfium2 as pdfium

import documentation
import generator

_CACHE = OrderedDict()
_ROOT = tempfile.TemporaryDirectory(prefix='wfa-render-')
_RENDER_LOCK = threading.RLock()
_STATE = {'busy': False, 'last_error': '', 'last_success': None}
LOG = logging.getLogger('wfa')


class RenderBusyError(RuntimeError):
    pass


def health():
    installed = False
    if os.name == 'nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r'Word.Application\CLSID'):
                installed = True
        except OSError:
            pass
    return {**_STATE, 'word_installed': installed}


def serial_render(function):
    @wraps(function)
    def guarded(*args, **kwargs):
        # One Word worker per server; regular HTTP and local autosave remain available.
        if not _RENDER_LOCK.acquire(blocking=False):
            raise RenderBusyError('Dokumen lain sedang diproses. Tunggu proses tersebut selesai, lalu coba lagi.')
        outer = not _STATE['busy']
        if outer:
            _STATE['busy'] = True
        try:
            return function(*args, **kwargs)
        finally:
            if outer:
                _STATE['busy'] = False
            _RENDER_LOCK.release()
    return guarded


def _prepare(items, pegawai):
    from project_store import report
    data = report({'items': items, 'pegawai': pegawai or generator.DEFAULT_PEGAWAI})
    pegawai = data['pegawai']
    missing = [key for key in ('nama', 'nip', 'jabatan', 'unit_kerja', 'atasan_langsung', 'jabatan_atasan', 'kota_ttd') if not pegawai[key].strip()]
    if missing:
        raise ValueError('Profil belum lengkap: ' + ', '.join(missing) + '. Lengkapi Pegawai & atasan sebelum mengekspor.')
    documentation.paraf_for(pegawai)
    items = [{**item, 'link_dok': item.get('link_dok') or pegawai.get('link_dok', '')} for item in data['items']]
    for item in items:
        try:
            documentation.images_for(item)
        except ValueError as error:
            raise ValueError(f"Tanggal {item['tanggal']} {generator.NAMA_BULAN[item['bulan']]}: {error}") from error
    key = hashlib.sha256(json.dumps([items, pegawai], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return items, pegawai, key


def docx_bytes(items, pegawai=None):
    items, pegawai, key = _prepare(items, pegawai)
    if _RENDER_LOCK.acquire(blocking=False):
        try:
            if key in _CACHE:
                return _CACHE[key]['docx'].read_bytes()
        finally:
            _RENDER_LOCK.release()
    output = io.BytesIO()
    generator.build_docx_document(items, pegawai).save(output)
    return output.getvalue()


def _word_to_pdf(jobs, directory):
    manifest = directory / 'jobs.json'
    manifest.write_text(json.dumps(jobs, ensure_ascii=False), encoding='utf-8')
    started = time.monotonic()
    try:
        result = subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
             '-File', str(Path(__file__).parent / 'scripts' / 'word-export.ps1'), '-Manifest', str(manifest)],
            capture_output=True, timeout=int(os.environ.get('WFA_RENDER_TIMEOUT', '90')), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired) as error:
        _STATE['last_error'] = 'Batas waktu render atau pekerja Word tidak tersedia.'
        LOG.exception('Word timeout/start failure after %.1fs; directory=%s', time.monotonic() - started, directory)
        LOG.error('Word last stages: %s', (getattr(error, 'stdout', None) or b'').decode('utf-8', errors='replace')[-3000:])
        try:
            subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                            '-File', str(Path(__file__).parent / 'scripts' / 'word-export.ps1'),
                            '-Manifest', str(manifest), '-CleanupOwned'], capture_output=True, timeout=8,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, subprocess.TimeoutExpired):
            LOG.exception('Owned Word cleanup could not finish; directory=%s', directory)
        raise RuntimeError('Word belum menyelesaikan dokumen. Unduh Word (.docx) tetap tersedia. Periksa Word lalu coba pratinjau kembali; rincian tersimpan dalam log aplikasi.') from error
    if result.returncode or any(not Path(job['pdf']).is_file() for job in jobs):
        _STATE['last_error'] = 'Konversi Word gagal.'
        LOG.error('Word failed after %.1fs: stdout=%s stderr=%s', time.monotonic() - started, result.stdout.decode('utf-8', errors='replace')[-4000:], result.stderr.decode('utf-8', errors='replace')[-4000:])
        raise RuntimeError('Konversi Word gagal. Unduh Word (.docx) tetap tersedia. Buka Word untuk memeriksa dialog/aktivasi, lalu coba lagi.')
    _STATE.update(last_error='', last_success=datetime.now(timezone.utc).isoformat())
    LOG.info('Word render completed in %.1fs: %s', time.monotonic() - started, result.stdout.decode('utf-8', errors='replace')[-2000:])


@serial_render
def render_report(items, pegawai=None, individual=False):
    items, pegawai, key = _prepare(items, pegawai)
    report = _CACHE.get(key)
    directory = Path(_ROOT.name) / key
    if report is None:
        directory.mkdir(parents=True, exist_ok=True)
        docx_path, pdf_path = directory / 'report.docx', directory / 'report.pdf'
        generator.build_docx_document(items, pegawai).save(docx_path)
        try:
            _word_to_pdf([{'docx': str(docx_path), 'pdf': str(pdf_path)}], directory)
            with pdfium.PdfDocument(str(pdf_path)) as pdf:
                page_count = len(pdf)
            starts = json.loads(Path(str(pdf_path) + '.pages.json').read_text(encoding='utf-8-sig'))
            if len(starts) != len(items) or starts[0] != 0 or any(a >= b for a, b in zip(starts, starts[1:])) or starts[-1] >= page_count:
                raise RuntimeError('Batas halaman kegiatan tidak valid. Ekspor dibatalkan agar halaman per tanggal tidak tertukar.')
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        report = {'key': key, 'directory': directory, 'docx': docx_path, 'pdf': pdf_path, 'page_count': page_count, 'starts': starts, 'individual': []}
        _CACHE[key] = report
    _CACHE.move_to_end(key)
    if individual and not report['individual']:
        files = []
        ends = report['starts'][1:] + [report['page_count']]
        with pdfium.PdfDocument(str(report['pdf'])) as merged:
            for index, item in enumerate(items):
                docx_path, pdf_path = directory / f'item-{index}.docx', directory / f'item-{index}.pdf'
                generator.build_docx_document([item], pegawai).save(docx_path)
                with pdfium.PdfDocument.new() as single:
                    single.import_pages(merged, pages=list(range(report['starts'][index], ends[index])))
                    single.save(str(pdf_path))
                files.append({'docx': docx_path, 'pdf': pdf_path, 'base': _item_name(item, pegawai)})
        report['individual'] = files
    # ponytail: bounded, process-local cache; no stale documents survive a server restart.
    while len(_CACHE) > 8:
        _, previous = _CACHE.popitem(last=False)
        if Path(previous['directory']).resolve().is_relative_to(Path(_ROOT.name).resolve()):
            shutil.rmtree(previous['directory'], ignore_errors=True)
    return report


@serial_render
def preview_report(items, pegawai=None):
    report = render_report(items, pegawai)
    if 'pages' not in report:
        pages = []
        with pdfium.PdfDocument(str(report['pdf'])) as pdf:
            for index in range(len(pdf)):
                page = pdf[index]
                path = report['directory'] / f'page-{index + 1}.png'
                bitmap = page.render(scale=1.5)
                bitmap.to_pil().save(path)
                bitmap.close()
                text_page = page.get_textpage()
                text = text_page.get_text_range()
                text_page.close()
                pages.append({'url': f"/api/render/{report['key']}/{path.name}", 'text': text, 'width': page.get_width(), 'height': page.get_height()})
                page.close()
        report['pages'] = pages
    return {'key': report['key'], 'pdf_url': f"/api/render/{report['key']}/report.pdf", 'docx_url': f"/api/render/{report['key']}/report.docx", 'page_count': report['page_count'], 'pages': report['pages']}


def rendered_asset(key, name):
    report = _CACHE.get(key)
    if report is None or name not in {'report.pdf', 'report.docx', *(f'page-{index + 1}.png' for index in range(report['page_count']))}:
        return None
    path = report['directory'] / name
    return path if path.is_file() else None


def _item_name(item, pegawai):
    name = f"{item['tanggal']:02d}-{generator.NAMA_BULAN[item['bulan']]}-{item['tahun']}-{pegawai.get('nama', 'Pegawai')}"
    return ''.join('_' if char in '<>:"/\\|?*' or ord(char) < 32 else char for char in name).strip().rstrip('.')


@serial_render
def archive_report(items, pegawai=None):
    report = render_report(items, pegawai, individual=True)
    month, year = generator.NAMA_BULAN[items[0]['bulan']].upper(), items[0]['tahun']
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.write(report['docx'], f'LENGKAP {month} {year}.docx')
        archive.write(report['pdf'], f'{month} {year} LENGKAP.pdf')
        for item in report['individual']:
            for extension in ('docx', 'pdf'):
                archive.write(item[extension], f"File Terpisah/{item['base']}.{extension}")
    return output.getvalue()


@serial_render
def save_report(items, pegawai=None, output_dir=None):
    report = render_report(items, pegawai, individual=True)
    month, year = generator.NAMA_BULAN[items[0]['bulan']], items[0]['tahun']
    root = Path(output_dir or Path(__file__).parent / 'exports').resolve()
    root.mkdir(parents=True, exist_ok=True)
    version = f'{year}-{items[0]["bulan"]:02d}-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8]
    directory = root / version
    staging = root / ('.pending-' + version)
    staging.mkdir()
    merged_docx, merged_pdf = f'LENGKAP {month.upper()} {year}.docx', f'{month.upper()} {year} LENGKAP.pdf'
    try:
        shutil.copy2(report['docx'], staging / merged_docx)
        shutil.copy2(report['pdf'], staging / merged_pdf)
        for item in report['individual']:
            for extension in ('docx', 'pdf'):
                shutil.copy2(item[extension], staging / f"{item['base']}.{extension}")
        manifest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in staging.iterdir()}
        (staging / 'manifest.json').write_text(json.dumps({'version': version, 'files': manifest}, indent=2), encoding='utf-8')
        os.replace(staging, directory)
    except Exception:
        if staging.resolve().is_relative_to(root) and staging.name.startswith('.pending-'):
            shutil.rmtree(staging, ignore_errors=True)
        raise
    return {'target_dir': str(directory), 'merged_docx': str(directory / merged_docx), 'merged_pdf': str(directory / merged_pdf), 'individual_count': len(items), 'total_pages': report['page_count']}
