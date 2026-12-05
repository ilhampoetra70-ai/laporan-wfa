"""Local image storage shared by upload, preview, and document exporters."""
import base64
import hashlib
import io
import os
import re
import tempfile
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

DIRECTORY = Path(os.environ.get('WFA_DOCUMENTATION_DIR', Path(os.environ.get('WFA_DATA_DIR', Path(__file__).parent / 'data')) / 'documentation')).resolve()
HEIGHT_INCHES = 3.3
MAX_RATIO = 3.8  # Fits Legal landscape at 3.3 inches without resizing or cropping.
MAX_FILES = 5
MAX_BYTES = 10 * 1024 * 1024


def image_path(identifier):
    if not isinstance(identifier, str) or not re.fullmatch(r'[a-f0-9]{64}', identifier):
        raise ValueError('Identitas gambar dokumentasi tidak valid.')
    return DIRECTORY / (identifier + '.jpg')


def paraf_path(identifier):
    return image_path(identifier).with_suffix('.png')


def save_image(payload, *, paraf=False, logo=False):
    data = payload.get('data', '')
    if not isinstance(data, str) or len(data) > MAX_BYTES * 4 // 3 + 100:
        raise ValueError('Ukuran gambar maksimal 10 MB.')
    try:
        header, encoded = data.split(',', 1)
        if header not in ('data:image/jpeg;base64', 'data:image/png;base64', 'data:image/webp;base64'):
            raise ValueError()
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_BYTES:
            raise ValueError()
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in ('JPEG', 'PNG', 'WEBP') or source.width * source.height > 40_000_000:
                raise ValueError()
            source.load()
            image = ImageOps.exif_transpose(source).convert('RGBA')
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError('File gambar tidak dapat dibaca. Pilih JPG, PNG, atau WebP maksimal 10 MB.') from exc
    if not paraf and not logo and image.width / image.height > MAX_RATIO:
        raise ValueError('Gambar terlalu lebar untuk tinggi 3,3 inci. Pilih gambar dengan rasio lebar:tinggi maksimal 3,8:1.')
    output = io.BytesIO()
    if paraf:
        # Common transparent canvas; print size is fitted to the signature column separately.
        image.thumbnail((696, 402))
        canvas = Image.new('RGBA', (696, 402), (255, 255, 255, 0))
        canvas.alpha_composite(image, ((696 - image.width) // 2, (402 - image.height) // 2))
        image = canvas
        image.save(output, format='PNG', dpi=(600, 600))
    elif logo:
        # Preserve original aspect ratio and transparency for customizable header logos.
        image.thumbnail((1600, 800))
        image.save(output, format='PNG', dpi=(300, 300))
    else:
        image.thumbnail((2400, 2400))
        background = Image.new('RGB', image.size, 'white')
        background.paste(image, mask=image.getchannel('A'))
        background.save(output, format='JPEG', quality=92, dpi=(96, 96))
    content = output.getvalue()
    identifier = hashlib.sha256(content).hexdigest()
    path = paraf_path(identifier) if (paraf or logo) else image_path(identifier)
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=DIRECTORY, prefix='.upload-', delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return {'id': identifier, 'name': str(payload.get('name', 'Dokumentasi'))[:180], 'width': image.width, 'height': image.height}


def paraf_for(pegawai):
    identifier = pegawai.get('paraf_id')
    if not identifier:
        return None
    path = paraf_path(identifier)
    if not path.is_file():
        raise ValueError('Gambar paraf atasan tidak ditemukan. Unggah ulang melalui Atasan & pengesahan, lalu Simpan profil.')
    return str(path)


def paraf_dimensions(path, max_width_pt, max_height_pt):
    with Image.open(path) as image:
        width, height = image.size
    scale = min(max_width_pt / width, max_height_pt / height)
    return width * scale, height * scale


def images_for(item):
    entries = item.get('documentation', [])
    if not isinstance(entries, list) or len(entries) > MAX_FILES:
        raise ValueError('Maksimal 5 gambar dokumentasi per kegiatan.')
    result = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError('Data gambar dokumentasi tidak valid.')
        path = image_path(entry.get('id'))
        if not path.is_file():
            raise ValueError('File dokumentasi tidak ditemukan. Unggah ulang gambar melalui tombol Dokumentasi pada kegiatan terkait.')
        with Image.open(path) as image:
            width, height = image.size
        if width / height > MAX_RATIO:
            raise ValueError('Gambar dokumentasi terlalu lebar untuk tinggi 3,3 inci.')
        result.append({'path': str(path), 'name': str(entry.get('name', 'Dokumentasi'))[:180], 'ratio': width / height})
    return result


def page_count(items):
    return sum(2 + len(item.get('documentation', [])) for item in items)
