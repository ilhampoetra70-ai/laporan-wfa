"""Run existing Word/PDF pixel comparisons against the actual frozen backend."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
build = json.loads((ROOT / '.build/last-portable-build.json').read_text())
source = Path(build['app'])
sandbox = Path(tempfile.mkdtemp(prefix='wfa-frozen-exports-'))
app = sandbox / 'Aplikasi uji'
manifest = json.loads((source / 'manifest.json').read_text())
for name, digest in manifest['files'].items():
    original = source / name
    assert hashlib.sha256(original.read_bytes()).hexdigest() == digest, name
    target = app / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(original, target)
with socket.socket() as listener:
    listener.bind(('127.0.0.1', 0))
    port = listener.getsockname()[1]
environment = {key: value for key, value in os.environ.items() if not key.startswith(('WFA_', 'PYTHON'))}
environment['PATH'] = os.pathsep.join([os.environ['SystemRoot'], str(Path(os.environ['SystemRoot']) / 'System32'), str(Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0')])
process = subprocess.Popen([str(app / 'Laporan WFA.exe'), '--serve-only', '--port', str(port)], cwd=sandbox, env=environment, creationflags=subprocess.CREATE_NO_WINDOW)
try:
    statefile = app / 'data/desktop-state.json'
    for _ in range(150):
        if statefile.exists():
            state = json.loads(statefile.read_text())
            if state.get('ready'):
                break
        if process.poll() is not None:
            raise RuntimeError('Frozen backend exited early')
        time.sleep(.1)
    else:
        raise RuntimeError('Frozen backend did not start')
    assert state['pid'] == process.pid, 'Only the owned test process may be terminated'
    review = sandbox / 'export-parity'
    test_environment = {**os.environ, 'WFA_URL': state['url'], 'WFA_REVIEW_DIR': str(review)}
    subprocess.run([sys.executable, str(ROOT / 'scripts/check-export-parity.py')], cwd=ROOT, env=test_environment, check=True, timeout=600)
    print('FROZEN_EXPORTS_OK ' + str(review), flush=True)
    (ROOT / '.impeccable/review/portable/frozen-exports-path.txt').write_text(str(review), encoding='utf-8')
finally:
    process.terminate()
    process.wait(timeout=15)
    print('ARTIFACTS ' + str(sandbox), flush=True)
