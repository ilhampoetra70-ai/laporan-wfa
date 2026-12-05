"""Safe 1-click application updater with rate-limit-free discovery, SHA-256 verification,
Zip-Slip protection, and PowerShell atomic swap + automatic rollback."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import zipfile

from app_version import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_UPDATE_REPO,
    PORTABLE_EXE_NAME,
    is_newer_version,
    normalize_version,
)

SOURCE_MODES = ("github", "manifest_url", "local_folder")
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SHA256_RE = re.compile(r"\b([a-fA-F0-9]{64})\b")
_CHANGELOG_HEADING_RE = re.compile(r"^##\s+\[?v?([^\]\s]+)\]?(.*)$", re.MULTILINE)
_APP_VERSION_ASSIGN_RE = re.compile(r'APP_VERSION\s*=\s*["\']([^"\']+)["\']')

PROTECTED_NAMES = frozenset(
    {
        "data",
        "exports",
        "backups",
        "config",
        ".git",
        ".gitignore",
        ".github",
        ".build",
        "build",
        "dist",
        ".impeccable",
        "node_modules",
        "__pycache__",
        ".env",
        "updater-settings.json",
        "update-receipt.json",
        "desktop-port.json",
        "desktop-state.json",
    }
)


class UpdateError(RuntimeError):
    """Base error for updater operations."""


class UpdateNetworkError(UpdateError):
    """Network or HTTP error during release discovery or download."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class UpdateIntegrityError(UpdateError):
    """Raised when SHA-256 checksum verification fails."""


class UpdateSecurityError(UpdateError):
    """Raised when an archive violates Zip-Slip or path traversal protections."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_app_root(app_dir: Path | str | None = None) -> Path:
    """Return the application root directory (EXE parent when frozen, repo root otherwise)."""
    if app_dir is not None:
        return Path(app_dir).resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_data_dir(data_dir: Path | str | None = None, app_dir: Path | str | None = None) -> Path:
    """Return writable data directory, respecting WFA_DATA_DIR."""
    if data_dir is not None:
        return Path(data_dir).resolve()
    env_dir = os.environ.get("WFA_DATA_DIR")
    if env_dir:
        return Path(env_dir).resolve()
    return get_app_root(app_dir) / "data"


def detect_install_mode(app_dir: Path | str | None = None) -> str:
    """Detect whether running as 'portable' (frozen PyInstaller EXE) or 'source'."""
    if app_dir is None and getattr(sys, "frozen", False):
        return "portable"
    root = get_app_root(app_dir)
    if (root / PORTABLE_EXE_NAME).is_file() and (root / "_internal").is_dir():
        return "portable"
    return "source"


def is_auto_update_check_disabled() -> bool:
    """Return True when APP_DISABLE_AUTO_UPDATE_CHECK disables startup checks."""
    value = os.environ.get("APP_DISABLE_AUTO_UPDATE_CHECK", "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def default_update_settings() -> dict:
    """Return default updater settings."""
    return {
        "source_mode": "github",
        "github_repo": DEFAULT_UPDATE_REPO,
        "github_token": "",
        "manifest_url": "",
        "local_folder": "",
        "auto_check_on_startup": True,
    }


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".wfa-upd-", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def validate_update_settings(raw: dict | None, existing: dict | None = None) -> dict:
    """Validate and normalize updater settings dictionary."""
    base = default_update_settings()
    if isinstance(existing, dict):
        for key in base:
            if key in existing:
                base[key] = existing[key]
    if not isinstance(raw, dict):
        raise ValueError("Pengaturan pembaruan harus berupa objek JSON.")

    merged = dict(base)
    if "source_mode" in raw:
        mode = str(raw["source_mode"] or "").strip().lower()
        if mode not in SOURCE_MODES:
            raise ValueError("Sumber pembaruan harus github, manifest_url, atau local_folder.")
        merged["source_mode"] = mode

    if "github_repo" in raw:
        repo = str(raw["github_repo"] or "").strip().strip("/")
        if repo and not _REPO_RE.fullmatch(repo):
            raise ValueError("Format repositori GitHub harus 'pemilik/nama-repo'.")
        merged["github_repo"] = repo or DEFAULT_UPDATE_REPO

    if "github_token" in raw:
        token = raw["github_token"]
        if token is not None:
            if not isinstance(token, str) or "\x00" in token or "\n" in token or "\r" in token:
                raise ValueError("Token GitHub tidak valid.")
            # Sentinel "__KEEP__" lets UI save other fields without erasing stored token
            if token != "__KEEP__":
                merged["github_token"] = token.strip()

    if "manifest_url" in raw:
        url = str(raw["manifest_url"] or "").strip()
        if url:
            parsed = urlparse(url)
            if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
                raise ValueError("URL manifest harus menggunakan http:// atau https://.")
        merged["manifest_url"] = url

    if "local_folder" in raw:
        folder = str(raw["local_folder"] or "").strip()
        if "\x00" in folder:
            raise ValueError("Jalur folder pembaruan tidak valid.")
        merged["local_folder"] = folder

    if "auto_check_on_startup" in raw:
        merged["auto_check_on_startup"] = bool(raw["auto_check_on_startup"])

    return merged


def settings_file_path(data_dir: Path | str | None = None) -> Path:
    return get_data_dir(data_dir) / "updater-settings.json"


def receipt_file_path(data_dir: Path | str | None = None) -> Path:
    return get_data_dir(data_dir) / "update-receipt.json"


def load_update_settings(data_dir: Path | str | None = None) -> dict:
    """Load updater settings from disk, falling back to defaults."""
    path = settings_file_path(data_dir)
    if not path.is_file():
        return default_update_settings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return validate_update_settings(raw)
    except (OSError, ValueError):
        return default_update_settings()


def save_update_settings(raw: dict, data_dir: Path | str | None = None) -> dict:
    """Persist validated updater settings atomically."""
    existing = load_update_settings(data_dir)
    clean = validate_update_settings(raw, existing=existing)
    _atomic_write_json(settings_file_path(data_dir), clean)
    return clean


def public_update_settings(settings: dict) -> dict:
    """Return a copy of settings safe for UI exposure (never leaking raw GitHub token)."""
    has_token = bool(settings.get("github_token"))
    return {
        "source_mode": settings.get("source_mode", "github"),
        "github_repo": settings.get("github_repo", DEFAULT_UPDATE_REPO),
        "has_github_token": has_token,
        "manifest_url": settings.get("manifest_url", ""),
        "local_folder": settings.get("local_folder", ""),
        "auto_check_on_startup": bool(settings.get("auto_check_on_startup", True)),
    }


def read_update_receipt(data_dir: Path | str | None = None) -> dict | None:
    """Read pending update receipt written by the swap script, if any."""
    path = receipt_file_path(data_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def write_update_receipt(receipt: dict, data_dir: Path | str | None = None) -> Path:
    path = receipt_file_path(data_dir)
    _atomic_write_json(path, receipt)
    return path


def acknowledge_update_receipt(data_dir: Path | str | None = None) -> bool:
    """Remove pending update receipt after the UI displays it."""
    path = receipt_file_path(data_dir)
    existed = path.exists()
    path.unlink(missing_ok=True)
    return existed


def find_changelog_path(app_dir: Path | str | None = None) -> Path | None:
    """Locate CHANGELOG.md in source or bundled resource folder."""
    candidates = []
    if app_dir is not None:
        candidates.append(Path(app_dir) / "CHANGELOG.md")
    candidates.append(get_app_root(app_dir) / "CHANGELOG.md")
    candidates.append(Path(__file__).resolve().parent / "CHANGELOG.md")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def extract_changelog_section(
    changelog_path: Path | str | None = None,
    version: str | None = None,
) -> str:
    """Extract release notes for a specific version (or latest released version) from CHANGELOG.md."""
    path = Path(changelog_path) if changelog_path is not None else find_changelog_path()
    if path is None or not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    matches = list(_CHANGELOG_HEADING_RE.finditer(text))
    if not matches:
        return ""

    target_norm = normalize_version(version) if version else None
    for idx, match in enumerate(matches):
        heading_ver = match.group(1).strip()
        if heading_ver.lower() == "unreleased":
            continue
        try:
            heading_norm = normalize_version(heading_ver)
        except ValueError:
            continue
        if target_norm is None or heading_norm == target_norm:
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            return text[start:end].strip()
    return ""


def compute_sha256(file_path: Path | str) -> str:
    """Compute lowercase SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with Path(file_path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest().lower()


def parse_sha256_text(text: str) -> str:
    """Extract a 64-character hex SHA-256 digest from a .sha256 file or string."""
    if not isinstance(text, str):
        raise UpdateIntegrityError("Format checksum SHA-256 tidak valid.")
    match = _SHA256_RE.search(text.strip())
    if not match:
        raise UpdateIntegrityError("Checksum SHA-256 64-heksadesimal tidak ditemukan.")
    return match.group(1).lower()


def verify_sha256(file_path: Path | str, expected_sha256: str) -> str:
    """Verify file SHA-256 matches expected_sha256; return actual digest or raise UpdateIntegrityError."""
    expected = parse_sha256_text(expected_sha256)
    actual = compute_sha256(file_path)
    if actual != expected:
        raise UpdateIntegrityError(
            f"Verifikasi integritas SHA-256 gagal! Diharapkan {expected}, didapat {actual}."
        )
    return actual


def _win_long_path(path: Path | str) -> str:
    """Return Windows extended-length path (\\\\?\\...) when length >= 240 chars."""
    p = os.path.abspath(str(path))
    if os.name != "nt" or p.startswith("\\\\?\\"):
        return p
    if len(p) >= 240:
        if p.startswith("\\\\"):
            return "\\\\?\\UNC\\" + p[2:]
        return "\\\\?\\" + p
    return p


def _validate_zip_entry(info: zipfile.ZipInfo, dest_root: Path) -> list[str]:
    raw_name = info.filename
    if "\x00" in raw_name:
        raise UpdateSecurityError(f"Entri ZIP mengandung karakter nol ilegal: {raw_name!r}")
    normalized = raw_name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise UpdateSecurityError(f"Entri ZIP memakai jalur absolut (Zip-Slip ditolak): {raw_name!r}")
    if stat.S_ISLNK(info.external_attr >> 16):
        raise UpdateSecurityError(f"Entri ZIP berupa symlink tidak diizinkan: {raw_name!r}")
    parts = [part for part in PurePosixPath(normalized).parts if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise UpdateSecurityError(f"Entri ZIP mencoba keluar dari folder tujuan (Zip-Slip ditolak): {raw_name!r}")
    norm_root = os.path.normcase(os.path.abspath(str(dest_root)))
    candidate = os.path.normcase(os.path.normpath(os.path.join(norm_root, *parts))) if parts else norm_root
    if candidate != norm_root and os.path.commonpath([norm_root, candidate]) != norm_root:
        raise UpdateSecurityError(f"Entri ZIP melewati batas direktori (Zip-Slip ditolak): {raw_name!r}")
    return parts


def safe_extract_zip(zip_path: Path | str, dest_dir: Path | str) -> Path:
    """Extract ZIP safely after checking every entry against Zip-Slip path traversal.

    Strips a single top-level wrapper directory during extraction (which also keeps
    extracted paths shorter on Windows MAX_PATH).
    """
    archive_path = Path(zip_path)
    dest_root = Path(dest_dir).resolve()
    os.makedirs(_win_long_path(dest_root), exist_ok=True)
    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            infos = zf.infolist()
            if not infos:
                raise UpdateError("Berkas ZIP pembaruan kosong.")
            validated: list[tuple[zipfile.ZipInfo, list[str]]] = []
            for info in infos:
                parts = _validate_zip_entry(info, dest_root)
                validated.append((info, parts))

            # Detect single top-level wrapper folder (ignore __MACOSX) and unwrap before disk write.
            non_mac = [(info, parts) for info, parts in validated if parts and parts[0] != "__MACOSX"]
            top_names = {parts[0] for _, parts in non_mac}
            has_top_file = any(len(parts) == 1 and not info.is_dir() for info, parts in non_mac)
            strip_wrapper = len(top_names) == 1 and not has_top_file

            for info, parts in validated:
                if not parts or parts[0] == "__MACOSX":
                    continue
                rel_parts = parts[1:] if strip_wrapper else parts
                if not rel_parts:
                    continue
                target = dest_root.joinpath(*rel_parts)
                if info.is_dir():
                    os.makedirs(_win_long_path(target), exist_ok=True)
                    continue
                os.makedirs(_win_long_path(target.parent), exist_ok=True)
                with zf.open(info, "r") as src, open(_win_long_path(target), "wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)
    except zipfile.BadZipFile as error:
        raise UpdateIntegrityError(f"Berkas ZIP pembaruan rusak atau tidak valid: {error}") from error

    return dest_root


def _default_open(request: Request, timeout: float):
    return urlopen(request, timeout=timeout)


def _http_get_bytes(
    url: str,
    *,
    token: str = "",
    accept: str = "application/json",
    timeout: float = 15,
    opener=None,
) -> bytes:
    headers = {
        "User-Agent": f"{APP_NAME.replace(' ', '')}-Updater/{APP_VERSION}",
        "Accept": accept,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(url, headers=headers, method="GET")
    open_fn = opener or _default_open
    try:
        with open_fn(req, timeout) as resp:
            return resp.read()
    except HTTPError as error:
        code = getattr(error, "code", None)
        if code == 403:
            raise UpdateNetworkError(
                "Akses GitHub ditolak (HTTP 403 / batas rate-limit API tercapai). "
                "Gunakan rilis yang menyertakan berkas latest.json, masukkan Token GitHub pada Pengaturan Sumber, "
                "atau pasang melalui ZIP Lokal.",
                status_code=403,
            ) from error
        if code == 404:
            raise UpdateNetworkError(
                f"Berkas rilis tidak ditemukan pada sumber pembaruan (HTTP 404): {url}",
                status_code=404,
            ) from error
        if code == 401:
            raise UpdateNetworkError(
                "Autentikasi sumber pembaruan gagal (HTTP 401). Periksa Token GitHub Anda.",
                status_code=401,
            ) from error
        raise UpdateNetworkError(
            f"Gagal menghubungi sumber pembaruan (HTTP {code}): {url}",
            status_code=code,
        ) from error
    except (URLError, TimeoutError, OSError) as error:
        raise UpdateNetworkError(
            f"Tidak dapat terhubung ke sumber pembaruan ({error}). Periksa koneksi internet atau gunakan Pasang dari ZIP Lokal."
        ) from error


def _http_get_json(
    url: str,
    *,
    token: str = "",
    accept: str = "application/json",
    timeout: float = 15,
    opener=None,
) -> dict:
    raw = _http_get_bytes(url, token=token, accept=accept, timeout=timeout, opener=opener)
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UpdateError(f"Manifest pembaruan dari {url} bukan JSON yang valid.") from error
    if not isinstance(data, dict):
        raise UpdateError(f"Manifest pembaruan dari {url} harus berupa objek JSON.")
    return data


def _normalize_manifest(raw: dict, base_dir: Path | None = None) -> dict:
    version_raw = raw.get("version") or raw.get("tag_name") or ""
    version = normalize_version(str(version_raw))
    packages = raw.get("packages")
    if not isinstance(packages, dict):
        packages = {}

    normalized_packages = {}
    for mode in ("portable", "source"):
        pkg = packages.get(mode)
        if not isinstance(pkg, dict):
            continue
        url = str(pkg.get("url") or pkg.get("filename") or "").strip()
        if base_dir is not None and url and not url.lower().startswith(("http://", "https://")):
            url = str((base_dir / url).resolve())
        sha256 = str(pkg.get("sha256") or "").strip().lower()
        if not sha256 and base_dir is not None and url:
            sidecar = Path(str(url) + ".sha256")
            if sidecar.is_file():
                sha256 = parse_sha256_text(sidecar.read_text(encoding="utf-8"))
        normalized_packages[mode] = {
            "url": url,
            "filename": str(pkg.get("filename") or (Path(urlparse(url).path).name if url else "")),
            "sha256": sha256,
            "size": int(pkg.get("size") or 0),
        }

    return {
        "app_name": str(raw.get("app_name") or APP_NAME),
        "version": version,
        "version_label": f"v{version}",
        "release_date": str(raw.get("release_date") or ""),
        "release_notes": str(raw.get("release_notes") or raw.get("changelog") or "").strip(),
        "packages": normalized_packages,
    }


def _manifest_from_github_release_api(
    release_data: dict,
    *,
    token: str = "",
    timeout: float = 15,
    opener=None,
) -> dict:
    assets = release_data.get("assets") or []
    # If latest.json was uploaded as a release asset, prefer downloading it directly.
    for asset in assets:
        name = str(asset.get("name") or "").lower()
        if name == "latest.json":
            download_url = asset.get("browser_download_url") or asset.get("url")
            if download_url:
                accept = "application/octet-stream" if "api.github.com" in download_url else "application/json"
                manifest_raw = _http_get_json(
                    download_url, token=token, accept=accept, timeout=timeout, opener=opener
                )
                return _normalize_manifest(manifest_raw)

    tag = str(release_data.get("tag_name") or "")
    version = normalize_version(tag)
    sha_cache: dict[str, str] = {}
    for asset in assets:
        name = str(asset.get("name") or "")
        if name.lower().endswith(".sha256"):
            url = asset.get("browser_download_url") or ""
            if url:
                try:
                    raw_sha = _http_get_bytes(url, token=token, accept="text/plain", timeout=timeout, opener=opener)
                    sha_cache[name[:-7].lower()] = parse_sha256_text(raw_sha.decode("utf-8", errors="replace"))
                except UpdateError:
                    pass

    packages: dict[str, dict] = {}
    for asset in assets:
        name = str(asset.get("name") or "")
        lower = name.lower()
        if not lower.endswith(".zip"):
            continue
        url = str(asset.get("browser_download_url") or "")
        size = int(asset.get("size") or 0)
        sha256 = sha_cache.get(lower, "")
        if "portable" in lower and "portable" not in packages:
            packages["portable"] = {"url": url, "filename": name, "sha256": sha256, "size": size}
        elif "source" in lower and "source" not in packages:
            packages["source"] = {"url": url, "filename": name, "sha256": sha256, "size": size}

    if not packages and release_data.get("zipball_url"):
        packages["source"] = {
            "url": str(release_data["zipball_url"]),
            "filename": f"source-v{version}.zip",
            "sha256": "",
            "size": 0,
        }

    return {
        "app_name": APP_NAME,
        "version": version,
        "version_label": f"v{version}",
        "release_date": str(release_data.get("published_at") or "")[:10],
        "release_notes": str(release_data.get("body") or "").strip(),
        "packages": packages,
    }


def check_for_updates(
    settings: dict | None = None,
    *,
    current_version: str = APP_VERSION,
    install_mode: str | None = None,
    timeout: float = 15,
    opener=None,
) -> dict:
    """Check for available updates using rate-limit-free latest.json first, with fallbacks."""
    cfg = settings if isinstance(settings, dict) else load_update_settings()
    mode = install_mode or detect_install_mode()
    source_mode = cfg.get("source_mode", "github")
    token = str(cfg.get("github_token") or "")

    manifest: dict
    source_used: str

    if source_mode == "manifest_url":
        manifest_url = str(cfg.get("manifest_url") or "").strip()
        if not manifest_url:
            raise ValueError("URL manifest belum diisi pada pengaturan pembaruan.")
        raw = _http_get_json(manifest_url, token=token, timeout=timeout, opener=opener)
        manifest = _normalize_manifest(raw)
        source_used = "manifest_url"
    elif source_mode == "local_folder":
        folder_str = str(cfg.get("local_folder") or "").strip()
        if not folder_str:
            raise ValueError("Folder sumber pembaruan belum diisi pada pengaturan.")
        folder = Path(folder_str).resolve()
        manifest_path = folder / "latest.json"
        if not manifest_path.is_file():
            raise UpdateError(f"Berkas latest.json tidak ditemukan di folder: {folder}")
        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            raise UpdateError(f"Gagal membaca manifest lokal {manifest_path}: {error}") from error
        manifest = _normalize_manifest(raw, base_dir=folder)
        source_used = "local_folder"
    else:
        repo = str(cfg.get("github_repo") or DEFAULT_UPDATE_REPO).strip()
        direct_url = f"https://github.com/{repo}/releases/latest/download/latest.json"
        try:
            raw = _http_get_json(direct_url, token=token, timeout=timeout, opener=opener)
            manifest = _normalize_manifest(raw)
            source_used = "latest_json_direct"
        except UpdateError as direct_err:
            # Fallback to GitHub API when direct latest.json is unavailable (e.g., private repo or missing asset)
            api_url = f"https://api.github.com/repos/{repo}/releases/latest"
            try:
                release_data = _http_get_json(
                    api_url,
                    token=token,
                    accept="application/vnd.github+json",
                    timeout=timeout,
                    opener=opener,
                )
                manifest = _manifest_from_github_release_api(
                    release_data, token=token, timeout=timeout, opener=opener
                )
                source_used = "github_api"
            except UpdateError as api_err:
                if getattr(api_err, "status_code", None) in (401, 403, 404):
                    raise api_err
                if getattr(direct_err, "status_code", None) in (401, 403):
                    raise direct_err
                raise api_err

    latest_version = manifest["version"]
    current_norm = normalize_version(current_version)
    update_available = is_newer_version(latest_version, current_norm)
    asset = manifest["packages"].get(mode) or manifest["packages"].get("portable") or manifest["packages"].get("source")

    return {
        "checked_at": _now_iso(),
        "current_version": current_norm,
        "current_version_label": f"v{current_norm}",
        "latest_version": latest_version,
        "latest_version_label": f"v{latest_version}",
        "release_date": manifest.get("release_date", ""),
        "release_notes": manifest.get("release_notes", ""),
        "update_available": update_available,
        "install_mode": mode,
        "source_mode": source_mode,
        "source_used": source_used,
        "asset": asset,
        "packages": manifest["packages"],
    }


def download_update_package(
    asset_url: str,
    dest_path: Path | str,
    *,
    expected_sha256: str | None = None,
    token: str = "",
    progress_callback=None,
    timeout: float = 120,
    opener=None,
) -> Path:
    """Download (or copy from local path) a release ZIP and verify its SHA-256 checksum."""
    destination = Path(dest_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    part_path = destination.parent / (destination.name + ".part")

    parsed = urlparse(asset_url)
    is_http = parsed.scheme.lower() in {"http", "https"}

    try:
        if not is_http:
            source_file = Path(asset_url).resolve()
            if not source_file.is_file():
                raise UpdateError(f"Berkas paket pembaruan lokal tidak ditemukan: {source_file}")
            total = source_file.stat().st_size
            copied = 0
            with source_file.open("rb") as src, part_path.open("wb") as dst:
                while chunk := src.read(256 * 1024):
                    dst.write(chunk)
                    copied += len(chunk)
                    if progress_callback:
                        progress_callback(copied, total)
                dst.flush()
                os.fsync(dst.fileno())
        else:
            headers = {"User-Agent": f"{APP_NAME.replace(' ', '')}-Updater/{APP_VERSION}"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            req = Request(asset_url, headers=headers, method="GET")
            open_fn = opener or _default_open
            try:
                with open_fn(req, timeout) as resp, part_path.open("wb") as dst:
                    total_hdr = resp.headers.get("Content-Length") if hasattr(resp, "headers") and resp.headers else None
                    total = int(total_hdr) if total_hdr and str(total_hdr).isdigit() else 0
                    downloaded = 0
                    while chunk := resp.read(256 * 1024):
                        dst.write(chunk)
                        downloaded += len(chunk)
                        if progress_callback:
                            progress_callback(downloaded, total)
                    dst.flush()
                    os.fsync(dst.fileno())
            except HTTPError as error:
                code = getattr(error, "code", None)
                raise UpdateNetworkError(
                    f"Gagal mengunduh paket pembaruan (HTTP {code}).", status_code=code
                ) from error
            except (URLError, TimeoutError, OSError) as error:
                raise UpdateNetworkError(f"Unduhan paket pembaruan terputus: {error}") from error

        if expected_sha256:
            verify_sha256(part_path, expected_sha256)
        os.replace(part_path, destination)
        return destination
    except Exception:
        part_path.unlink(missing_ok=True)
        raise


def detect_staged_version(staging_root: Path) -> str | None:
    """Detect SemVer from a staged payload's release-info.json or app_version.py if present."""
    release_info = staging_root / "release-info.json"
    if release_info.is_file():
        try:
            ver = json.loads(release_info.read_text(encoding="utf-8")).get("version")
            if ver:
                return normalize_version(str(ver))
        except (OSError, ValueError):
            pass
    app_ver_py = staging_root / "app_version.py"
    if app_ver_py.is_file():
        try:
            match = _APP_VERSION_ASSIGN_RE.search(app_ver_py.read_text(encoding="utf-8"))
            if match:
                return normalize_version(match.group(1))
        except (OSError, ValueError):
            pass
    return None


def expected_entry_point(install_mode: str) -> str:
    return PORTABLE_EXE_NAME if install_mode == "portable" else "server.py"


def stage_local_zip(
    zip_path: Path | str,
    staging_root: Path | str,
    *,
    install_mode: str,
    expected_sha256: str | None = None,
) -> dict:
    """Verify (optional/sidecar SHA-256) and safe-extract a local ZIP into staging_root."""
    archive = Path(zip_path).resolve()
    if not archive.is_file():
        raise UpdateError(f"Berkas ZIP tidak ditemukan: {archive}")

    sha_to_check = expected_sha256
    if not sha_to_check:
        sidecar = archive.parent / (archive.name + ".sha256")
        if sidecar.is_file():
            sha_to_check = parse_sha256_text(sidecar.read_text(encoding="utf-8"))

    actual_sha = verify_sha256(archive, sha_to_check) if sha_to_check else compute_sha256(archive)

    staging_base = Path(staging_root).resolve()
    if staging_base.exists():
        shutil.rmtree(_win_long_path(staging_base), ignore_errors=True)
    payload_dir = safe_extract_zip(archive, staging_base)

    entry = expected_entry_point(install_mode)
    if not (payload_dir / entry).is_file():
        raise UpdateError(
            f"Paket pembaruan tidak cocok dengan mode instalasi '{install_mode}' "
            f"(berkas utama '{entry}' tidak ditemukan di dalam ZIP)."
        )

    detected_version = detect_staged_version(payload_dir)
    return {
        "staging_base": staging_base,
        "payload_dir": payload_dir,
        "entry_point": entry,
        "sha256": actual_sha,
        "version": detected_version,
    }


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def build_swap_script(
    *,
    target_dir: Path | str,
    staging_dir: Path | str,
    backup_root: Path | str,
    receipt_path: Path | str,
    install_mode: str,
    from_version: str,
    to_version: str,
    parent_pid: int = 0,
    entry_point: str | None = None,
    relaunch_exe: str = "",
    relaunch_args: list[str] | None = None,
    protected_names: frozenset[str] | set[str] | None = None,
    log_path: Path | str | None = None,
) -> str:
    """Generate a self-contained PowerShell script for atomic swap, backup, and rollback."""
    target_str = str(Path(target_dir).resolve())
    staging_str = str(Path(staging_dir).resolve())
    backup_str = str(Path(backup_root).resolve())
    receipt_obj = Path(receipt_path).resolve()
    receipt_str = str(receipt_obj)
    log_str = str(Path(log_path).resolve()) if log_path is not None else str(receipt_obj.parent / "logs" / "updater-swap.log")
    entry = entry_point or expected_entry_point(install_mode)
    prot = sorted({name.lower() for name in (protected_names or PROTECTED_NAMES)})
    prot_array = ", ".join(_ps_quote(name) for name in prot)
    args_list = relaunch_args or []
    args_array = ", ".join(_ps_quote(a) for a in args_list)

    return f"""$ErrorActionPreference = 'Stop'
$ParentPid = {int(parent_pid)}
$TargetDir = {_ps_quote(target_str)}
$StagingDir = {_ps_quote(staging_str)}
$BackupRoot = {_ps_quote(backup_str)}
$ReceiptPath = {_ps_quote(receipt_str)}
$LogPath = {_ps_quote(log_str)}
$InstallMode = {_ps_quote(install_mode)}
$FromVersion = {_ps_quote(from_version)}
$ToVersion = {_ps_quote(to_version)}
$EntryPoint = {_ps_quote(entry)}
$RelaunchExe = {_ps_quote(relaunch_exe)}
$RelaunchArgs = @({args_array})
$Protected = @({prot_array})

function Write-SwapLog {{
    param([string]$Message)
    try {{
        $logParent = Split-Path -Parent $LogPath
        if (-not (Test-Path -LiteralPath $logParent)) {{
            New-Item -ItemType Directory -Path $logParent -Force | Out-Null
        }}
        $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $Message`r`n"
        [System.IO.File]::AppendAllText($LogPath, $line, (New-Object System.Text.UTF8Encoding($false)))
    }} catch {{}}
}}

function Write-ReceiptJson {{
    param([hashtable]$Payload)
    $parent = Split-Path -Parent $ReceiptPath
    if (-not (Test-Path -LiteralPath $parent)) {{
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }}
    $json = $Payload | ConvertTo-Json -Depth 4
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($ReceiptPath, $json, $utf8NoBom)
}}

function Is-ProtectedName {{
    param([string]$Name)
    return $Protected -contains $Name.ToLowerInvariant()
}}

function To-LongPath {{
    param([string]$Path)
    $full = [System.IO.Path]::GetFullPath($Path)
    if ($full.StartsWith('\\\\?\\')) {{ return $full }}
    if ($full.Length -ge 240) {{
        if ($full.StartsWith('\\\\')) {{ return '\\\\?\\UNC\\' + $full.Substring(2) }}
        return '\\\\?\\' + $full
    }}
    return $full
}}

function Copy-ItemSafe {{
    param([string]$Src, [string]$Dst)
    $srcLong = To-LongPath $Src
    if (Test-Path -LiteralPath $srcLong -PathType Container) {{
        $dstLong = To-LongPath $Dst
        if (-not [System.IO.Directory]::Exists($dstLong)) {{
            [System.IO.Directory]::CreateDirectory($dstLong) | Out-Null
        }}
        & robocopy.exe $Src $Dst /E /R:2 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) {{
            throw "Robocopy gagal ($LASTEXITCODE) dari $Src ke $Dst"
        }}
    }} else {{
        $dstLong = To-LongPath $Dst
        $parentLong = To-LongPath (Split-Path -Parent $Dst)
        if (-not [System.IO.Directory]::Exists($parentLong)) {{
            [System.IO.Directory]::CreateDirectory($parentLong) | Out-Null
        }}
        [System.IO.File]::Copy($srcLong, $dstLong, $true)
    }}
}}

function Remove-ItemSafe {{
    param([string]$Path)
    $longPath = To-LongPath $Path
    for ($attempt = 1; $attempt -le 6; $attempt++) {{
        try {{
            if (Test-Path -LiteralPath $longPath -PathType Container) {{
                try {{
                    Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop
                    return
                }} catch {{
                    $emptyDir = Join-Path ([System.IO.Path]::GetTempPath()) ("wfa-empty-" + [guid]::NewGuid().ToString('N'))
                    New-Item -ItemType Directory -Path $emptyDir -Force | Out-Null
                    try {{
                        & robocopy.exe $emptyDir $Path /MIR /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
                        [System.IO.Directory]::Delete($longPath, $true)
                    }} finally {{
                        Remove-Item -LiteralPath $emptyDir -Force -ErrorAction SilentlyContinue
                    }}
                    return
                }}
            }} elseif ([System.IO.File]::Exists($longPath)) {{
                [System.IO.File]::Delete($longPath)
                return
            }} else {{
                return
            }}
        }} catch {{
            if ($attempt -eq 6) {{ throw }}
            Start-Sleep -Milliseconds 500
        }}
    }}
}}

Write-SwapLog "Swap dimulai: mode=$InstallMode from=$FromVersion to=$ToVersion parent_pid=$ParentPid"
if ($ParentPid -gt 0) {{
    Write-SwapLog "Menunggu proses induk PID=$ParentPid keluar..."
    for ($i = 0; $i -lt 160; $i++) {{
        $proc = Get-Process -Id $ParentPid -ErrorAction SilentlyContinue
        if (-not $proc) {{ break }}
        Start-Sleep -Milliseconds 250
    }}
    Start-Sleep -Milliseconds 1000
    Write-SwapLog "Proses induk sudah keluar; lanjut tahap backup."
}}

try {{
    if (-not (Test-Path -LiteralPath $BackupRoot)) {{
        New-Item -ItemType Directory -Path $BackupRoot -Force | Out-Null
    }}
    $Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $BackupDir = Join-Path $BackupRoot ("backup-" + $Stamp)
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null

    $StagedItems = @(Get-ChildItem -LiteralPath $StagingDir -Force | Where-Object {{ -not (Is-ProtectedName $_.Name) }})
    $StagedNames = @($StagedItems | ForEach-Object {{ $_.Name.ToLowerInvariant() }})
    $BackedUpNames = @()

    # 1. Backup existing non-protected items
    Write-SwapLog "Membuat cadangan ke $BackupDir..."
    $ExistingItems = @(Get-ChildItem -LiteralPath $TargetDir -Force | Where-Object {{ -not (Is-ProtectedName $_.Name) }})
    foreach ($item in $ExistingItems) {{
        if ($InstallMode -eq 'portable' -or ($StagedNames -contains $item.Name.ToLowerInvariant())) {{
            Copy-ItemSafe $item.FullName (Join-Path $BackupDir $item.Name)
            $BackedUpNames += $item.Name.ToLowerInvariant()
        }}
    }}
}}
catch {{
    $ErrMessage = "Gagal tahap backup: $($_.Exception.Message)"
    Write-SwapLog $ErrMessage
    Write-ReceiptJson @{{
        status = 'rolled_back'
        from_version = $FromVersion
        to_version = $ToVersion
        install_mode = $InstallMode
        error = $ErrMessage
        backup_dir = $BackupDir
        updated_at = (Get-Date).ToString('o')
    }}
    exit 1
}}

# 2. Atomic swap with automatic rollback on failure
try {{
    Write-SwapLog "Menukar berkas aplikasi ke $TargetDir..."
    if ($InstallMode -eq 'portable') {{
        foreach ($item in $ExistingItems) {{
            Remove-ItemSafe $item.FullName
        }}
    }}
    foreach ($item in $StagedItems) {{
        $dest = Join-Path $TargetDir $item.Name
        if ($InstallMode -eq 'source' -and (Test-Path -LiteralPath (To-LongPath $dest))) {{
            Remove-ItemSafe $dest
        }}
        Copy-ItemSafe $item.FullName $dest
    }}

    $VerifyPath = Join-Path $TargetDir $EntryPoint
    if (-not (Test-Path -LiteralPath (To-LongPath $VerifyPath))) {{
        throw "Entry point tidak ditemukan setelah pembaruan: $VerifyPath"
    }}
    Write-SwapLog "Verifikasi entry point berhasil: $VerifyPath"
}}
catch {{
    $ErrMessage = $_.Exception.Message
    Write-SwapLog "Swap gagal, memulai rollback: $ErrMessage"
    try {{
        # Rollback: remove swapped non-protected items and restore from $BackupDir
        $CurrentNonProtected = @(Get-ChildItem -LiteralPath $TargetDir -Force | Where-Object {{ -not (Is-ProtectedName $_.Name) }})
        foreach ($item in $CurrentNonProtected) {{
            if ($InstallMode -eq 'portable' -or ($StagedNames -contains $item.Name.ToLowerInvariant())) {{
                try {{ Remove-ItemSafe $item.FullName }} catch {{}}
            }}
        }}
        $BackupItems = @(Get-ChildItem -LiteralPath $BackupDir -Force)
        foreach ($item in $BackupItems) {{
            Copy-ItemSafe $item.FullName (Join-Path $TargetDir $item.Name)
        }}
        Write-SwapLog "Rollback selesai dari $BackupDir"
    }}
    catch {{
        $ErrMessage = "$ErrMessage | Rollback error: $($_.Exception.Message)"
        Write-SwapLog $ErrMessage
    }}
    Write-ReceiptJson @{{
        status = 'rolled_back'
        from_version = $FromVersion
        to_version = $ToVersion
        install_mode = $InstallMode
        error = $ErrMessage
        backup_dir = $BackupDir
        updated_at = (Get-Date).ToString('o')
    }}
    exit 1
}}

# 3. Record success receipt
Write-ReceiptJson @{{
    status = 'success'
    from_version = $FromVersion
    to_version = $ToVersion
    install_mode = $InstallMode
    backup_dir = $BackupDir
    updated_at = (Get-Date).ToString('o')
}}
Write-SwapLog "Pembaruan selesai (success) ke v$ToVersion."

# Cleanup old backups (keep latest 3)
try {{
    $OldBackups = @(Get-ChildItem -LiteralPath $BackupRoot -Directory | Sort-Object Name -Descending | Select-Object -Skip 3)
    foreach ($old in $OldBackups) {{
        try {{ Remove-ItemSafe $old.FullName }} catch {{}}
    }}
}} catch {{}}

# 4. Relaunch application if requested
if ($RelaunchExe -and (Test-Path -LiteralPath $RelaunchExe)) {{
    Write-SwapLog "Menjalankan ulang aplikasi: $RelaunchExe"
    if ($RelaunchArgs.Count -gt 0) {{
        Start-Process -FilePath $RelaunchExe -ArgumentList $RelaunchArgs -WorkingDirectory $TargetDir | Out-Null
    }} else {{
        Start-Process -FilePath $RelaunchExe -WorkingDirectory $TargetDir | Out-Null
    }}
}}

exit 0
"""


def write_swap_script(script_path: Path | str, script_text: str) -> Path:
    path = Path(script_path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    # UTF-8 with BOM ensures Windows PowerShell 5.1 parses non-ASCII characters reliably.
    path.write_text(script_text, encoding="utf-8-sig")
    return path


def launch_swap_script(
    script_path: Path | str,
    *,
    wait: bool = False,
    timeout: int = 120,
) -> subprocess.Popen | subprocess.CompletedProcess:
    """Launch the PowerShell swap script detached (or wait synchronously in tests)."""
    ps_exe = "powershell.exe"
    cmd = [
        ps_exe,
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(Path(script_path).resolve()),
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if wait:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=flags)
    # Note: CREATE_NO_WINDOW and DETACHED_PROCESS are mutually exclusive in Windows CreateProcess.
    detached = flags | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        creationflags=detached,
        close_fds=True,
    )
