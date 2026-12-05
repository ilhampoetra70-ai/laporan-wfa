"""Comprehensive tests for versioning, changelog, updater security, PowerShell swap/rollback, and offscreen UI."""
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["APP_DISABLE_AUTO_UPDATE_CHECK"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _load_local(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


import app_updater as updater
import app_version
rilis_versi = _load_local("wfa_rilis_versi", ROOT / "packaging" / "rilis_versi.py")
build_version_info_text = _load_local("wfa_version_info", ROOT / "packaging" / "version_info.py").build_version_info_text
import server
import update_dialog


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, content in entries.items():
            zf.writestr(arcname, content)
    return buf.getvalue()


class _MockReleaseHandler(BaseHTTPRequestHandler):
    routes: dict[str, tuple[int, dict, bytes]] = {}
    requests_seen: list[tuple[str, dict]] = []

    def log_message(self, format, *args):
        return

    def do_GET(self):
        self.requests_seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
        entry = self.routes.get(self.path)
        if not entry:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'{"message":"Not Found"}')
            return
        status, headers, body = entry
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class UpdaterTestSuite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wfa-updater-tests-")
        self.addCleanup(self.tmp.cleanup)
        self.tmp_path = Path(self.tmp.name)

    def test_01_semver_parsing_comparison_bump_and_filenames(self):
        self.assertEqual(app_version.parse_version("1.0.0"), (1, 0, 0))
        self.assertEqual(app_version.parse_version("v2.10.3"), (2, 10, 3))
        self.assertEqual(app_version.format_version_label("1.2.3"), "v1.2.3")
        self.assertTrue(app_version.is_newer_version("1.0.1", "1.0.0"))
        self.assertTrue(app_version.is_newer_version("v1.1.0", "1.0.9"))
        self.assertTrue(app_version.is_newer_version("2.0.0", "1.99.99"))
        self.assertFalse(app_version.is_newer_version("1.0.0", "1.0.0"))
        self.assertFalse(app_version.is_newer_version("0.9.9", "1.0.0"))

        for bad in ("", "1.0", "1.0.0.1", "v1.2.x", "01.0.0", "1.-1.0"):
            with self.assertRaises(ValueError):
                app_version.parse_version(bad)

        self.assertEqual(app_version.bump_version("1.0.0", "patch"), "1.0.1")
        self.assertEqual(app_version.bump_version("1.0.9", "minor"), "1.1.0")
        self.assertEqual(app_version.bump_version("1.4.2", "major"), "2.0.0")
        self.assertEqual(app_version.bump_version("1.0.0", "v3.5.7"), "3.5.7")

        # Regression test: dotted version strings must NEVER be truncated by Path.with_suffix()
        p_zip = rilis_versi.portable_zip_filename("1.0.1")
        s_zip = rilis_versi.source_zip_filename("1.0.1")
        self.assertEqual(p_zip, "Laporan-WFA-Portable-v1.0.1-win64.zip")
        self.assertEqual(s_zip, "Laporan-WFA-Source-v1.0.1.zip")
        self.assertEqual(
            rilis_versi.sha256_sidecar_path(self.tmp_path / p_zip).name,
            "Laporan-WFA-Portable-v1.0.1-win64.zip.sha256",
        )
        self.assertEqual(
            rilis_versi.sha256_sidecar_path(self.tmp_path / s_zip).name,
            "Laporan-WFA-Source-v1.0.1.zip.sha256",
        )

        # Windows EXE metadata generator matches APP_VERSION
        vi_text = build_version_info_text("2.3.4")
        self.assertIn("filevers=(2, 3, 4, 0)", vi_text)
        self.assertIn("StringStruct('ProductVersion', '2.3.4')", vi_text)
        self.assertIn("StringStruct('OriginalFilename', 'Laporan WFA.exe')", vi_text)

    def test_02_changelog_extraction_and_bump(self):
        current_notes = updater.extract_changelog_section(ROOT / "CHANGELOG.md", app_version.APP_VERSION)
        self.assertTrue(
            any(h in current_notes for h in ("### Added", "### Fixed", "### Changed")),
            f"Unexpected changelog format: {current_notes!r}",
        )
        latest = updater.extract_changelog_section(ROOT / "CHANGELOG.md")
        self.assertEqual(latest, current_notes)
        v100_notes = updater.extract_changelog_section(ROOT / "CHANGELOG.md", "1.0.0")
        self.assertIn("app_updater.py", v100_notes)

        copy_root = self.tmp_path / "repo"
        copy_root.mkdir()
        shutil.copy2(ROOT / "app_version.py", copy_root / "app_version.py")
        (copy_root / "CHANGELOG.md").write_text(
            "# Changelog\n\n## [Unreleased]\n\n### Fixed\n- Perbaikan bug A.\n\n## [1.0.0] - 2026-12-05\n\n### Added\n- Rilis awal.\n",
            encoding="utf-8",
        )
        rilis_versi.update_app_version_file(copy_root, "1.0.1", "2026-12-06")
        rilis_versi.update_changelog_file(copy_root, "1.0.1", "2026-12-06")
        self.assertIn('APP_VERSION = "1.0.1"', (copy_root / "app_version.py").read_text(encoding="utf-8"))
        extracted = updater.extract_changelog_section(copy_root / "CHANGELOG.md", "1.0.1")
        self.assertIn("Perbaikan bug A.", extracted)

    def test_03_release_discovery_direct_fallback_and_403_404(self):
        httpd = HTTPServer(("127.0.0.1", 0), _MockReleaseHandler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close()))
        base_url = f"http://127.0.0.1:{httpd.server_port}"

        def rewrite_opener(req: Request, timeout: float):
            url = req.full_url
            if url.startswith("https://github.com/"):
                path = "/" + url.split("https://github.com/", 1)[1]
            elif url.startswith("https://api.github.com/"):
                path = "/api/" + url.split("https://api.github.com/", 1)[1]
            else:
                path = "/" + url.split("://", 1)[1].split("/", 1)[1]
            rewritten = Request(base_url + path, headers=dict(req.header_items()), method=req.get_method())
            return urlopen(rewritten, timeout=timeout)

        # 3a. Primary direct latest.json (no API call needed!)
        _MockReleaseHandler.requests_seen = []
        _MockReleaseHandler.routes = {
            "/owner/repo/releases/latest/download/latest.json": (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "version": "1.2.0",
                        "release_date": "2026-12-10",
                        "release_notes": "Rilis via latest.json langsung",
                        "packages": {
                            "portable": {
                                "url": f"{base_url}/pkg.zip",
                                "filename": "Laporan-WFA-Portable-v1.2.0-win64.zip",
                                "sha256": "a" * 64,
                                "size": 1024,
                            }
                        },
                    }
                ).encode("utf-8"),
            )
        }
        res = updater.check_for_updates(
            {"source_mode": "github", "github_repo": "owner/repo"},
            current_version="1.0.0",
            install_mode="portable",
            opener=rewrite_opener,
        )
        self.assertTrue(res["update_available"])
        self.assertEqual(res["latest_version"], "1.2.0")
        self.assertEqual(res["source_used"], "latest_json_direct")
        self.assertEqual(len(_MockReleaseHandler.requests_seen), 1)

        # 3b. Fallback to GitHub API when direct latest.json returns 404, forwarding Bearer token
        _MockReleaseHandler.requests_seen = []
        _MockReleaseHandler.routes = {
            "/owner/repo/releases/latest/download/latest.json": (404, {}, b"Not Found"),
            "/api/repos/owner/repo/releases/latest": (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "tag_name": "v1.3.0",
                        "published_at": "2026-12-12T00:00:00Z",
                        "body": "Catatan API fallback",
                        "assets": [
                            {
                                "name": "Laporan-WFA-Source-v1.3.0.zip",
                                "browser_download_url": f"{base_url}/src.zip",
                                "size": 2048,
                            },
                            {
                                "name": "Laporan-WFA-Source-v1.3.0.zip.sha256",
                                "browser_download_url": f"{base_url}/src.zip.sha256",
                            },
                        ],
                    }
                ).encode("utf-8"),
            ),
            "/src.zip.sha256": (200, {"Content-Type": "text/plain"}, ("b" * 64 + "  Laporan-WFA-Source-v1.3.0.zip").encode()),
        }
        res_api = updater.check_for_updates(
            {"source_mode": "github", "github_repo": "owner/repo", "github_token": "tok_secret_123"},
            current_version="1.0.0",
            install_mode="source",
            opener=rewrite_opener,
        )
        self.assertEqual(res_api["source_used"], "github_api")
        self.assertEqual(res_api["latest_version"], "1.3.0")
        self.assertEqual(res_api["asset"]["sha256"], "b" * 64)
        api_req_headers = _MockReleaseHandler.requests_seen[1][1]
        self.assertEqual(api_req_headers.get("authorization"), "Bearer tok_secret_123")

        # 3c. HTTP 403 rate limit / forbidden handling
        _MockReleaseHandler.routes = {
            "/owner/repo/releases/latest/download/latest.json": (404, {}, b"Not Found"),
            "/api/repos/owner/repo/releases/latest": (403, {}, b'{"message":"API rate limit exceeded"}'),
        }
        with self.assertRaises(updater.UpdateNetworkError) as ctx_403:
            updater.check_for_updates(
                {"source_mode": "github", "github_repo": "owner/repo"},
                current_version="1.0.0",
                install_mode="portable",
                opener=rewrite_opener,
            )
        self.assertEqual(ctx_403.exception.status_code, 403)
        self.assertIn("403", str(ctx_403.exception))

        # 3d. HTTP 404 handling
        _MockReleaseHandler.routes = {
            "/owner/repo/releases/latest/download/latest.json": (404, {}, b"Not Found"),
            "/api/repos/owner/repo/releases/latest": (404, {}, b'{"message":"Not Found"}'),
        }
        with self.assertRaises(updater.UpdateNetworkError) as ctx_404:
            updater.check_for_updates(
                {"source_mode": "github", "github_repo": "owner/repo"},
                current_version="1.0.0",
                install_mode="portable",
                opener=rewrite_opener,
            )
        self.assertEqual(ctx_404.exception.status_code, 404)

        # 3e. Local folder manifest mode
        local_repo = self.tmp_path / "local-releases"
        local_repo.mkdir()
        pkg_bytes = _make_zip_bytes({"server.py": b"# v1.4.0\n"})
        pkg_sha = hashlib.sha256(pkg_bytes).hexdigest()
        (local_repo / "Laporan-WFA-Source-v1.4.0.zip").write_bytes(pkg_bytes)
        (local_repo / "latest.json").write_text(
            json.dumps(
                {
                    "version": "1.4.0",
                    "packages": {
                        "source": {
                            "filename": "Laporan-WFA-Source-v1.4.0.zip",
                            "url": "Laporan-WFA-Source-v1.4.0.zip",
                            "sha256": pkg_sha,
                            "size": len(pkg_bytes),
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        res_local = updater.check_for_updates(
            {"source_mode": "local_folder", "local_folder": str(local_repo)},
            current_version="1.0.0",
            install_mode="source",
        )
        self.assertTrue(res_local["update_available"])
        self.assertEqual(res_local["source_used"], "local_folder")
        self.assertEqual(Path(res_local["asset"]["url"]).resolve(), (local_repo / "Laporan-WFA-Source-v1.4.0.zip").resolve())

    def test_04_sha256_verification_and_zip_slip_protection(self):
        sample = self.tmp_path / "sample.zip"
        raw = _make_zip_bytes({"app/hello.txt": b"halo dunia"})
        sample.write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(updater.verify_sha256(sample, digest), digest)
        self.assertEqual(updater.verify_sha256(sample, f"{digest.upper()}  sample.zip\n"), digest)
        with self.assertRaises(updater.UpdateIntegrityError):
            updater.verify_sha256(sample, "0" * 64)

        # Zip-Slip vectors must all be rejected before writing anything outside target
        for evil_name in ("../escape.txt", "a/../../escape.txt", "/etc/passwd", "C:/evil.txt", "..\\win_escape.txt"):
            evil_zip = self.tmp_path / "evil.zip"
            evil_zip.write_bytes(_make_zip_bytes({evil_name: b"PWN"}))
            dest = self.tmp_path / "extract_target"
            with self.assertRaises(updater.UpdateSecurityError, msg=f"Should reject {evil_name}"):
                updater.safe_extract_zip(evil_zip, dest)
            self.assertFalse((self.tmp_path / "escape.txt").exists())
            self.assertFalse((self.tmp_path / "win_escape.txt").exists())

    def test_05_real_powershell_atomic_swap_portable_source_and_rollback(self):
        # 5a. Portable mode atomic swap + protected data preservation
        portable_dir = self.tmp_path / "portable_app"
        (portable_dir / "_internal").mkdir(parents=True)
        (portable_dir / "data" / "workspaces").mkdir(parents=True)
        (portable_dir / "exports").mkdir(parents=True)
        (portable_dir / "Laporan WFA.exe").write_bytes(b"EXE-V1")
        (portable_dir / "_internal" / "old.dll").write_bytes(b"OLD-DLL")
        (portable_dir / "data" / "workspaces" / "2026-11.json").write_text('{"keep":"user"}', encoding="utf-8")
        (portable_dir / "exports" / "report.pdf").write_bytes(b"%PDF-USER")

        pkg_portable = self.tmp_path / "portable-v2.zip"
        pkg_portable.write_bytes(
            _make_zip_bytes(
                {
                    "Laporan-WFA-Portable-v1.1.0-win64/Laporan WFA.exe": b"EXE-V2",
                    "Laporan-WFA-Portable-v1.1.0-win64/_internal/new.dll": b"NEW-DLL",
                    "Laporan-WFA-Portable-v1.1.0-win64/release-info.json": json.dumps({"version": "1.1.0"}).encode(),
                    # Trap protected directory inside ZIP: must NEVER overwrite user data!
                    "Laporan-WFA-Portable-v1.1.0-win64/data/workspaces/2026-11.json": b'{"corrupted":true}',
                }
            )
        )
        staged = updater.stage_local_zip(pkg_portable, self.tmp_path / "stage_portable", install_mode="portable")
        backup_root = portable_dir / "data" / "update-backups"
        receipt_path = portable_dir / "data" / "update-receipt.json"
        script = updater.write_swap_script(
            self.tmp_path / "swap_portable.ps1",
            updater.build_swap_script(
                target_dir=portable_dir,
                staging_dir=staged["payload_dir"],
                backup_root=backup_root,
                receipt_path=receipt_path,
                install_mode="portable",
                from_version="1.0.0",
                to_version="1.1.0",
            ),
        )
        proc = updater.launch_swap_script(script, wait=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + "\n" + proc.stdout)
        self.assertEqual((portable_dir / "Laporan WFA.exe").read_bytes(), b"EXE-V2")
        self.assertTrue((portable_dir / "_internal" / "new.dll").is_file())
        self.assertFalse((portable_dir / "_internal" / "old.dll").exists())
        self.assertEqual((portable_dir / "data" / "workspaces" / "2026-11.json").read_text(encoding="utf-8"), '{"keep":"user"}')
        self.assertEqual((portable_dir / "exports" / "report.pdf").read_bytes(), b"%PDF-USER")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
        self.assertEqual(receipt["status"], "success")
        self.assertEqual(receipt["to_version"], "1.1.0")

        # 5b. Unpacked / Source mode atomic swap + .git & data protection
        source_dir = self.tmp_path / "source_app"
        (source_dir / ".git").mkdir(parents=True)
        (source_dir / "data").mkdir(parents=True)
        (source_dir / "server.py").write_text("# v1\n", encoding="utf-8")
        (source_dir / "app_version.py").write_text('APP_VERSION = "1.0.0"\n', encoding="utf-8")
        (source_dir / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        (source_dir / "data" / "settings.json").write_text('{"pegawai":"ilham"}', encoding="utf-8")

        pkg_source = self.tmp_path / "source-v2.zip"
        pkg_source.write_bytes(
            _make_zip_bytes(
                {
                    "server.py": b"# v2\n",
                    "app_version.py": b'APP_VERSION = "1.1.0"\n',
                    ".git/HEAD": b"HIJACKED",
                    "data/settings.json": b"WIPED",
                }
            )
        )
        staged_src = updater.stage_local_zip(pkg_source, self.tmp_path / "stage_source", install_mode="source")
        receipt_src = source_dir / "data" / "update-receipt.json"
        script_src = updater.write_swap_script(
            self.tmp_path / "swap_source.ps1",
            updater.build_swap_script(
                target_dir=source_dir,
                staging_dir=staged_src["payload_dir"],
                backup_root=source_dir / "data" / "update-backups",
                receipt_path=receipt_src,
                install_mode="source",
                from_version="1.0.0",
                to_version="1.1.0",
            ),
        )
        proc_src = updater.launch_swap_script(script_src, wait=True)
        self.assertEqual(proc_src.returncode, 0, proc_src.stderr + "\n" + proc_src.stdout)
        self.assertEqual((source_dir / "server.py").read_text(encoding="utf-8"), "# v2\n")
        self.assertEqual((source_dir / ".git" / "HEAD").read_text(encoding="utf-8"), "ref: refs/heads/main\n")
        self.assertEqual((source_dir / "data" / "settings.json").read_text(encoding="utf-8"), '{"pegawai":"ilham"}')
        self.assertEqual(json.loads(receipt_src.read_text(encoding="utf-8-sig"))["status"], "success")

        # 5c. Automatic rollback when main EXE is missing after swap
        rb_dir = self.tmp_path / "rollback_app"
        (rb_dir / "_internal").mkdir(parents=True)
        (rb_dir / "data").mkdir(parents=True)
        (rb_dir / "Laporan WFA.exe").write_bytes(b"ORIG-EXE-V1")
        (rb_dir / "_internal" / "orig.dll").write_bytes(b"ORIG-DLL")
        (rb_dir / "data" / "user.json").write_text('{"safe":true}', encoding="utf-8")

        broken_stage = self.tmp_path / "broken_stage"
        (broken_stage / "_internal").mkdir(parents=True)
        (broken_stage / "_internal" / "bad.dll").write_bytes(b"BAD-DLL")  # Missing Laporan WFA.exe!

        rb_receipt = rb_dir / "data" / "update-receipt.json"
        rb_script = updater.write_swap_script(
            self.tmp_path / "swap_rollback.ps1",
            updater.build_swap_script(
                target_dir=rb_dir,
                staging_dir=broken_stage,
                backup_root=rb_dir / "data" / "update-backups",
                receipt_path=rb_receipt,
                install_mode="portable",
                from_version="1.0.0",
                to_version="1.1.0",
            ),
        )
        proc_rb = updater.launch_swap_script(rb_script, wait=True)
        self.assertNotEqual(proc_rb.returncode, 0)
        self.assertEqual((rb_dir / "Laporan WFA.exe").read_bytes(), b"ORIG-EXE-V1")
        self.assertEqual((rb_dir / "_internal" / "orig.dll").read_bytes(), b"ORIG-DLL")
        self.assertFalse((rb_dir / "_internal" / "bad.dll").exists())
        self.assertEqual((rb_dir / "data" / "user.json").read_text(encoding="utf-8"), '{"safe":true}')
        receipt_rb = json.loads(rb_receipt.read_text(encoding="utf-8-sig"))
        self.assertEqual(receipt_rb["status"], "rolled_back")

    def test_06_update_dialog_offscreen_smoke_and_http_api(self):
        smoke = update_dialog.run_offscreen_smoke_test()
        self.assertTrue(smoke["ok"])

        prev_data = os.environ.get("WFA_DATA_DIR")
        test_data = self.tmp_path / "srv_data"
        os.environ["WFA_DATA_DIR"] = str(test_data)
        self.addCleanup(
            lambda: os.environ.__setitem__("WFA_DATA_DIR", prev_data)
            if prev_data is not None
            else os.environ.pop("WFA_DATA_DIR", None)
        )

        # Write a pending receipt to verify GET /status surfaces it and /receipt/ack clears it
        updater.write_update_receipt(
            {"status": "success", "from_version": "0.9.0", "to_version": app_version.APP_VERSION},
            data_dir=test_data,
        )
        httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.WFAAppServer)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close()))
        base = f"http://127.0.0.1:{httpd.server_port}"

        with urlopen(base + "/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
        self.assertIn("modal-update-dialog", html)
        self.assertIn("btn-open-update-dialog", html)
        self.assertIn(app_version.format_version_label(), html)

        with urlopen(base + "/updater.js", timeout=5) as resp:
            self.assertEqual(resp.status, 200)

        with urlopen(base + "/api/update/status", timeout=5) as resp:
            st = json.load(resp)
        self.assertEqual(st["app_version"], app_version.APP_VERSION)
        self.assertTrue(st["auto_check_disabled"])
        self.assertEqual(st["receipt"]["status"], "success")

        # Background check must be skipped when APP_DISABLE_AUTO_UPDATE_CHECK=1
        req_bg = Request(
            base + "/api/update/check",
            data=json.dumps({"background": True, "sync": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req_bg, timeout=5) as resp:
            bg_res = json.load(resp)
        self.assertFalse(bg_res["started"])
        self.assertTrue(bg_res["skipped"])

        # Settings save masks github_token in returned state
        req_set = Request(
            base + "/api/update/settings",
            data=json.dumps({"source_mode": "github", "github_repo": "ilhampoetra70-ai/laporan-wfa", "github_token": "ghp_test123"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req_set, timeout=5) as resp:
            set_res = json.load(resp)
        self.assertTrue(set_res["settings"]["has_github_token"])
        self.assertNotIn("github_token", set_res["settings"])

        # Acknowledge receipt
        req_ack = Request(
            base + "/api/update/receipt/ack",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req_ack, timeout=5) as resp:
            ack_res = json.load(resp)
        self.assertTrue(ack_res["acknowledged"])
        self.assertIsNone(ack_res["state"]["receipt"])

    def test_07_windows_long_path_extraction_and_swap(self):
        # Reproduce >260-char nested portable path with lxml iso_schematron XSL file
        deep_rel = (
            "_internal/lxml/isoschematron/resources/xsl/iso-schematron-xslt1/"
            "iso_schematron_skeleton_for_xslt1.xsl"
        )
        nested_target = (
            self.tmp_path
            / ("PROYEK_APP_BAWASLU_" + "A" * 30)
            / "Laporan-WFA-Portable-v1.0.0-win64"
            / "Laporan-WFA-Portable-v1.0.0-win64"
        )
        os.makedirs(updater._win_long_path(nested_target / "_internal" / "lxml" / "isoschematron" / "resources" / "xsl" / "iso-schematron-xslt1"), exist_ok=True)
        os.makedirs(updater._win_long_path(nested_target / "data"), exist_ok=True)
        with open(updater._win_long_path(nested_target / "Laporan WFA.exe"), "wb") as f:
            f.write(b"EXE-V1")
        with open(updater._win_long_path(nested_target / deep_rel), "wb") as f:
            f.write(b"<xsl:stylesheet>v1</xsl:stylesheet>")
        with open(updater._win_long_path(nested_target / "data" / "keep.txt"), "w", encoding="utf-8") as f:
            f.write("user-data")

        deep_zip = self.tmp_path / "long-path-v1.1.1.zip"
        deep_zip.write_bytes(
            _make_zip_bytes(
                {
                    "Laporan-WFA-Portable-v1.1.1-win64/Laporan WFA.exe": b"EXE-V2",
                    f"Laporan-WFA-Portable-v1.1.1-win64/{deep_rel}": b"<xsl:stylesheet>v2</xsl:stylesheet>",
                    "Laporan-WFA-Portable-v1.1.1-win64/release-info.json": json.dumps({"version": "1.1.1"}).encode(),
                }
            )
        )

        # Even if staging base itself is long, wrapper stripping + \\?\ extraction must succeed
        long_stage = self.tmp_path / ("stage_" + "S" * 90) / "p"
        staged = updater.stage_local_zip(deep_zip, long_stage, install_mode="portable")
        staged_xsl = staged["payload_dir"] / deep_rel
        self.assertGreater(len(str(staged_xsl)), 260)
        self.assertTrue(os.path.isfile(updater._win_long_path(staged_xsl)))

        target_xsl = nested_target / deep_rel
        self.assertGreater(len(str(target_xsl)), 260)
        receipt_path = nested_target / "data" / "update-receipt.json"
        script = updater.write_swap_script(
            self.tmp_path / "swap_long.ps1",
            updater.build_swap_script(
                target_dir=nested_target,
                staging_dir=staged["payload_dir"],
                backup_root=nested_target / "data" / "_bak",
                receipt_path=receipt_path,
                install_mode="portable",
                from_version="1.0.0",
                to_version="1.1.1",
            ),
        )
        proc = updater.launch_swap_script(script, wait=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + "\n" + proc.stdout)
        with open(updater._win_long_path(nested_target / "Laporan WFA.exe"), "rb") as f:
            self.assertEqual(f.read(), b"EXE-V2")
        with open(updater._win_long_path(target_xsl), "rb") as f:
            self.assertEqual(f.read(), b"<xsl:stylesheet>v2</xsl:stylesheet>")
        with open(updater._win_long_path(nested_target / "data" / "keep.txt"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "user-data")
        root_long = ("\\\\?\\" + os.path.abspath(str(self.tmp_path))) if os.name == "nt" else str(self.tmp_path)
        shutil.rmtree(root_long, ignore_errors=True)
        self.tmp_path.mkdir(exist_ok=True)

    def test_08_detached_swap_launch_executes_and_writes_receipt(self):
        app_dir = self.tmp_path / "detached_app"
        (app_dir / "data").mkdir(parents=True)
        (app_dir / "Laporan WFA.exe").write_bytes(b"EXE-V1")
        (app_dir / "data" / "user.json").write_text('{"ok":true}', encoding="utf-8")

        stage_dir = self.tmp_path / "detached_stage"
        stage_dir.mkdir(parents=True)
        (stage_dir / "Laporan WFA.exe").write_bytes(b"EXE-V2")

        receipt_path = app_dir / "data" / "update-receipt.json"
        script = updater.write_swap_script(
            self.tmp_path / "swap_detached.ps1",
            updater.build_swap_script(
                target_dir=app_dir,
                staging_dir=stage_dir,
                backup_root=app_dir / "data" / "_bak",
                receipt_path=receipt_path,
                install_mode="portable",
                from_version="1.1.1",
                to_version="1.1.2",
                parent_pid=0,
            ),
        )
        proc = updater.launch_swap_script(script, wait=False)
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline and not receipt_path.is_file():
            time.sleep(0.2)
        if proc.poll() is None:
            proc.wait(timeout=10)

        self.assertTrue(receipt_path.is_file(), "Detached PowerShell swap did not write update-receipt.json")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
        self.assertEqual(receipt["status"], "success")
        self.assertEqual((app_dir / "Laporan WFA.exe").read_bytes(), b"EXE-V2")
        self.assertEqual((app_dir / "data" / "user.json").read_text(encoding="utf-8"), '{"ok":true}')
        swap_log = app_dir / "data" / "logs" / "updater-swap.log"
        self.assertTrue(swap_log.is_file())
        self.assertIn("Pembaruan selesai (success)", swap_log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
