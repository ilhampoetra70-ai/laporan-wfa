"""Verify physical image size and proportions in real Word/PDF/ZIP outputs."""
import io
import json
from pathlib import Path
import zipfile

import pdfplumber
from docx import Document
from docx.oxml.ns import qn

ROOT = Path('.impeccable/review')
RATIOS = [1.5, 0.6]


def check_pdf(data, expected_images, expected_pages=None):
    with pdfplumber.open(io.BytesIO(data)) as document:
        if expected_pages is not None:
            assert len(document.pages) == expected_pages, (len(document.pages), expected_pages)
        rectangles = [image for page in document.pages for image in page.images]
        assert len(rectangles) == expected_images, (len(rectangles), expected_images)
        for rect, ratio in zip(rectangles, RATIOS):
            assert abs(rect['height'] - 3.3 * 72) < 0.05, rect
            assert abs(rect['width'] / rect['height'] - ratio) < 0.001, rect
        return len(document.pages)


def check_docx(data, expected_images):
    document = Document(io.BytesIO(data))
    assert len(document.inline_shapes) == expected_images
    for shape, ratio in zip(document.inline_shapes, RATIOS):
        spacing = shape._inline.xpath('ancestor::w:p[1]/w:pPr/w:spacing')
        assert spacing and spacing[0].get(qn('w:lineRule')) == 'auto', 'Exact text line height clips inline pictures.'
        assert abs(shape.height.inches - 3.3) < 0.00001, shape.height.inches
        assert abs(shape.width / shape.height - ratio) < 0.001
        locks = shape._inline.xpath('.//a:graphicFrameLocks')
        assert locks and locks[0].get('noChangeAspect') == '1'


# Browser printing contains full rendered pages; native PDF printing keeps vector text.
with pdfplumber.open(ROOT / 'documentation-print.pdf') as printed:
    assert len(printed.pages) == 4
assert check_pdf((ROOT / 'documentation-export.pdf').read_bytes(), 2, 20) == 20
check_docx((ROOT / 'documentation-export.docx').read_bytes(), 2)

with zipfile.ZipFile(ROOT / 'documentation-export.zip') as archive:
    assert len(archive.namelist()) == 20
    for name in archive.namelist():
        count = 2 if ('LENGKAP' in name or '02-Oktober' in name) else 0
        if name.endswith('.pdf'):
            check_pdf(archive.read(name), count, 20 if 'LENGKAP' in name else 2 + count)
        elif name.endswith('.docx'):
            check_docx(archive.read(name), count)

files = list((ROOT / 'documentation-save-local').iterdir())
assert len(files) == 20
for file in files:
    count = 2 if ('LENGKAP' in file.name or '02-Oktober' in file.name) else 0
    if file.suffix == '.pdf':
        check_pdf(file.read_bytes(), count, 20 if 'LENGKAP' in file.name else 2 + count)
    elif file.suffix == '.docx':
        check_docx(file.read_bytes(), count)

result = {'height_inches': 3.3, 'height_points': 237.6, 'aspect_ratios': RATIOS, 'word_aspect_lock': True, 'print_pages': 4, 'merged_pdf_pages': 20, 'zip_files': 20, 'local_files': 20}
(ROOT / 'documentation-artifacts.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result, indent=2))
