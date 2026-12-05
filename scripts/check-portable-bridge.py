"""Native download boundaries and interrupted responses; no user data or dialogs."""
import io
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from portable import NativeDownloads
from server import WFAAppServer


class DownloadChecks(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory(prefix='wfa-native-download-')
        self.addCleanup(self.root.cleanup)
        self.target = Path(self.root.name) / 'salinan ü.json'
        self.target.write_bytes(b'previous version')
        self.api = NativeDownloads('http://127.0.0.1:12345')
        self.api._window = Mock()
        self.api._window.get_current_url.return_value = self.api._url + '/'
        self.api._window.create_file_dialog.return_value = (str(self.target),)
        self.fake = patch.dict(sys.modules, {'webview': types.SimpleNamespace(FileDialog=types.SimpleNamespace(SAVE=30))})
        self.fake.start()
        self.addCleanup(self.fake.stop)

    def test_json_native_save_and_cancel(self):
        result = self.api.save_download('salinan.json', {'json': '{"kegiatan":"ü"}'})
        self.assertTrue(result['saved'])
        self.assertEqual(self.target.read_text(encoding='utf-8'), '{"kegiatan":"ü"}')
        self.api._window.create_file_dialog.return_value = None
        self.assertEqual(self.api.save_download('salinan.json', {'json': '{}'}), {'ok': True, 'saved': False})
        self.assertFalse(self.api._lock.locked())

    def test_restricted_origin_endpoint_and_filename(self):
        for name, request in [('../file', {'json': '{}'}), ('', {'json': '{}'}), ('backup.zip', {'path': '/api/restore'}), ('backup.zip', {'path': 'https://example.org/'})]:
            self.assertFalse(self.api.save_download(name, request)['ok'])
        self.api._window.get_current_url.return_value = 'https://example.org/'
        self.assertFalse(self.api.save_download('copy.json', {'json': '{}'})['ok'])
        self.api._window.create_file_dialog.assert_not_called()
        self.assertEqual(self.target.read_bytes(), b'previous version')

    def test_http_failure_preserves_destination_and_removes_temporary(self):
        error = HTTPError(self.api._url, 503, 'Busy', {}, io.BytesIO(b'{"error":"Word belum siap"}'))
        with patch('portable.build_opener') as opener:
            opener.return_value.open.side_effect = error
            result = self.api.save_download('report.pdf', {'path': '/api/export/pdf', 'body': {}})
        self.assertEqual(result, {'ok': False, 'error': 'Word belum siap'})
        self.assertEqual(self.target.read_bytes(), b'previous version')
        self.assertEqual(list(Path(self.root.name).glob('.wfa-download-*')), [])
        self.assertFalse(self.api._lock.locked())

    def test_lembur_exports_are_permitted_for_native_save(self):
        for endpoint, payload_bytes in [
            ('/api/lembur/export/docx', b'PK-docx-sample'),
            ('/api/lembur/export/xlsx', b'PK-xlsx-sample'),
            ('/api/lembur/export/pdf', b'%PDF-1.7-sample'),
            ('/api/lembur/export/zip', b'PK-zip-sample'),
        ]:
            stream = io.BytesIO(payload_bytes)
            stream.__enter__ = lambda s=stream: s
            stream.__exit__ = lambda *args: False
            with patch('portable.build_opener') as opener:
                opener.return_value.open.return_value = stream
                result = self.api.save_download('dokumen.out', {'path': endpoint, 'body': {'data': {}}})
            self.assertEqual(result['ok'], True)
            self.assertEqual(result['saved'], True)
            self.assertEqual(self.target.read_bytes(), payload_bytes)

    def test_only_one_native_save_at_once(self):
        self.api._lock.acquire()
        try:
            self.assertFalse(self.api.save_download('copy.json', {'json': '{}'})['ok'])
            self.api._window.create_file_dialog.assert_not_called()
        finally:
            self.api._lock.release()

    def test_aborted_json_headers_and_body_are_tolerated(self):
        for phase in ('end_headers', 'write'):
            handler = object.__new__(WFAAppServer)
            handler.send_response = Mock()
            handler.send_header = Mock()
            handler.end_headers = Mock()
            handler.wfile = Mock()
            (handler.end_headers if phase == 'end_headers' else handler.wfile.write).side_effect = ConnectionAbortedError(10053, 'Client closed')
            handler._send_json({'ok': True})


if __name__ == '__main__':
    unittest.main(verbosity=2)
