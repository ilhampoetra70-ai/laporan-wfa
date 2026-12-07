"""Windows desktop entry point; resources are bundled, writable data stays beside EXE."""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener

from app_version import APP_NAME, APP_VERSION, format_version_label
import update_dialog

VERSION = APP_VERSION
TITLE = f'{APP_NAME} {format_version_label()}'
RESOURCE_ROOT = Path(__file__).resolve().parent
APP_HOME = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else RESOURCE_ROOT
LOG = logging.getLogger('wfa')
NETFX_EXE_CONFIG_XML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<configuration>\n'
    '  <runtime>\n'
    '    <loadFromRemoteSources enabled="true" />\n'
    '  </runtime>\n'
    '</configuration>\n'
)
_MOTW_SUFFIXES = ('.dll', '.pyd', '.exe', '.config')


def arguments():
    parser = argparse.ArgumentParser(description='Laporan WFA portable untuk Windows x64.')
    parser.add_argument('--serve-only', action='store_true', help='Jalankan backend tanpa jendela, untuk pemeriksaan.')
    parser.add_argument('--port', type=int, help='Port loopback; default disimpan per folder data.')
    parser.add_argument('--test-mode', action='store_true', help='Aktifkan opsi pemeriksaan desktop terisolasi.')
    parser.add_argument('--hidden', action='store_true')
    parser.add_argument('--cdp-port', type=int)
    result = parser.parse_args()
    if (result.hidden or result.cdp_port) and not result.test_mode:
        parser.error('--hidden dan --cdp-port hanya tersedia bersama --test-mode.')
    if result.cdp_port and not 1024 <= result.cdp_port <= 65535:
        parser.error('Port pemeriksaan harus 1024–65535.')
    return result


def prepare_paths():
    data = Path(os.environ.setdefault('WFA_DATA_DIR', str(APP_HOME / 'data'))).resolve()
    exports = Path(os.environ.setdefault('WFA_EXPORT_DIR', str(APP_HOME / 'exports'))).resolve()
    for path in (data, exports, data / 'logs'):
        path.mkdir(parents=True, exist_ok=True)
        # Check actual writes; a read-only portable folder must not silently redirect data.
        with tempfile.TemporaryFile(dir=path) as stream:
            stream.write(b'WFA')
    handler = RotatingFileHandler(data / 'logs' / 'desktop.log', maxBytes=2_000_000, backupCount=2, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s'))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    if sys.stdout is None:
        sys.stdout = open(data / 'logs' / 'console.log', 'a', encoding='utf-8', buffering=1)
    if sys.stderr is None:
        sys.stderr = sys.stdout
    return data, exports


def read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    from project_store import atomic_write
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8'))


def evergreen_version():
    import winreg
    suffix = r'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    for hive, prefix in [(winreg.HKEY_CURRENT_USER, 'SOFTWARE\\'), (winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\WOW6432Node\\'), (winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\')]:
        try:
            with winreg.OpenKey(hive, prefix + suffix) as key:
                value = str(winreg.QueryValueEx(key, 'pv')[0])
                if all(part.isdigit() for part in value.split('.')) and any(int(part) for part in value.split('.')):
                    return value
        except OSError:
            pass
    raise RuntimeError('WebView2 Evergreen belum tersedia. Pasang runtime dari https://developer.microsoft.com/microsoft-edge/webview2/ lalu buka aplikasi kembali. Data laporan tetap disimpan.')


def _win_long_path(path):
    raw = str(path)
    if os.name != 'nt':
        return raw
    resolved = os.path.abspath(raw)
    if resolved.startswith('\\\\?\\'):
        return resolved
    if resolved.startswith('\\\\'):
        return '\\\\?\\UNC\\' + resolved[2:]
    return '\\\\?\\' + resolved


def netfx_version():
    """Verify .NET Framework 4.6.2+ is installed on Windows before initializing pythonnet."""
    import winreg
    key_path = r'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full'
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
            release, _ = winreg.QueryValueEx(key, 'Release')
            release_int = int(release)
    except (OSError, ValueError, TypeError):
        release_int = 0
    if release_int < 394802:
        raise RuntimeError(
            'Microsoft .NET Framework 4.8 (minimal 4.6.2) belum terpasang di Windows ini. '
            'Unduh dan pasang .NET Framework 4.8 Runtime dari '
            'https://dotnet.microsoft.com/download/dotnet-framework/net48 lalu buka aplikasi kembali.'
        )
    return release_int


def ensure_exe_config(executable_path=None):
    """Ensure <exe>.config enables .NET loadFromRemoteSources beside the frozen EXE."""
    if os.name != 'nt':
        return None
    if executable_path is None:
        if not getattr(sys, 'frozen', False):
            return None
        exe = Path(sys.executable).resolve()
    else:
        exe = Path(executable_path).resolve()
    target = exe.parent / (exe.name + '.config')
    if target.is_file():
        return target
    try:
        target.write_text(NETFX_EXE_CONFIG_XML, encoding='utf-8')
        LOG.info('Created .NET runtime config: %s', target)
        return target
    except OSError:
        LOG.warning('Could not write .NET runtime config at %s', target)
        return None


def unblock_mark_of_the_web(*roots):
    """Strip Windows Mark-of-the-Web Zone.Identifier streams from runtime binaries."""
    if os.name != 'nt':
        return 0
    seen = set()
    removed = 0
    for root in roots:
        if root is None:
            continue
        try:
            resolved = Path(root).resolve()
        except OSError:
            continue
        key = os.path.normcase(str(resolved))
        if key in seen or not resolved.is_dir():
            continue
        seen.add(key)
        for current, _, files in os.walk(resolved):
            for name in files:
                if not name.lower().endswith(_MOTW_SUFFIXES):
                    continue
                ads = _win_long_path(os.path.join(current, name)) + ':Zone.Identifier'
                try:
                    os.remove(ads)
                    removed += 1
                except OSError:
                    pass
    if removed:
        LOG.info('Unblocked %d file(s) with Windows Mark of the Web', removed)
    return removed


def format_startup_error(error):
    text = str(error)
    markers = ('Python.Runtime.Loader', 'Python.Runtime.dll', 'clr_loader', 'Failed to create a .NET runtime')
    if any(marker in text for marker in markers):
        return (
            'Gagal memuat runtime .NET / Python Loader saat membuka aplikasi.\n\n'
            'Penyebab umum pada komputer baru:\n'
            '1. Berkas hasil unduhan masih diblokir Windows (Mark of the Web).\n'
            '   Pastikan berkas "Laporan WFA.exe.config" berada di folder yang sama dengan "Laporan WFA.exe", '
            'atau klik kanan berkas ZIP/EXE -> Properties -> centang Unblock lalu ekstrak ulang '
            '(atau jalankan di PowerShell: Get-ChildItem -Recurse | Unblock-File).\n'
            '2. Microsoft .NET Framework 4.8 belum terpasang atau bermasalah.\n\n'
            f'Detail teknis: {text}\n\n'
            'Periksa folder data/logs/desktop.log atau baca PORTABLE.md. Tidak ada data yang dipindahkan otomatis.'
        )
    return text + '\n\nPeriksa folder data/logs atau baca PORTABLE.md. Tidak ada data yang dipindahkan otomatis.'


class SingleInstance:
    """One desktop per data directory, including two copies pointing at the same data."""
    def __init__(self, data):
        self.data = data
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel.CreateMutexW.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        name = 'Local\\WFA-' + hashlib.sha256(os.path.normcase(str(data)).encode()).hexdigest()
        self.handle = self.kernel.CreateMutexW(None, False, name)
        self.existing = ctypes.get_last_error() == 183
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def focus_existing(self):
        user = ctypes.WinDLL('user32', use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user.SetForegroundWindow.argtypes = [wintypes.HWND]
        for _ in range(50):
            pid = read_json(self.data / 'desktop-state.json').get('pid')
            found = []
            @callback_type
            def visit(hwnd, _):
                owner = wintypes.DWORD()
                user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if owner.value == pid and user.IsWindowVisible(hwnd):
                    found.append(hwnd)
                    return False
                return True
            user.EnumWindows(visit, 0)
            if found:
                user.ShowWindow(found[0], 9)
                user.SetForegroundWindow(found[0])
                return
            time.sleep(.1)

    def close(self):
        self.kernel.CloseHandle(self.handle)


def run_backend(data, port):
    import server
    ready = threading.Event()
    state = {'server': None, 'error': None, 'url': None}
    def started(httpd, url):
        state.update(server=httpd, url=url)
        write_json(data / 'desktop-port.json', {'port': httpd.server_port})
        write_json(data / 'desktop-state.json', {'pid': os.getpid(), 'url': url, 'version': VERSION, 'ready': False})
        ready.set()
    def work():
        try:
            try:
                server.run_server(port, False, started)
            except RuntimeError as error:
                if 'Port ' not in str(error):
                    raise
                server.run_server(0, False, started)
        except Exception as error:
            state['error'] = error
            LOG.exception('Desktop backend failed')
            ready.set()
    thread = threading.Thread(target=work, name='wfa-local-server', daemon=True)
    thread.start()
    if not ready.wait(15):
        raise RuntimeError('Server lokal belum siap. Periksa folder data dan log aplikasi.')
    if state['error']:
        raise state['error']
    return state, thread


class NativeDownloads:
    """Save only application-generated downloads through the native file dialog."""
    def __init__(self, url):
        self._url = url
        self._window = None
        self._lock = threading.Lock()

    def save_download(self, filename, request):
        LOG.info('Native save requested: %s', filename)
        if not self._lock.acquire(blocking=False):
            return {'ok': False, 'error': 'Berkas lain sedang disimpan. Tunggu sampai selesai.'}
        temporary = None
        try:
            if not self._window or self._window.get_current_url() != self._url + '/':
                raise ValueError('Unduhan hanya tersedia dari halaman aplikasi lokal.')
            if not isinstance(filename, str) or not filename or len(filename) > 180 or any(c in filename for c in '/\\\x00\r\n') or filename in ('.', '..'):
                raise ValueError('Nama berkas unduhan tidak valid.')
            if not isinstance(request, dict):
                raise ValueError('Permintaan unduhan tidak valid.')
            endpoint = request.get('path')
            if endpoint not in (
                '/api/backup',
                '/api/export/docx', '/api/export/pdf', '/api/export/zip',
                '/api/lembur/export/docx', '/api/lembur/export/pdf', '/api/lembur/export/xlsx', '/api/lembur/export/zip',
                None,
            ):
                raise ValueError('Jenis unduhan tidak diizinkan.')
            if endpoint is None and not isinstance(request.get('json'), str):
                raise ValueError('Salinan pemulihan tidak valid.')
            import webview
            LOG.info('Opening native save dialog')
            chosen = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=filename)
            LOG.info('Native save dialog completed: selected=%s', bool(chosen))
            if not chosen:
                return {'ok': True, 'saved': False}
            destination = Path(chosen[0]).resolve()
            with tempfile.NamedTemporaryFile(dir=destination.parent, prefix='.wfa-download-', delete=False) as output:
                temporary = Path(output.name)
                if endpoint is None:
                    raw = request['json'].encode('utf-8')
                    if len(raw) > 15 * 1024 * 1024:
                        raise ValueError('Salinan pemulihan terlalu besar.')
                    output.write(raw)
                else:
                    body = None if endpoint == '/api/backup' else json.dumps(request.get('body')).encode('utf-8')
                    upstream = Request(self._url + endpoint, data=body, headers={'Content-Type': 'application/json'})
                    with build_opener(ProxyHandler({})).open(upstream, timeout=150) as response:
                        while block := response.read(1024 * 1024):
                            output.write(block)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, destination)
            return {'ok': True, 'saved': True, 'path': str(destination)}
        except HTTPError as error:
            try:
                detail = json.loads(error.read()).get('error', str(error))
            except (ValueError, OSError):
                detail = str(error)
            return {'ok': False, 'error': detail}
        except Exception as error:
            LOG.exception('Native download failed')
            return {'ok': False, 'error': str(error)}
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            self._lock.release()


def protect_close(window, downloads):
    # Closing is synchronous on the GUI thread; perform JS/HTTP work on a worker.
    state = {'approved': False, 'running': False}
    script = """(async () => {
      if (typeof appState === 'undefined' || !appState.ready) return { ok: true };
      const lemburBusy = (typeof lemburState !== 'undefined' && lemburState.exportBusy) || (typeof lemburPhotoBusy !== 'undefined' && lemburPhotoBusy);
      if (exportBusy || documentationBusy || parafBusy || lemburBusy) {
        showToast('Tunggu proses dokumen atau unggahan selesai sebelum menutup aplikasi.', 'info');
        return { ok: false };
      }
      const sessionOK = saveLastSession();
      const saved = await flushAllDiskChanges();
      const lemburSaved = (typeof lemburState !== 'undefined' && lemburState.ready) ? await flushLembur() : true;
      const pending = ($('modal-edit-dialog').open && editorChanged()) || profileChanged();
      if (!saved || !lemburSaved || (pending && !sessionOK)) {
        showToast('Perubahan belum aman. Simpan atau unduh salinan perubahan sebelum menutup aplikasi.', 'error', 16000);
        return { ok: false };
      }
      return { ok: true };
    })()"""
    def work():
        try:
            from report_export import health
            if health()['busy'] or downloads._lock.locked():
                window.evaluate_js("showToast('Tunggu pratinjau atau ekspor dokumen selesai sebelum menutup aplikasi.', 'info')")
                return
            if not window.events.loaded.is_set():
                state['approved'] = True
            else:
                done = threading.Event()
                result = []
                def received(value):
                    result.append(value)
                    done.set()
                window.evaluate_js(script, callback=received)
                if done.wait(40) and result and isinstance(result[0], dict) and result[0].get('ok') is True:
                    state['approved'] = True
            if state['approved']:
                window.destroy()
        except Exception:
            LOG.exception('Could not safely close desktop window')
        finally:
            state['running'] = False
    def closing():
        if state['approved']:
            return True
        if not state['running']:
            state['running'] = True
            threading.Thread(target=work, name='wfa-close', daemon=True).start()
        return False
    window.events.closing += closing

    def force_close():
        state['approved'] = True
        window.destroy()

    return force_close


def main():
    opts = arguments()
    if os.name != 'nt':
        raise RuntimeError('Paket desktop ini dibuat untuk Windows x64.')
    if opts.test_mode:
        os.environ.setdefault('WFA_DISABLE_ONBOARDING', '1')
    data, exports = prepare_paths()
    port = opts.port if opts.port is not None else read_json(data / 'desktop-port.json').get('port', 8765)
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError('Port aplikasi tidak valid.')
    if opts.serve_only:
        import server
        server.run_server(port or 8765, False, lambda httpd, url: write_json(data / 'desktop-state.json', {'pid': os.getpid(), 'url': url, 'ready': True, 'version': VERSION}))
        return
    instance = SingleInstance(data)
    backend = None
    try:
        if instance.existing:
            instance.focus_existing()
            return
        runtime = evergreen_version()
        netfx_version()
        ensure_exe_config()
        unblock_mark_of_the_web(APP_HOME, RESOURCE_ROOT)
        os.environ.setdefault('PYTHONNET_RUNTIME', 'netfx')
        import webview
        webview.settings['ALLOW_DOWNLOADS'] = True
        webview.settings['ALLOW_FILE_URLS'] = False
        webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True
        webview.settings['OPEN_DEVTOOLS_IN_DEBUG'] = False
        if opts.cdp_port:
            webview.settings['REMOTE_DEBUGGING_PORT'] = opts.cdp_port
        backend, thread = run_backend(data, port)
        downloads = NativeDownloads(backend['url'])
        window = webview.create_window(TITLE, backend['url'], width=1280, height=850, min_size=(800, 600), hidden=opts.hidden, text_select=True, js_api=downloads)
        downloads._window = window
        force_close = protect_close(window, downloads)
        update_dialog.get_controller().set_shutdown_callback(force_close)
        def loaded():
            write_json(data / 'desktop-state.json', {'pid': os.getpid(), 'url': backend['url'], 'ready': True, 'version': VERSION, 'renderer': webview.renderer, 'evergreen': runtime, 'data_dir': str(data), 'export_dir': str(exports), 'profile_dir': str(data / 'webview')})
        window.events.loaded += loaded
        webview.start(gui='edgechromium', private_mode=False, storage_path=str(data / 'webview'), debug=False,
                      localization={'windows.fileFilter.allFiles': 'Semua berkas'})
    finally:
        if backend and backend['server']:
            backend['server'].shutdown()
            thread.join(timeout=5)
        statefile = data / 'desktop-state.json'
        if read_json(statefile).get('pid') == os.getpid():
            statefile.unlink(missing_ok=True)
        instance.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        LOG.exception('Portable startup failed')
        message = format_startup_error(error)
        if '--test-mode' not in sys.argv and os.name == 'nt':
            ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)
        else:
            print(message, file=sys.stderr)
        raise SystemExit(1)
