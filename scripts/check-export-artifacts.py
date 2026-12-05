"""Validate artifacts produced by ui-smoke.cjs without changing report data."""
from pathlib import Path
import json
import zipfile

import pypdfium2 as pdfium
from docx import Document

root = Path(__file__).resolve().parents[1] / '.impeccable' / 'review'
result = {}
for name in ('export.pdf', 'browser-print.pdf'):
    pdf = pdfium.PdfDocument(str(root / name))
    assert len(pdf) == 18, (name, len(pdf))
    sizes = [tuple(page.get_size()) for page in pdf]
    assert all(size == (1008.0, 612.0) for size in sizes), (name, sizes)
    result[name] = {'pages': len(pdf), 'page_size_points': sizes[0]}
    pdf.close()

doc = Document(str(root / 'export.docx'))
assert len(doc.tables) == 36, len(doc.tables)  # Identity, results, assessment, signature per day.
assert 'Pegawai Uji' in doc.tables[0].cell(0, 2).text
assert 'Rencana hasil kerja uji dari tabel' in doc.tables[1].cell(1, 1).text
assert 'https://example.com/dokumentasi-uji' in doc.tables[1].cell(1, 5).text
section = doc.sections[0]
assert round(section.page_width.inches) == 14 and round(section.page_height.inches, 1) == 8.5
result['export.docx'] = {'tables': len(doc.tables), 'landscape': True}

with zipfile.ZipFile(root / 'export.zip') as archive:
    assert len(archive.namelist()) == 20
    assert archive.testzip() is None
    assert sum(name.endswith('.pdf') for name in archive.namelist()) == 10
    result['export.zip'] = {'files': 20, 'valid': True}

assert len(list((root / 'save-local-test').iterdir())) == 20
result['save-local'] = {'files': 20, 'isolated_test_folder': True}
(root / 'artifact-checks.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result, indent=2))
