"""Detect clipped pictures using visible corner pixels, not just image extents."""
import base64
import io
import json
import os
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / '.impeccable' / 'review' / 'documentation-visibility'
OUTPUT.mkdir(parents=True, exist_ok=True)
os.environ['WFA_DOCUMENTATION_DIR'] = str(OUTPUT / 'images')
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw
from docx import Document
from docx.oxml.ns import qn
import pdfplumber
import pypdfium2 as pdfium

import documentation
import generator
import report_export

COLORS = [(230, 30, 30), (20, 180, 30), (20, 60, 230), (210, 20, 180)]
SAMPLES = [(.08, .08), (.92, .08), (.08, .92), (.92, .92)]
RATIOS = [1.5, .6, 3.8]
entries = []
for name, size in [('landscape', (1200, 800)), ('portrait', (600, 1000)), ('wide', (1900, 500))]:
    image = Image.new('RGB', size, '#dddddd')
    draw = ImageDraw.Draw(image)
    width, height = size
    boxes = [(0, 0, width * .2, height * .2), (width * .8, 0, width - 1, height * .2),
             (0, height * .8, width * .2, height - 1), (width * .8, height * .8, width - 1, height - 1)]
    for box, color in zip(boxes, COLORS):
        draw.rectangle(box, fill=color)
    draw.text((width * .25, height * .45), 'FULL IMAGE - FOUR CORNERS MUST BE VISIBLE', fill='black')
    content = io.BytesIO()
    image.save(content, format='PNG')
    entries.append(documentation.save_image({'name': name + '.png', 'data': 'data:image/png;base64,' + base64.b64encode(content.getvalue()).decode()}))

items = [{**generator.generate_schedule_items()[0], 'documentation': entries}]
report = report_export.render_report(items, individual=True)
preview = report_export.preview_report(items)


def check_docx(data):
    document = Document(io.BytesIO(data))
    assert len(document.inline_shapes) == 3
    for shape, ratio in zip(document.inline_shapes, RATIOS):
        spacing = shape._inline.xpath('ancestor::w:p[1]/w:pPr/w:spacing')
        assert spacing and spacing[0].get(qn('w:lineRule')) == 'auto', 'Picture paragraph inherits a clipping text line height.'
        assert abs(shape.height.inches - 3.3) < .00001
        assert abs(shape.width / shape.height - ratio) < .001


def check_pdf(data, name, check_preview=False):
    count = 0
    with pdfplumber.open(io.BytesIO(data)) as geometry, pdfium.PdfDocument(data) as pdf:
        assert len(pdf) == 5
        for index, page in enumerate(geometry.pages):
            for image in page.images:
                assert abs(image['height'] - 237.6) < .05
                assert abs(image['width'] / image['height'] - RATIOS[count]) < .001
                assert image['top'] >= 36 and image['bottom'] <= 612 - 36, 'Image lies outside printable page.'
                bitmap = pdf[index].render(scale=1.5).to_pil().convert('RGB')
                candidates = [bitmap]
                if check_preview:
                    candidates.append(Image.open(report['directory'] / f'page-{index + 1}.png').convert('RGB'))
                for rendered in candidates:
                    for (x, y), expected in zip(SAMPLES, COLORS):
                        point = (round((image['x0'] + image['width'] * x) * 1.5), round((image['top'] + image['height'] * y) * 1.5))
                        actual = rendered.getpixel(point)
                        assert max(abs(a - b) for a, b in zip(actual, expected)) < 25, (name, index, point, expected, actual, 'A corner is clipped or distorted.')
                if check_preview:
                    bitmap.save(OUTPUT / f'visible-{entries[count]["name"]}.png')
                count += 1
    assert count == 3


check_docx(report['docx'].read_bytes())
check_pdf(report['pdf'].read_bytes(), 'merged PDF', check_preview=True)
(OUTPUT / 'fixed.docx').write_bytes(report['docx'].read_bytes())
(OUTPUT / 'fixed.pdf').write_bytes(report['pdf'].read_bytes())
with zipfile.ZipFile(io.BytesIO(report_export.archive_report(items))) as archive:
    for name in archive.namelist():
        if name.endswith('.pdf'):
            check_pdf(archive.read(name), name)
        elif name.endswith('.docx'):
            check_docx(archive.read(name))
saved = report_export.save_report(items, output_dir=str(OUTPUT / 'save-local'))
for path in Path(saved['target_dir']).iterdir():
    if path.suffix == '.pdf':
        check_pdf(path.read_bytes(), path.name)
    elif path.suffix == '.docx':
        check_docx(path.read_bytes())

result = {'pages': preview['page_count'], 'images': 3, 'height_inches': 3.3, 'ratios': RATIOS, 'visible_corners_per_image': 4, 'outputs': ['Word', 'PDF', 'preview', 'ZIP', 'save-local']}
(OUTPUT / 'checks.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result, indent=2))
