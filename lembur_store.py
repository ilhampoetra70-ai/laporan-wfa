"""Validated local storage for Dokumen Lembur workspaces (SPKL, Daftar Hadir, Laporan)."""
import calendar
import copy
from datetime import date, datetime
import math
import re
import uuid

import generator
import project_store as store

DEFAULT_PENUTUP = (
    'Demikian laporan kegiatan lembur ini sebagai bagian dari pertanggungjawaban untuk diketahui.'
)

DEFAULT_LEMBUR_HEADER = {
    'instansi_header': 'NAMA INSTANSI',
    'instansi_lengkap': 'Nama Lengkap Instansi / Unit Kerja',
    'satuan_kerja': 'Nama Satuan Kerja',
    'nomor_spkl': '001/SPKL/01/{month:02d}/{year}',
    'kota_ttd': 'Kota',
    'tanggal_penetapan': '',
    'unit_ttd_baris1': 'NAMA INSTANSI',
    'unit_ttd_baris2': 'UNIT KERJA',
    'jabatan_atasan': 'JABATAN ATASAN LANGSUNG',
    'nama_atasan': 'NAMA ATASAN LANGSUNG',
    'status_atasan': 'PNS',
    'nip_atasan': '',
    'paraf_atasan_id': '',
    'nama_pelaksana': generator.DEFAULT_PEGAWAI['nama'],
    'ttd_pelaksana_id': '',
    'header_logo_id': '',
    'show_header_logo': True,
    'header_logo_align': 'left',
    'header_logo_size': 'medium',
}

_SHA256_RE = re.compile(r'^[a-f0-9]{64}$')
_ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_TIME_RE = re.compile(r'^\d{1,2}:\d{2}(:\d{2})?$')


def _lembur_dir():
    return store.ROOT / 'lembur'


def _new_id(prefix):
    return f'{prefix}-{uuid.uuid4().hex[:10]}'


def format_tanggal_id(iso_str):
    """Convert 'YYYY-MM-DD' to 'DD Bulan YYYY'; return '' if empty."""
    if not isinstance(iso_str, str) or not iso_str.strip():
        return ''
    value = iso_str.strip()
    if not _ISO_DATE_RE.fullmatch(value):
        return value
    try:
        parsed = datetime.strptime(value, '%Y-%m-%d').date()
    except ValueError:
        return value
    month_name = generator.NAMA_BULAN.get(parsed.month, '')
    return f'{parsed.day:02d} {month_name} {parsed.year}'.strip()


def _validate_iso_date(value, label):
    val = store.text(value or '', label, 20).strip()
    if not val:
        return ''
    if not _ISO_DATE_RE.fullmatch(val):
        raise ValueError(f'{label} harus menggunakan format YYYY-MM-DD.')
    try:
        datetime.strptime(val, '%Y-%m-%d')
    except ValueError as error:
        raise ValueError(f'{label} tidak valid.') from error
    return val


def _validate_image_id(value, label):
    val = store.text(value or '', label, 64).strip()
    if val and not _SHA256_RE.fullmatch(val):
        raise ValueError(f'{label} tidak valid.')
    return val


def _validate_status_pegawai(value, label='Status kepegawaian'):
    val = store.text(str(value or 'PNS'), label, 20).strip().upper() or 'PNS'
    if val not in ('PNS', 'PPPK'):
        raise ValueError(f'{label} harus PNS atau PPPK.')
    return val


def _validate_time(value, label):
    val = store.text(value or '', label, 16).strip()
    if val and not _TIME_RE.fullmatch(val):
        raise ValueError(f'{label} harus berformat HH:MM atau HH:MM:SS.')
    if val:
        parts = [int(p) for p in val.split(':')]
        if parts[0] > 23 or parts[1] > 59 or (len(parts) == 3 and parts[2] > 59):
            raise ValueError(f'{label} di luar rentang jam yang valid.')
    return val


def default_lembur(year, month, wfa_profile=None, lembur_defaults=None):
    """Create starter v1 workspace for the given month/year."""
    store.period(year, month)
    prof = wfa_profile if isinstance(wfa_profile, dict) else generator.DEFAULT_PEGAWAI
    ldef = lembur_defaults if isinstance(lembur_defaults, dict) else {}
    last_day = calendar.monthrange(year, month)[1]
    today = date.today()
    sample_day = min(today.day, last_day) if (today.year == year and today.month == month) else 1
    sample_iso = f'{year:04d}-{month:02d}-{sample_day:02d}'
    sample_label = format_tanggal_id(sample_iso)

    nama_pelaksana = str(prof.get('nama') or generator.DEFAULT_PEGAWAI['nama']).strip()
    status_pelaksana = _validate_status_pegawai(prof.get('status_pegawai') or 'PNS', 'Status pelaksana')
    nip_pelaksana = str(prof.get('nip') or generator.DEFAULT_PEGAWAI['nip']).strip()
    kota_ttd = str(prof.get('kota_ttd') or DEFAULT_LEMBUR_HEADER['kota_ttd']).strip()
    paraf_id = str(prof.get('paraf_id') or '').strip()
    if not _SHA256_RE.fullmatch(paraf_id):
        paraf_id = ''

    instansi_lengkap = str(ldef.get('instansi_lengkap') or prof.get('unit_kerja') or DEFAULT_LEMBUR_HEADER['instansi_lengkap']).strip()
    instansi_header = str(ldef.get('instansi_header') or instansi_lengkap or DEFAULT_LEMBUR_HEADER['instansi_header']).strip().upper()
    satuan_kerja = str(ldef.get('satuan_kerja') or DEFAULT_LEMBUR_HEADER['satuan_kerja']).strip()
    unit_baris1 = str(ldef.get('unit_ttd_baris1') or instansi_header or DEFAULT_LEMBUR_HEADER['unit_ttd_baris1']).strip().upper()
    unit_baris2 = str(ldef.get('unit_ttd_baris2') or kota_ttd or DEFAULT_LEMBUR_HEADER['unit_ttd_baris2']).strip().upper()
    nama_atasan = str(prof.get('atasan_langsung') or DEFAULT_LEMBUR_HEADER['nama_atasan']).strip()
    jabatan_atasan = str(prof.get('jabatan_atasan') or DEFAULT_LEMBUR_HEADER['jabatan_atasan']).strip().upper()
    nip_atasan = str(ldef.get('nip_atasan') or DEFAULT_LEMBUR_HEADER['nip_atasan']).strip()
    status_atasan = _validate_status_pegawai(ldef.get('status_atasan') or DEFAULT_LEMBUR_HEADER['status_atasan'], 'Status atasan')

    header = {
        **DEFAULT_LEMBUR_HEADER,
        'instansi_header': instansi_header,
        'instansi_lengkap': instansi_lengkap,
        'satuan_kerja': satuan_kerja,
        'nomor_spkl': DEFAULT_LEMBUR_HEADER['nomor_spkl'].format(month=month, year=year),
        'kota_ttd': kota_ttd,
        'tanggal_penetapan': f'{year:04d}-{month:02d}-01',
        'unit_ttd_baris1': unit_baris1,
        'unit_ttd_baris2': unit_baris2,
        'jabatan_atasan': jabatan_atasan,
        'nama_atasan': nama_atasan,
        'status_atasan': status_atasan,
        'nip_atasan': nip_atasan,
        'paraf_atasan_id': paraf_id,
        'nama_pelaksana': nama_pelaksana,
        'ttd_pelaksana_id': '',
    }

    pegawai_lembur = [
        {
            'id': _new_id('peg'),
            'nama': nama_pelaksana,
            'status_pegawai': status_pelaksana,
            'nip': nip_pelaksana,
            'tanggal_penugasan': f'01 s.d {last_day:02d}',
            'uraian_spkl': '',
        }
    ]

    daftar_hadir = [
        {
            'id': _new_id('dh'),
            'tanggal_iso': sample_iso,
            'tanggal_label': sample_label,
            'entries': [
                {
                    'nama': nama_pelaksana,
                    'status_pegawai': status_pelaksana,
                    'nip': nip_pelaksana,
                    'mulai': '17:00',
                    'selesai': '20:00',
                    'uraian_kegiatan': '',
                }
            ],
        }
    ]

    laporan = [
        {
            'id': _new_id('lap'),
            'tanggal_iso': sample_iso,
            'tanggal_label': sample_label,
            'maksud_tujuan': '',
            'proses_kegiatan': '',
            'penutup': DEFAULT_PENUTUP,
            'nama_pelaksana': nama_pelaksana,
            'ttd_id': '',
            'documentation': [],
        }
    ]

    return {
        'version': 1,
        'year': year,
        'month': month,
        'header': header,
        'pegawai_lembur': pegawai_lembur,
        'daftar_hadir': daftar_hadir,
        'laporan': laporan,
    }


def _validate_header(raw_header, year, month):
    if not isinstance(raw_header, dict):
        raise ValueError('Header dokumen lembur harus berupa objek.')
    result = {
        **DEFAULT_LEMBUR_HEADER,
        'nomor_spkl': DEFAULT_LEMBUR_HEADER['nomor_spkl'].format(month=month, year=year),
        'tanggal_penetapan': f'{year:04d}-{month:02d}-01',
    }
    text_keys = (
        'instansi_header', 'instansi_lengkap', 'satuan_kerja', 'nomor_spkl',
        'kota_ttd', 'unit_ttd_baris1', 'unit_ttd_baris2', 'jabatan_atasan',
        'nama_atasan', 'nip_atasan', 'nama_pelaksana',
    )
    for key in text_keys:
        if key in raw_header and raw_header[key] is not None:
            result[key] = store.text(str(raw_header[key]), f'Header {key}', 500)
    if 'tanggal_penetapan' in raw_header and raw_header['tanggal_penetapan'] is not None:
        result['tanggal_penetapan'] = _validate_iso_date(raw_header['tanggal_penetapan'], 'Tanggal penetapan')
    result['paraf_atasan_id'] = _validate_image_id(raw_header.get('paraf_atasan_id', ''), 'Paraf atasan')
    result['status_atasan'] = _validate_status_pegawai(raw_header.get('status_atasan', 'PNS'), 'Status pejabat pengesah')
    result['ttd_pelaksana_id'] = _validate_image_id(raw_header.get('ttd_pelaksana_id', ''), 'TTD pelaksana')
    result['header_logo_id'] = _validate_image_id(raw_header.get('header_logo_id', ''), 'Logo header')
    show_logo = raw_header.get('show_header_logo', True)
    if not isinstance(show_logo, bool):
        raise ValueError('Status tampilkan logo header harus berupa boolean.')
    result['show_header_logo'] = show_logo
    align = str(raw_header.get('header_logo_align') or 'left').strip()
    if align not in ('left', 'center', 'right'):
        raise ValueError('Posisi logo header harus left, center, atau right.')
    result['header_logo_align'] = align
    size = str(raw_header.get('header_logo_size') or 'medium').strip()
    if size not in ('small', 'medium', 'large'):
        raise ValueError('Ukuran logo header harus small, medium, atau large.')
    result['header_logo_size'] = size
    return result


def _validate_documentation_list(entries):
    if entries is None:
        return []
    if not isinstance(entries, list) or len(entries) > 5:
        raise ValueError('Maksimal 5 gambar dokumentasi per laporan lembur.')
    clean_entries = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get('id'), str) or not _SHA256_RE.fullmatch(entry['id']):
            raise ValueError('Referensi gambar dokumentasi tidak valid.')
        width, height = entry.get('width'), entry.get('height')
        if type(width) is not int or type(height) is not int or min(width, height) <= 0 or width * height > 40_000_000:
            raise ValueError('Ukuran gambar dokumentasi tidak valid.')
        clean_entries.append({
            'id': entry['id'],
            'name': store.text(entry.get('name', 'Dokumentasi'), 'Nama gambar', 180),
            'width': width,
            'height': height,
        })
    return clean_entries


def validate_lembur(value, *, key=None):
    """Validate and normalize a full Lembur workspace payload."""
    if not isinstance(value, dict):
        raise ValueError('Data dokumen lembur harus berupa objek.')
    year, month = value.get('year'), value.get('month')
    actual_key = store.period(year, month)
    if key is not None and key != actual_key:
        raise ValueError('Periode isi dokumen lembur berbeda dari periode tujuan.')

    header = _validate_header(value.get('header', {}), year, month)

    raw_pegawai = value.get('pegawai_lembur', [])
    if not isinstance(raw_pegawai, list) or len(raw_pegawai) > 50:
        raise ValueError('Daftar pegawai SPKL maksimal 50 baris.')
    pegawai_lembur = []
    for idx, raw in enumerate(raw_pegawai):
        if not isinstance(raw, dict):
            raise ValueError(f'Baris pegawai SPKL ke-{idx + 1} tidak valid.')
        pegawai_lembur.append({
            'id': store.text(str(raw.get('id') or _new_id('peg')), 'ID pegawai SPKL', 64),
            'nama': store.text(raw.get('nama', ''), 'Nama pegawai SPKL', 500),
            'status_pegawai': _validate_status_pegawai(raw.get('status_pegawai', 'PNS'), 'Status pegawai SPKL'),
            'nip': store.text(raw.get('nip', ''), 'NIP/NIPPPK pegawai SPKL', 100),
            'tanggal_penugasan': store.text(raw.get('tanggal_penugasan', ''), 'Tanggal penugasan', 120),
            'uraian_spkl': store.text(raw.get('uraian_spkl', ''), 'Uraian kegiatan SPKL', 10000),
        })

    raw_dh = value.get('daftar_hadir', [])
    if not isinstance(raw_dh, list) or len(raw_dh) > 31:
        raise ValueError('Daftar hadir lembur maksimal 31 tanggal per bulan.')
    daftar_hadir = []
    for idx, raw in enumerate(raw_dh):
        if not isinstance(raw, dict):
            raise ValueError(f'Daftar hadir ke-{idx + 1} tidak valid.')
        t_iso = _validate_iso_date(raw.get('tanggal_iso', ''), 'Tanggal daftar hadir')
        t_label = store.text(raw.get('tanggal_label', ''), 'Label tanggal daftar hadir', 120)
        if not t_label and t_iso:
            t_label = format_tanggal_id(t_iso)
        raw_entries = raw.get('entries', [])
        if not isinstance(raw_entries, list) or len(raw_entries) > 50:
            raise ValueError('Baris pegawai pada daftar hadir maksimal 50.')
        entries = []
        for e_idx, ent in enumerate(raw_entries):
            if not isinstance(ent, dict):
                raise ValueError(f'Entri daftar hadir ke-{e_idx + 1} tidak valid.')
            entries.append({
                'nama': store.text(ent.get('nama', ''), 'Nama pegawai daftar hadir', 500),
                'status_pegawai': _validate_status_pegawai(ent.get('status_pegawai', 'PNS'), 'Status pegawai daftar hadir'),
                'nip': store.text(ent.get('nip', ''), 'NIP/NIPPPK pegawai daftar hadir', 100),
                'mulai': _validate_time(ent.get('mulai', ''), 'Jam mulai lembur'),
                'selesai': _validate_time(ent.get('selesai', ''), 'Jam selesai lembur'),
                'uraian_kegiatan': store.text(ent.get('uraian_kegiatan', ''), 'Uraian kegiatan daftar hadir', 10000),
            })
        daftar_hadir.append({
            'id': store.text(str(raw.get('id') or _new_id('dh')), 'ID daftar hadir', 64),
            'tanggal_iso': t_iso,
            'tanggal_label': t_label,
            'entries': entries,
        })

    raw_laporan = value.get('laporan', [])
    if not isinstance(raw_laporan, list) or len(raw_laporan) > 31:
        raise ValueError('Daftar laporan pelaksanaan lembur maksimal 31 entri.')
    laporan = []
    for idx, raw in enumerate(raw_laporan):
        if not isinstance(raw, dict):
            raise ValueError(f'Laporan lembur ke-{idx + 1} tidak valid.')
        t_iso = _validate_iso_date(raw.get('tanggal_iso', ''), 'Tanggal pelaksanaan laporan')
        t_label = store.text(raw.get('tanggal_label', ''), 'Label tanggal laporan', 120)
        if not t_label and t_iso:
            t_label = format_tanggal_id(t_iso)
        laporan.append({
            'id': store.text(str(raw.get('id') or _new_id('lap')), 'ID laporan lembur', 64),
            'tanggal_iso': t_iso,
            'tanggal_label': t_label,
            'maksud_tujuan': store.text(raw.get('maksud_tujuan', ''), 'Maksud dan tujuan', 5000),
            'proses_kegiatan': store.text(raw.get('proses_kegiatan', ''), 'Proses kegiatan', 50000),
            'penutup': store.text(raw.get('penutup', DEFAULT_PENUTUP), 'Penutup', 5000),
            'nama_pelaksana': store.text(raw.get('nama_pelaksana', ''), 'Nama pelaksana', 500),
            'ttd_id': _validate_image_id(raw.get('ttd_id', ''), 'TTD pelaksana laporan'),
            'documentation': _validate_documentation_list(raw.get('documentation', [])),
        })

    return {
        'version': 1,
        'year': year,
        'month': month,
        'header': header,
        'pegawai_lembur': pegawai_lembur,
        'daftar_hadir': daftar_hadir,
        'laporan': laporan,
    }


def load(key):
    store.period_parts(key)
    with store.LOCK:
        data = store.read_json(_lembur_dir() / f'{key}.json')
        if data is not None:
            validate_lembur(data, key=key)
        return data


DEFAULT_LEMBUR_RULES = {
    'version': 1,
    'golongan': 'III',
    'calc_target': 'pelaksana',
    'apply_pph': True,
    'holiday_multiplier': 2.0,
    'min_hours_for_overtime': 1.0,
    'min_hours_for_meal': 2.0,
    'min_hours_for_double_meal': 8.0,
    'max_hours_workday': 3.0,
    'max_hours_holiday': 8.0,
    'max_hours_week': 14.0,
    'max_hours_month': 40.0,
    'max_hours_year': 480.0,
    'rates': {
        'I': {'hourly': 18000, 'meal': 35000, 'pph_percent': 0.0},
        'II': {'hourly': 24000, 'meal': 35000, 'pph_percent': 0.0},
        'III': {'hourly': 30000, 'meal': 37000, 'pph_percent': 5.0},
        'IV': {'hourly': 36000, 'meal': 41000, 'pph_percent': 15.0},
    },
}


def _rules_path():
    return store.ROOT / 'lembur-rules.json'


def _num_range(value, label, minimum, maximum, *, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{label} harus berupa angka.')
    num = float(value)
    if math.isnan(num) or math.isinf(num) or not (minimum <= num <= maximum):
        raise ValueError(f'{label} harus berada antara {minimum} sampai {maximum}.')
    if integer:
        if not float(num).is_integer():
            raise ValueError(f'{label} harus berupa bilangan bulat.')
        return int(num)
    return round(num, 2)


def validate_rules(value):
    """Validate and normalize ASN overtime thresholds and rates."""
    if not isinstance(value, dict):
        raise ValueError('Pengaturan aturan lembur harus berupa objek.')
    defaults = copy.deepcopy(DEFAULT_LEMBUR_RULES)
    golongan = str(value.get('golongan', defaults['golongan'])).strip().upper()
    if golongan not in ('I', 'II', 'III', 'IV'):
        raise ValueError('Golongan ASN harus I, II, III, atau IV.')
    calc_target = str(value.get('calc_target', defaults['calc_target'])).strip().lower()
    if calc_target not in ('pelaksana', 'semua'):
        raise ValueError('Target perhitungan lembur tidak valid.')
    apply_pph = value.get('apply_pph', defaults['apply_pph'])
    if not isinstance(apply_pph, bool):
        raise ValueError('Status pemotongan PPh 21 harus berupa boolean.')

    raw_rates = value.get('rates', {})
    if not isinstance(raw_rates, dict):
        raise ValueError('Daftar tarif per golongan harus berupa objek.')
    rates = {}
    for gol, def_rate in defaults['rates'].items():
        entry = raw_rates.get(gol, def_rate)
        if not isinstance(entry, dict):
            raise ValueError(f'Tarif Golongan {gol} harus berupa objek.')
        rates[gol] = {
            'hourly': _num_range(entry.get('hourly', def_rate['hourly']), f'Tarif lembur per jam Golongan {gol}', 0, 10_000_000, integer=True),
            'meal': _num_range(entry.get('meal', def_rate['meal']), f'Uang makan lembur Golongan {gol}', 0, 10_000_000, integer=True),
            'pph_percent': _num_range(entry.get('pph_percent', def_rate['pph_percent']), f'Tarif PPh 21 Golongan {gol}', 0.0, 50.0),
        }

    return {
        'version': 1,
        'golongan': golongan,
        'calc_target': calc_target,
        'apply_pph': apply_pph,
        'holiday_multiplier': _num_range(value.get('holiday_multiplier', defaults['holiday_multiplier']), 'Pengali hari libur', 1.0, 5.0),
        'min_hours_for_overtime': _num_range(value.get('min_hours_for_overtime', defaults['min_hours_for_overtime']), 'Minimal jam lembur', 0.0, 24.0),
        'min_hours_for_meal': _num_range(value.get('min_hours_for_meal', defaults['min_hours_for_meal']), 'Minimal jam uang makan', 0.0, 24.0),
        'min_hours_for_double_meal': _num_range(value.get('min_hours_for_double_meal', defaults['min_hours_for_double_meal']), 'Minimal jam 2x uang makan', 0.0, 24.0),
        'max_hours_workday': _num_range(value.get('max_hours_workday', defaults['max_hours_workday']), 'Batas jam hari kerja', 0.5, 24.0),
        'max_hours_holiday': _num_range(value.get('max_hours_holiday', defaults['max_hours_holiday']), 'Batas jam hari libur', 0.5, 24.0),
        'max_hours_week': _num_range(value.get('max_hours_week', defaults['max_hours_week']), 'Batas jam per minggu', 1.0, 168.0),
        'max_hours_month': _num_range(value.get('max_hours_month', defaults['max_hours_month']), 'Batas jam per bulan', 1.0, 744.0),
        'max_hours_year': _num_range(value.get('max_hours_year', defaults['max_hours_year']), 'Batas jam per tahun', 1.0, 8784.0),
        'rates': rates,
    }


def load_rules():
    with store.LOCK:
        raw = store.read_json(_rules_path())
        if raw is None:
            return copy.deepcopy(DEFAULT_LEMBUR_RULES)
        clean = validate_rules(raw)
        if 'updatedAt' in raw:
            clean['updatedAt'] = raw['updatedAt']
        return clean


def save_rules(value):
    clean = validate_rules(value)
    with store.LOCK:
        clean['updatedAt'] = store.timestamp()
        store.atomic_write(_rules_path(), store._json_bytes(clean))
        return clean


def list_periods():
    with store.LOCK:
        result = []
        directory = _lembur_dir()
        if not directory.is_dir():
            return result
        for path in sorted(directory.glob('*.json'), reverse=True):
            if not re.fullmatch(r'\d{4}-\d{2}', path.stem):
                continue
            data = load(path.stem)
            if data:
                result.append({
                    'period': path.stem,
                    'revision': data.get('revision', 0),
                    'updatedAt': data.get('updatedAt', ''),
                    'laporan_count': len(data.get('laporan', [])),
                    'hadir_count': len(data.get('daftar_hadir', [])),
                    'pegawai_count': len(data.get('pegawai_lembur', [])),
                })
        return result


def year_summary(year):
    store.period(year, 1)
    with store.LOCK:
        months = []
        for month in range(1, 13):
            key = f'{year:04d}-{month:02d}'
            doc = load(key)
            if doc:
                months.append({
                    'period': key,
                    'month': month,
                    'daftar_hadir': doc.get('daftar_hadir', []),
                    'nama_pelaksana': doc.get('header', {}).get('nama_pelaksana', ''),
                })
        return {'year': year, 'months': months}


def save(key, value, expected_revision, checkpoint=False):
    clean = validate_lembur(value, key=key)
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError('Nomor revisi dokumen lembur tidak valid.')
    with store.LOCK:
        old = load(key)
        revision = old.get('revision', 0) if old else 0
        if revision != expected_revision:
            raise store.ConflictError(
                'Dokumen lembur sudah berubah di tab lain. Muat versi terbaru atau salin perubahan Anda sebelum menyimpan ulang.'
            )
        if old and checkpoint:
            snapshot = store.ROOT / 'backups' / f'lembur-{key}-r{revision}-{datetime.now().strftime("%Y%m%d-%H%M%S-%f")}.json'
            store.atomic_write(snapshot, store._json_bytes(old))
        clean.update(revision=revision + 1, updatedAt=store.timestamp())
        store.atomic_write(_lembur_dir() / f'{key}.json', store._json_bytes(clean))
        return clean


def referenced_assets(docs):
    """Return all documentation JPG and signature PNG filenames referenced across Lembur docs."""
    names = set()
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        header = doc.get('header', {})
        for key in ('paraf_atasan_id', 'ttd_pelaksana_id', 'header_logo_id'):
            ident = header.get(key)
            if isinstance(ident, str) and _SHA256_RE.fullmatch(ident):
                names.add(f'{ident}.png')
        for item in doc.get('laporan', []):
            ttd = item.get('ttd_id')
            if isinstance(ttd, str) and _SHA256_RE.fullmatch(ttd):
                names.add(f'{ttd}.png')
            for entry in item.get('documentation', []):
                ident = entry.get('id')
                if isinstance(ident, str) and _SHA256_RE.fullmatch(ident):
                    names.add(f'{ident}.jpg')
    return names
