"""Compare preview pixels with PDF and independently rendered exported Word files."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import zipfile
from urllib.request import Request, urlopen

from PIL import Image, ImageChops
import pypdfium2 as pdfium
from docx import Document

BASE = os.environ.get('WFA_URL', 'http://127.0.0.1:8080')
PROJECT = Path(__file__).resolve().parents[1]
OUTPUT = Path(os.environ.get('WFA_REVIEW_DIR', PROJECT / '.impeccable' / 'review' / 'export-parity'))
OUTPUT.mkdir(parents=True, exist_ok=True)


def request(path, data=None):
    req = Request(BASE + path, data=json.dumps(data).encode() if data is not None else None,
                  headers={'Content-Type': 'application/json'})
    with urlopen(req, timeout=150) as response:
        return response.read()


default = json.loads(request('/api/default-data'))
pegawai = {**default['pegawai'], 'nama': 'Pegawai Uji Konsistensi'}
image = Image.new('RGB', (1200, 800), '#dce8f5')
image_data = io.BytesIO()
image.save(image_data, format='PNG')
entry = json.loads(request('/api/documentation', {'name': 'Dokumentasi uji konsistensi.png', 'data': 'data:image/png;base64,' + base64.b64encode(image_data.getvalue()).decode()}))
paraf_image = Image.new('RGBA', (696, 402), (0, 0, 0, 0))
from PIL import ImageDraw
draw = ImageDraw.Draw(paraf_image)
for color, box in [('#e61e1e', (0, 0, 140, 80)), ('#14b41e', (556, 0, 695, 80)), ('#143ce6', (0, 322, 140, 401)), ('#d214b4', (556, 322, 695, 401))]:
    draw.rectangle(box, fill=color)
draw.line([(200, 270), (300, 120), (420, 270)], fill='#16356c', width=8)
paraf_data = io.BytesIO(); paraf_image.save(paraf_data, 'PNG')
paraf = json.loads(request('/api/paraf', {'name': 'Paraf uji.png', 'data': 'data:image/png;base64,' + base64.b64encode(paraf_data.getvalue()).decode()}))
cases = {
    'normal': [default['items'][0]],
    'multiline-and-image': [{**default['items'][0], 'rincian_kerja': 'Koordinasi hasil kerja\nVerifikasi <dokumen> & tindak lanjut\nPenyusunan laporan', 'documentation': [entry]}],
    'overflow': [{**default['items'][0], 'rincian_kerja': '\n'.join(f'{n}. Memeriksa hasil pengawasan dan mencatat tindak lanjut untuk laporan kinerja.' for n in range(1, 86))}, default['items'][1]],
    'paraf': default['items'][:2],
}
results = {}
for name, items in cases.items():
    payload = {'items': items, 'pegawai': {**pegawai, **({'paraf_id': paraf['id']} if name == 'paraf' else {})}}
    preview = json.loads(request('/api/preview', payload))
    pdf_data = request('/api/export/pdf', payload)
    docx_data = request('/api/export/docx', payload)
    assert request(preview['pdf_url']) == pdf_data, name
    assert request(preview['docx_url']) == docx_data, name
    (OUTPUT / f'{name}.pdf').write_bytes(pdf_data)
    docx_path = OUTPUT / f'{name}.docx'
    docx_path.write_bytes(docx_data)
    independent_path = OUTPUT / f'{name}-word.pdf'
    manifest = OUTPUT / f'{name}-jobs.json'
    manifest.write_text(json.dumps([{'docx': str(docx_path), 'pdf': str(independent_path)}]), encoding='utf-8')
    subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(PROJECT / 'scripts' / 'word-export.ps1'), '-Manifest', str(manifest)], check=True, timeout=120)
    with pdfium.PdfDocument(pdf_data) as pdf, pdfium.PdfDocument(str(independent_path)) as word_pdf:
        assert len(pdf) == preview['page_count'] == len(preview['pages']) == len(word_pdf), name
        if name == 'overflow':
            assert len(pdf) > 2, 'Long content must paginate; never clip to the estimated two pages.'
        for index, metadata in enumerate(preview['pages']):
            page = pdf[index]
            assert tuple(page.get_size()) == (1008.0, 612.0), name
            expected = page.render(scale=1.5).to_pil().convert('RGB')
            actual = Image.open(io.BytesIO(request(metadata['url']))).convert('RGB')
            assert ImageChops.difference(expected, actual).getbbox() is None, (name, index, 'preview differs from exported PDF')
            independent = word_pdf[index].render(scale=1.5).to_pil().convert('RGB')
            assert ImageChops.difference(expected, independent).getbbox() is None, (name, index, 'Word differs from PDF')
        pdf[0].render(scale=1).to_pil().save(OUTPUT / f'{name}-page-1.png')
    doc = Document(io.BytesIO(docx_data))
    assert all(table.autofit is False for table in doc.tables), name
    if name == 'multiline-and-image':
        assert abs(doc.inline_shapes[0].height.inches - 3.3) < 0.00001
    if name == 'paraf':
        assert len(doc.inline_shapes) == 2 and preview['page_count'] == 4
        for shape in doc.inline_shapes:
            assert abs(shape.height.inches - 1.5) < .00001
            assert abs(shape.width / shape.height - 696 / 402) < .00001
            assert shape._inline.xpath('ancestor::w:tc')
        import pdfplumber
        with pdfplumber.open(io.BytesIO(pdf_data)) as geometry, pdfium.PdfDocument(pdf_data) as rendered:
            for index in [1, 3]:
                image = geometry.pages[index].images[0]
                assert 732 <= image['x0'] < image['x1'] <= 960
                assert abs(image['height'] - 108) < .15
                assert abs(image['x0'] + image['width'] / 2 - 846) < .15
                page_image = rendered[index].render(scale=3).to_pil().convert('RGB')
                for (x, y), color in zip([(.08, .08), (.92, .08), (.08, .92), (.92, .92)], [(230, 30, 30), (20, 180, 30), (20, 60, 230), (210, 20, 180)]):
                    actual = page_image.getpixel((round((image['x0'] + image['width'] * x) * 3), round((image['top'] + image['height'] * y) * 3)))
                    assert max(abs(a - b) for a, b in zip(actual, color)) < 25
            rendered[1].render(scale=1.5).to_pil().save(OUTPUT / 'paraf-signature.png')
    if name == 'overflow':
        archive = zipfile.ZipFile(io.BytesIO(request('/api/export/zip', payload)))
        single_names = sorted(entry for entry in archive.namelist() if entry.startswith('File Terpisah/') and entry.endswith('.pdf'))
        cursor = 0
        with pdfium.PdfDocument(pdf_data) as merged:
            for index, single_name in enumerate(single_names):
                single_docx = OUTPUT / f'overflow-item-{index}.docx'
                single_docx.write_bytes(archive.read(single_name[:-4] + '.docx'))
                single_word_pdf = OUTPUT / f'overflow-item-{index}-word.pdf'
                manifest.write_text(json.dumps([{'docx': str(single_docx), 'pdf': str(single_word_pdf)}]), encoding='utf-8')
                subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(PROJECT / 'scripts' / 'word-export.ps1'), '-Manifest', str(manifest)], check=True, timeout=120)
                with pdfium.PdfDocument(archive.read(single_name)) as single, pdfium.PdfDocument(str(single_word_pdf)) as word_single:
                    assert len(single) == len(word_single)
                    for offset in range(len(single)):
                        expected = merged[cursor + offset].render(scale=1.5).to_pil().convert('RGB')
                        for rendered in (single[offset], word_single[offset]):
                            actual = rendered.render(scale=1.5).to_pil().convert('RGB')
                            assert ImageChops.difference(expected, actual).getbbox() is None, (name, single_name, offset)
                    cursor += len(single)
            assert cursor == len(merged), 'Individual documents must cover every merged page exactly once.'
    results[name] = {'pages': preview['page_count'], 'preview_pdf_pixel_differences': 0, 'word_pdf_pixel_differences': 0}
    print(name, results[name], flush=True)
(OUTPUT / 'checks.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
