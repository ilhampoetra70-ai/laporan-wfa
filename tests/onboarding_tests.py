"""Tests for first-run onboarding profile wizard backend, migration safety, and HTML assets."""
import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["APP_DISABLE_AUTO_UPDATE_CHECK"] = "1"

import generator
import lembur_store
import project_store as store
import server


class OnboardingTestSuite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wfa-onboarding-tests-")
        self.addCleanup(self.tmp.cleanup)
        self.prev_data = os.environ.get("WFA_DATA_DIR")
        self.prev_export = os.environ.get("WFA_EXPORT_DIR")
        self.prev_disable = os.environ.get("WFA_DISABLE_ONBOARDING")

        self.data_dir = Path(self.tmp.name) / "data"
        self.export_dir = Path(self.tmp.name) / "exports"
        os.environ["WFA_DATA_DIR"] = str(self.data_dir)
        os.environ["WFA_EXPORT_DIR"] = str(self.export_dir)
        os.environ.pop("WFA_DISABLE_ONBOARDING", None)

        store.ROOT = self.data_dir.resolve()
        lembur_store.store.ROOT = self.data_dir.resolve()
        server.EXPORT_ROOT = self.export_dir.resolve()

        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.WFAAppServer)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._cleanup_server)

    def _cleanup_server(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        if self.prev_data is None:
            os.environ.pop("WFA_DATA_DIR", None)
        else:
            os.environ["WFA_DATA_DIR"] = self.prev_data
        if self.prev_export is None:
            os.environ.pop("WFA_EXPORT_DIR", None)
        else:
            os.environ["WFA_EXPORT_DIR"] = self.prev_export
        if self.prev_disable is None:
            os.environ.pop("WFA_DISABLE_ONBOARDING", None)
        else:
            os.environ["WFA_DISABLE_ONBOARDING"] = self.prev_disable

    def request(self, method: str, path: str, payload: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=5)
        raw = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if raw is not None else {}
        conn.request(method, path, raw, headers)
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp.status, body

    def test_01_fresh_install_needs_onboarding_and_generic_defaults(self):
        self.assertNotIn("Muh Ilham", generator.DEFAULT_PEGAWAI["nama"])
        self.assertNotIn("Ibrahim", generator.DEFAULT_PEGAWAI["atasan_langsung"])
        self.assertEqual(generator.DEFAULT_PEGAWAI["link_dok"], "")
        self.assertNotIn("IBRAHIM", lembur_store.DEFAULT_LEMBUR_HEADER["nama_atasan"])

        status, body = self.request("GET", "/api/settings")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["needsOnboarding"])
        self.assertFalse(data["onboardingCompleted"])
        self.assertFalse(data["onboardingDisabled"])

    def test_02_existing_v100_settings_upgrade_skips_onboarding(self):
        legacy_settings = {
            "pegawai": dict(generator.DEFAULT_PEGAWAI, nama="Pengguna Lama"),
            "customPresets": [],
            "rencanaPresets": [],
            "autofill": {"version": 1, "enabled": True, "learn": True, "items": [], "blocked": []},
            "revision": 3,
        }
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "settings.json").write_text(json.dumps(legacy_settings), encoding="utf-8")

        status, body = self.request("GET", "/api/settings")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["onboardingCompleted"])
        self.assertFalse(data["needsOnboarding"])

    def test_03_complete_onboarding_persists_profile_lembur_defaults_and_workspace(self):
        payload = {
            "pegawai": {
                "nama": "Siti Rahmawati, S.AP",
                "status_pegawai": "PPPK",
                "nip": "199403152024212008",
                "jabatan": "Analis Sumber Daya Manusia Aparatur",
                "unit_kerja": "Sekretariat Bawaslu Kota Palu",
                "atasan_langsung": "Drs. Hendra Wijaya",
                "jabatan_atasan": "Kepala Sekretariat",
                "kota_ttd": "Palu",
                "link_dok": "https://example.org/dok",
                "rencana_default": "Menyusun laporan kinerja harian",
            },
            "lemburDefaults": {
                "instansi_lengkap": "Bawaslu Kota Palu",
                "instansi_header": "BAWASLU KOTA PALU",
                "nip_atasan": "19760412 200312 1 002",
            },
            "year": 2026,
            "month": 12,
            "weekdays": [0, 2, 4],
        }
        status, body = self.request("POST", "/api/onboarding/complete", payload)
        self.assertEqual(status, 200, body.decode("utf-8", errors="replace"))
        res = json.loads(body)
        self.assertFalse(res["skipped"])
        self.assertTrue(res["settings"]["onboardingCompleted"])
        self.assertEqual(res["settings"]["pegawai"]["nama"], "Siti Rahmawati, S.AP")
        self.assertEqual(res["workspace"]["year"], 2026)
        self.assertEqual(res["workspace"]["month"], 12)
        self.assertEqual(res["workspace"]["weekdays"], [0, 2, 4])
        self.assertTrue(len(res["workspace"]["items"]) > 0)

        # Verify subsequent /api/settings shows needsOnboarding == False
        _, st_body = self.request("GET", "/api/settings")
        self.assertFalse(json.loads(st_body)["needsOnboarding"])

        # Verify /api/lembur/default inherits the configured profile and instansi
        _, lem_body = self.request("GET", "/api/lembur/default?year=2026&month=12")
        lem_data = json.loads(lem_body)
        self.assertEqual(lem_data["header"]["nama_pelaksana"], "Siti Rahmawati, S.AP")
        self.assertEqual(lem_data["header"]["instansi_header"], "BAWASLU KOTA PALU")
        self.assertEqual(lem_data["header"]["nama_atasan"], "Drs. Hendra Wijaya")
        self.assertEqual(lem_data["header"]["nip_atasan"], "19760412 200312 1 002")

    def test_04_skip_onboarding_and_env_disable_flag(self):
        status, body = self.request("POST", "/api/onboarding/complete", {"skip": True})
        self.assertEqual(status, 200)
        res = json.loads(body)
        self.assertTrue(res["skipped"])
        self.assertTrue(res["settings"]["onboardingCompleted"])

        _, st_body = self.request("GET", "/api/settings")
        self.assertFalse(json.loads(st_body)["needsOnboarding"])

        # Fresh data dir + WFA_DISABLE_ONBOARDING=1 suppresses onboarding
        fresh_dir = Path(self.tmp.name) / "fresh_disabled"
        store.ROOT = fresh_dir.resolve()
        os.environ["WFA_DISABLE_ONBOARDING"] = "1"
        _, st_disabled = self.request("GET", "/api/settings")
        parsed = json.loads(st_disabled)
        self.assertTrue(parsed["onboardingDisabled"])
        self.assertFalse(parsed["needsOnboarding"])

    def test_05_html_and_js_assets_served(self):
        status, html_bytes = self.request("GET", "/")
        self.assertEqual(status, 200)
        html = html_bytes.decode("utf-8")
        for marker in (
            "modal-onboarding-wizard",
            "btn-open-onboarding-wizard",
            "onboarding.js",
            "onb-nama",
            "onb-step-5",
            "onboarding-step-counter",
            'closedby="none"',
        ):
            self.assertIn(marker, html)

        status_js, js_bytes = self.request("GET", "/onboarding.js")
        self.assertEqual(status_js, 200)
        self.assertIn("maybeShowOnboardingWizard", js_bytes.decode("utf-8"))

    def test_06_onboarding_replaces_existing_placeholder_wfa_and_lembur_workspaces(self):
        # Simulate fresh-startup placeholder workspaces saved before user completes onboarding
        ws_items = generator.generate_schedule_items(2026, 12, [1, 4], generator.DEFAULT_PEGAWAI)
        store.save(
            "2026-12",
            {
                "version": 1,
                "year": 2026,
                "month": 12,
                "weekdays": [1, 4],
                "items": ws_items,
                "pegawai": dict(generator.DEFAULT_PEGAWAI),
            },
            0,
        )
        lws = lembur_store.default_lembur(2026, 12, generator.DEFAULT_PEGAWAI)
        lembur_store.save("2026-12", lws, 0)

        # User completes onboarding targeting a DIFFERENT initial month (2026-11)
        payload = {
            "pegawai": {
                "nama": "Ahmad Fauzi, S.H",
                "status_pegawai": "PNS",
                "nip": "199208102019031004",
                "jabatan": "Analis Hukum",
                "unit_kerja": "Sekretariat Bawaslu Kabupaten Donggala",
                "atasan_langsung": "Ir. Rahmat Hidayat",
                "jabatan_atasan": "Kepala Sekretariat",
                "kota_ttd": "Donggala",
                "link_dok": "https://drive.google.com/drive/folders/test",
            },
            "lemburDefaults": {
                "instansi_lengkap": "Bawaslu Kabupaten Donggala",
                "instansi_header": "BAWASLU KABUPATEN DONGGALA",
                "nip_atasan": "19750202 200112 1 001",
            },
            "year": 2026,
            "month": 11,
            "weekdays": [1, 3],
        }
        status, body = self.request("POST", "/api/onboarding/complete", payload)
        self.assertEqual(status, 200, body.decode("utf-8", errors="replace"))

        # Both the chosen month (2026-11) and previously auto-created placeholder month (2026-12) must use real profile
        ws_dec = store.load("2026-12")
        self.assertIsNotNone(ws_dec)
        self.assertEqual(ws_dec["pegawai"]["nama"], "Ahmad Fauzi, S.H")
        self.assertEqual(ws_dec["pegawai"]["unit_kerja"], "Sekretariat Bawaslu Kabupaten Donggala")

        # Existing placeholder Dokumen Lembur workspace must also be updated
        lws_dec = lembur_store.load("2026-12")
        self.assertIsNotNone(lws_dec)
        self.assertEqual(lws_dec["header"]["nama_pelaksana"], "Ahmad Fauzi, S.H")
        self.assertEqual(lws_dec["header"]["instansi_header"], "BAWASLU KABUPATEN DONGGALA")
        self.assertEqual(lws_dec["header"]["nama_atasan"], "Ir. Rahmat Hidayat")


if __name__ == "__main__":
    unittest.main(verbosity=2)
