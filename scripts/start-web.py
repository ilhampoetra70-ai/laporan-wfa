"""Launcher with actionable dependency errors before importing application code."""
import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
missing = [name for module, name in [('docx', 'python-docx'), ('pypdfium2', 'pypdfium2'), ('PIL', 'Pillow')] if importlib.util.find_spec(module) is None]
if missing:
    print('Komponen Python belum tersedia: ' + ', '.join(missing))
    print('Jalankan dari folder aplikasi: python -m pip install -r requirements.txt')
    raise SystemExit(1)

try:
    import server
    server.run_server()
except (OSError, ValueError, RuntimeError, ImportError) as error:
    print('Aplikasi belum dapat dimulai: ' + str(error))
    raise SystemExit(1)
