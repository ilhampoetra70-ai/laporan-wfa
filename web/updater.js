/* In-app updater UI controller: non-blocking startup check, release notes, progress, and local ZIP install. */
(() => {
  let updateState = null;
  let pollTimer = null;
  let settingsPopulated = false;

  function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (!n) return '0 B';
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  }

  function syncSourceVisibility() {
    const mode = $('update-source-mode')?.value || 'github';
    if ($('update-group-repo')) $('update-group-repo').hidden = mode !== 'github';
    if ($('update-group-token')) $('update-group-token').hidden = mode !== 'github';
    if ($('update-group-manifest')) $('update-group-manifest').hidden = mode !== 'manifest_url';
    if ($('update-group-folder')) $('update-group-folder').hidden = mode !== 'local_folder';
  }

  function populateSettingsForm(state) {
    if (!state?.settings) return;
    const s = state.settings;
    $('update-source-mode').value = s.source_mode || 'github';
    $('update-github-repo').value = s.github_repo || '';
    $('update-github-token').value = s.has_github_token ? '__KEEP__' : '';
    $('update-github-token').placeholder = s.has_github_token
      ? 'Token tersimpan (kosongkan untuk menghapus, atau ganti baru)'
      : 'Kosongkan jika memakai rilis publik atau pertahankan token tersimpan';
    $('update-manifest-url').value = s.manifest_url || '';
    $('update-local-folder').value = s.local_folder || '';
    $('update-auto-check').checked = s.auto_check_on_startup !== false;
    syncSourceVisibility();
    settingsPopulated = true;
  }

  function renderUpdateState(state) {
    if (!state) return;
    updateState = state;

    const versionLabel = state.version_label || 'v1.0.0';
    if ($('header-version-label')) $('header-version-label').textContent = versionLabel;
    if ($('settings-version-summary')) {
      $('settings-version-summary').textContent =
        `Versi terpasang ${versionLabel} (${state.install_mode_label || state.install_mode}) · Periksa rilis terbaru atau pasang paket pembaruan ZIP secara aman.`;
    }
    if (document.title && !document.title.includes(versionLabel)) {
      document.title = `Laporan Kinerja WFA ${versionLabel} — Bawaslu Tojo Una-Una`;
    }

    const last = state.last_check;
    const available = Boolean(last && last.update_available);
    if ($('update-badge-dot')) $('update-badge-dot').hidden = !available;

    if ($('update-modal-subtitle')) {
      $('update-modal-subtitle').textContent = `${versionLabel} · ${state.install_mode_label || state.install_mode}`;
    }
    if ($('update-installed-version')) $('update-installed-version').textContent = versionLabel;
    if ($('update-install-mode')) {
      $('update-install-mode').textContent = state.install_mode === 'portable' ? 'Portable EXE' : 'Source / Unpacked';
    }
    if ($('update-latest-version')) {
      $('update-latest-version').textContent = last ? last.latest_version_label : 'Belum diperiksa';
    }

    const banner = $('update-status-banner');
    const titleEl = $('update-status-title');
    const detailEl = $('update-status-detail');
    if (banner && titleEl && detailEl) {
      banner.classList.remove('is-available', 'is-error', 'is-success');
      if (state.phase === 'error' && state.error_message) {
        banner.classList.add('is-error');
        titleEl.textContent = state.status_message || 'Pembaruan gagal';
        detailEl.textContent = state.error_message;
      } else if (state.phase === 'ready_to_restart') {
        banner.classList.add('is-success');
        titleEl.textContent = 'Pembaruan siap diterapkan';
        detailEl.textContent = state.status_message || 'Aplikasi akan memulai ulang otomatis.';
      } else if (available) {
        banner.classList.add('is-available');
        titleEl.textContent = `Pembaruan ${last.latest_version_label} tersedia`;
        const assetSize = last.asset?.size ? ` · Ukuran ${formatBytes(last.asset.size)}` : '';
        detailEl.textContent = `Sumber: ${last.source_used || last.source_mode}${assetSize}. Folder data/ dan konfigurasi pengguna tetap dipertahankan.`;
      } else if (last) {
        banner.classList.add('is-success');
        titleEl.textContent = `Sudah versi terbaru (${versionLabel})`;
        detailEl.textContent = `Terakhir diperiksa melalui ${last.source_used || last.source_mode}.`;
      } else {
        titleEl.textContent = state.status_message || 'Siap memeriksa pembaruan';
        detailEl.textContent = 'Data kerja di folder data/ dan konfigurasi tetap aman selama proses pembaruan.';
      }
    }

    const showProgress = state.busy || ['downloading', 'extracting', 'applying', 'ready_to_restart'].includes(state.phase);
    if ($('update-progress-wrap')) {
      $('update-progress-wrap').hidden = !showProgress;
      if (showProgress) {
        const pct = Math.max(0, Math.min(100, Number(state.progress_percent || 0)));
        $('update-progress-bar').value = pct;
        $('update-progress-label').textContent = state.status_message || 'Memproses…';
        $('update-progress-text').textContent = state.total_bytes
          ? `${pct}% (${formatBytes(state.downloaded_bytes)} / ${formatBytes(state.total_bytes)})`
          : `${pct}%`;
      }
    }

    if ($('update-changelog')) {
      const notes = (last && last.release_notes) || state.local_changelog || 'Belum ada catatan rilis.';
      $('update-changelog').textContent = notes;
    }
    if ($('update-release-meta')) {
      if (last && last.release_date) {
        $('update-release-meta').textContent = `Rilis ${last.latest_version_label} · ${last.release_date}`;
      } else if (state.release_date) {
        $('update-release-meta').textContent = `Rilis ${versionLabel} · ${state.release_date}`;
      } else {
        $('update-release-meta').textContent = '';
      }
    }

    if ($('btn-update-check')) $('btn-update-check').disabled = Boolean(state.busy);
    if ($('btn-update-local-zip')) $('btn-update-local-zip').disabled = Boolean(state.busy);
    if ($('btn-update-install')) {
      const hasAsset = Boolean(last && last.asset && last.asset.url);
      $('btn-update-install').disabled = Boolean(state.busy) || !available || !hasAsset;
    }

    if (!settingsPopulated || !$('modal-update-dialog')?.open) {
      populateSettingsForm(state);
    }
  }

  async function refreshStatus() {
    const state = await fetchJSON('/api/update/status');
    renderUpdateState(state);
    return state;
  }

  function startPolling() {
    stopPolling();
    pollTimer = setInterval(async () => {
      try {
        const state = await refreshStatus();
        if (!state.busy) stopPolling();
      } catch {
        stopPolling();
      }
    }, 350);
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  async function handleReceipt(state) {
    const receipt = state?.receipt;
    if (!receipt) return;
    if (receipt.status === 'success') {
      showToast(
        `Aplikasi berhasil diperbarui dari v${receipt.from_version || '?'} ke v${receipt.to_version || state.app_version}.`,
        'success',
        12000
      );
    } else if (receipt.status === 'rolled_back') {
      showToast(
        `Pembaruan gagal dan dikembalikan otomatis ke versi sebelumnya (${receipt.error || 'lihat log'}).`,
        'error',
        16000
      );
    }
    try {
      await fetchJSON('/api/update/receipt/ack', postOptions({}));
    } catch {
      // Ignore cleanup failure; user already saw the notification.
    }
  }

  async function flushBeforeUpdate() {
    try {
      if (typeof flushAllDiskChanges === 'function') {
        const ok = await flushAllDiskChanges();
        if (!ok) return false;
      }
      if (typeof lemburState !== 'undefined' && lemburState.ready && typeof flushLembur === 'function') {
        const okLembur = await flushLembur();
        if (!okLembur) return false;
      }
    } catch {
      return false;
    }
    return true;
  }

  async function checkNow() {
    try {
      const res = await fetchJSON('/api/update/check', postOptions({ background: false }));
      if (res?.state) renderUpdateState(res.state);
      if (res?.started) startPolling();
    } catch (error) {
      showToast(`Pemeriksaan pembaruan gagal: ${error.message}`, 'error');
    }
  }

  async function installNow() {
    const targetLabel = updateState?.last_check?.latest_version_label || 'versi baru';
    if (!confirm(`Pasang pembaruan ${targetLabel} sekarang? Aplikasi akan menutup sementara, membackup versi lama, lalu memulai ulang otomatis.`)) {
      return;
    }
    if (!await flushBeforeUpdate()) return;
    try {
      const res = await fetchJSON('/api/update/install', postOptions({}));
      if (res?.state) renderUpdateState(res.state);
      if (res?.started) startPolling();
    } catch (error) {
      showToast(`Pemasangan pembaruan gagal: ${error.message}`, 'error', 14000);
    }
  }

  async function installLocalZip(file) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.zip')) {
      showToast('Pilih berkas paket pembaruan berformat .zip.', 'error');
      return;
    }
    if (!confirm(`Pasang pembaruan dari berkas "${file.name}"? Folder data/ dan konfigurasi tetap aman.`)) {
      return;
    }
    if (!await flushBeforeUpdate()) return;
    try {
      if ($('update-progress-wrap')) {
        $('update-progress-wrap').hidden = false;
        $('update-progress-bar').value = 30;
        $('update-progress-label').textContent = `Mengunggah & memverifikasi ${file.name}…`;
        $('update-progress-text').textContent = formatBytes(file.size);
      }
      const res = await fetchJSON(
        '/api/update/install-local',
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/zip',
            'X-Update-Filename': encodeURIComponent(file.name),
          },
          body: file,
        },
        180000
      );
      if (res?.state) renderUpdateState(res.state);
      showToast('Paket pembaruan lokal siap. Aplikasi akan memulai ulang otomatis.', 'success', 12000);
    } catch (error) {
      await refreshStatus().catch(() => {});
      showToast(`Gagal memasang ZIP lokal: ${error.message}`, 'error', 14000);
    }
  }

  async function saveSettings(event) {
    event.preventDefault();
    const errEl = $('update-settings-error');
    if (errEl) errEl.hidden = true;
    const payload = {
      source_mode: $('update-source-mode').value,
      github_repo: $('update-github-repo').value.trim(),
      github_token: $('update-github-token').value,
      manifest_url: $('update-manifest-url').value.trim(),
      local_folder: $('update-local-folder').value.trim(),
      auto_check_on_startup: $('update-auto-check').checked,
    };
    try {
      const state = await fetchJSON('/api/update/settings', postOptions(payload));
      settingsPopulated = false;
      renderUpdateState(state);
      populateSettingsForm(state);
      showToast('Pengaturan sumber pembaruan disimpan.', 'success');
    } catch (error) {
      if (errEl) {
        errEl.textContent = error.message;
        errEl.hidden = false;
      }
    }
  }

  function openUpdateModal() {
    settingsPopulated = false;
    refreshStatus().catch(() => {});
    openDialog('modal-update-dialog');
  }

  function closeUpdateModal() {
    stopPolling();
    const dialog = $('modal-update-dialog');
    if (dialog && dialog.open) dialog.close();
    document.body.style.overflow = '';
  }

  async function initUpdater() {
    const dialog = $('modal-update-dialog');
    if (!dialog) return;

    $('btn-open-update-dialog')?.addEventListener('click', openUpdateModal);
    $('btn-settings-open-update')?.addEventListener('click', openUpdateModal);
    $('btn-close-update-modal')?.addEventListener('click', closeUpdateModal);
    dialog.addEventListener('close', () => {
      stopPolling();
      document.body.style.overflow = '';
    });

    $('btn-update-check')?.addEventListener('click', checkNow);
    $('btn-update-install')?.addEventListener('click', installNow);
    $('btn-update-local-zip')?.addEventListener('click', () => $('update-local-zip-input')?.click());
    $('update-local-zip-input')?.addEventListener('change', async event => {
      const file = event.target.files?.[0];
      event.target.value = '';
      if (file) await installLocalZip(file);
    });
    $('update-source-mode')?.addEventListener('change', syncSourceVisibility);
    $('form-update-settings')?.addEventListener('submit', saveSettings);

    try {
      const state = await refreshStatus();
      await handleReceipt(state);
      if (!state.auto_check_disabled && state.settings?.auto_check_on_startup) {
        setTimeout(() => {
          fetchJSON('/api/update/check', postOptions({ background: true }))
            .then(res => {
              if (res?.state) renderUpdateState(res.state);
              if (res?.started) {
                setTimeout(() => refreshStatus().catch(() => {}), 1800);
              }
            })
            .catch(() => {});
        }, 1500);
      }
    } catch {
      // Non-blocking startup: ignore transient errors during initial page load.
    }
  }

  document.addEventListener('DOMContentLoaded', initUpdater);
})();
