"""Actual subprocess restarts and per-data-directory single-instance behavior."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
temporary = tempfile.TemporaryDirectory(prefix='wfa-launcher-check-')
environment = {**os.environ, 'WFA_DATA_DIR': str(Path(temporary.name) / 'data')}
environment.pop('WFA_DOCUMENTATION_DIR', None)
def free_port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0)); return listener.getsockname()[1]
port, alternate = free_port(), free_port()
def start(selected):
    return subprocess.Popen([sys.executable, '-u', 'server.py', str(selected), '--no-browser'], cwd=ROOT, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
def wait_ready():
    for _ in range(100):
        try:
            with urlopen(f'http://127.0.0.1:{port}/api/health', timeout=.3) as response: return json.load(response)
        except OSError: time.sleep(.1)
    raise AssertionError('Server did not start')
def stop(process):
    process.terminate(); process.wait(timeout=10)
process = start(port)
try:
    assert wait_ready()['app'] == 'wfa'
    repeated = start(port); output = repeated.communicate(timeout=10)[0].decode(errors='replace')
    assert repeated.returncode == 0 and 'sudah berjalan' in output
    other = start(alternate); output = other.communicate(timeout=10)[0].decode(errors='replace')
    assert other.returncode == 1 and 'sudah dipakai' in output
    base = f'http://127.0.0.1:{port}'
    data = json.load(urlopen(base + '/api/default-data'))
    data['items'][0]['output'] = 'Persisted across a real process restart'
    key = f"{data['year']}-{data['month']:02d}"
    payload = json.dumps({**data, 'revision': 0}).encode()
    with urlopen(Request(base + '/api/workspaces/' + key, data=payload, headers={'Content-Type': 'application/json'}, method='PUT')) as response:
        assert json.load(response)['revision'] == 1
    stop(process); process = start(port); wait_ready()
    with urlopen(base + '/api/workspaces/' + key) as response:
        assert json.load(response)['items'][0]['output'] == data['items'][0]['output']
    print('PASS: same-port reuse, other-port lock, real server restart, saved report persistence')
finally:
    stop(process)
    temporary.cleanup()
