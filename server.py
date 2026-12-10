"""Loopback-only WFA workspace server. Data and web assets have separate roots."""
from datetime import date
import json
import logging
import mimetypes
import os
from pathlib import Path
import re
import socket
import sys
import webbrowser
from http.server import ThreadingHTTPServer as BaseThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, unquote, parse_qs
import app_updater
import app_version
import documentation
import generator
import lembur_export
import lembur_store
import project_store as store
import report_export
import update_dialog

WEB = Path(__file__).parent / 'web'
EXPORT_ROOT = Path(os.environ.get('WFA_EXPORT_DIR', Path(__file__).parent / 'exports')).resolve()
STATIC = {p.name for p in WEB.iterdir() if p.is_file() and p.suffix in ('.html', '.css', '.js', '.png')}
LOG = logging.getLogger('wfa')


class ThreadingHTTPServer(BaseThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if os.name == 'nt':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class WFAAppServer(BaseHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')
        super().end_headers()

    def _safe_request(self):
        port = self.server.server_address[1]
        hosts = {f'localhost:{port}', f'127.0.0.1:{port}'}
        if port == 80:
            hosts.update(('localhost', '127.0.0.1'))
        if self.headers.get('Host', '').lower() not in hosts:
            self._send_json({'error': 'Host tidak diizinkan.'}, 403)
            return False
        origin = self.headers.get('Origin')
        if origin and origin.lower() not in {'http://' + host for host in hosts}:
            self._send_json({'error': 'Asal permintaan tidak diizinkan.'}, 403)
            return False
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            self._send_json({'error': 'Permintaan lintas situs tidak diizinkan.'}, 403)
            return False
        return True

    def _dispatch(self):
        if not self._safe_request():
            self.close_connection = True
            return
        try:
            parsed = urlsplit(self.path)
            path = unquote(parsed.path)
            if '\\' in path or '\x00' in path or '..' in path.split('/'):
                return self._send_json({'error': 'Jalur tidak diizinkan.'}, 403)
            if self.command == 'GET':
                return self._get(path, parse_qs(parsed.query))
            if self.command == 'OPTIONS':
                self.send_response(204)
                self.send_header('Allow', 'GET, POST, PUT, OPTIONS')
                self.end_headers()
                return
            is_binary = path in ('/api/restore', '/api/update/install-local')
            max_bytes = 250 * 1024 * 1024 if path == '/api/update/install-local' else store.MAX_BACKUP
            return self._write(path, self._body(binary=is_binary, max_bytes=max_bytes))
        except store.ConflictError as error:
            self._send_json({'error': str(error), 'code': 'revision_conflict'}, 409)
        except app_updater.UpdateError as error:
            self._send_json({'error': str(error), 'code': 'update_error'}, 400)
        except (ValueError, KeyError, TypeError, OverflowError) as error:
            self._send_json({'error': str(error) or 'Data permintaan tidak valid.'}, 400)
        except report_export.RenderBusyError as error:
            self._send_json({'error': str(error), 'code': 'renderer_busy'}, 503)
        except RuntimeError as error:
            self._send_json({'error': str(error), 'code': 'render_failed'}, 503)
        except ConnectionError:
            LOG.info('Klien menutup koneksi: %s %s', self.command, self.path)
        except OSError:
            LOG.exception('Berkas gagal: %s %s', self.command, self.path)
            self._send_json({'error': 'Berkas belum berhasil diproses. Periksa ruang disk dan izin folder; data lama tetap dipertahankan.'}, 503)
        except Exception:
            LOG.exception('Permintaan gagal: %s %s', self.command, self.path)
            self._send_json({'error': 'Proses gagal. Perubahan yang belum tersimpan tetap perlu diamankan. Periksa log aplikasi.'}, 500)

    do_GET = do_POST = do_PUT = do_OPTIONS = _dispatch

    def _body(self, binary=False, max_bytes=None):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as error:
            raise ValueError('Panjang permintaan tidak valid.') from error
        maximum = (max_bytes or store.MAX_BACKUP) if binary else 15 * 1024 * 1024
        if not 0 < length <= maximum or self.headers.get('Transfer-Encoding'):
            self.close_connection = True
            raise ValueError(f'Ukuran permintaan harus 1 sampai {maximum // 1024 // 1024} MB.')
        content_type = self.headers.get('Content-Type', '').split(';')[0].strip().lower()
        if content_type not in (('application/zip', 'application/x-zip-compressed', 'application/octet-stream') if binary else ('application/json',)):
            self.close_connection = True
            raise ValueError('Jenis isi permintaan tidak sesuai.')
        self.connection.settimeout(120 if binary else 30)
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError('Unggahan terputus. Kirim ulang berkas secara lengkap.')
        if binary:
            return raw
        try:
            value = json.loads(raw.decode('utf-8'))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise ValueError('Isi JSON tidak valid.') from error
        if not isinstance(value, dict):
            raise ValueError('Data permintaan harus berupa objek.')
        return value

    def _get(self, path, query):
        if path == '/api/health':
            return self._send_json({
                'app': 'wfa',
                'version': app_version.APP_VERSION,
                'version_label': app_version.format_version_label(),
                'data_dir': str(store.ROOT),
                'renderer': report_export.health(),
            })
        if path == '/api/update/status':
            return self._send_json(update_dialog.get_controller().get_state())
        if path == '/api/default-data':
            today = date.today()
            config = store.load_settings()
            pegawai = config['pegawai'] if config else generator.DEFAULT_PEGAWAI
            return self._send_json({'pegawai': pegawai, 'year': today.year, 'month': today.month, 'weekdays': [1, 4],
                                    'items': generator.generate_schedule_items(today.year, today.month, (1, 4), pegawai)})
        if path == '/api/lembur/default':
            today = date.today()
            year = int(query['year'][0]) if query.get('year') and query['year'][0].isdigit() else today.year
            month = int(query['month'][0]) if query.get('month') and query['month'][0].isdigit() else today.month
            config = store.load_settings()
            pegawai = config['pegawai'] if config else generator.DEFAULT_PEGAWAI
            lembur_defs = config.get('lemburDefaults') if config else None
            return self._send_json(lembur_store.default_lembur(year, month, pegawai, lembur_defaults=lembur_defs))
        if path == '/api/lembur/rules':
            return self._send_json(lembur_store.load_rules())
        if path == '/api/lembur/summary':
            today = date.today()
            year = int(query['year'][0]) if query.get('year') and query['year'][0].isdigit() else today.year
            return self._send_json(lembur_store.year_summary(year))
        if path == '/api/lembur/workspaces':
            return self._send_json({'items': lembur_store.list_periods()})
        if path.startswith('/api/lembur/workspaces/'):
            key = path.removeprefix('/api/lembur/workspaces/')
            data = lembur_store.load(key)
            return self._send_json(data if data else {'error': 'Periode lembur belum tersimpan.'}, 200 if data else 404)
        if path.startswith('/api/lembur/render/'):
            parts = path.split('/')
            asset = lembur_export.rendered_asset(parts[4], parts[5]) if len(parts) == 6 else None
            if asset is None:
                return self._send_json({'error': 'Pratinjau lembur sudah kedaluwarsa. Buka ulang pratinjau.'}, 404)
            return self._serve_file(asset)
        if path == '/api/workspaces':
            return self._send_json({'items': store.list_workspaces()})
        if path.startswith('/api/workspaces/'):
            key = path.removeprefix('/api/workspaces/')
            data = store.load(key)
            return self._send_json(data if data else {'error': 'Periode belum tersimpan.'}, 200 if data else 404)
        if path == '/api/settings':
            payload = store.load_settings() or {'revision': 0, 'onboardingCompleted': False}
            payload['needsOnboarding'] = store.needs_onboarding()
            payload['onboardingDisabled'] = store.onboarding_disabled()
            return self._send_json(payload)
        if path == '/api/backup':
            return self._send_download(store.backup(), 'application/zip', f'CADANGAN_WFA_{date.today().isoformat()}.zip')
        if path == '/api/recovery':
            key = query.get('period', [''])[0]
            store.period_parts(key)
            entries = []
            with store.LOCK:
                for snapshot in sorted((store.ROOT / 'backups').glob(key + '-r*.json'), reverse=True):
                    data = store.read_json(snapshot)
                    entries.append({'name': snapshot.name, 'updatedAt': data.get('updatedAt', ''), 'count': len(data.get('items', [])), 'revision': data.get('revision', 0)})
            return self._send_json({'items': entries})
        if path.startswith('/api/documentation/') or path.startswith('/api/paraf/') or path.startswith('/api/logo/'):
            is_png = path.startswith('/api/paraf/') or path.startswith('/api/logo/')
            name = path.rsplit('/', 1)[-1]
            if not re.fullmatch(r'[a-f0-9]{64}\.' + ('png' if is_png else 'jpg'), name):
                raise ValueError('Referensi gambar tidak valid.')
            return self._serve_file(documentation.DIRECTORY / name)
        if path.startswith('/api/render/'):
            parts = path.split('/')
            asset = report_export.rendered_asset(parts[3], parts[4]) if len(parts) == 5 else None
            if asset is None:
                return self._send_json({'error': 'Pratinjau sudah kedaluwarsa. Buka ulang pratinjau.'}, 404)
            return self._serve_file(asset)
        name = 'index.html' if path == '/' else path.lstrip('/')
        if name in STATIC:
            target = (WEB / name).resolve()
            if target.is_relative_to(WEB.resolve()):
                return self._serve_file(target)
        if path == '/radar_pemilu.png':
            return self._serve_file(Path(__file__).parent / 'radar pemilu.png')
        self._send_json({'error': 'Halaman atau berkas tidak ditemukan.'}, 404)

    def _write(self, path, data):
        if path == '/api/migrate':
            clean = store.workspace(data.get('workspace'))
            key = store.period(clean['year'], clean['month'])
            import hashlib
            raw = store._json_bytes(data)
            snapshot = store.ROOT / 'backups' / ('migrasi-browser-' + hashlib.sha256(raw).hexdigest()[:24] + '.json')
            with store.LOCK:
                if not snapshot.exists():
                    store.atomic_write(snapshot, raw)
                existing = store.load(key)
                result = existing or store.save(key, clean, 0)
                return self._send_json({'workspace': result, 'already_exists': existing is not None, 'recovery': str(snapshot)})
        if path == '/api/settings':
            return self._send_json(store.save_settings(data, data.get('revision')))
        if path == '/api/onboarding/complete':
            return self._send_json(self._complete_onboarding(data))
        if path.startswith('/api/workspaces/'):
            key = path.removeprefix('/api/workspaces/')
            if key.endswith('/recover'):
                key = key.removesuffix('/recover')
                store.period_parts(key)
                name = data.get('snapshot', '')
                if not isinstance(name, str) or not re.fullmatch(re.escape(key) + r'-r\d+-\d{8}-\d{6}-\d{6}\.json', name):
                    raise ValueError('Salinan pemulihan tidak valid.')
                restored = store.read_json(store.ROOT / 'backups' / name)
                if restored is None:
                    raise ValueError('Salinan pemulihan tidak ditemukan.')
                return self._send_json(store.save(key, restored, data.get('revision'), True))
            return self._send_json(store.save(key, data, data.get('revision'), data.get('checkpoint') is True))
        if path == '/api/restore':
            return self._send_json(store.restore(data))
        if path == '/api/update/settings':
            return self._send_json(update_dialog.get_controller().update_settings(data))
        if path == '/api/update/check':
            return self._send_json(
                update_dialog.get_controller().start_check(
                    background=bool(data.get('background')),
                    sync=bool(data.get('sync')),
                )
            )
        if path == '/api/update/install':
            return self._send_json(update_dialog.get_controller().start_install(sync=bool(data.get('sync'))))
        if path == '/api/update/install-local':
            filename = unquote(self.headers.get('X-Update-Filename', 'local-update.zip'))
            expected_sha = self.headers.get('X-Update-Sha256') or None
            return self._send_json(
                update_dialog.get_controller().install_from_local_zip(
                    data, filename=filename, expected_sha256=expected_sha
                )
            )
        if path == '/api/update/receipt/ack':
            return self._send_json(update_dialog.get_controller().acknowledge_receipt())
        if path == '/api/reset-data':
            if data.get('confirmation') != 'KONFIRMASI':
                raise ValueError('Ketik KONFIRMASI dengan huruf kapital untuk melanjutkan reset.')
            return self._send_json(store.reset_data(data.get('scope')))
        if path in ('/api/documentation', '/api/paraf', '/api/logo'):
            return self._send_json(documentation.save_image(data, paraf=path == '/api/paraf', logo=path == '/api/logo'))
        if path == '/api/generate-schedule':
            year, month = data.get('year'), data.get('month')
            store.period(year, month)
            days = store.weekdays(data.get('weekdays'))
            pegawai = store.profile(data.get('pegawai', {}))
            return self._send_json({'year': year, 'month': month, 'weekdays': days,
                                    'items': generator.generate_schedule_items(year, month, days, pegawai)})
        if path in ('/api/preview', '/api/export/docx', '/api/export/pdf', '/api/export/zip', '/api/save-local'):
            clean = store.report(data)
            items, pegawai = clean['items'], clean['pegawai']
            month, year = generator.NAMA_BULAN[clean['month']], clean['year']
            if path == '/api/preview':
                return self._send_json(report_export.preview_report(items, pegawai))
            if path == '/api/save-local':
                target = Path(data.get('output_dir') or EXPORT_ROOT).resolve()
                if not target.is_relative_to(EXPORT_ROOT):
                    raise ValueError('Tujuan ekspor harus berada di folder ekspor aplikasi.')
                result = report_export.save_report(items, pegawai, target)
                if data.get('open_folder') is True:
                    try:
                        os.startfile(result['target_dir'])
                    except OSError:
                        pass
                return self._send_json({'status': 'success', 'message': f"Seluruh dokumen tersimpan sebagai versi baru: {result['target_dir']}", 'result': result})
            if path == '/api/export/zip':
                return self._send_download(report_export.archive_report(items, pegawai), 'application/zip', f'LAPORAN_WFA_{month.upper()}_{year}.zip')
            if path == '/api/export/docx':
                return self._send_download(report_export.docx_bytes(items, pegawai), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', f'LENGKAP {month.upper()} {year}.docx')
            report = report_export.render_report(items, pegawai)
            return self._send_download(report['pdf'].read_bytes(), 'application/pdf', f'{month.upper()} {year} LENGKAP.pdf')
        if path == '/api/lembur/rules':
            return self._send_json(lembur_store.save_rules(data))
        if path.startswith('/api/lembur/workspaces/'):
            key = path.removeprefix('/api/lembur/workspaces/')
            return self._send_json(lembur_store.save(key, data, data.get('revision'), data.get('checkpoint') is True))
        if path in ('/api/lembur/preview', '/api/lembur/export/docx', '/api/lembur/export/pdf', '/api/lembur/export/xlsx', '/api/lembur/export/zip', '/api/lembur/save-local'):
            payload = data.get('data') if isinstance(data.get('data'), dict) else data
            clean = lembur_store.validate_lembur(payload)
            month, year = generator.NAMA_BULAN[clean['month']].upper(), clean['year']
            doc_type = data.get('doc_type', 'laporan')
            if path == '/api/lembur/preview':
                return self._send_json(lembur_export.preview_lembur(clean, doc_type))
            if path == '/api/lembur/export/xlsx':
                return self._send_download(lembur_export.xlsx_bytes(clean), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', f'SPKL & DAFTAR HADIR LEMBUR {month} {year}.xlsx')
            if path == '/api/lembur/export/zip':
                return self._send_download(lembur_export.archive_lembur(clean), 'application/zip', f'DOKUMEN_LEMBUR_{month}_{year}.zip')
            if path == '/api/lembur/save-local':
                target = Path(data.get('output_dir') or EXPORT_ROOT).resolve()
                if not target.is_relative_to(EXPORT_ROOT):
                    raise ValueError('Tujuan ekspor harus berada di folder ekspor aplikasi.')
                result = lembur_export.save_lembur(clean, target)
                if data.get('open_folder') is True:
                    try:
                        os.startfile(result['target_dir'])
                    except OSError:
                        pass
                return self._send_json({'status': 'success', 'message': f"Dokumen lembur tersimpan: {result['target_dir']}", 'result': result})
            prefix = 'LAPORAN PELAKSANAAN LEMBUR' if doc_type == 'laporan' else 'SPKL & DAFTAR HADIR LEMBUR'
            if path == '/api/lembur/export/docx':
                return self._send_download(lembur_export.docx_bytes(clean, doc_type), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', f'{prefix} {month} {year}.docx')
            rendered = lembur_export.render_lembur(clean, doc_type)
            return self._send_download(rendered['pdf'].read_bytes(), 'application/pdf', f'{prefix} {month} {year}.pdf')
        self._send_json({'error': 'Endpoint API tidak ditemukan.'}, 404)

    def _complete_onboarding(self, data):
        with store.LOCK:
            existing_cfg = store.load_settings() or {}
            revision = existing_cfg.get('revision', 0)
            base_settings = {
                'pegawai': existing_cfg.get('pegawai') or dict(generator.DEFAULT_PEGAWAI),
                'customPresets': existing_cfg.get('customPresets', []),
                'rencanaPresets': existing_cfg.get('rencanaPresets', []),
                'autofill': existing_cfg.get('autofill', {'version': 1, 'items': [], 'blocked': []}),
                'lemburDefaults': existing_cfg.get('lemburDefaults', {}),
                'onboardingCompleted': True,
            }
            if data.get('skip') is True:
                saved_settings = store.save_settings(base_settings, revision)
                return {'settings': saved_settings, 'workspace': None, 'skipped': True}

            pegawai = store.profile(data.get('pegawai') if data.get('pegawai') is not None else base_settings['pegawai'])
            lembur_defs = store.lembur_defaults(
                data.get('lemburDefaults') if data.get('lemburDefaults') is not None else base_settings['lemburDefaults']
            )
            base_settings['pegawai'] = pegawai
            base_settings['lemburDefaults'] = lembur_defs
            saved_settings = store.save_settings(base_settings, revision)

            today = date.today()
            year = data.get('year', today.year)
            month = data.get('month', today.month)
            key = store.period(year, month)
            days = store.weekdays(data.get('weekdays', [1, 4]))

            existing_ws = store.load(key)
            if existing_ws is None or all(
                not item.get('rincian_kerja', '').strip() and not item.get('output', '').strip()
                for item in existing_ws.get('items', [])
            ):
                items = generator.generate_schedule_items(year, month, days, pegawai)
                ws_payload = {
                    'version': 1,
                    'year': year,
                    'month': month,
                    'weekdays': days,
                    'items': items,
                    'pegawai': pegawai,
                }
                saved_ws = store.save(key, ws_payload, existing_ws['revision'] if existing_ws else 0)
            else:
                updated_ws = dict(existing_ws)
                updated_ws['pegawai'] = pegawai
                saved_ws = store.save(key, updated_ws, existing_ws['revision'], checkpoint=True)

            # Sync any untouched placeholder workspaces created during startup before onboarding completed.
            default_name = generator.DEFAULT_PEGAWAI['nama']
            for meta in store.list_workspaces():
                period_key = meta.get('period')
                if not period_key or period_key == key:
                    continue
                other_ws = store.load(period_key)
                if other_ws and other_ws.get('pegawai', {}).get('nama') == default_name:
                    patched_ws = dict(other_ws)
                    patched_ws['pegawai'] = pegawai
                    store.save(period_key, patched_ws, other_ws['revision'])

            # Sync any placeholder Dokumen Lembur workspaces that still hold default profile values.
            for lmeta in lembur_store.list_periods():
                lkey = lmeta.get('period')
                if not lkey:
                    continue
                lws = lembur_store.load(lkey)
                if lws and lws.get('header', {}).get('nama_pelaksana') == default_name:
                    fresh_lws = lembur_store.default_lembur(lws['year'], lws['month'], pegawai, lembur_defs)
                    patched_lws = dict(lws)
                    patched_lws['header'] = fresh_lws['header']
                    lembur_store.save(lkey, patched_lws, lws['revision'])

            return {'settings': saved_settings, 'workspace': saved_ws, 'skipped': False}

    def _send_download(self, data, content_type, filename):
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except ConnectionError:
            LOG.info('Klien menutup unduhan: %s', self.path)

    def _serve_file(self, path):
        path = Path(path)
        if not path.is_file():
            return self._send_json({'error': 'Berkas tidak ditemukan.'}, 404)
        data = path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(str(path))[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass

    def log_message(self, format, *args):
        LOG.info('%s %s', self.address_string(), format % args)


def run_server(port=8080, open_browser=True, on_started=None):
    store.ROOT.mkdir(parents=True, exist_ok=True)
    logs = store.ROOT / 'logs'
    logs.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=[logging.FileHandler(logs / 'server.log', encoding='utf-8')])
    if not 0 <= port <= 65535 or (port == 0 and on_started is None):
        raise ValueError('Port harus berada di antara 1 dan 65535.')
    url = f'http://localhost:{port}'
    def open_existing():
        from urllib.request import urlopen
        try:
            with urlopen(url + '/api/health', timeout=2) as response:
                existing = json.load(response)
            if existing.get('app') == 'wfa' and existing.get('data_dir') == str(store.ROOT):
                print(f'Aplikasi sudah berjalan: {url}')
                if open_browser:
                    webbrowser.open(url)
                return True
        except (OSError, ValueError):
            pass
        return False
    if port and on_started is None and open_existing():
        return
    try:
        httpd = ThreadingHTTPServer(('127.0.0.1', port), WFAAppServer)
    except OSError:
        if on_started is None and open_existing():
            return
        raise RuntimeError(f'Port {port} dipakai proses lain. Tutup proses tersebut atau jalankan dengan port lain secara eksplisit.')
    lockfile = open(store.ROOT / '.server.lock', 'a+b')
    try:
        lockfile.seek(0); lockfile.write(b'1'); lockfile.flush(); lockfile.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(lockfile.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        lockfile.close(); httpd.server_close()
        raise RuntimeError('Folder data ini sudah dipakai aplikasi WFA lain. Gunakan jendela aplikasi yang sudah berjalan.') from error
    try:
        store.recover_pending_restore()
        url = f'http://127.0.0.1:{httpd.server_port}' if on_started else url
        if on_started:
            on_started(httpd, url)
        else:
            update_dialog.get_controller().set_shutdown_callback(httpd.shutdown)
        print(f'Laporan WFA: {url}\nData lokal: {store.ROOT}\nCtrl+C untuk menghentikan server.')
        if open_browser:
            webbrowser.open(url)
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        lockfile.close()


if __name__ == '__main__':
    try:
        run_server(next((int(arg) for arg in sys.argv[1:] if arg.isdigit()), 8080), '--no-browser' not in sys.argv)
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        print(f'Aplikasi belum dapat dimulai: {error}', file=sys.stderr)
        sys.exit(1)
