"""Application update dialog controller, API state machine, and offscreen smoke test."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time

import app_updater as updater
from app_version import (
    APP_FULL_TITLE,
    APP_NAME,
    APP_VERSION,
    PORTABLE_EXE_NAME,
    RELEASE_DATE,
    format_version_label,
)


class UpdateDialogController:
    """Thread-safe state manager for the in-app update dialog."""

    def __init__(
        self,
        *,
        app_root: Path | str | None = None,
        data_dir: Path | str | None = None,
        install_mode: str | None = None,
        shutdown_callback=None,
    ):
        self._lock = threading.RLock()
        self.app_root = updater.get_app_root(app_root)
        self.data_dir = updater.get_data_dir(data_dir, app_dir=self.app_root)
        self.install_mode = install_mode or updater.detect_install_mode(self.app_root)
        self._shutdown_callback = shutdown_callback

        self._busy = False
        self._phase = "idle"
        self._progress_percent = 0
        self._downloaded_bytes = 0
        self._total_bytes = 0
        self._status_message = "Siap memeriksa pembaruan."
        self._error_message = ""
        self._last_check: dict | None = None
        self._worker: threading.Thread | None = None

    def set_shutdown_callback(self, callback) -> None:
        with self._lock:
            self._shutdown_callback = callback

    def _trigger_shutdown(self, delay: float = 0.6) -> None:
        with self._lock:
            cb = self._shutdown_callback
        if not cb:
            return

        def _run():
            time.sleep(delay)
            try:
                cb()
            except Exception:
                pass

        threading.Thread(target=_run, name="wfa-update-shutdown", daemon=True).start()

    def _install_mode_label(self) -> str:
        if self.install_mode == "portable":
            return "Portable (EXE Windows x64)"
        return "Unpacked / Source (Python)"

    def get_state(self) -> dict:
        with self._lock:
            settings = updater.load_update_settings(self.data_dir)
            receipt = updater.read_update_receipt(self.data_dir)
            local_notes = updater.extract_changelog_section(
                updater.find_changelog_path(self.app_root), APP_VERSION
            )
            return {
                "app_name": APP_NAME,
                "app_full_title": APP_FULL_TITLE,
                "app_version": APP_VERSION,
                "version_label": format_version_label(APP_VERSION),
                "release_date": RELEASE_DATE,
                "install_mode": self.install_mode,
                "install_mode_label": self._install_mode_label(),
                "app_root": str(self.app_root),
                "data_dir": str(self.data_dir),
                "auto_check_disabled": updater.is_auto_update_check_disabled(),
                "settings": updater.public_update_settings(settings),
                "busy": self._busy,
                "phase": self._phase,
                "progress_percent": self._progress_percent,
                "downloaded_bytes": self._downloaded_bytes,
                "total_bytes": self._total_bytes,
                "status_message": self._status_message,
                "error_message": self._error_message,
                "local_changelog": local_notes,
                "last_check": self._last_check,
                "receipt": receipt,
            }

    def update_settings(self, payload: dict) -> dict:
        with self._lock:
            if self._busy:
                raise updater.UpdateError("Tunggu proses pembaruan selesai sebelum mengubah pengaturan.")
            updater.save_update_settings(payload, data_dir=self.data_dir)
            return self.get_state()

    def acknowledge_receipt(self) -> dict:
        with self._lock:
            removed = updater.acknowledge_update_receipt(self.data_dir)
            return {"acknowledged": removed, "state": self.get_state()}

    def start_check(self, *, background: bool = False, sync: bool = False, opener=None) -> dict:
        with self._lock:
            settings = updater.load_update_settings(self.data_dir)
            if background and (
                updater.is_auto_update_check_disabled() or not settings.get("auto_check_on_startup", True)
            ):
                return {"started": False, "skipped": True, "state": self.get_state()}
            if self._busy:
                return {"started": False, "busy": True, "state": self.get_state()}
            self._busy = True
            self._phase = "checking"
            self._progress_percent = 0
            self._downloaded_bytes = 0
            self._total_bytes = 0
            self._error_message = ""
            self._status_message = "Memeriksa pembaruan terbaru…"

        def _work():
            try:
                result = updater.check_for_updates(
                    settings=settings,
                    current_version=APP_VERSION,
                    install_mode=self.install_mode,
                    opener=opener,
                )
                with self._lock:
                    self._last_check = result
                    self._phase = "idle"
                    if result["update_available"]:
                        self._status_message = (
                            f"Tersedia pembaruan {result['latest_version_label']} "
                            f"(terpasang {result['current_version_label']})."
                        )
                    else:
                        self._status_message = f"Aplikasi sudah menggunakan versi terbaru ({result['current_version_label']})."
            except Exception as error:
                with self._lock:
                    if background:
                        self._phase = "idle"
                        self._error_message = ""
                        self._status_message = "Siap memeriksa pembaruan."
                    else:
                        self._phase = "error"
                        self._error_message = str(error)
                        self._status_message = "Pemeriksaan pembaruan gagal."
            finally:
                with self._lock:
                    self._busy = False

        if sync:
            _work()
            return {"started": True, "skipped": False, "state": self.get_state()}

        thread = threading.Thread(target=_work, name="wfa-update-check", daemon=True)
        with self._lock:
            self._worker = thread
        thread.start()
        return {"started": True, "skipped": False, "state": self.get_state()}

    def _relaunch_command(self) -> tuple[str, list[str]]:
        if self.install_mode == "portable":
            exe_path = self.app_root / PORTABLE_EXE_NAME
            return str(exe_path), []
        if getattr(sys, "frozen", False):
            return "", []
        entry_script = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else (self.app_root / "server.py")
        if entry_script.is_file():
            args = [str(entry_script)] + [arg for arg in sys.argv[1:] if arg != "--no-browser"]
            return sys.executable, args
        return "", []

    def _prepare_swap_from_staged(self, staged: dict, to_version: str, launch_swap: bool) -> dict:
        relaunch_exe, relaunch_args = self._relaunch_command()
        backup_root = self.data_dir / "_bak"
        receipt_path = updater.receipt_file_path(self.data_dir)
        script_path = staged["payload_dir"].parent / "apply-update.ps1"
        script_text = updater.build_swap_script(
            target_dir=self.app_root,
            staging_dir=staged["payload_dir"],
            backup_root=backup_root,
            receipt_path=receipt_path,
            install_mode=self.install_mode,
            from_version=APP_VERSION,
            to_version=to_version,
            parent_pid=os.getpid() if launch_swap else 0,
            entry_point=staged["entry_point"],
            relaunch_exe=relaunch_exe if launch_swap else "",
            relaunch_args=relaunch_args if launch_swap else [],
        )
        updater.write_swap_script(script_path, script_text)
        if launch_swap:
            updater.launch_swap_script(script_path, wait=False)
            self._trigger_shutdown(delay=0.6)
        return {
            "script_path": str(script_path),
            "to_version": to_version,
            "install_mode": self.install_mode,
            "launched": bool(launch_swap),
        }

    def start_install(self, *, sync: bool = False, launch_swap: bool = True, opener=None) -> dict:
        with self._lock:
            if self._busy:
                raise updater.UpdateError("Proses pembaruan lain sedang berjalan.")
            if not self._last_check:
                raise updater.UpdateError("Periksa pembaruan terlebih dahulu sebelum memasang.")
            if not self._last_check.get("update_available"):
                raise updater.UpdateError("Tidak ada pembaruan baru untuk dipasang.")
            asset = self._last_check.get("asset") or {}
            asset_url = str(asset.get("url") or "").strip()
            if not asset_url:
                raise updater.UpdateError(
                    f"Rilis tidak menyediakan paket unduhan untuk mode '{self.install_mode}'."
                )
            expected_sha = str(asset.get("sha256") or "").strip()
            to_version = str(self._last_check.get("latest_version") or APP_VERSION)
            settings = updater.load_update_settings(self.data_dir)
            token = str(settings.get("github_token") or "")

            self._busy = True
            self._phase = "downloading"
            self._progress_percent = 2
            self._downloaded_bytes = 0
            self._total_bytes = int(asset.get("size") or 0)
            self._error_message = ""
            self._status_message = f"Mengunduh pembaruan v{to_version}…"

        def _work():
            staging_root = Path(tempfile.gettempdir()) / "wfa-upd" / f"v{to_version}"
            zip_dest = staging_root / (asset.get("filename") or f"update-v{to_version}.zip")
            try:
                if staging_root.exists():
                    shutil.rmtree(updater._win_long_path(staging_root), ignore_errors=True)
                staging_root.mkdir(parents=True, exist_ok=True)

                def _on_progress(done: int, total: int):
                    with self._lock:
                        self._downloaded_bytes = done
                        if total > 0:
                            self._total_bytes = total
                            pct = int((done / total) * 80)
                            self._progress_percent = max(2, min(80, pct))
                        else:
                            self._progress_percent = min(75, self._progress_percent + 2)

                updater.download_update_package(
                    asset_url,
                    zip_dest,
                    expected_sha256=expected_sha or None,
                    token=token,
                    progress_callback=_on_progress,
                    opener=opener,
                )
                with self._lock:
                    self._phase = "extracting"
                    self._progress_percent = 88
                    self._status_message = "Memverifikasi & mengekstrak paket pembaruan…"

                extract_dir = staging_root / "p"
                staged = updater.stage_local_zip(
                    zip_dest,
                    extract_dir,
                    install_mode=self.install_mode,
                    expected_sha256=expected_sha or None,
                )
                with self._lock:
                    self._phase = "applying"
                    self._progress_percent = 96
                    self._status_message = f"Menerapkan pembaruan v{to_version}…"

                self._prepare_swap_from_staged(staged, to_version, launch_swap=launch_swap)
                with self._lock:
                    self._phase = "ready_to_restart"
                    self._progress_percent = 100
                    self._status_message = (
                        f"Pembaruan v{to_version} siap. Aplikasi akan memulai ulang secara otomatis."
                    )
            except Exception as error:
                with self._lock:
                    self._phase = "error"
                    self._error_message = str(error)
                    self._status_message = "Pemasangan pembaruan gagal."
            finally:
                with self._lock:
                    self._busy = False

        if sync:
            _work()
            return {"started": True, "state": self.get_state()}

        thread = threading.Thread(target=_work, name="wfa-update-install", daemon=True)
        with self._lock:
            self._worker = thread
        thread.start()
        return {"started": True, "state": self.get_state()}

    def install_from_local_zip(
        self,
        zip_bytes: bytes,
        *,
        filename: str = "local-update.zip",
        expected_sha256: str | None = None,
        launch_swap: bool = True,
    ) -> dict:
        if not isinstance(zip_bytes, (bytes, bytearray)) or len(zip_bytes) < 22:
            raise updater.UpdateError("Berkas ZIP pembaruan tidak valid atau kosong.")
        with self._lock:
            if self._busy:
                raise updater.UpdateError("Proses pembaruan lain sedang berjalan.")
            self._busy = True
            self._phase = "extracting"
            self._progress_percent = 45
            self._downloaded_bytes = len(zip_bytes)
            self._total_bytes = len(zip_bytes)
            self._error_message = ""
            self._status_message = f"Memverifikasi berkas ZIP lokal ({filename})…"

        staging_root = Path(tempfile.gettempdir()) / "wfa-upd" / "local"
        try:
            if staging_root.exists():
                shutil.rmtree(updater._win_long_path(staging_root), ignore_errors=True)
            staging_root.mkdir(parents=True, exist_ok=True)
            safe_name = Path(filename or "local-update.zip").name or "local-update.zip"
            zip_path = staging_root / safe_name
            zip_path.write_bytes(zip_bytes)

            staged = updater.stage_local_zip(
                zip_path,
                staging_root / "p",
                install_mode=self.install_mode,
                expected_sha256=expected_sha256,
            )
            to_version = staged["version"] or APP_VERSION
            with self._lock:
                self._phase = "applying"
                self._progress_percent = 92
                self._status_message = f"Menerapkan paket lokal v{to_version}…"
            swap_info = self._prepare_swap_from_staged(staged, to_version, launch_swap=launch_swap)
            with self._lock:
                self._phase = "ready_to_restart"
                self._progress_percent = 100
                self._status_message = (
                    f"Paket lokal v{to_version} siap dipasang. Aplikasi akan memulai ulang."
                )
            return {"ok": True, "swap": swap_info, "state": self.get_state()}
        except Exception as error:
            with self._lock:
                self._phase = "error"
                self._error_message = str(error)
                self._status_message = "Pemasangan ZIP lokal gagal."
            raise
        finally:
            with self._lock:
                self._busy = False


_CONTROLLER_LOCK = threading.Lock()
_CONTROLLER: UpdateDialogController | None = None


def get_controller() -> UpdateDialogController:
    """Return singleton UpdateDialogController aligned with current WFA_DATA_DIR."""
    global _CONTROLLER
    current_data = updater.get_data_dir()
    with _CONTROLLER_LOCK:
        if _CONTROLLER is None or _CONTROLLER.data_dir != current_data:
            _CONTROLLER = UpdateDialogController(data_dir=current_data)
        return _CONTROLLER


def run_offscreen_smoke_test() -> dict:
    """Validate update dialog controller & HTML assets in headless/offscreen mode."""
    prev = os.environ.get("APP_DISABLE_AUTO_UPDATE_CHECK")
    os.environ["APP_DISABLE_AUTO_UPDATE_CHECK"] = "1"
    tmp = tempfile.TemporaryDirectory(prefix="wfa-update-smoke-")
    try:
        ctrl = UpdateDialogController(data_dir=Path(tmp.name) / "data")
        state = ctrl.get_state()
        assert state["app_version"] == APP_VERSION
        assert state["auto_check_disabled"] is True
        bg = ctrl.start_check(background=True, sync=True)
        assert bg["skipped"] is True

        web_dir = Path(__file__).resolve().parent / "web"
        html = (web_dir / "index.html").read_text(encoding="utf-8")
        for element_id in (
            "btn-open-update-dialog",
            "modal-update-dialog",
            "btn-update-check",
            "btn-update-install",
            "btn-update-local-zip",
            "update-progress-bar",
            "update-changelog",
            "form-update-settings",
        ):
            assert element_id in html, f"Elemen dialog pembaruan tidak ditemukan di index.html: {element_id}"
        assert (web_dir / "updater.js").is_file(), "Berkas web/updater.js tidak ditemukan."
        return {"ok": True, "version": state["version_label"], "install_mode": state["install_mode"]}
    finally:
        tmp.cleanup()
        if prev is None:
            os.environ.pop("APP_DISABLE_AUTO_UPDATE_CHECK", None)
        else:
            os.environ["APP_DISABLE_AUTO_UPDATE_CHECK"] = prev
