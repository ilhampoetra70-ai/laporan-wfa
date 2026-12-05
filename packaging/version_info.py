"""Generate Windows VSVersionInfo metadata file synchronized with app_version.py."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_version import (
    APP_COMPANY,
    APP_DESCRIPTION,
    APP_NAME,
    APP_VERSION,
    PORTABLE_EXE_NAME,
    normalize_version,
    version_tuple,
)


def build_version_info_text(version: str = APP_VERSION) -> str:
    """Build PyInstaller VSVersionInfo resource text for the given SemVer."""
    clean_version = normalize_version(version)
    quad = version_tuple(clean_version)
    quad_str = f"{quad[0]}.{quad[1]}.{quad[2]}.{quad[3]}"
    # Escape backslashes/quotes safely for Python literal embedding
    return (
        "# UTF-8\n"
        "# Generated automatically from app_version.py; do not edit manually.\n"
        "VSVersionInfo(\n"
        "  ffi=FixedFileInfo(\n"
        f"    filevers={quad},\n"
        f"    prodvers={quad},\n"
        "    mask=0x3F,\n"
        "    flags=0x0,\n"
        "    OS=0x40004,\n"
        "    fileType=0x1,\n"
        "    subtype=0x0,\n"
        "    date=(0, 0)\n"
        "  ),\n"
        "  kids=[\n"
        "    StringFileInfo([\n"
        "      StringTable(\n"
        "        '040904B0',\n"
        "        [\n"
        f"          StringStruct('CompanyName', {APP_COMPANY!r}),\n"
        f"          StringStruct('FileDescription', {APP_DESCRIPTION!r}),\n"
        f"          StringStruct('FileVersion', {quad_str!r}),\n"
        f"          StringStruct('InternalName', {APP_NAME!r}),\n"
        f"          StringStruct('OriginalFilename', {PORTABLE_EXE_NAME!r}),\n"
        f"          StringStruct('ProductName', {APP_NAME!r}),\n"
        f"          StringStruct('ProductVersion', {clean_version!r}),\n"
        "        ]\n"
        "      )\n"
        "    ]),\n"
        "    VarFileInfo([VarStruct('Translation', [1033, 1200])])\n"
        "  ]\n"
        ")\n"
    )


def generate_version_info(output_path: Path | str | None = None, version: str = APP_VERSION) -> Path:
    """Write VSVersionInfo text to output_path (default: packaging/version_info.txt)."""
    target = Path(output_path) if output_path is not None else (Path(__file__).resolve().parent / "version_info.txt")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_version_info_text(version), encoding="utf-8")
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Generate Windows EXE version metadata from app_version.py.")
    parser.add_argument("--output", type=Path, default=None, help="Output file path (default: packaging/version_info.txt)")
    parser.add_argument("--version", type=str, default=APP_VERSION, help="Override SemVer (default: app_version.APP_VERSION)")
    args = parser.parse_args(argv)
    written = generate_version_info(args.output, version=args.version)
    print(f"Generated Windows version metadata: {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
