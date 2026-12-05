"""Real Word/PDF acceptance suite; owns an isolated server, data root and artifacts."""
import json
import logging
import os
from pathlib import Path
import runpy
import sys
import tempfile
import threading
import hashlib

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
OUTPUT = Path(tempfile.mkdtemp(prefix='wfa-export-acceptance-'))
os.environ.update(WFA_DATA_DIR=str(OUTPUT / 'data'), WFA_DOCUMENTATION_DIR=str(OUTPUT / 'data/documentation'), WFA_EXPORT_DIR=str(OUTPUT / 'exports'), WFA_REVIEW_DIR=str(OUTPUT / 'artifacts'))
import server

logging.basicConfig(filename=OUTPUT / 'server.log', level=logging.INFO, encoding='utf-8')
httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.WFAAppServer)
os.environ['WFA_URL'] = f'http://127.0.0.1:{httpd.server_port}'
threading.Thread(target=httpd.serve_forever, daemon=True).start()
print('ARTIFACTS', OUTPUT, flush=True)
try:
    runpy.run_path(str(PROJECT / 'scripts/check-export-parity.py'), run_name='__main__')
    from urllib.request import urlopen, Request
    payload = json.load(urlopen(os.environ['WFA_URL'] + '/api/default-data'))
    payload['items'] = payload['items'][:2]
    directories = []
    for _ in range(2):
        request = Request(os.environ['WFA_URL'] + '/api/save-local', data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json'})
        result = json.load(urlopen(request, timeout=120))['result']
        directory = Path(result['target_dir']); directories.append(directory)
        manifest = json.loads((directory / 'manifest.json').read_text())
        assert len(manifest['files']) == 6
        assert all(hashlib.sha256((directory / name).read_bytes()).hexdigest() == digest for name, digest in manifest['files'].items())
    assert directories[0] != directories[1] and all(path.is_dir() for path in directories)
    assert not list((OUTPUT / 'exports').glob('.pending-*'))
    print('PASS: two complete local export versions and all file checksums', flush=True)
    print('PASS: real Word, PDF, preview pixels, overflow, images, paraf and individual ZIP pages', flush=True)
finally:
    httpd.shutdown(); httpd.server_close()
