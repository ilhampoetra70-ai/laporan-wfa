"""Word COM PDF rendering, PDFium preview, ZIP archive, and versioned local saves for Dokumen Lembur."""
from collections import OrderedDict
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid
import zipfile

import pypdfium2 as pdfium

import documentation
import generator
import lembur_generator
import lembur_store
import report_export

_CACHE = OrderedDict()
_ROOT = tempfile.TemporaryDirectory(prefix='lembur-render-')


def _validate_doc_type(doc_type):
    if doc_type not in ('laporan', 'spkl'):
        raise ValueError("Jenis dokumen lembur harus 'laporan' atau 'spkl'.")
    return doc_type


def _prepare(data):
    clean = lembur_store.validate_lembur(data)
    header = clean['header']
    for img_id, label in [
        (header.get('paraf_atasan_id'), 'Paraf atasan'),
        (header.get('ttd_pelaksana_id'), 'Tanda tangan pelaksana'),
    ]:
        if img_id and not documentation.paraf_path(img_id).is_file():
            raise ValueError(f'{label} tidak ditemukan. Unggah ulang gambar sebelum mengekspor.')
    if header.get('show_header_logo', True) and header.get('header_logo_id'):
        if not documentation.paraf_path(header['header_logo_id']).is_file():
            raise ValueError('Logo header tidak ditemukan. Unggah ulang logo atau kembalikan logo bawaan sebelum mengekspor.')
    for item in clean['laporan']:
        if item.get('ttd_id') and not documentation.paraf_path(item['ttd_id']).is_file():
            raise ValueError('Tanda tangan pelaksana laporan tidak ditemukan. Unggah ulang gambar sebelum mengekspor.')
        for entry in item.get('documentation', []):
            if not documentation.image_path(entry['id']).is_file():
                raise ValueError('Foto dokumentasi lembur tidak ditemukan. Unggah ulang foto terkait.')
    return clean


def _build_docx_for_type(clean, doc_type):
    if doc_type == 'laporan':
        return lembur_generator.build_laporan_lembur_docx(clean)
    return lembur_generator.build_spkl_daftar_hadir_docx(clean)


def docx_bytes(data, doc_type='laporan'):
    _validate_doc_type(doc_type)
    clean = _prepare(data)
    output = io.BytesIO()
    _build_docx_for_type(clean, doc_type).save(output)
    return output.getvalue()


def xlsx_bytes(data):
    clean = _prepare(data)
    return lembur_generator.build_spkl_daftar_hadir_xlsx(clean)


@report_export.serial_render
def render_lembur(data, doc_type='laporan'):
    _validate_doc_type(doc_type)
    clean = _prepare(data)
    key = hashlib.sha256(json.dumps({'doc_type': doc_type, 'data': clean}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    cached = _CACHE.get(key)
    directory = Path(_ROOT.name) / key
    if cached is None:
        directory.mkdir(parents=True, exist_ok=True)
        docx_path, pdf_path = directory / 'report.docx', directory / 'report.pdf'
        _build_docx_for_type(clean, doc_type).save(docx_path)
        try:
            report_export._word_to_pdf([{'docx': str(docx_path), 'pdf': str(pdf_path)}], directory)
            with pdfium.PdfDocument(str(pdf_path)) as pdf:
                page_count = len(pdf)
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        cached = {'key': key, 'directory': directory, 'docx': docx_path, 'pdf': pdf_path, 'page_count': page_count}
        _CACHE[key] = cached
    _CACHE.move_to_end(key)
    while len(_CACHE) > 8:
        _, previous = _CACHE.popitem(last=False)
        if Path(previous['directory']).resolve().is_relative_to(Path(_ROOT.name).resolve()):
            shutil.rmtree(previous['directory'], ignore_errors=True)
    return cached


@report_export.serial_render
def preview_lembur(data, doc_type='laporan'):
    rendered = render_lembur(data, doc_type)
    if 'pages' not in rendered:
        pages = []
        with pdfium.PdfDocument(str(rendered['pdf'])) as pdf:
            for index in range(len(pdf)):
                page = pdf[index]
                path = rendered['directory'] / f'page-{index + 1}.png'
                bitmap = page.render(scale=1.5)
                bitmap.to_pil().save(path)
                bitmap.close()
                text_page = page.get_textpage()
                text = text_page.get_text_range()
                text_page.close()
                pages.append({
                    'url': f"/api/lembur/render/{rendered['key']}/{path.name}",
                    'text': text,
                    'width': page.get_width(),
                    'height': page.get_height(),
                })
                page.close()
        rendered['pages'] = pages
    return {
        'key': rendered['key'],
        'pdf_url': f"/api/lembur/render/{rendered['key']}/report.pdf",
        'docx_url': f"/api/lembur/render/{rendered['key']}/report.docx",
        'page_count': rendered['page_count'],
        'pages': rendered['pages'],
    }


def rendered_asset(key, name):
    rendered = _CACHE.get(key)
    if rendered is None or name not in {'report.pdf', 'report.docx', *(f'page-{index + 1}.png' for index in range(rendered['page_count']))}:
        return None
    path = rendered['directory'] / name
    return path if path.is_file() else None


def _generated_bundle(clean):
    month = generator.NAMA_BULAN[clean['month']].upper()
    year = clean['year']
    files = []
    total_pages = 0
    if clean['laporan']:
        rep_lap = render_lembur(clean, 'laporan')
        total_pages += rep_lap['page_count']
        files.append((f'LAPORAN PELAKSANAAN LEMBUR {month} {year}.docx', rep_lap['docx'].read_bytes()))
        files.append((f'LAPORAN PELAKSANAAN LEMBUR {month} {year}.pdf', rep_lap['pdf'].read_bytes()))
    if clean['pegawai_lembur'] or clean['daftar_hadir']:
        rep_spkl = render_lembur(clean, 'spkl')
        total_pages += rep_spkl['page_count']
        files.append((f'SPKL & DAFTAR HADIR LEMBUR {month} {year}.docx', rep_spkl['docx'].read_bytes()))
        files.append((f'SPKL & DAFTAR HADIR LEMBUR {month} {year}.pdf', rep_spkl['pdf'].read_bytes()))
        files.append((f'SPKL & DAFTAR HADIR LEMBUR {month} {year}.xlsx', lembur_generator.build_spkl_daftar_hadir_xlsx(clean)))
    if not files:
        raise ValueError('Belum ada data laporan atau SPKL/daftar hadir untuk diekspor.')
    return files, total_pages


@report_export.serial_render
def archive_lembur(data):
    clean = _prepare(data)
    files, _ = _generated_bundle(clean)
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for filename, content in files:
            archive.writestr(filename, content)
    return output.getvalue()


@report_export.serial_render
def save_lembur(data, output_dir=None):
    clean = _prepare(data)
    files, total_pages = _generated_bundle(clean)
    root = Path(output_dir or Path(__file__).parent / 'exports').resolve()
    root.mkdir(parents=True, exist_ok=True)
    version = f'lembur-{clean["year"]}-{clean["month"]:02d}-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8]
    directory = root / version
    staging = root / ('.pending-' + version)
    staging.mkdir()
    try:
        manifest = {}
        for filename, content in files:
            target = staging / filename
            target.write_bytes(content)
            manifest[filename] = hashlib.sha256(content).hexdigest()
        (staging / 'manifest.json').write_text(json.dumps({'version': version, 'files': manifest}, indent=2), encoding='utf-8')
        os.replace(staging, directory)
    except Exception:
        if staging.resolve().is_relative_to(root) and staging.name.startswith('.pending-'):
            shutil.rmtree(staging, ignore_errors=True)
        raise
    return {
        'target_dir': str(directory),
        'file_count': len(files),
        'files': [name for name, _ in files],
        'total_pages': total_pages,
    }
