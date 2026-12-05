"""Run: python scripts/check-workspaces.py. All mutable files use a temporary root."""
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
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
SANDBOX = tempfile.TemporaryDirectory(prefix='wfa-workspace-checks-')
os.environ['WFA_DATA_DIR'] = str(Path(SANDBOX.name) / 'data')
os.environ['WFA_EXPORT_DIR'] = str(Path(SANDBOX.name) / 'exports')
os.environ.pop('WFA_DOCUMENTATION_DIR', None)
import generator
import project_store as store
import report_export
import server


def draft(month=11):
    return {'version': 1, 'year': 2026, 'month': month, 'weekdays': [1, 4],
            'items': generator.generate_schedule_items(2026, month), 'pegawai': generator.DEFAULT_PEGAWAI}


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.WFAAppServer)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def request(self, method, path, data=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.httpd.server_port, timeout=5)
        raw = json.dumps(data).encode() if data is not None else None
        merged = {'Content-Type': 'application/json'} if raw else {}
        merged.update(headers or {})
        connection.request(method, path, raw, merged)
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result

    def test_security(self):
        for path in ['/../server.py', '/%2e%2e/server.py', '/..%5cserver.py']:
            self.assertEqual(self.request('GET', path)[0], 403)
        self.assertEqual(self.request('GET', '/api/health', headers={'Host': 'attacker.invalid'})[0], 403)
        self.assertEqual(self.request('GET', '/api/default-data', headers={'Origin': 'http://attacker.invalid'})[0], 403)
        status, headers, _ = self.request('GET', '/api/default-data')
        self.assertEqual(status, 200)
        self.assertNotIn('Access-Control-Allow-Origin', headers)

    def test_validation_and_empty_schedule(self):
        for payload in [{'year': 'x', 'month': 11, 'weekdays': [1]}, {'year': 2026, 'month': 13, 'weekdays': [1]}, {'year': 2026, 'month': 11, 'weekdays': [1, 1]}]:
            status, _, body = self.request('POST', '/api/generate-schedule', payload)
            self.assertEqual(status, 400)
            self.assertIn('error', json.loads(body))
        self.assertEqual(self.request('POST', '/api/preview', {'items': [{}]})[0], 400)
        self.assertEqual(self.request('POST', '/api/save-local', {**draft(), 'output_dir': str(Path(SANDBOX.name).parent)})[0], 400)
        self.assertTrue(all(not i['output'] and not i['rincian_kerja'] for i in draft()['items']))
        invalid = draft(); invalid['items'][0].pop('output')
        with self.assertRaises(ValueError): store.workspace(invalid)

    def test_revisions_and_atomic_failure(self):
        data = store.save('2026-09', draft(9), 0)
        with self.assertRaises(store.ConflictError): store.save('2026-09', draft(9), 0)
        old = (store.ROOT / 'workspaces/2026-09.json').read_bytes()
        with patch.object(store.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError): store.save('2026-09', draft(9), data['revision'])
        self.assertEqual((store.ROOT / 'workspaces/2026-09.json').read_bytes(), old)
        self.assertFalse(list((store.ROOT / 'workspaces').glob('.pending-*')))

    def test_checkpoint_and_periods(self):
        if store.load('2026-10') is None:
            store.save('2026-10', draft(10), 0)
        old = store.load('2026-11')
        first = store.save('2026-11', draft(), old['revision'] if old else 0)
        changed = {**first, 'items': first['items'][1:]}
        store.save('2026-11', changed, first['revision'], True)
        self.assertTrue(list((store.ROOT / 'backups').glob('2026-11-r*.json')))
        self.assertTrue(store.load('2026-10'))

    def test_backup_restore_and_integrity(self):
        import documentation
        from PIL import Image
        image = io.BytesIO(); Image.new('RGB', (50, 30), 'red').save(image, 'PNG')
        import base64
        entry = documentation.save_image({'name': 'test.png', 'data': 'data:image/png;base64,' + base64.b64encode(image.getvalue()).decode()})
        current = store.load('2026-12')
        data = draft(12); data['items'][0]['documentation'] = [entry]
        original = store.save('2026-12', data, current['revision'] if current else 0)
        archive = store.backup()
        altered = {**original, 'items': []}
        store.save('2026-12', altered, original['revision'])
        result = store.restore(archive)
        self.assertEqual(result['status'], 'success')
        self.assertEqual(len(store.load('2026-12')['items']), len(original['items']))
        self.assertGreater(store.load('2026-12')['revision'], original['revision'])
        with zipfile.ZipFile(io.BytesIO(archive)) as source:
            output = io.BytesIO()
            with zipfile.ZipFile(output, 'w') as target:
                for name in source.namelist():
                    target.writestr(name, b'corrupt' if name.endswith('.jpg') else source.read(name))
        before = (store.ROOT / 'workspaces/2026-12.json').read_bytes()
        with self.assertRaises(ValueError): store.restore(output.getvalue())
        self.assertEqual((store.ROOT / 'workspaces/2026-12.json').read_bytes(), before)
        malicious = io.BytesIO()
        with zipfile.ZipFile(malicious, 'w') as bad: bad.writestr('../outside.txt', 'x')
        with self.assertRaises(ValueError): store.restore(malicious.getvalue())

    def test_renderer_does_not_block_http_or_docx(self):
        entered, release = threading.Event(), threading.Event()
        @report_export.serial_render
        def work():
            entered.set(); release.wait(5)
        thread = threading.Thread(target=work)
        thread.start(); self.assertTrue(entered.wait(2))
        try:
            self.assertTrue(json.loads(self.request('GET', '/api/health')[2])['renderer']['busy'])
            with self.assertRaises(report_export.RenderBusyError): report_export.render_report(draft()['items'])
            data = report_export.docx_bytes(draft()['items'])
            self.assertTrue(data.startswith(b'PK'))
            self.assertEqual(self.request('GET', '/api/workspaces')[0], 200)
        finally:
            release.set(); thread.join()

    def test_restore_failure_rollback_and_restart_journal(self):
        import base64
        archive = store.backup()
        before = {path: path.read_bytes() for path in (store.ROOT / 'workspaces').glob('*.json')}
        original_write = store.atomic_write
        writes = 0
        def fail_second_workspace(path, data):
            nonlocal writes
            if path.parent.name == 'workspaces':
                writes += 1
                if writes == 2: raise OSError('simulated disk failure')
            return original_write(path, data)
        with patch.object(store, 'atomic_write', side_effect=fail_second_workspace):
            with self.assertRaises(OSError): store.restore(archive)
        self.assertTrue(all(path.read_bytes() == data for path, data in before.items()))
        self.assertFalse((store.ROOT / '.restore-journal.json').exists())
        path = next(iter(before))
        store.atomic_write(store.ROOT / '.restore-journal.json', store._json_bytes({'originals': {str(path.relative_to(store.ROOT)).replace('\\', '/'): base64.b64encode(before[path]).decode()}}))
        path.write_text('interrupted restore', encoding='utf-8')
        self.assertTrue(store.recover_pending_restore())
        self.assertEqual(path.read_bytes(), before[path])

    def test_restore_repairs_missing_asset_and_corrupt_json(self):
        import documentation
        image_paths = list(documentation.DIRECTORY.glob('*.jpg'))
        self.assertTrue(image_paths)
        archive = store.backup()
        image = image_paths[0]; original = image.read_bytes(); image.unlink()
        store.restore(archive)
        self.assertEqual(image.read_bytes(), original)
        report = next((store.ROOT / 'workspaces').glob('*.json'))
        report.write_bytes(b'corrupt JSON')
        store.restore(archive)
        self.assertIsInstance(json.loads(report.read_bytes())['items'], list)

    def test_settings_conflicts_and_backups(self):
        old = store.load_settings()
        settings = store.settings({})
        settings['customPresets'] = [{'label': 'Test', 'rincian': 'Kerja', 'output': 'Hasil'}]
        saved = store.save_settings(settings, old['revision'] if old else 0)
        with self.assertRaises(store.ConflictError): store.save_settings(settings, saved['revision'] - 1)
        settings['customPresets'] = []
        store.save_settings(settings, saved['revision'])
        self.assertTrue(list((store.ROOT / 'backups').glob('settings-r*.json')))

    def test_pppk_profile_and_docx_label(self):
        import documentation
        import generator
        prof = store.profile({'status_pegawai': 'PPPK', 'nip': '199401012024211009'})
        self.assertEqual(prof['status_pegawai'], 'PPPK')
        with self.assertRaises(ValueError):
            store.profile({'status_pegawai': 'HONORER'})
        payload = draft(1)
        payload['pegawai'] = prof
        existing_img = list(documentation.DIRECTORY.glob('*.jpg'))
        self.assertTrue(existing_img)
        payload['items'][0]['documentation'] = [{'id': existing_img[0].stem, 'name': 'WhatsApp Image 2026-12-02.jpeg', 'width': 400, 'height': 300}]
        parsed = generator.build_docx_document(payload['items'], pegawai=payload['pegawai'])
        table_text = '\n'.join(cell.text for cell in parsed.tables[0].rows[1].cells)
        self.assertIn('NIPPPK', table_text)
        self.assertIn('199401012024211009', table_text)
        para_text = '\n'.join(p.text for p in parsed.paragraphs)
        expected_hari = payload['items'][0]['hari'].replace("Jum'at", 'Jumat')
        self.assertIn(f"Dokumentasi WFA {expected_hari}, {payload['items'][0]['tanggal']:02d} {generator.NAMA_BULAN[payload['items'][0]['bulan']]} {payload['items'][0]['tahun']}", para_text)
        self.assertNotIn('WhatsApp Image 2026-12-02.jpeg', para_text)

    def test_render_failure_cleanup_and_docx_fallback(self):
        data = draft(8)
        with patch.object(report_export, '_word_to_pdf', side_effect=RuntimeError('Word unavailable')):
            status, _, _ = self.request('POST', '/api/preview', data)
            self.assertEqual(status, 503)
            self.assertTrue(self.request('POST', '/api/export/docx', data)[2].startswith(b'PK'))
        self.assertFalse(report_export.health()['busy'])
        self.assertFalse(list(Path(report_export._ROOT.name).glob('*/report.docx')))

    def test_failed_export_preserves_versions(self):
        root = Path(SANDBOX.name) / 'export-fixture'; root.mkdir()
        cache = Path(SANDBOX.name) / 'cache'; cache.mkdir()
        docx, pdf = cache / 'new.docx', cache / 'new.pdf'
        docx.write_bytes(b'new docx'); pdf.write_bytes(b'new pdf')
        prior = root / 'previous'; prior.mkdir(); (prior / 'old.pdf').write_bytes(b'old pdf')
        prepared = {'docx': docx, 'pdf': pdf, 'individual': [], 'page_count': 2}
        original = report_export.shutil.copy2
        def fail_pdf(source, target):
            if Path(source).suffix == '.pdf': raise OSError('disk full')
            return original(source, target)
        with patch.object(report_export, 'render_report', return_value=prepared), patch.object(report_export.shutil, 'copy2', side_effect=fail_pdf):
            with self.assertRaises(OSError): report_export.save_report(draft()['items'], output_dir=root)
        self.assertEqual(list(root.iterdir()), [prior])
        self.assertEqual((prior / 'old.pdf').read_bytes(), b'old pdf')
        with patch.object(report_export, 'render_report', return_value=prepared):
            first = report_export.save_report(draft()['items'], output_dir=root)
            second = report_export.save_report(draft()['items'], output_dir=root)
        self.assertNotEqual(first['target_dir'], second['target_dir'])
        self.assertTrue((Path(first['target_dir']) / 'manifest.json').is_file())


if __name__ == '__main__':
    unittest.main(verbosity=2)
