"""Validated local workspaces, optimistic revisions, and recoverable project backups."""
import calendar
import base64
from datetime import date, datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import zipfile

import generator

ROOT = Path(os.environ.get('WFA_DATA_DIR', Path(__file__).parent / 'data')).resolve()
LOCK = threading.RLock()
MAX_BACKUP = 128 * 1024 * 1024
FIELDS = ('rencana_kerja', 'rincian_kerja', 'output')


class ConflictError(ValueError):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def text(value, label, limit=100000):
    if not isinstance(value, str) or len(value) > limit or '\x00' in value:
        raise ValueError(f'{label} harus berupa teks maksimal {limit} karakter.')
    return value


def period(year, month):
    if type(year) is not int or not 2024 <= year <= 2035 or type(month) is not int or not 1 <= month <= 12:
        raise ValueError('Pilih bulan 1–12 dan tahun 2024–2035.')
    return f'{year:04d}-{month:02d}'


def period_parts(key):
    if not isinstance(key, str) or not re.fullmatch(r'\d{4}-\d{2}', key):
        raise ValueError('Identitas periode tidak valid.')
    year, month = map(int, key.split('-'))
    period(year, month)
    return year, month


def weekdays(value):
    if not isinstance(value, list) or not value or any(type(x) is not int or not 0 <= x <= 6 for x in value):
        raise ValueError('Pilih minimal satu hari WFA yang valid.')
    if len(value) != len(set(value)):
        raise ValueError('Pilihan hari WFA tidak boleh berulang.')
    return sorted(value)


def profile(value):
    if not isinstance(value, dict):
        raise ValueError('Profil pegawai tidak valid.')
    result = dict(generator.DEFAULT_PEGAWAI)
    for key in (*result, 'paraf_id'):
        if key in value:
            result[key] = text(value[key], f'Profil {key}', 100000 if key == 'rencana_default' else 2000)
    status_peg = str(result.get('status_pegawai') or 'PNS').strip().upper()
    if status_peg not in ('PNS', 'PPPK'):
        raise ValueError('Status kepegawaian harus PNS atau PPPK.')
    result['status_pegawai'] = status_peg
    if result.get('paraf_id') and not re.fullmatch(r'[a-f0-9]{64}', result['paraf_id']):
        raise ValueError('Identitas paraf tidak valid.')
    for key in ('link_dok',):
        if result.get(key) and not re.match(r'^https?://[^\s]+$', result[key]):
            raise ValueError('Tautan dokumentasi harus memakai http:// atau https://.')
    return result


def workspace(value, *, key=None):
    if not isinstance(value, dict):
        raise ValueError('Data laporan harus berupa objek.')
    year, month = value.get('year'), value.get('month')
    actual_key = period(year, month)
    if key is not None and key != actual_key:
        raise ValueError('Periode isi laporan berbeda dari periode tujuan.')
    days = weekdays(value.get('weekdays', [1, 4]))
    raw_items = value.get('items')
    if not isinstance(raw_items, list) or len(raw_items) > 31:
        raise ValueError('Daftar kegiatan harus berisi maksimal 31 tanggal.')
    items, seen = [], set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            raise ValueError('Data kegiatan tidak valid.')
        day = raw.get('tanggal')
        if type(day) is not int or not 1 <= day <= calendar.monthrange(year, month)[1]:
            raise ValueError('Tanggal kegiatan tidak valid untuk bulan ini.')
        if raw.get('bulan') != month or raw.get('tahun') != year or day in seen:
            raise ValueError('Tanggal kegiatan ganda atau berada di luar periode laporan.')
        seen.add(day)
        item = {'tanggal': day, 'bulan': month, 'tahun': year, 'hari': generator.NAMA_HARI[date(year, month, day).weekday()]}
        for field in FIELDS:
            item[field] = text(raw.get(field), field)
        item['link_dok'] = text(raw.get('link_dok', ''), 'Tautan kegiatan', 2000)
        if item['link_dok'] and not re.match(r'^https?://[^\s]+$', item['link_dok']):
            raise ValueError('Tautan kegiatan harus memakai http:// atau https://.')
        entries = raw.get('documentation', [])
        if not isinstance(entries, list) or len(entries) > 5:
            raise ValueError('Maksimal 5 gambar dokumentasi per kegiatan.')
        item['documentation'] = []
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get('id'), str) or not re.fullmatch(r'[a-f0-9]{64}', entry['id']):
                raise ValueError('Referensi gambar dokumentasi tidak valid.')
            width, height = entry.get('width'), entry.get('height')
            if type(width) is not int or type(height) is not int or min(width, height) <= 0 or width * height > 40000000:
                raise ValueError('Ukuran gambar dokumentasi tidak valid.')
            item['documentation'].append({'id': entry['id'], 'name': text(entry.get('name', 'Dokumentasi'), 'Nama gambar', 180), 'width': width, 'height': height})
        templates = raw.get('templates', {})
        if not isinstance(templates, dict) or any(k not in FIELDS for k in templates):
            raise ValueError('Template kegiatan tidak valid.')
        if templates:
            item['templates'] = {k: text(v, 'Teks template') for k, v in templates.items()}
        items.append(item)
    items.sort(key=lambda x: x['tanggal'])
    return {'version': 1, 'year': year, 'month': month, 'weekdays': days, 'items': items,
            'pegawai': profile(value.get('pegawai', {})), 'lastResetId': text(value.get('lastResetId') or '', 'Identitas reset', 100) or None}


def report(value):
    if not isinstance(value, dict) or not isinstance(value.get('items'), list) or not value['items'] or not isinstance(value['items'][0], dict):
        raise ValueError('Daftar laporan kosong atau tidak valid.')
    first = value['items'][0]
    return workspace({**value, 'year': first.get('tahun'), 'month': first.get('bulan')})


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.pending-', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f'Berkas {path.name} tidak dapat dibaca. Pulihkan cadangan; data tidak diganti otomatis.') from error


def load(key):
    period_parts(key)
    with LOCK:
        data = read_json(ROOT / 'workspaces' / f'{key}.json')
        if data is not None:
            workspace(data, key=key)
        return data


def list_workspaces():
    with LOCK:
        result = []
        for path in sorted((ROOT / 'workspaces').glob('*.json'), reverse=True):
            data = load(path.stem)
            result.append({'period': path.stem, 'revision': data['revision'], 'updatedAt': data['updatedAt'],
                           'count': len(data['items']), 'complete': sum(all(i[f].strip() for f in FIELDS) for i in data['items'])})
        return result


def save(key, value, expected_revision, checkpoint=False):
    clean = workspace(value, key=key)
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError('Nomor revisi laporan tidak valid.')
    with LOCK:
        old = load(key)
        revision = old['revision'] if old else 0
        if revision != expected_revision:
            raise ConflictError('Laporan sudah berubah di tab lain. Perubahan Anda tetap tersedia; muat versi terbaru atau simpan salinan pemulihan.')
        if old and checkpoint:
            snapshot = ROOT / 'backups' / f'{key}-r{revision}-{datetime.now().strftime("%Y%m%d-%H%M%S-%f")}.json'
            atomic_write(snapshot, _json_bytes(old))
        clean.update(revision=revision + 1, updatedAt=timestamp())
        atomic_write(ROOT / 'workspaces' / f'{key}.json', _json_bytes(clean))
        return clean


def lembur_defaults(value):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError('Pengaturan bawaan lembur tidak valid.')
    clean = {}
    for key in ('instansi_header', 'instansi_lengkap', 'satuan_kerja', 'unit_ttd_baris1', 'unit_ttd_baris2', 'nip_atasan'):
        if key in value and value[key] is not None:
            clean[key] = text(str(value[key]), f'Lembur {key}', 300).strip()
    if 'status_atasan' in value and value['status_atasan'] is not None:
        status_val = str(value['status_atasan'] or 'PNS').strip().upper()
        if status_val not in ('PNS', 'PPPK'):
            raise ValueError('Status kepegawaian atasan harus PNS atau PPPK.')
        clean['status_atasan'] = status_val
    return clean


def settings(value):
    if not isinstance(value, dict):
        raise ValueError('Pengaturan tidak valid.')
    clean = {'pegawai': profile(value.get('pegawai', {}))}
    for key, fields in [('customPresets', ('label', 'rincian', 'output')), ('rencanaPresets', ('label', 'text'))]:
        entries = value.get(key, [])
        if not isinstance(entries, list) or len(entries) > 1000:
            raise ValueError('Katalog preset tidak valid atau terlalu besar.')
        clean[key] = [{field: text(entry.get(field), 'Isi preset') for field in fields} if isinstance(entry, dict) else _invalid() for entry in entries]
    auto = value.get('autofill', {'version': 1, 'items': [], 'blocked': []})
    if not isinstance(auto, dict) or not isinstance(auto.get('items'), list) or len(auto['items']) > 1000 or not isinstance(auto.get('blocked'), list) or len(auto['blocked']) > 10000:
        raise ValueError('Katalog saran tidak valid.')
    entries = []
    for item in auto['items']:
        if not isinstance(item, dict) or item.get('field') not in FIELDS:
            raise ValueError('Kolom saran tidak valid.')
        entries.append({'id': text(item.get('id'), 'Identitas saran', 100), 'field': item['field'], 'text': text(item.get('text'), 'Teks saran'), 'enabled': item.get('enabled') is not False, 'source': text(item.get('source', 'manual'), 'Sumber saran', 100)})
    clean['autofill'] = {'version': 1, 'enabled': auto.get('enabled') is not False, 'learn': auto.get('learn') is not False,
                         'items': entries, 'blocked': [text(x, 'Saran diabaikan') for x in auto['blocked']]}
    if 'onboardingCompleted' in value:
        clean['onboardingCompleted'] = bool(value.get('onboardingCompleted'))
    if 'lemburDefaults' in value and value['lemburDefaults'] is not None:
        clean['lemburDefaults'] = lembur_defaults(value['lemburDefaults'])
    return clean


def _invalid():
    raise ValueError('Isi preset tidak valid.')


def load_settings():
    with LOCK:
        data = read_json(ROOT / 'settings.json')
        if isinstance(data, dict) and 'onboardingCompleted' not in data:
            data['onboardingCompleted'] = True
        return data


def onboarding_disabled():
    return os.environ.get('WFA_DISABLE_ONBOARDING', '').strip().lower() in {'1', 'true', 'yes', 'on'}


def needs_onboarding():
    if onboarding_disabled():
        return False
    with LOCK:
        config = load_settings()
        if config is not None:
            return not bool(config.get('onboardingCompleted', True))
        return len(list_workspaces()) == 0


def save_settings(value, expected_revision):
    clean = settings(value)
    with LOCK:
        old = load_settings()
        revision = old.get('revision', 0) if old else 0
        if type(expected_revision) is not int or revision != expected_revision:
            raise ConflictError('Preset atau profil bawaan berubah di tab lain. Muat ulang pengaturan sebelum menyimpan.')
        if old and (old.get('pegawai') != clean['pegawai'] or any(len(clean[k]) < len(old.get(k, [])) for k in ('customPresets', 'rencanaPresets')) or len(clean['autofill']['items']) < len(old.get('autofill', {}).get('items', []))):
            atomic_write(ROOT / 'backups' / f'settings-r{revision}-{datetime.now().strftime("%Y%m%d-%H%M%S-%f")}.json', _json_bytes(old))
        clean.update(revision=revision + 1, updatedAt=timestamp())
        atomic_write(ROOT / 'settings.json', _json_bytes(clean))
        return clean


def _assets(workspaces, config):
    names = set()
    for work in workspaces:
        if work['pegawai'].get('paraf_id'):
            names.add(work['pegawai']['paraf_id'] + '.png')
        for item in work['items']:
            names.update(entry['id'] + '.jpg' for entry in item.get('documentation', []))
    if config and config['pegawai'].get('paraf_id'):
        names.add(config['pegawai']['paraf_id'] + '.png')
    return names


def backup():
    import documentation
    import lembur_store
    with LOCK:
        works = {f'workspaces/{entry["period"]}.json': load(entry['period']) for entry in list_workspaces()}
        lembur_docs = {f'lembur/{entry["period"]}.json': lembur_store.load(entry['period']) for entry in lembur_store.list_periods()}
        config = load_settings()
        lembur_rules = lembur_store.load_rules() if (ROOT / 'lembur-rules.json').is_file() else None
        files = {name: _json_bytes(value) for name, value in works.items()}
        files.update({name: _json_bytes(value) for name, value in lembur_docs.items() if value is not None})
        if config:
            files['settings.json'] = _json_bytes(config)
        if lembur_rules:
            files['lembur-rules.json'] = _json_bytes(lembur_rules)
        all_assets = _assets(works.values(), config) | lembur_store.referenced_assets(lembur_docs.values())
        for name in all_assets:
            path = documentation.DIRECTORY / name
            if not path.is_file():
                raise ValueError(f'Gambar {name[:12]} tidak tersedia. Pulihkan gambar sebelum mencadangkan proyek.')
            files['documentation/' + name] = path.read_bytes()
        manifest = {'version': 1, 'createdAt': timestamp(), 'files': {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}}
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('manifest.json', _json_bytes(manifest))
            for name, data in files.items():
                archive.writestr(name, data)
        if output.tell() > MAX_BACKUP:
            raise ValueError('Cadangan melebihi batas 128 MB. Cadangkan folder data secara langsung.')
        return output.getvalue()


def restore(content):
    """Validate the entire archive before writes; preserve old state and roll back failures."""
    import documentation
    import lembur_store
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = archive.infolist()
            names = [i.filename for i in infos]
            if len(names) != len(set(names)) or len(names) > 3000 or sum(i.file_size for i in infos) > 512 * 1024 * 1024:
                raise ValueError('Cadangan berulang atau terlalu besar.')
            if any(not re.fullmatch(r'(manifest\.json|settings\.json|lembur-rules\.json|workspaces/\d{4}-\d{2}\.json|lembur/\d{4}-\d{2}\.json|documentation/[a-f0-9]{64}\.(jpg|png))', n) for n in names):
                raise ValueError('Cadangan berisi jalur berkas yang tidak diizinkan.')
            manifest = json.loads(archive.read('manifest.json'))
            if not isinstance(manifest, dict):
                raise ValueError('Manifest cadangan harus berupa objek.')
            if manifest.get('version') != 1 or not isinstance(manifest.get('files'), dict) or set(names) != {'manifest.json', *manifest['files']}:
                raise ValueError('Manifest cadangan tidak valid.')
            files = {n: archive.read(n) for n in manifest['files']}
            if any(hashlib.sha256(data).hexdigest() != manifest['files'][n] for n, data in files.items()):
                raise ValueError('Isi cadangan tidak cocok dengan pemeriksaan integritas.')
            works = {Path(n).stem: workspace(json.loads(data), key=Path(n).stem) for n, data in files.items() if n.startswith('workspaces/')}
            lembur_docs = {Path(n).stem: lembur_store.validate_lembur(json.loads(data), key=Path(n).stem) for n, data in files.items() if n.startswith('lembur/')}
            config = settings(json.loads(files['settings.json'])) if 'settings.json' in files else None
            lembur_rules = lembur_store.validate_rules(json.loads(files['lembur-rules.json'])) if 'lembur-rules.json' in files else None
            required = _assets(works.values(), config) | lembur_store.referenced_assets(lembur_docs.values())
            if any('documentation/' + n not in files for n in required):
                raise ValueError('Cadangan tidak memuat seluruh gambar yang dirujuk.')
            from PIL import Image
            for n, data in files.items():
                if n.startswith('documentation/'):
                    if hashlib.sha256(data).hexdigest() != Path(n).stem:
                        raise ValueError('Identitas gambar cadangan tidak cocok.')
                    with Image.open(io.BytesIO(data)) as image:
                        if image.width * image.height > 40000000 or image.format not in ('JPEG', 'PNG'):
                            raise ValueError('Gambar cadangan tidak valid.')
                        image.verify()
    except (KeyError, TypeError, UnicodeError, zipfile.BadZipFile, json.JSONDecodeError, OSError) as error:
        raise ValueError('Cadangan rusak atau tidak sesuai format proyek WFA.') from error
    with LOCK:
        recover_pending_restore()
        recovery = ROOT / 'backups' / ('sebelum-pemulihan-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.zip')
        try:
            old_backup = _backup_or_raw_bytes()
        except Exception:
            raise
        atomic_write(recovery, old_backup)
        destinations = [
            *(ROOT / 'workspaces' / f'{key}.json' for key in works),
            *(ROOT / 'lembur' / f'{key}.json' for key in lembur_docs),
        ]
        if config is not None:
            destinations.append(ROOT / 'settings.json')
        if lembur_rules is not None:
            destinations.append(ROOT / 'lembur-rules.json')
        originals = {str(path.relative_to(ROOT)).replace('\\', '/'): base64.b64encode(path.read_bytes()).decode() if path.exists() else None for path in destinations}
        journal = ROOT / '.restore-journal.json'
        atomic_write(journal, _json_bytes({'originals': originals}))
        def next_revision(path):
            try:
                revision = read_json(path).get('revision', 0)
                return revision + 1 if type(revision) is int and revision >= 0 else 1
            except (ValueError, AttributeError):
                return 1
        try:
            # Immutable image IDs are additive: restoring never removes existing photographs.
            for n, data in files.items():
                if n.startswith('documentation/'):
                    destination = documentation.DIRECTORY / Path(n).name
                    if not destination.exists() or hashlib.sha256(destination.read_bytes()).hexdigest() != Path(n).stem:
                        atomic_write(destination, data)
            for key, work in works.items():
                destination = ROOT / 'workspaces' / f'{key}.json'
                work.update(revision=next_revision(destination), updatedAt=timestamp())
                atomic_write(destination, _json_bytes(work))
            for key, doc in lembur_docs.items():
                destination = ROOT / 'lembur' / f'{key}.json'
                doc.update(revision=next_revision(destination), updatedAt=timestamp())
                atomic_write(destination, _json_bytes(doc))
            if config is not None:
                destination = ROOT / 'settings.json'
                config.update(revision=next_revision(destination), updatedAt=timestamp())
                atomic_write(destination, _json_bytes(config))
            if lembur_rules is not None:
                destination = ROOT / 'lembur-rules.json'
                lembur_rules['updatedAt'] = timestamp()
                atomic_write(destination, _json_bytes(lembur_rules))
        except Exception:
            recover_pending_restore()
            raise
        journal.unlink()
        return {'status': 'success', 'count': len(works), 'lembur_count': len(lembur_docs), 'recovery': str(recovery), 'message': 'Cadangan dipulihkan. Periode lain tetap disimpan; versi sebelumnya tersedia dalam cadangan pemulihan.'}


def _backup_or_raw_bytes():
    try:
        return backup()
    except ValueError:
        # Preserve every existing JSON byte when a normal backup fails on corrupt/incomplete data.
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as raw:
            for path in [ROOT / 'settings.json', ROOT / 'lembur-rules.json', *sorted((ROOT / 'workspaces').glob('*.json')), *sorted((ROOT / 'lembur').glob('*.json'))]:
                if path.is_file():
                    raw.writestr(str(path.relative_to(ROOT)).replace('\\', '/'), path.read_bytes())
            raw.writestr('RECOVERY.txt', 'Salinan mentah sebelum pemulihan atau reset. JSON/gambar sebelumnya tidak lengkap; gunakan untuk pemeriksaan manual.')
        return output.getvalue()


def reset_data(scope):
    """Create a safety ZIP backup, then delete WFA, Lembur, or both workspace folders."""
    if scope not in ('wfa', 'lembur', 'both'):
        raise ValueError('Pilihan cakupan reset harus wfa, lembur, atau both.')
    with LOCK:
        recover_pending_restore()
        snapshot = ROOT / 'backups' / f'sebelum-reset-{scope}-{datetime.now().strftime("%Y%m%d-%H%M%S-%f")}.zip'
        atomic_write(snapshot, _backup_or_raw_bytes())

        deleted_wfa = 0
        deleted_lembur = 0
        if scope in ('wfa', 'both'):
            ws_dir = ROOT / 'workspaces'
            if ws_dir.is_dir():
                for path in list(ws_dir.glob('*.json')):
                    path.unlink(missing_ok=True)
                    deleted_wfa += 1
        if scope in ('lembur', 'both'):
            lem_dir = ROOT / 'lembur'
            if lem_dir.is_dir():
                for path in list(lem_dir.glob('*.json')):
                    path.unlink(missing_ok=True)
                    deleted_lembur += 1

        labels = {'wfa': 'Laporan WFA', 'lembur': 'Dokumen Lembur', 'both': 'Laporan WFA & Dokumen Lembur'}
        return {
            'status': 'success',
            'scope': scope,
            'deleted_wfa': deleted_wfa,
            'deleted_lembur': deleted_lembur,
            'backup': str(snapshot),
            'message': f'Seluruh isi dokumen {labels[scope]} berhasil direset. Cadangan otomatis disimpan di folder backups.',
        }


def recover_pending_restore():
    """Rollback an interrupted restore before serving any reports after restart."""
    with LOCK:
        journal = ROOT / '.restore-journal.json'
        pending = read_json(journal)
        if pending is None:
            return False
        originals = pending.get('originals')
        if not isinstance(originals, dict) or any(not re.fullmatch(r'(settings\.json|lembur-rules\.json|workspaces/\d{4}-\d{2}\.json|lembur/\d{4}-\d{2}\.json)', name) for name in originals):
            raise ValueError('Jurnal pemulihan tidak valid. Pertahankan folder data untuk pemeriksaan.')
        for name, original in originals.items():
            destination = ROOT / name
            if original is None:
                destination.unlink(missing_ok=True)
            else:
                atomic_write(destination, base64.b64decode(original, validate=True))
        journal.unlink()
        return True
