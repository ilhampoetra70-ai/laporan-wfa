"""Isolated acceptance test suite for Dokumen Lembur (storage, DOCX, XLSX, Word PDF, preview, ZIP, backup/restore)."""
import base64
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import zipfile

import docx
import openpyxl
from PIL import Image
import pypdfium2 as pdfium

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
SANDBOX = tempfile.TemporaryDirectory(prefix='wfa-lembur-checks-')
os.environ['WFA_DATA_DIR'] = str(Path(SANDBOX.name) / 'data')
os.environ['WFA_DOCUMENTATION_DIR'] = str(Path(SANDBOX.name) / 'data' / 'documentation')
os.environ['WFA_EXPORT_DIR'] = str(Path(SANDBOX.name) / 'exports')

import documentation
import lembur_export
import lembur_generator
import lembur_store
import project_store as store
import server


def _sample_png_data_url(color='navy', size=(240, 120)):
    buf = io.BytesIO()
    Image.new('RGBA', size, color).save(buf, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()


def _sample_jpg_data_url(color='red'):
    buf = io.BytesIO()
    Image.new('RGB', (800, 600), color).save(buf, 'JPEG')
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()


class LemburChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.WFAAppServer)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def request(self, method, path, data=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.httpd.server_port, timeout=120)
        raw = json.dumps(data).encode('utf-8') if data is not None else None
        headers = {'Content-Type': 'application/json'} if raw is not None else {}
        conn.request(method, path, raw, headers)
        resp = conn.getresponse()
        body = resp.read()
        result = resp.status, dict(resp.getheaders()), body
        conn.close()
        return result

    def test_01_validation_errors(self):
        status, _, _ = self.request('PUT', '/api/lembur/workspaces/2026-13', {'year': 2026, 'month': 13, 'revision': 0})
        self.assertEqual(status, 400)

        bad_time = lembur_store.default_lembur(2026, 11)
        bad_time['daftar_hadir'][0]['entries'][0]['mulai'] = '25:99'
        with self.assertRaises(ValueError):
            lembur_store.validate_lembur(bad_time)

        bad_img = lembur_store.default_lembur(2026, 11)
        bad_img['header']['ttd_pelaksana_id'] = 'not-a-hash'
        with self.assertRaises(ValueError):
            lembur_store.validate_lembur(bad_img)

        bad_align = lembur_store.default_lembur(2026, 11)
        bad_align['header']['header_logo_align'] = 'justify'
        with self.assertRaises(ValueError):
            lembur_store.validate_lembur(bad_align)

        with self.assertRaises(ValueError):
            lembur_store.validate_rules({'golongan': 'V'})
        with self.assertRaises(ValueError):
            lembur_store.validate_rules({'max_hours_workday': 99})

    def test_02_crud_and_revision_conflict(self):
        status, _, raw = self.request('GET', '/api/lembur/default?year=2026&month=11')
        self.assertEqual(status, 200)
        default_doc = json.loads(raw)
        self.assertEqual(default_doc['year'], 2026)
        self.assertEqual(default_doc['month'], 11)
        self.assertEqual(len(default_doc['laporan']), 1)

        default_doc['laporan'][0]['maksud_tujuan'] = 'Pemeriksaan LPJ Keuangan'
        status, _, saved_raw = self.request('PUT', '/api/lembur/workspaces/2026-11', {**default_doc, 'revision': 0})
        self.assertEqual(status, 200)
        saved = json.loads(saved_raw)
        self.assertEqual(saved['revision'], 1)

        # Conflict on stale revision
        status, _, _ = self.request('PUT', '/api/lembur/workspaces/2026-11', {**default_doc, 'revision': 0})
        self.assertEqual(status, 409)

        status, _, list_raw = self.request('GET', '/api/lembur/workspaces')
        self.assertEqual(status, 200)
        self.assertTrue(any(item['period'] == '2026-11' for item in json.loads(list_raw)['items']))

    def test_03_docx_xlsx_pdf_preview_zip_and_local_save(self):
        paraf_res = documentation.save_image({'name': 'ttd.png', 'data': _sample_png_data_url()}, paraf=True)
        koord_res = documentation.save_image({'name': 'koord.png', 'data': _sample_png_data_url('black')}, paraf=True)
        foto_res = documentation.save_image({'name': 'dok1.jpg', 'data': _sample_jpg_data_url()})
        logo_status, _, logo_raw = self.request('POST', '/api/logo', {'name': 'custom-logo.png', 'data': _sample_png_data_url('crimson', (400, 100))})
        self.assertEqual(logo_status, 200)
        custom_logo = json.loads(logo_raw)
        with Image.open(documentation.paraf_path(custom_logo['id'])) as saved_logo_img:
            self.assertEqual(saved_logo_img.size, (400, 100))

        doc_data = lembur_store.default_lembur(2025, 2)
        doc_data['header']['instansi_header'] = 'BAWASLU KABUPATEN BANGGAI'
        doc_data['header']['instansi_lengkap'] = 'Badan Pengawas Pemilihan Umum Kabupaten Banggai'
        doc_data['header']['status_atasan'] = 'PPPK'
        doc_data['header']['paraf_atasan_id'] = koord_res['id']
        doc_data['header']['ttd_pelaksana_id'] = paraf_res['id']
        doc_data['header']['header_logo_id'] = ''
        doc_data['header']['show_header_logo'] = True
        doc_data['header']['nama_pelaksana'] = 'Moh. Khairul Hs. Pandipa'
        doc_data['pegawai_lembur'] = [
            {
                'id': 'peg-1',
                'nama': 'Zulfikar, S.Kom',
                'status_pegawai': 'PNS',
                'nip': '199001012020011001',
                'tanggal_penugasan': '06 s.d 07',
                'uraian_spkl': 'Pemeriksaan LPJ Keuangan Panwaslu Kecamatan',
            },
            {
                'id': 'peg-2',
                'nama': 'RA. Yusriani K.Dip, S.E',
                'status_pegawai': 'PPPK',
                'nip': '199205052024212005',
                'tanggal_penugasan': '06 s.d 07',
                'uraian_spkl': 'Verifikasi bukti pengeluaran dan pajak pada aplikasi SAKTI',
            },
        ]
        doc_data['daftar_hadir'] = [
            {
                'id': 'dh-1',
                'tanggal_iso': '2025-02-06',
                'tanggal_label': '06 Februari 2025',
                'entries': [
                    {'nama': 'Zulfikar, S.Kom', 'status_pegawai': 'PNS', 'nip': '', 'mulai': '17:00', 'selesai': '20:00', 'uraian_kegiatan': 'Pemeriksaan berkas LPJ Nuhon'},
                    {'nama': 'RA. Yusriani K.Dip, S.E', 'status_pegawai': 'PPPK', 'nip': '199205052024212005', 'mulai': '17:30', 'selesai': '20:30', 'uraian_kegiatan': 'Perekaman bukti setor pajak'},
                ],
            },
            {
                'id': 'dh-2',
                'tanggal_iso': '2025-02-07',
                'tanggal_label': '07 Februari 2025',
                'entries': [
                    {'nama': 'Zulfikar, S.Kom', 'nip': '', 'mulai': '17:00', 'selesai': '21:00', 'uraian_kegiatan': 'Verifikasi LPJ Simpang Raya & Bunta'},
                ],
            },
        ]
        doc_data['laporan'] = [
            {
                'id': 'lap-1',
                'tanggal_iso': '2025-02-06',
                'tanggal_label': '06 Februari 2025',
                'maksud_tujuan': 'Pemeriksaan Laporan Pertanggungjawaban Keuangan Bulan Januari 2025',
                'proses_kegiatan': 'Pada agenda lembur ini dilakukan pemeriksaan dan verifikasi berkas LPJ.',
                'penutup': lembur_store.DEFAULT_PENUTUP,
                'nama_pelaksana': 'Moh. Khairul Hs. Pandipa',
                'ttd_id': paraf_res['id'],
                'documentation': [foto_res],
            }
        ]

        # Save to disk
        status, _, _ = self.request('PUT', '/api/lembur/workspaces/2025-02', {**doc_data, 'revision': 0})
        self.assertEqual(status, 200)

        # Verify Laporan DOCX structure: borderless main table + bundled header logo + single line spacing
        status, _, lap_docx_bytes = self.request('POST', '/api/lembur/export/docx', {'doc_type': 'laporan', 'data': doc_data})
        self.assertEqual(status, 200)
        lap_doc = docx.Document(io.BytesIO(lap_docx_bytes))
        self.assertGreaterEqual(len(lap_doc.inline_shapes), 2)
        border_vals = [el.get(docx.oxml.ns.qn('w:val')) for el in lap_doc.tables[0]._tbl.tblPr.xpath('.//w:tblBorders/*')]
        self.assertTrue(border_vals and all(val == 'none' for val in border_vals))
        hdr_para = lap_doc.sections[0].header.paragraphs[0]
        self.assertTrue(hdr_para._p.xpath('.//w:drawing'))
        self.assertEqual(hdr_para.paragraph_format.line_spacing, 1.0)
        for p in lap_doc.paragraphs:
            if p._p.xpath('.//w:drawing'):
                self.assertEqual(p.paragraph_format.line_spacing, 1.0)

        # Verify custom logo alignment/size and toggle hide option
        custom_doc_data = json.loads(json.dumps(doc_data))
        custom_doc_data['header']['header_logo_id'] = custom_logo['id']
        custom_doc_data['header']['header_logo_align'] = 'center'
        custom_doc_data['header']['header_logo_size'] = 'large'
        status, _, custom_docx_bytes = self.request('POST', '/api/lembur/export/docx', {'doc_type': 'laporan', 'data': custom_doc_data})
        self.assertEqual(status, 200)
        lap_custom = docx.Document(io.BytesIO(custom_docx_bytes))
        self.assertEqual(lap_custom.sections[0].header.paragraphs[0].alignment, docx.enum.text.WD_ALIGN_PARAGRAPH.CENTER)
        self.assertTrue(lap_custom.sections[0].header.paragraphs[0]._p.xpath('.//w:drawing'))
        self.assertAlmostEqual(lap_custom.sections[0].top_margin.cm, 3.7, places=1)
        self.assertIn(f"{custom_logo['id']}.png", lembur_store.referenced_assets([custom_doc_data]))

        hidden_logo_data = json.loads(json.dumps(custom_doc_data))
        hidden_logo_data['header']['show_header_logo'] = False
        status, _, hidden_docx_bytes = self.request('POST', '/api/lembur/export/docx', {'doc_type': 'laporan', 'data': hidden_logo_data})
        self.assertEqual(status, 200)
        lap_hidden = docx.Document(io.BytesIO(hidden_docx_bytes))
        self.assertFalse(lap_hidden.sections[0].header.paragraphs[0]._p.xpath('.//w:drawing'))
        self.assertAlmostEqual(lap_hidden.sections[0].top_margin.cm, 2.0, places=1)

        # Verify SPKL DOCX still retains bordered tables
        status, _, spkl_docx_bytes = self.request('POST', '/api/lembur/export/docx', {'doc_type': 'spkl', 'data': doc_data})
        self.assertEqual(status, 200)
        spkl_doc = docx.Document(io.BytesIO(spkl_docx_bytes))
        spkl_borders = [el.get(docx.oxml.ns.qn('w:val')) for el in spkl_doc.tables[0]._tbl.tblPr.xpath('.//w:tblBorders/*')]
        self.assertTrue(any(val == 'single' for val in spkl_borders))
        all_text = '\n'.join(p.text for p in spkl_doc.paragraphs)
        self.assertIn('SURAT PERINTAH KERJA LEMBUR', all_text)
        self.assertIn('DAFTAR HADIR LEMBUR', all_text)
        spkl_table_text = '\n'.join(cell.text for t in spkl_doc.tables for row in t.rows for cell in row.cells)
        self.assertIn('NAMA/NIP/NIPPPK', spkl_table_text)
        self.assertIn('NIP. 199001012020011001', spkl_table_text)
        self.assertIn('NIPPPK. 199205052024212005', spkl_table_text)
        self.assertIn(f"NIPPPK. {doc_data['header']['nip_atasan']}", spkl_table_text)

        # Verify XLSX
        status, _, xlsx_raw = self.request('POST', '/api/lembur/export/xlsx', {'data': doc_data})
        self.assertEqual(status, 200)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_raw))
        self.assertEqual(len(wb.sheetnames), 3)
        self.assertEqual(wb.sheetnames[0], 'SPKL')
        self.assertEqual(wb['SPKL']['A1'].value, 'SURAT PERINTAH KERJA LEMBUR')
        self.assertEqual(wb['SPKL']['B6'].value, 'NAMA/NIP/NIPPPK')
        self.assertEqual(wb['SPKL']['B7'].value, 'Zulfikar, S.Kom\nNIP. 199001012020011001')
        self.assertEqual(wb['SPKL']['B8'].value, 'RA. Yusriani K.Dip, S.E\nNIPPPK. 199205052024212005')

        # Verify real Word COM PDF & Preview for both document types
        for doc_type, min_pages in [('laporan', 2), ('spkl', 3)]:
            status, _, pdf_raw = self.request('POST', '/api/lembur/export/pdf', {'doc_type': doc_type, 'data': doc_data})
            self.assertEqual(status, 200)
            with pdfium.PdfDocument(pdf_raw) as pdf:
                self.assertGreaterEqual(len(pdf), min_pages)

            status, _, prev_raw = self.request('POST', '/api/lembur/preview', {'doc_type': doc_type, 'data': doc_data})
            self.assertEqual(status, 200)
            prev = json.loads(prev_raw)
            self.assertGreaterEqual(prev['page_count'], min_pages)
            img_status, _, img_bytes = self.request('GET', prev['pages'][0]['url'])
            self.assertEqual(img_status, 200)
            self.assertTrue(img_bytes.startswith(b'\x89PNG'))

        # Verify ZIP package
        status, _, zip_raw = self.request('POST', '/api/lembur/export/zip', {'data': doc_data})
        self.assertEqual(status, 200)
        with zipfile.ZipFile(io.BytesIO(zip_raw)) as zf:
            names = set(zf.namelist())
            self.assertEqual(names, {
                'LAPORAN PELAKSANAAN LEMBUR FEBRUARI 2025.docx',
                'LAPORAN PELAKSANAAN LEMBUR FEBRUARI 2025.pdf',
                'SPKL & DAFTAR HADIR LEMBUR FEBRUARI 2025.docx',
                'SPKL & DAFTAR HADIR LEMBUR FEBRUARI 2025.pdf',
                'SPKL & DAFTAR HADIR LEMBUR FEBRUARI 2025.xlsx',
            })

        # Verify local save + manifest checksums
        status, _, save_raw = self.request('POST', '/api/lembur/save-local', {'data': doc_data, 'open_folder': False})
        self.assertEqual(status, 200)
        res = json.loads(save_raw)['result']
        target_dir = Path(res['target_dir'])
        manifest = json.loads((target_dir / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(len(manifest['files']), 5)
        for name, digest in manifest['files'].items():
            self.assertEqual(hashlib.sha256((target_dir / name).read_bytes()).hexdigest(), digest)

    def test_04_project_backup_and_restore_includes_lembur(self):
        status, _, archive = self.request('GET', '/api/backup')
        self.assertEqual(status, 200)
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            self.assertIn('lembur/2025-02.json', zf.namelist())

        # Modify lembur doc then restore archive
        existing = lembur_store.load('2025-02')
        existing['header']['instansi_header'] = 'DIUBAH SEMENTARA'
        lembur_store.save('2025-02', existing, existing['revision'])

        result = store.restore(archive)
        self.assertEqual(result['status'], 'success')
        self.assertGreaterEqual(result.get('lembur_count', 0), 1)
        restored = lembur_store.load('2025-02')
        self.assertEqual(restored['header']['instansi_header'], 'BAWASLU KABUPATEN BANGGAI')

    def test_05_rules_year_summary_and_backup(self):
        status, _, rules_raw = self.request('GET', '/api/lembur/rules')
        self.assertEqual(status, 200)
        rules = json.loads(rules_raw)
        self.assertEqual(rules['rates']['III']['hourly'], 30000)
        self.assertEqual(rules['rates']['III']['meal'], 37000)
        self.assertEqual(rules['max_hours_workday'], 3.0)
        self.assertEqual(rules['max_hours_month'], 40.0)

        bad_status, _, _ = self.request('PUT', '/api/lembur/rules', {'golongan': 'Z'})
        self.assertEqual(bad_status, 400)

        updated = {**rules, 'golongan': 'IV', 'max_hours_workday': 5.0}
        save_status, _, saved_raw = self.request('PUT', '/api/lembur/rules', updated)
        self.assertEqual(save_status, 200)
        self.assertEqual(json.loads(saved_raw)['max_hours_workday'], 5.0)

        sum_status, _, sum_raw = self.request('GET', '/api/lembur/summary?year=2025')
        self.assertEqual(sum_status, 200)
        summary = json.loads(sum_raw)
        self.assertTrue(any(m['period'] == '2025-02' for m in summary['months']))

        b_status, _, archive = self.request('GET', '/api/backup')
        self.assertEqual(b_status, 200)
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            self.assertIn('lembur-rules.json', zf.namelist())

        lembur_store.save_rules({**rules, 'max_hours_workday': 2.0})
        store.restore(archive)
        self.assertEqual(lembur_store.load_rules()['max_hours_workday'], 5.0)

    def test_06_reset_data_requires_konfirmasi_and_backs_up(self):
        # Seed one WFA workspace beside existing lembur docs
        wfa_sample = {
            'version': 1, 'year': 2026, 'month': 10, 'weekdays': [1, 4],
            'items': [{'tanggal': 2, 'bulan': 10, 'tahun': 2026, 'hari': 'Jumat', 'rencana_kerja': 'R', 'rincian_kerja': 'Detail', 'output': 'Out'}],
            'pegawai': {'nama': 'Test', 'nip': '123', 'jabatan': 'J', 'unit_kerja': 'U', 'atasan_langsung': 'A', 'jabatan_atasan': 'JA', 'kota_ttd': 'Ampana', 'link_dok': '', 'paraf_id': ''},
        }
        store.save('2026-10', wfa_sample, 0)

        for bad_payload in [
            {'scope': 'lembur', 'confirmation': 'konfirmasi'},
            {'scope': 'lembur', 'confirmation': ''},
            {'scope': 'invalid', 'confirmation': 'KONFIRMASI'},
        ]:
            status, _, _ = self.request('POST', '/api/reset-data', bad_payload)
            self.assertEqual(status, 400)

        # Reset lembur only: wipes lembur/*.json, backs up ZIP, preserves WFA
        status, _, raw = self.request('POST', '/api/reset-data', {'scope': 'lembur', 'confirmation': 'KONFIRMASI'})
        self.assertEqual(status, 200)
        res = json.loads(raw)
        self.assertGreaterEqual(res['deleted_lembur'], 1)
        self.assertEqual(res['deleted_wfa'], 0)
        self.assertEqual(lembur_store.list_periods(), [])
        self.assertIsNotNone(store.load('2026-10'))
        self.assertTrue(Path(res['backup']).is_file())

        # Reset both: wipes remaining WFA workspaces too
        status, _, raw_both = self.request('POST', '/api/reset-data', {'scope': 'both', 'confirmation': 'KONFIRMASI'})
        self.assertEqual(status, 200)
        res_both = json.loads(raw_both)
        self.assertGreaterEqual(res_both['deleted_wfa'], 1)
        self.assertEqual(store.list_workspaces(), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
