"""Single source of truth for application metadata and SemVer helpers."""
import re

APP_NAME = "Laporan WFA"
APP_FULL_TITLE = "Laporan Kinerja WFA"
APP_SLUG = "laporan-wfa"
APP_COMPANY = "Bawaslu Kabupaten Tojo Una-Una"
APP_DESCRIPTION = "Aplikasi Laporan Kinerja WFA & Dokumen Lembur Lokal"
APP_VERSION = "1.2.3"
RELEASE_DATE = "2026-12-10"
DEFAULT_UPDATE_REPO = "ilhampoetra70-ai/laporan-wfa"
PORTABLE_EXE_NAME = "Laporan WFA.exe"

_SEMVER_RE = re.compile(r"^[vV]?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def parse_version(value: str) -> tuple[int, int, int]:
    """Parse a strict SemVer MAJOR.MINOR.PATCH string (optional leading 'v')."""
    if not isinstance(value, str):
        raise ValueError(f"Versi harus berupa teks, bukan {type(value).__name__}.")
    cleaned = value.strip()
    match = _SEMVER_RE.fullmatch(cleaned)
    if not match:
        raise ValueError(f"Format versi SemVer tidak valid: {value!r} (harus MAJOR.MINOR.PATCH).")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def normalize_version(value: str) -> str:
    """Return canonical 'MAJOR.MINOR.PATCH' string without leading 'v'."""
    major, minor, patch = parse_version(value)
    return f"{major}.{minor}.{patch}"


def is_newer_version(candidate: str, current: str = APP_VERSION) -> bool:
    """Return True when candidate SemVer is strictly greater than current."""
    return parse_version(candidate) > parse_version(current)


def bump_version(current: str, target: str) -> str:
    """Bump current SemVer by 'patch', 'minor', 'major', or set explicit SemVer."""
    major, minor, patch = parse_version(current)
    if not isinstance(target, str) or not target.strip():
        raise ValueError("Target bump versi tidak boleh kosong.")
    mode = target.strip().lower()
    if mode == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if mode == "minor":
        return f"{major}.{minor + 1}.0"
    if mode == "major":
        return f"{major + 1}.0.0"
    return normalize_version(target)


def format_version_label(version: str = APP_VERSION) -> str:
    """Format a SemVer string as 'vX.Y.Z'."""
    return f"v{normalize_version(version)}"


def version_tuple(version: str = APP_VERSION) -> tuple[int, int, int, int]:
    """Return 4-part Windows file/product version tuple (MAJOR, MINOR, PATCH, 0)."""
    major, minor, patch = parse_version(version)
    return major, minor, patch, 0
