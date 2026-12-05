"""Check physical size, placement, transparency and visible corners of supervisor initials."""
import io
import json
from pathlib import Path
import zipfile

from PIL import Image
from docx import Document
from docx.oxml.ns import qn
import pdfplumber
import pypdfium2 as pdfium

ROOT = Path('.impeccable/review')
COLORS = [(230, 30, 30), (20, 180, 30), (20, 60, 230), (210, 20, 180)]
SAMPLES = [(.08, .08), (.92, .08), (.08, .92), (.92, .92)]


def docx_check(data, count):
    doc = Document(io.BytesIO(data))
    assert len(doc.inline_shapes) == count
    for shape in doc.inline_shapes:
        assert abs(shape.height.inches - 1.5) < .00001
        assert 2.5 < shape.width.inches <= 228 / 72
        assert abs(shape.width / shape.height - 696 / 402) < .00001
        assert shape._inline.xpath('ancestor::w:tc'), 'Paraf must be in the signature table cell.'
        assert shape._inline.xpath('ancestor::w:p[1]/w:pPr/w:spacing')[0].get(qn('w:lineRule')) == 'auto'


def pdf_check(data, count):
    with pdfplumber.open(io.BytesIO(data)) as geometry, pdfium.PdfDocument(data) as pdf:
        assert len(pdf) == count * 2
        images = [(index, image) for index, page in enumerate(geometry.pages) for image in page.images]
        assert len(images) == count
        for index, image in images:
            assert index % 2 == 1, 'Paraf must appear on the assessment/signature page only.'
            # Word rounds image placement/resampling in PDF by fractions of a point.
            # DOCX extents above remain exact; tolerate at most 0.1 pt (0.0014 inch).
            assert abs(image['width'] - 108 * 696 / 402) < .15 and abs(image['height'] - 108) < .15
            assert image['x0'] >= 732 and image['x1'] <= 960, image
            assert abs(image['x0'] + image['width'] / 2 - 846) < .15, image
            words = geometry.pages[index].extract_words()
            name = next(word for word in words if word['text'] == 'Ibrahim')
            assert image['bottom'] < name['top'], 'Paraf must sit above the supervisor name.'
            rendered = pdf[index].render(scale=3).to_pil().convert('RGB')
            for (x, y), color in zip(SAMPLES, COLORS):
                actual = rendered.getpixel((round((image['x0'] + image['width'] * x) * 3), round((image['top'] + image['height'] * y) * 3)))
                assert max(abs(a - b) for a, b in zip(actual, color)) < 25, (index, actual, color, 'Paraf corner clipped.')
        pdf[1].render(scale=1.5).to_pil().save(ROOT / 'paraf-signature-page.png')


uploaded = Image.open(ROOT / 'paraf-upload.png')
assert uploaded.size == (696, 402) and uploaded.mode == 'RGBA'
assert uploaded.getpixel((20, 200))[3] == 0, 'PNG transparency must be preserved.'
docx_check((ROOT / 'paraf-export.docx').read_bytes(), 2)
pdf_check((ROOT / 'paraf-export.pdf').read_bytes(), 2)
assert (ROOT / 'paraf-preview.pdf').read_bytes() == (ROOT / 'paraf-export.pdf').read_bytes()
with zipfile.ZipFile(ROOT / 'paraf-export.zip') as archive:
    assert len(archive.namelist()) == 6
    for name in archive.namelist():
        count = 1 if name.startswith('File Terpisah/') else 2
        if name.endswith('.pdf'):
            pdf_check(archive.read(name), count)
        elif name.endswith('.docx'):
            docx_check(archive.read(name), count)
for path in (ROOT / 'paraf-save-local').iterdir():
    count = 2 if 'LENGKAP' in path.name else 1
    if path.suffix == '.pdf':
        pdf_check(path.read_bytes(), count)
    elif path.suffix == '.docx':
        docx_check(path.read_bytes(), count)
with pdfplumber.open(ROOT / 'paraf-removed.pdf') as removed:
    assert not any(page.images for page in removed.pages)
result = {'width_inches': 1.5 * 696 / 402, 'height_inches': 1.5, 'max_column_width_inches': 228 / 72, 'png_transparency': True, 'corners_visible': 4, 'signature_column': True, 'outputs': ['Word', 'PDF', 'preview', 'ZIP', 'save-local']}
(ROOT / 'paraf-artifacts.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result, indent=2))
