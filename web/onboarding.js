/* 3-step first-run onboarding wizard for new installations and profile setup. */
(() => {
  const GENERIC_PLACEHOLDERS = new Set([
    'Nama Pegawai',
    '199001012020011001',
    'Jabatan Pegawai',
    'Unit Kerja / Instansi',
    'Nama Atasan Langsung',
    'Jabatan Atasan Langsung',
    'Kota',
  ]);

  let currentStep = 1;
  let wizardBusy = false;
  let parafUploading = false;
  let openedOnce = false;

  function cleanValue(val) {
    const s = String(val || '').trim();
    return GENERIC_PLACEHOLDERS.has(s) ? '' : s;
  }

  function showError(message) {
    const el = $('onboarding-error');
    if (!el) return;
    el.textContent = message || '';
    el.hidden = !message;
  }

  function syncNipLabel() {
    if ($('onb-nip-label') && $('onb-status')) {
      $('onb-nip-label').textContent = $('onb-status').value === 'PPPK' ? 'NIPPPK' : 'NIP';
    }
  }

  function renderParafPreview() {
    const id = $('onb-paraf-id')?.value || '';
    const url = /^[a-f0-9]{64}$/.test(id) ? `/api/paraf/${id}.png` : '';
    if ($('onb-paraf-preview')) $('onb-paraf-preview').hidden = !url;
    if ($('onb-paraf-empty')) $('onb-paraf-empty').hidden = Boolean(url);
    if ($('onb-paraf-image')) {
      if (url) $('onb-paraf-image').src = url;
      else $('onb-paraf-image').removeAttribute('src');
    }
    if ($('btn-onb-remove-paraf')) $('btn-onb-remove-paraf').hidden = !url;
  }

  function selectedWeekdays() {
    return [...document.querySelectorAll('input[name="onb-day"]:checked')]
      .map(el => Number(el.value))
      .sort((a, b) => a - b);
  }

  function countScheduleDays(year, month, days) {
    if (!Number.isInteger(year) || !Number.isInteger(month) || !days.length) return 0;
    const totalDays = new Date(year, month, 0).getDate();
    let count = 0;
    for (let d = 1; d <= totalDays; d++) {
      const weekday = (new Date(year, month - 1, d).getDay() + 6) % 7;
      if (days.includes(weekday)) count++;
    }
    return count;
  }

  function updateStep3Preview() {
    const year = Number($('onb-tahun')?.value || appState.year);
    const month = Number($('onb-bulan')?.value || appState.month);
    const days = selectedWeekdays();
    const count = countScheduleDays(year, month, days);
    const monthName = (typeof NAMA_BULAN !== 'undefined' && NAMA_BULAN[month]) ? NAMA_BULAN[month] : month;

    if ($('onb-projection')) {
      $('onb-projection').textContent = days.length
        ? `Perkiraan jadwal ${monthName} ${year}: ${count} hari WFA akan disiapkan.`
        : 'Pilih minimal satu hari WFA setiap minggu.';
    }
    if ($('onb-summary')) {
      const nama = $('onb-nama')?.value.trim() || '—';
      const status = $('onb-status')?.value || 'PNS';
      const nip = $('onb-nip')?.value.trim() || '—';
      const jabatan = $('onb-jabatan')?.value.trim() || '—';
      const atasan = $('onb-atasan')?.value.trim() || '—';
      const kota = $('onb-kota')?.value.trim() || '—';
      $('onb-summary').innerHTML =
        `<strong>Ringkasan profil</strong>` +
        `<div class="onboarding-summary-grid">` +
        `<span><b>Pegawai:</b> ${escapeHtml(nama)} (${escapeHtml(status)} · ${escapeHtml(nip)})</span>` +
        `<span><b>Jabatan:</b> ${escapeHtml(jabatan)}</span>` +
        `<span><b>Atasan:</b> ${escapeHtml(atasan)}</span>` +
        `<span><b>Kota TTD:</b> ${escapeHtml(kota)}</span>` +
        `</div>`;
    }
  }

  function setStep(step) {
    currentStep = Math.max(1, Math.min(3, step));
    showError('');
    for (let i = 1; i <= 3; i++) {
      const panel = $(`onb-step-${i}`);
      const pill = $(`onb-step-pill-${i}`);
      if (panel) panel.hidden = i !== currentStep;
      if (pill) {
        pill.classList.toggle('active', i === currentStep);
        pill.classList.toggle('done', i < currentStep);
      }
    }
    if ($('btn-onb-prev')) $('btn-onb-prev').hidden = currentStep === 1;
    if ($('btn-onb-next')) $('btn-onb-next').hidden = currentStep === 3;
    if ($('btn-onb-finish')) $('btn-onb-finish').hidden = currentStep !== 3;
    if (currentStep === 3) updateStep3Preview();
  }

  function validateStep(step) {
    showError('');
    if (step === 1) {
      if (!$('onb-nama').value.trim()) { $('onb-nama').focus(); showError('Isi nama lengkap pegawai.'); return false; }
      if (!$('onb-nip').value.trim()) { $('onb-nip').focus(); showError(`Isi ${$('onb-nip-label').textContent} pegawai.`); return false; }
      if (!$('onb-jabatan').value.trim()) { $('onb-jabatan').focus(); showError('Isi jabatan pegawai.'); return false; }
      if (!$('onb-unit').value.trim()) { $('onb-unit').focus(); showError('Isi unit kerja.'); return false; }
    } else if (step === 2) {
      if (!$('onb-atasan').value.trim()) { $('onb-atasan').focus(); showError('Isi nama atasan langsung.'); return false; }
      if (!$('onb-jabatan-atasan').value.trim()) { $('onb-jabatan-atasan').focus(); showError('Isi jabatan atasan langsung.'); return false; }
      if (!$('onb-kota').value.trim()) { $('onb-kota').focus(); showError('Isi kota penandatanganan.'); return false; }
      const link = $('onb-link').value.trim();
      if (link && !/^https?:\/\/\S+$/i.test(link)) {
        $('onb-link').focus();
        showError('Tautan dokumentasi harus diawali http:// atau https://.');
        return false;
      }
      if (parafUploading) {
        showError('Tunggu proses unggah gambar paraf selesai.');
        return false;
      }
    } else if (step === 3) {
      const year = Number($('onb-tahun').value);
      if (!Number.isInteger(year) || year < 2024 || year > 2035) {
        $('onb-tahun').focus();
        showError('Pilih tahun antara 2024 dan 2035.');
        return false;
      }
      if (!selectedWeekdays().length) {
        showError('Pilih minimal satu hari WFA setiap minggu.');
        return false;
      }
    }
    return true;
  }

  function populateWizard(freshInstall = false) {
    const p = appState.pegawai || {};
    const ld = (typeof lemburDefaults !== 'undefined' && lemburDefaults) ? lemburDefaults : {};
    const pick = val => (freshInstall ? cleanValue(val) : String(val || '').trim());

    $('onb-nama').value = pick(p.nama);
    $('onb-status').value = p.status_pegawai === 'PPPK' ? 'PPPK' : 'PNS';
    $('onb-nip').value = pick(p.nip);
    $('onb-jabatan').value = pick(p.jabatan);
    $('onb-unit').value = pick(p.unit_kerja);
    $('onb-atasan').value = pick(p.atasan_langsung);
    $('onb-jabatan-atasan').value = pick(p.jabatan_atasan);
    $('onb-nip-atasan').value = String(ld.nip_atasan || '').trim();
    $('onb-kota').value = pick(p.kota_ttd);
    $('onb-instansi').value = String(ld.instansi_lengkap || (freshInstall ? '' : p.unit_kerja) || '').trim();
    $('onb-link').value = String(p.link_dok || '').trim();
    $('onb-paraf-id').value = String(p.paraf_id || '').trim();

    $('onb-bulan').value = String(appState.month || (new Date().getMonth() + 1));
    $('onb-tahun').value = String(appState.year || new Date().getFullYear());
    const activeDays = Array.isArray(appState.weekdays) && appState.weekdays.length ? appState.weekdays : [1, 4];
    document.querySelectorAll('input[name="onb-day"]').forEach(cb => {
      cb.checked = activeDays.includes(Number(cb.value));
    });

    syncNipLabel();
    renderParafPreview();
    setStep(1);
  }

  function openOnboardingWizard(freshInstall = false) {
    const dialog = $('modal-onboarding-wizard');
    if (!dialog) return;
    populateWizard(freshInstall);
    if (!dialog.open) openDialog('modal-onboarding-wizard');
  }

  function closeOnboardingWizard() {
    const dialog = $('modal-onboarding-wizard');
    if (dialog && dialog.open) dialog.close();
    document.body.style.overflow = '';
  }

  async function uploadWizardParaf(file) {
    if (!file || parafUploading) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) {
      showError('Pilih gambar paraf JPG, PNG, atau WebP maksimal 10 MB.');
      $('onb-paraf-file').value = '';
      return;
    }
    parafUploading = true;
    showError('');
    try {
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error('Berkas gambar tidak dapat dibaca.'));
        reader.readAsDataURL(file);
      });
      const res = await fetchJSON('/api/paraf', postOptions({ name: file.name, data }));
      $('onb-paraf-id').value = res.id;
      renderParafPreview();
    } catch (error) {
      showError(`Gagal mengunggah paraf: ${error.message}`);
    } finally {
      parafUploading = false;
      $('onb-paraf-file').value = '';
    }
  }

  async function finishWizard(event) {
    event.preventDefault();
    if (wizardBusy) return;
    if (!validateStep(1)) { setStep(1); return; }
    if (!validateStep(2)) { setStep(2); return; }
    if (!validateStep(3)) { setStep(3); return; }

    wizardBusy = true;
    const finishBtn = $('btn-onb-finish');
    if (finishBtn) finishBtn.disabled = true;

    const unit = $('onb-unit').value.trim();
    const instansi = $('onb-instansi').value.trim() || unit;
    const kota = $('onb-kota').value.trim();
    const payload = {
      pegawai: {
        ...(appState.pegawai || {}),
        nama: $('onb-nama').value.trim(),
        status_pegawai: $('onb-status').value,
        nip: $('onb-nip').value.trim(),
        jabatan: $('onb-jabatan').value.trim(),
        unit_kerja: unit,
        atasan_langsung: $('onb-atasan').value.trim(),
        jabatan_atasan: $('onb-jabatan-atasan').value.trim(),
        kota_ttd: kota,
        link_dok: $('onb-link').value.trim(),
        paraf_id: $('onb-paraf-id').value.trim(),
      },
      lemburDefaults: {
        instansi_lengkap: instansi,
        instansi_header: instansi.toUpperCase(),
        unit_ttd_baris1: instansi.toUpperCase(),
        unit_ttd_baris2: kota.toUpperCase(),
        nip_atasan: $('onb-nip-atasan').value.trim(),
      },
      year: Number($('onb-tahun').value),
      month: Number($('onb-bulan').value),
      weekdays: selectedWeekdays(),
    };

    try {
      const result = await fetchJSON('/api/onboarding/complete', postOptions(payload));
      if (result.settings) {
        settingsRevision = result.settings.revision || settingsRevision;
        defaultProfile = structuredClone(result.settings.pegawai);
        onboardingCompleted = true;
        lemburDefaults = result.settings.lemburDefaults || payload.lemburDefaults;
        settingsDirty = false;
      }
      if (result.workspace && typeof activateWorkspace === 'function') {
        await activateWorkspace(result.workspace, true);
      }
      if (typeof lemburState !== 'undefined' && lemburState.ready && typeof initLembur === 'function') {
        await initLembur();
      }
      closeOnboardingWizard();
      showToast('Pengaturan awal profil berhasil disimpan. Selamat menggunakan Laporan WFA!', 'success', 9000);
    } catch (error) {
      showError(error.message);
    } finally {
      wizardBusy = false;
      if (finishBtn) finishBtn.disabled = false;
    }
  }

  async function skipWizard() {
    if (wizardBusy) return;
    wizardBusy = true;
    try {
      const result = await fetchJSON('/api/onboarding/complete', postOptions({ skip: true }));
      if (result.settings) {
        settingsRevision = result.settings.revision || settingsRevision;
        onboardingCompleted = true;
        settingsDirty = false;
      }
      closeOnboardingWizard();
      showToast('Anda dapat melengkapi identitas kapan saja melalui tab Pegawai & atasan.', 'info', 8000);
    } catch (error) {
      showError(error.message);
    } finally {
      wizardBusy = false;
    }
  }

  window.maybeShowOnboardingWizard = function (settings) {
    if (openedOnce) return;
    if (!settings?.needsOnboarding || settings?.onboardingDisabled) return;
    const allowWebdriverTest = new URLSearchParams(location.search).get('onboarding') === '1' || readStorage('wfa_test_onboarding', null) === '1';
    if (navigator.webdriver && !allowWebdriverTest) return;
    if (document.querySelector('dialog[open]')) return;
    openedOnce = true;
    openOnboardingWizard(true);
  };

  window.openOnboardingWizard = openOnboardingWizard;

  document.addEventListener('DOMContentLoaded', () => {
    const dialog = $('modal-onboarding-wizard');
    if (!dialog) return;

    $('btn-open-onboarding-wizard')?.addEventListener('click', () => openOnboardingWizard(false));
    $('btn-close-onboarding-modal')?.addEventListener('click', () => {
      if (!onboardingCompleted) skipWizard();
      else closeOnboardingWizard();
    });
    dialog.addEventListener('close', () => { document.body.style.overflow = ''; });

    $('onb-status')?.addEventListener('change', syncNipLabel);
    $('onb-paraf-file')?.addEventListener('change', event => uploadWizardParaf(event.target.files?.[0]));
    $('btn-onb-remove-paraf')?.addEventListener('click', () => {
      $('onb-paraf-id').value = '';
      renderParafPreview();
    });

    $('btn-onb-next')?.addEventListener('click', () => {
      if (validateStep(currentStep)) setStep(currentStep + 1);
    });
    $('btn-onb-prev')?.addEventListener('click', () => setStep(currentStep - 1));
    $('btn-onb-skip')?.addEventListener('click', () => {
      if (!onboardingCompleted) skipWizard();
      else closeOnboardingWizard();
    });

    $('btn-onb-import-backup')?.addEventListener('click', () => {
      closeOnboardingWizard();
      $('project-backup-file')?.click();
    });

    $('onb-bulan')?.addEventListener('change', updateStep3Preview);
    $('onb-tahun')?.addEventListener('input', updateStep3Preview);
    document.querySelectorAll('input[name="onb-day"]').forEach(cb => cb.addEventListener('change', updateStep3Preview));

    $('form-onboarding-wizard')?.addEventListener('submit', finishWizard);
  });
})();
