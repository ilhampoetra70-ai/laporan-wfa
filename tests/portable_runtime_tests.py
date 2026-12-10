"""Regression tests for Windows Mark-of-the-Web unblocking, .NET config, and startup diagnostics."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import portable


def _load_rilis_versi():
    spec = importlib.util.spec_from_file_location("wfa_rilis_versi_test", ROOT / "packaging" / "rilis_versi.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class PortableRuntimeTests(unittest.TestCase):
    def test_01_unblock_mark_of_the_web_strips_zone_identifier(self):
        with tempfile.TemporaryDirectory(prefix="wfa-test-motw-") as td:
            app = Path(td) / "Laporan WFA"
            pyrt = app / "_internal" / "pythonnet" / "runtime" / "Python.Runtime.dll"
            exe = app / "Laporan WFA.exe"
            pyd = app / "_internal" / "_ssl.pyd"
            cfg = app / "Laporan WFA.exe.config"
            clean = app / "_internal" / "keep.dll"
            txt = app / "notes.txt"
            for target, payload in [
                (pyrt, b"DLL-BYTES"),
                (exe, b"EXE-BYTES"),
                (pyd, b"PYD-BYTES"),
                (cfg, b"<configuration/>"),
                (clean, b"CLEAN-DLL"),
                (txt, b"hello"),
            ]:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)

            if os.name != "nt":
                self.assertEqual(portable.unblock_mark_of_the_web(app), 0)
                return

            tagged = (pyrt, exe, pyd, cfg, txt)
            for item in tagged:
                with open(portable._win_long_path(item) + ":Zone.Identifier", "w", encoding="ascii") as ads:
                    ads.write("[ZoneTransfer]\r\nZoneId=3\r\n")

            removed = portable.unblock_mark_of_the_web(app, app / "_internal")
            self.assertEqual(removed, 4)

            for item in (pyrt, exe, pyd, cfg):
                self.assertFalse(os.path.exists(portable._win_long_path(item) + ":Zone.Identifier"))
            # Non-binary .txt is untouched, and original binary contents remain intact
            self.assertTrue(os.path.exists(portable._win_long_path(txt) + ":Zone.Identifier"))
            self.assertEqual(pyrt.read_bytes(), b"DLL-BYTES")
            self.assertEqual(clean.read_bytes(), b"CLEAN-DLL")
            # Second pass is a no-op
            self.assertEqual(portable.unblock_mark_of_the_web(app), 0)

    def test_02_ensure_exe_config_creates_valid_config_and_preserves_existing(self):
        with tempfile.TemporaryDirectory(prefix="wfa-test-cfg-") as td:
            exe = Path(td) / "Laporan WFA v1.2.1.exe"
            exe.write_bytes(b"stub")

            cfg = portable.ensure_exe_config(exe)
            if os.name != "nt":
                self.assertIsNone(cfg)
                return

            expected = (Path(td) / "Laporan WFA v1.2.1.exe.config").resolve()
            self.assertEqual(cfg, expected)
            self.assertTrue(expected.is_file())
            root = ET.fromstring(expected.read_text(encoding="utf-8"))
            node = root.find("./runtime/loadFromRemoteSources")
            self.assertIsNotNone(node)
            self.assertEqual(node.attrib.get("enabled"), "true")

            # Existing custom config must not be overwritten
            custom_xml = "<configuration><custom /></configuration>\n"
            expected.write_text(custom_xml, encoding="utf-8")
            self.assertEqual(portable.ensure_exe_config(exe), expected)
            self.assertEqual(expected.read_text(encoding="utf-8"), custom_xml)

    def test_03_netfx_version_checks_registry_threshold(self):
        fake_key = MagicMock()
        fake_key.__enter__.return_value = fake_key
        fake_key.__exit__.return_value = False

        with patch("winreg.OpenKey", return_value=fake_key), patch("winreg.QueryValueEx", return_value=(528040, 4)):
            self.assertEqual(portable.netfx_version(), 528040)

        with patch("winreg.OpenKey", return_value=fake_key), patch("winreg.QueryValueEx", return_value=(379893, 4)):
            with self.assertRaises(RuntimeError) as ctx:
                portable.netfx_version()
            self.assertIn(".NET Framework", str(ctx.exception))

        with patch("winreg.OpenKey", side_effect=FileNotFoundError):
            with self.assertRaises(RuntimeError) as ctx:
                portable.netfx_version()
            self.assertIn("https://dotnet.microsoft.com/download/dotnet-framework/net48", str(ctx.exception))

    def test_04_format_startup_error_explains_python_runtime_loader(self):
        err = RuntimeError(
            "Failed to resolve Python.Runtime.Loader.Initialize from C:\\app\\_internal\\pythonnet\\runtime\\Python.Runtime.dll"
        )
        msg = portable.format_startup_error(err)
        self.assertIn("Mark of the Web", msg)
        self.assertIn("Laporan WFA.exe.config", msg)
        self.assertIn("Unblock-File", msg)
        self.assertIn("Python.Runtime.Loader.Initialize", msg)

        other = portable.format_startup_error(RuntimeError("Port sibuk"))
        self.assertEqual(
            other,
            "Port sibuk\n\nPeriksa folder data/logs atau baca PORTABLE.md. Tidak ada data yang dipindahkan otomatis.",
        )

    def test_05_release_bundler_writes_portable_exe_config(self):
        rilis = _load_rilis_versi()
        with tempfile.TemporaryDirectory(prefix="wfa-test-relcfg-") as td:
            app_dir = Path(td) / "Laporan WFA"
            cfg_path = rilis.write_portable_exe_config(app_dir)
            self.assertEqual(cfg_path, app_dir / "Laporan WFA.exe.config")
            root = ET.fromstring(cfg_path.read_text(encoding="utf-8"))
            node = root.find("./runtime/loadFromRemoteSources")
            self.assertIsNotNone(node)
            self.assertEqual(node.attrib.get("enabled"), "true")

    def test_06_code_signing_hook_skips_when_unconfigured_and_enforces_required(self):
        rilis = _load_rilis_versi()
        with tempfile.TemporaryDirectory(prefix="wfa-test-sign-") as td:
            app_dir = Path(td) / "Laporan WFA"
            app_dir.mkdir(parents=True, exist_ok=True)
            (app_dir / "Laporan WFA.exe").write_bytes(b"MZ-stub")

            self.assertFalse(rilis.maybe_sign_portable_exe(app_dir, env={}))
            with self.assertRaises(RuntimeError) as ctx:
                rilis.maybe_sign_portable_exe(app_dir, env={"CODESIGN_REQUIRED": "1"})
            self.assertIn("CODESIGN_REQUIRED", str(ctx.exception))

    def test_07_code_signing_hook_decodes_base64_signs_and_scrubs_password(self):
        import base64
        import types

        rilis = _load_rilis_versi()
        with tempfile.TemporaryDirectory(prefix="wfa-test-sign2-") as td:
            tmp = Path(td)
            app_dir = tmp / "Laporan WFA"
            app_dir.mkdir(parents=True, exist_ok=True)
            exe = app_dir / "Laporan WFA.exe"
            exe.write_bytes(b"MZ-stub")
            fake_tool = tmp / "signtool.exe"
            fake_tool.write_bytes(b"tool")
            seen_cmds = []
            seen_pfx_paths = []

            def fake_run(cmd, **kwargs):
                seen_cmds.append(list(cmd))
                pfx_idx = cmd.index("/f") + 1
                pfx_file = Path(cmd[pfx_idx])
                seen_pfx_paths.append(pfx_file)
                self.assertEqual(pfx_file.read_bytes(), b"FAKE-PFX-CONTENT")
                return types.SimpleNamespace(returncode=0, stdout="Successfully signed", stderr="")

            env = {
                "CODESIGN_PFX_BASE64": base64.b64encode(b"FAKE-PFX-CONTENT").decode("ascii"),
                "CODESIGN_PFX_PASSWORD": "super-secret-password",
                "CODESIGN_TIMESTAMP_URL": "http://timestamp.example.test",
            }
            with patch.object(rilis, "find_signtool", return_value=fake_tool), patch.object(rilis.subprocess, "run", side_effect=fake_run):
                self.assertTrue(rilis.maybe_sign_portable_exe(app_dir, env=env))

            self.assertEqual(len(seen_cmds), 1)
            cmd = seen_cmds[0]
            self.assertIn("/fd", cmd)
            self.assertIn("SHA256", cmd)
            self.assertIn("/tr", cmd)
            self.assertIn("http://timestamp.example.test", cmd)
            self.assertIn("/td", cmd)
            self.assertFalse(seen_pfx_paths[0].exists(), "Temporary PFX file must be removed after signing")

            # Verify password scrubbing on failure
            def fail_run(cmd, **kwargs):
                return types.SimpleNamespace(returncode=1, stdout="", stderr="Error with super-secret-password")

            with patch.object(rilis, "find_signtool", return_value=fake_tool), patch.object(rilis.subprocess, "run", side_effect=fail_run):
                with self.assertRaises(RuntimeError) as ctx:
                    rilis.maybe_sign_portable_exe(app_dir, env=env)
                self.assertNotIn("super-secret-password", str(ctx.exception))
                self.assertIn("***", str(ctx.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
