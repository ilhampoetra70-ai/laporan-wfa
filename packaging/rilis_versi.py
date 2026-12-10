"""1-command release automation: SemVer bump, Portable/Source ZIP build, SHA-256, latest.json, and git tag/push."""
import argparse
import base64
from datetime import date
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_updater import extract_changelog_section
from app_version import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_UPDATE_REPO,
    PORTABLE_EXE_NAME,
    bump_version,
    format_version_label,
    normalize_version,
)
from portable import NETFX_EXE_CONFIG_XML


def _load_version_info_module():
    path = Path(__file__).resolve().parent / "version_info.py"
    spec = importlib.util.spec_from_file_location("wfa_version_info", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


generate_version_info = _load_version_info_module().generate_version_info

_APP_VER_RE = re.compile(r'(APP_VERSION\s*=\s*)["\'][^"\']+["\']')
_REL_DATE_RE = re.compile(r'(RELEASE_DATE\s*=\s*)["\'][^"\']+["\']')
_UNRELEASED_RE = re.compile(r"(##\s+\[Unreleased\][ \t]*\r?\n)(.*?)(?=\r?\n##\s+\[|\Z)", re.DOTALL)

SOURCE_EXCLUDE_DIRS = frozenset(
    {
        ".git",
        ".build",
        "build",
        "dist",
        "data",
        "exports",
        "backups",
        "__pycache__",
        "node_modules",
        ".impeccable",
        ".pytest_cache",
        "juli",
        "agustus",
        "september",
        "oktober wfa 2026",
        "november wfa 2026",
    }
)
SOURCE_EXCLUDE_FILES = frozenset(
    {
        "lohloh.png",
        "lohloh1.png",
        "picture1.jpg",
        "logo-bawaslu-ri.png",
        "retail_performance_analytical_brief.html",
        "updater-settings.json",
        "update-receipt.json",
        "desktop-state.json",
        "desktop-port.json",
        ".env",
    }
)
SOURCE_EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".pyd", ".log", ".lock", ".spec", ".pdf", ".docx")


def portable_zip_filename(version: str) -> str:
    """Return Portable ZIP filename using string concatenation (never Path.with_suffix)."""
    return f"Laporan-WFA-Portable-v{normalize_version(version)}-win64.zip"


def source_zip_filename(version: str) -> str:
    """Return Source ZIP filename using string concatenation (never Path.with_suffix)."""
    return f"Laporan-WFA-Source-v{normalize_version(version)}.zip"


def sha256_sidecar_path(zip_path: Path | str) -> Path:
    """Return '<zip_name>.sha256' without truncating dotted version segments."""
    path = Path(zip_path)
    return path.parent / (path.name + ".sha256")


def compute_file_sha256(file_path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(file_path).open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest().lower()


def write_sha256_sidecar(zip_path: Path) -> tuple[Path, str]:
    digest = compute_file_sha256(zip_path)
    sidecar = sha256_sidecar_path(zip_path)
    sidecar.write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    return sidecar, digest


def update_app_version_file(root: Path, new_version: str, release_date: str) -> Path:
    clean_ver = normalize_version(new_version)
    target = Path(root) / "app_version.py"
    text = target.read_text(encoding="utf-8")
    updated, count_ver = _APP_VER_RE.subn(rf'\g<1>"{clean_ver}"', text, count=1)
    updated, count_date = _REL_DATE_RE.subn(rf'\g<1>"{release_date}"', updated, count=1)
    if count_ver != 1 or count_date != 1:
        raise RuntimeError(f"Gagal memperbarui APP_VERSION/RELEASE_DATE di {target}.")
    target.write_text(updated, encoding="utf-8")
    return target


def update_changelog_file(
    root: Path,
    new_version: str,
    release_date: str,
    notes: str | None = None,
) -> Path:
    clean_ver = normalize_version(new_version)
    target = Path(root) / "CHANGELOG.md"
    if not target.is_file():
        body = notes.strip() if notes and notes.strip() else "### Changed\n- Pembaruan pemeliharaan."
        target.write_text(
            f"# Changelog\n\n## [Unreleased]\n\n## [{clean_ver}] - {release_date}\n\n{body}\n",
            encoding="utf-8",
        )
        return target

    text = target.read_text(encoding="utf-8")
    if re.search(rf"^##\s+\[?v?{re.escape(clean_ver)}\]?\b", text, re.MULTILINE):
        return target

    match = _UNRELEASED_RE.search(text)
    if match:
        unreleased_body = match.group(2).strip()
        if notes and notes.strip():
            section_body = notes.strip()
        elif unreleased_body:
            section_body = unreleased_body
        else:
            section_body = "### Changed\n- Pembaruan aplikasi dan perbaikan kualitas."
        replacement = f"## [Unreleased]\n\n## [{clean_ver}] - {release_date}\n\n{section_body}\n"
        updated = text[: match.start()] + replacement + text[match.end() :]
    else:
        section_body = notes.strip() if notes and notes.strip() else "### Changed\n- Pembaruan aplikasi."
        updated = text.rstrip() + f"\n\n## [{clean_ver}] - {release_date}\n\n{section_body}\n"
    target.write_text(updated, encoding="utf-8")
    return target


def _should_exclude_source(rel_path: Path) -> bool:
    for part in rel_path.parts[:-1]:
        if part.lower() in SOURCE_EXCLUDE_DIRS:
            return True
    name_lower = rel_path.name.lower()
    if name_lower in SOURCE_EXCLUDE_DIRS or name_lower in SOURCE_EXCLUDE_FILES:
        return True
    if name_lower.endswith(SOURCE_EXCLUDE_SUFFIXES) or name_lower.endswith(".pages.json"):
        return True
    if name_lower.startswith(".env."):
        return True
    return False


def build_source_zip(root: Path, version: str, output_dir: Path) -> tuple[Path, Path, str]:
    """Create clean Source ZIP (without user data, .git, build/dist, or personal documents)."""
    root = Path(root).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    zip_path = output_dir / source_zip_filename(version)
    if zip_path.exists():
        zip_path.unlink()

    files_added = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(root)
            if _should_exclude_source(rel):
                continue
            archive.write(path, rel.as_posix())
            files_added += 1

    if files_added == 0:
        raise RuntimeError("Tidak ada berkas sumber yang dikemas ke Source ZIP.")
    sidecar, digest = write_sha256_sidecar(zip_path)
    return zip_path, sidecar, digest


def _resolve_build_python(root: Path, no_install: bool = False) -> Path:
    if importlib.util.find_spec("PyInstaller") is not None and importlib.util.find_spec("webview") is not None:
        return Path(sys.executable)
    env_dir = root / ".build" / "portable-env"
    env_python = env_dir / "Scripts" / "python.exe"
    if not env_python.exists():
        import venv

        venv.EnvBuilder(with_pip=True).create(env_dir)
    if not no_install:
        subprocess.run(
            [str(env_python), "-m", "pip", "install", "-r", str(root / "requirements-build.txt")],
            check=True,
        )
    return env_python


DEFAULT_TIMESTAMP_URL = "http://timestamp.digicert.com"


def find_signtool() -> Path | None:
    """Locate Windows SDK signtool.exe from PATH or standard Windows Kits directories."""
    on_path = shutil.which("signtool") or shutil.which("signtool.exe")
    if on_path:
        return Path(on_path)
    kits_root = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Windows Kits" / "10" / "bin"
    if kits_root.is_dir():
        candidates = sorted(kits_root.glob("*/x64/signtool.exe"), reverse=True)
        if candidates:
            return candidates[0]
        fallback = kits_root / "x64" / "signtool.exe"
        if fallback.is_file():
            return fallback
    return None


def sign_windows_executable(
    exe_path: Path,
    *,
    pfx_path: Path,
    pfx_password: str = "",
    timestamp_url: str = DEFAULT_TIMESTAMP_URL,
    description: str = APP_NAME,
    signtool: Path | None = None,
) -> None:
    """Sign a Windows PE executable with Authenticode SHA-256 + RFC 3161 timestamp."""
    exe = Path(exe_path)
    pfx = Path(pfx_path)
    if not exe.is_file():
        raise FileNotFoundError(f"Berkas EXE untuk ditandatangani tidak ditemukan: {exe}")
    if not pfx.is_file():
        raise FileNotFoundError(f"Berkas sertifikat PFX tidak ditemukan: {pfx}")
    tool = signtool or find_signtool()
    if tool is None or not Path(tool).is_file():
        raise RuntimeError(
            "signtool.exe tidak ditemukan. Pasang Windows 10/11 SDK atau jalankan di GitHub Actions windows-latest."
        )

    cmd = [str(tool), "sign", "/fd", "SHA256", "/f", str(pfx)]
    if pfx_password:
        cmd += ["/p", pfx_password]
    if timestamp_url:
        cmd += ["/tr", timestamp_url, "/td", "SHA256"]
    if description:
        cmd += ["/d", description]
    cmd.append(str(exe))

    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        detail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if pfx_password:
            detail = detail.replace(pfx_password, "***")
        raise RuntimeError(f"Code signing gagal untuk {exe.name} (kode {proc.returncode}): {detail}")


def maybe_sign_portable_exe(
    app_dir: Path,
    exe_name: str = PORTABLE_EXE_NAME,
    *,
    env: dict[str, str] | None = None,
) -> bool:
    """Sign Portable EXE when CODESIGN_PFX_PATH or CODESIGN_PFX_BASE64 is configured."""
    source_env = os.environ if env is None else env
    pfx_path_str = (source_env.get("CODESIGN_PFX_PATH") or "").strip()
    pfx_b64 = (source_env.get("CODESIGN_PFX_BASE64") or "").strip()
    pfx_password = source_env.get("CODESIGN_PFX_PASSWORD") or ""
    timestamp_url = (source_env.get("CODESIGN_TIMESTAMP_URL") or DEFAULT_TIMESTAMP_URL).strip()
    required = (source_env.get("CODESIGN_REQUIRED") or "").strip().lower() in {"1", "true", "yes", "on"}

    if not pfx_path_str and not pfx_b64:
        if required:
            raise RuntimeError(
                "CODESIGN_REQUIRED aktif tetapi CODESIGN_PFX_PATH maupun CODESIGN_PFX_BASE64 belum diatur."
            )
        return False

    exe_path = Path(app_dir) / exe_name
    if pfx_path_str:
        sign_windows_executable(
            exe_path,
            pfx_path=Path(pfx_path_str),
            pfx_password=pfx_password,
            timestamp_url=timestamp_url,
            description=APP_NAME,
        )
        return True

    try:
        raw_pfx = base64.b64decode(pfx_b64, validate=True)
    except Exception as error:
        raise RuntimeError("CODESIGN_PFX_BASE64 tidak valid (bukan Base64 yang benar).") from error

    with tempfile.TemporaryDirectory(prefix="wfa-codesign-") as tmp_str:
        temp_pfx = Path(tmp_str) / "codesign.pfx"
        temp_pfx.write_bytes(raw_pfx)
        try:
            sign_windows_executable(
                exe_path,
                pfx_path=temp_pfx,
                pfx_password=pfx_password,
                timestamp_url=timestamp_url,
                description=APP_NAME,
            )
        finally:
            temp_pfx.unlink(missing_ok=True)
    return True


def write_portable_exe_config(app_dir: Path, exe_name: str = PORTABLE_EXE_NAME) -> Path:
    """Write <exe>.config with loadFromRemoteSources so MOTW-tagged releases load pythonnet cleanly."""
    app_dir = Path(app_dir)
    app_dir.mkdir(parents=True, exist_ok=True)
    target = app_dir / (exe_name + ".config")
    target.write_text(NETFX_EXE_CONFIG_XML, encoding="utf-8")
    return target


def build_portable_zip(
    root: Path,
    version: str,
    output_dir: Path,
    *,
    no_install: bool = False,
) -> tuple[Path, Path, str]:
    """Freeze Windows x64 Portable EXE via PyInstaller and package clean Portable ZIP."""
    if os.name != "nt" or platform.architecture()[0] != "64bit":
        raise RuntimeError("Build Portable EXE memerlukan Python Windows 64-bit.")
    root = Path(root).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    clean_ver = normalize_version(version)
    build_python = _resolve_build_python(root, no_install=no_install)

    with tempfile.TemporaryDirectory(prefix="wfa-release-build-") as tmp_str:
        build_dir = Path(tmp_str)
        from PIL import Image, ImageDraw

        icon = Image.new("RGBA", (256, 256), "#b42332")
        draw = ImageDraw.Draw(icon)
        draw.line([(58, 77), (90, 186), (128, 109), (167, 186), (199, 77)], fill="white", width=19, joint="curve")
        icon_path = build_dir / "wfa.ico"
        icon.save(icon_path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

        version_file = generate_version_info(build_dir / "version_info.txt", version=clean_ver)
        cmd = [
            str(build_python),
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--windowed",
            "--onedir",
            "--name",
            "Laporan WFA",
            "--icon",
            str(icon_path),
            "--version-file",
            str(version_file),
            "--distpath",
            str(build_dir / "dist"),
            "--workpath",
            str(build_dir / "work"),
            "--specpath",
            str(build_dir),
            "--paths",
            str(root),
        ]
        for source, target in [
            ("web", "web"),
            ("scripts/word-export.ps1", "scripts"),
            ("radar pemilu.png", "."),
            ("CHANGELOG.md", "."),
            ("PORTABLE.md", "."),
        ]:
            cmd += ["--add-data", str(root / source) + os.pathsep + target]
        for mod in ("PyQt5", "PyQt6", "PySide2", "PySide6", "cefpython3", "tkinter", "numpy", "pytest", "pdfplumber"):
            cmd += ["--exclude-module", mod]
        cmd.append(str(root / "portable.py"))

        log_path = build_dir / "pyinstaller.log"
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.run(cmd, cwd=build_dir, stdout=log, stderr=subprocess.STDOUT)
        if proc.returncode != 0:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-6000:]
            raise RuntimeError(f"PyInstaller build gagal (kode {proc.returncode}):\n{tail}")

        app_dir = build_dir / "dist" / "Laporan WFA"
        write_portable_exe_config(app_dir)
        signed = maybe_sign_portable_exe(app_dir)
        shutil.copy2(root / "PORTABLE.md", app_dir / "PORTABLE.md")
        shutil.copy2(root / "CHANGELOG.md", app_dir / "CHANGELOG.md")
        build_script = root / "scripts" / "build-portable.py"
        if build_script.is_file():
            subprocess.run(
                [str(build_python), str(build_script), "--licenses-only", str(app_dir / "third-party-licenses")],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
        (app_dir / "release-info.json").write_text(
            json.dumps(
                {
                    "app_name": APP_NAME,
                    "version": clean_ver,
                    "architecture": "windows-x64",
                    "renderer": "WebView2 Evergreen",
                    "signed": signed,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        zip_path = output_dir / portable_zip_filename(clean_ver)
        if zip_path.exists():
            zip_path.unlink()
        bundle_root_name = f"Laporan-WFA-Portable-v{clean_ver}-win64"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for item in sorted(app_dir.rglob("*")):
                if item.is_file():
                    arcname = f"{bundle_root_name}/{item.relative_to(app_dir).as_posix()}"
                    archive.write(item, arcname)

    sidecar, digest = write_sha256_sidecar(zip_path)
    return zip_path, sidecar, digest


def generate_latest_manifest(
    *,
    version: str,
    release_date: str,
    repo: str,
    release_notes: str,
    output_dir: Path,
    portable_info: tuple[Path, Path, str] | None = None,
    source_info: tuple[Path, Path, str] | None = None,
) -> Path:
    """Write dist/latest.json for rate-limit-free release checks."""
    clean_ver = normalize_version(version)
    tag = format_version_label(clean_ver)
    packages: dict[str, dict] = {}
    if portable_info is not None:
        zip_path, _, digest = portable_info
        packages["portable"] = {
            "filename": zip_path.name,
            "url": f"https://github.com/{repo}/releases/download/{tag}/{zip_path.name}",
            "sha256": digest,
            "size": zip_path.stat().st_size,
        }
    if source_info is not None:
        zip_path, _, digest = source_info
        packages["source"] = {
            "filename": zip_path.name,
            "url": f"https://github.com/{repo}/releases/download/{tag}/{zip_path.name}",
            "sha256": digest,
            "size": zip_path.stat().st_size,
        }

    manifest = {
        "app_name": APP_NAME,
        "version": clean_ver,
        "version_label": tag,
        "release_date": release_date,
        "release_notes": release_notes.strip(),
        "packages": packages,
    }
    manifest_path = Path(output_dir).resolve() / "latest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def run_tests(root: Path) -> None:
    env = {**os.environ, "APP_DISABLE_AUTO_UPDATE_CHECK": "1", "QT_QPA_PLATFORM": "offscreen"}
    subprocess.run([sys.executable, "-m", "unittest", "tests/portable_runtime_tests.py", "-v"], cwd=root, env=env, check=True)
    subprocess.run([sys.executable, "-m", "unittest", "tests/updater_tests.py", "-v"], cwd=root, env=env, check=True)
    subprocess.run([sys.executable, "-m", "unittest", "tests/onboarding_tests.py", "-v"], cwd=root, env=env, check=True)
    subprocess.run([sys.executable, "scripts/check-workspaces.py"], cwd=root, env=env, check=True)
    subprocess.run([sys.executable, "scripts/check-portable-bridge.py"], cwd=root, env=env, check=True)
    subprocess.run([sys.executable, "scripts/check-launcher.py"], cwd=root, env=env, check=True)


def run_git_release(root: Path, version: str, *, commit: bool, tag: bool, push: bool) -> None:
    clean_ver = normalize_version(version)
    tag_name = format_version_label(clean_ver)
    if commit:
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=root)
        if diff.returncode != 0:
            subprocess.run(["git", "commit", "-m", f"chore(release): {tag_name}"], cwd=root, check=True)
    if tag:
        existing = subprocess.run(["git", "tag", "-l", tag_name], cwd=root, capture_output=True, text=True, check=True)
        if existing.stdout.strip() == tag_name:
            raise RuntimeError(f"Tag git '{tag_name}' sudah ada.")
        subprocess.run(["git", "tag", "-a", tag_name, "-m", f"Release {APP_NAME} {tag_name}"], cwd=root, check=True)
    if push:
        subprocess.run(["git", "push", "origin", "main"], cwd=root, check=True)
        if tag:
            subprocess.run(["git", "push", "origin", tag_name], cwd=root, check=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Rilis versi Laporan WFA (bump, build, checksum, manifest, git).")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--bump", choices=("patch", "minor", "major"), help="Naikkan versi SemVer otomatis.")
    group.add_argument("--version", type=str, help="Set versi SemVer eksplisit (mis. 1.0.1).")
    parser.add_argument("--notes", type=str, default=None, help="Catatan rilis tambahan untuk CHANGELOG.md.")
    parser.add_argument("--repo", type=str, default=DEFAULT_UPDATE_REPO, help="Repositori GitHub owner/repo.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist", help="Folder output paket rilis.")
    parser.add_argument("--skip-portable", action="store_true", help="Lewati build Portable EXE ZIP.")
    parser.add_argument("--skip-source", action="store_true", help="Lewati pembuatan Source ZIP.")
    parser.add_argument("--skip-tests", action="store_true", help="Lewati unit test sebelum build.")
    parser.add_argument("--no-install", action="store_true", help="Pakai environment build yang sudah ada.")
    parser.add_argument("--git-commit", action="store_true", help="Commit perubahan versi ke git.")
    parser.add_argument("--git-tag", action="store_true", help="Buat annotated tag vX.Y.Z.")
    parser.add_argument("--git-push", action="store_true", help="Push main dan tag ke origin.")
    parser.add_argument("--publish", action="store_true", help="Aktifkan --git-commit, --git-tag, dan --git-push sekaligus.")
    args = parser.parse_args(argv)

    today = date.today().isoformat()
    target_version = normalize_version(APP_VERSION)
    if args.bump:
        target_version = bump_version(APP_VERSION, args.bump)
    elif args.version:
        target_version = bump_version(APP_VERSION, args.version)

    if args.bump or args.version:
        update_app_version_file(ROOT, target_version, today)
        update_changelog_file(ROOT, target_version, today, notes=args.notes)
        generate_version_info(ROOT / "packaging" / "version_info.txt", version=target_version)
        release_date = today
    else:
        generate_version_info(ROOT / "packaging" / "version_info.txt", version=target_version)
        from app_version import RELEASE_DATE as CURRENT_RELEASE_DATE

        release_date = CURRENT_RELEASE_DATE

    if not args.skip_tests:
        run_tests(ROOT)

    portable_info = None if args.skip_portable else build_portable_zip(ROOT, target_version, args.output_dir, no_install=args.no_install)
    source_info = None if args.skip_source else build_source_zip(ROOT, target_version, args.output_dir)

    notes = extract_changelog_section(ROOT / "CHANGELOG.md", target_version)
    manifest_path = generate_latest_manifest(
        version=target_version,
        release_date=release_date,
        repo=args.repo,
        release_notes=notes,
        output_dir=args.output_dir,
        portable_info=portable_info,
        source_info=source_info,
    )

    commit = args.git_commit or args.publish
    tag = args.git_tag or args.publish
    push = args.git_push or args.publish
    if commit or tag or push:
        run_git_release(ROOT, target_version, commit=commit, tag=tag, push=push)

    summary = {
        "version": target_version,
        "tag": format_version_label(target_version),
        "manifest": str(manifest_path),
        "portable_zip": str(portable_info[0]) if portable_info else None,
        "source_zip": str(source_info[0]) if source_info else None,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
