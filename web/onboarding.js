/* Focused 5-step first-run onboarding wizard for new installations and profile setup. */
(() => {
  const TOTAL_STEPS = 5;
  const STEP_META = {
    1: {
      title: 'Identitas pegawai',
      subtitle: 'Data ini tampil pada kop biodata dan lembar tanda tangan laporan Anda.',
      focusId: 'onb-nama',
      nextLabel: 'Lanjut',
    },
    2: {
      title: 'Jabatan & unit kerja',
      subtitle: 'Menentukan jabatan pelaksana, nama unit kerja, kota TTD, dan kop dokumen instansi.',
      focusId: 'onb-jabatan',
      nextLabel: 'Lanjut',
    },
    3: {
      title: 'Atasan langsung',
      subtitle: 'Digunakan pada kolom penandatanganan laporan WFA dan SPKL Dokumen Lembur.',
      focusId: 'onb-atasan',
      nextLabel: 'Lanjut',
    },
    4: {
      title: 'Dokumentasi & paraf (opsional)',
      subtitle: 'Tambahkan tautan dokumentasi atau gambar paraf atasan. Langkah ini boleh langsung dilewati.',
      focusId: 'onb-link',
      nextLabel: 'Lanjut',
    },
    5: {
      title: 'Jadwal awal & konfirmasi',
      subtitle: 'Pilih bulan dan hari WFA mingguan, lalu periksa ringkasan profil Anda sebelum menyimpan.',
      focusId: 'onb-bulan',
      nextLabel: 'Simpan & Mulai',
    },
  };

  const GENERIC_PLACEHOLDERS = new Set([
    'Nama Pegawai',
    '199001012020011001',
    'Jabatan Pegawai',
    'Unit Kerja / Instansi',
    'Nama Atasan Langsung',
    'Jabatan Atasan Langsung',
    'Kota',
    'Nama Lengkap Instansi / Unit Kerja',
    'NAMA INSTANSI',
  ]);

  let currentStep = 1;
  let maxReachedStep = 1;
  let wizardBusy = false;
  let parafUploading = false;
  let openedOnce = false;
  let initialSnapshot = '';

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

  function captureWizardValues() {
    return JSON.stringify([
      $('onb-nama')?.value || '',
      $('onb-status')?.value || '',
      $('onb-nip')?.value || '',
      $('onb-jabatan')?.value || '',
      $('onb-unit')?.value || '',
      $('onb-kota')?.value || '',
      $('onb-instansi')?.value || '',
      $('onb-atasan')?.value || '',
      $('onb-jabatan-atasan')?.value || '',
      $('onb-nip-atasan')?.value || '',
      $('onb-link')?.value || '',
      $('onb-paraf-id')?.value || '',
    ]);
  }

  function wizardDirty() {
    return Boolean(initialSnapshot) && captureWizardValues() !== initialSnapshot;
  }

  function updateStep5Preview() {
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
      const unit = $('onb-unit')?.value.trim() || '—';
      const kota = $('onb-kota')?.value.trim() || '—';
      const atasan = $('onb-atasan')?.value.trim() || '—';
      const jabatanAtasan = $('onb-jabatan-atasan')?.value.trim() || '—';
      const parafReady = Boolean($('onb-paraf-id')?.value.trim());
      const linkReady = Boolean($('onb-link')?.value.trim());
      const extraText = [linkReady ? 'Tautan dokumentasi diisi' : '', parafReady ? 'Paraf terunggah' : ''].filter(Boolean).join(' · ') || 'Opsional (belum diisi)';

      $('onb-summary').innerHTML =
        `<div class="onboarding-summary-head"><strong>Ringkasan profil</strong></div>` +
        `<div class="onboarding-summary-list">` +
        `<div class="onboarding-summary-row"><div><span>Pegawai</span><b>${escapeHtml(nama)} (${escapeHtml(status)} · ${escapeHtml(nip)})</b></div><button type="button" class="btn btn-text btn-xs" data-onb-jump="1">Ubah</button></div>` +
        `<div class="onboarding-summary-row"><div><span>Jabatan &amp; Unit</span><b>${escapeHtml(jabatan)} · ${escapeHtml(unit)} (${escapeHtml(kota)})</b></div><button type="button" class="btn btn-text btn-xs" data-onb-jump="2">Ubah</button></div>` +
        `<div class="onboarding-summary-row"><div><span>Atasan Langsung</span><b>${escapeHtml(atasan)} · ${escapeHtml(jabatanAtasan)}</b></div><button type="button" class="btn btn-text btn-xs" data-onb-jump="3">Ubah</button></div>` +
        `<div class="onboarding-summary-row"><div><span>Dokumentasi &amp; Paraf</span><b>${escapeHtml(extraText)}</b></div><button type="button" class="btn btn-text btn-xs" data-onb-jump="4">Ubah</button></div>` +
        `</div>`;
    }
  }

  function setStep(step, focusField = true) {
    currentStep = Math.max(1, Math.min(TOTAL_STEPS, step));
    if (currentStep > maxReachedStep) maxReachedStep = currentStep;
    showError('');

    const meta = STEP_META[currentStep];
    if ($('onboarding-step-counter')) $('onboarding-step-counter').textContent = `Langkah ${currentStep} dari ${TOTAL_STEPS}`;
    if ($('onboarding-title')) $('onboarding-title').textContent = meta.title;
    if ($('onboarding-subtitle')) $('onboarding-subtitle').textContent = meta.subtitle;
    if ($('onboarding-progress-fill')) $('onboarding-progress-fill').style.width = `${Math.round((currentStep / TOTAL_STEPS) * 100)}%`;

    for (let i = 1; i <= TOTAL_STEPS; i++) {
      const panel = $(`onb-step-${i}`);
      const pill = $(`onb-step-pill-${i}`);
      if (panel) panel.hidden = i !== currentStep;
      if (pill) {
        pill.classList.toggle('active', i === currentStep);
        pill.classList.toggle('done', i < currentStep);
        pill.disabled = i > maxReachedStep;
        if (i === currentStep) pill.setAttribute('aria-current', 'step');
        else pill.removeAttribute('aria-current');
      }
    }

    if ($('btn-onb-prev')) $('btn-onb-prev').hidden = currentStep === 1;
    if ($('btn-onb-next')) {
      $('btn-onb-next').hidden = currentStep === TOTAL_STEPS;
      $('btn-onb-next').textContent = meta.nextLabel;
    }
    if ($('btn-onb-finish')) $('btn-onb-finish').hidden = currentStep !== TOTAL_STEPS;
    if (currentStep === TOTAL_STEPS) updateStep5Preview();

    if (focusField && meta.focusId) {
      requestAnimationFrame(() => {
        const target = $(meta.focusId);
        if (target && !target.hidden) target.focus();
      });
    }
  }

  function validateStep(step) {
    showError('');
    if (step === 1) {
      if (!$('onb-nama').value.trim()) { $('onb-nama').focus(); showError('Isi nama lengkap pegawai.'); return false; }
      if (!$('onb-nip').value.trim()) { $('onb-nip').focus(); showError(`Isi ${$('onb-nip-label').textContent} pegawai.`); return false; }
    } else if (step === 2) {
      if (!$('onb-jabatan').value.trim()) { $('onb-jabatan').focus(); showError('Isi jabatan pegawai.'); return false; }
      if (!$('onb-unit').value.trim()) { $('onb-unit').focus(); showError('Isi unit kerja.'); return false; }
      if (!$('onb-kota').value.trim()) { $('onb-kota').focus(); showError('Isi kota penandatanganan.'); return false; }
    } else if (step === 3) {
      if (!$('onb-atasan').value.trim()) { $('onb-atasan').focus(); showError('Isi nama atasan langsung.'); return false; }
      if (!$('onb-jabatan-atasan').value.trim()) { $('onb-jabatan-atasan').focus(); showError('Isi jabatan atasan langsung.'); return false; }
    } else if (step === 4) {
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
    } else if (step === 5) {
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

  function populateWizard() {
    const p = (appState.pegawai && Object.keys(appState.pegawai).length) ? appState.pegawai : (typeof defaultProfile !== 'undefined' ? defaultProfile : {});
    const ld = (typeof lemburDefaults !== 'undefined' && lemburDefaults) ? lemburDefaults : {};

    $('onb-nama').value = cleanValue(p.nama);
    $('onb-status').value = p.status_pegawai === 'PPPK' ? 'PPPK' : 'PNS';
    $('onb-nip').value = cleanValue(p.nip);
    $('onb-jabatan').value = cleanValue(p.jabatan);
    $('onb-unit').value = cleanValue(p.unit_kerja);
    $('onb-atasan').value = cleanValue(p.atasan_langsung);
    $('onb-jabatan-atasan').value = cleanValue(p.jabatan_atasan);
    $('onb-nip-atasan').value = cleanValue(ld.nip_atasan);
    $('onb-kota').value = cleanValue(p.kota_ttd);
    $('onb-instansi').value = cleanValue(ld.instansi_lengkap);
    $('onb-link').value = String(p.link_dok || '').trim();
    $('onb-paraf-id').value = String(p.paraf_id || '').trim();

    $('onb-bulan').value = String(appState.month || (new Date().getMonth() + 1));
    $('onb-tahun').value = String(appState.year || new Date().getFullYear());
    const activeDays = Array.isArray(appState.weekdays) && appState.weekdays.length ? appState.weekdays : [1, 4];
    document.querySelectorAll('input[name="onb-day"]').forEach(cb => {
      cb.checked = activeDays.includes(Number(cb.value));
    });

    maxReachedStep = ($('onb-nama').value && $('onb-jabatan').value && $('onb-atasan').value) ? TOTAL_STEPS : 1;
    syncNipLabel();
    renderParafPreview();
    initialSnapshot = captureWizardValues();
    setStep(1, true);
  }

  function openOnboardingWizard() {
    const dialog = $('modal-onboarding-wizard');
    if (!dialog) return;
    populateWizard();
    if (!dialog.open) openDialog('modal-onboarding-wizard');
  }

  function closeOnboardingWizard() {
    const dialog = $('modal-onboarding-wizard');
    if (dialog && dialog.open) dialog.close();
    document.body.style.overflow = '';
  }

  function requestCloseOnboardingWizard() {
    if (wizardBusy) return;
    if (wizardDirty() && !confirm('Isian profil yang sudah diketik belum disimpan. Tutup panduan pengaturan awal?')) {
      return;
    }
    if (!onboardingCompleted) skipWizard();
    else closeOnboardingWizard();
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
    for (let step = 1; step <= TOTAL_STEPS; step++) {
      if (!validateStep(step)) { setStep(step, true); return; }
    }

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
      if (typeof prepareForOnboardingCommit === 'function') {
        await prepareForOnboardingCommit();
      }
      const result = await fetchJSON('/api/onboarding/complete', postOptions(payload));
      if (result.settings) {
        settingsRevision = result.settings.revision || settingsRevision;
        defaultProfile = structuredClone(result.settings.pegawai);
        onboardingCompleted = true;
        lemburDefaults = result.settings.lemburDefaults || payload.lemburDefaults;
        settingsDirty = false;
        settingsConflict = false;
        if (typeof startupSettings === 'object' && startupSettings) {
          startupSettings.needsOnboarding = false;
          startupSettings.onboardingCompleted = true;
          startupSettings.pegawai = structuredClone(result.settings.pegawai);
          startupSettings.lemburDefaults = structuredClone(lemburDefaults);
        }
      }
      if (result.workspace && typeof activateWorkspace === 'function') {
        await activateWorkspace(result.workspace, true, { skipSessionRestore: true });
      }
      if (typeof lemburState !== 'undefined') {
        if (lemburState.ready && typeof initLembur === 'function') {
          await initLembur();
        } else {
          lemburState.ready = false;
        }
      }
      initialSnapshot = captureWizardValues();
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
      if (typeof prepareForOnboardingCommit === 'function') {
        await prepareForOnboardingCommit();
      }
      const result = await fetchJSON('/api/onboarding/complete', postOptions({ skip: true }));
      if (result.settings) {
        settingsRevision = result.settings.revision || settingsRevision;
        onboardingCompleted = true;
        settingsDirty = false;
        if (typeof startupSettings === 'object' && startupSettings) {
          startupSettings.needsOnboarding = false;
          startupSettings.onboardingCompleted = true;
        }
      }
      initialSnapshot = '';
      closeOnboardingWizard();
      showToast('Anda dapat melengkapi identitas kapan saja melalui tab Pegawai & atasan atau menu Pengaturan.', 'info', 8000);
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
    openOnboardingWizard();
  };

  window.openOnboardingWizard = openOnboardingWizard;
  window.requestCloseOnboardingWizard = requestCloseOnboardingWizard;

  document.addEventListener('DOMContentLoaded', () => {
    const dialog = $('modal-onboarding-wizard');
    if (!dialog) return;

    $('btn-open-onboarding-wizard')?.addEventListener('click', () => openOnboardingWizard());
    $('btn-close-onboarding-modal')?.addEventListener('click', requestCloseOnboardingWizard);
    dialog.addEventListener('close', () => { dialog.returnValue = ''; document.body.style.overflow = ''; });

    $('onb-status')?.addEventListener('change', syncNipLabel);
    $('onb-paraf-file')?.addEventListener('change', event => uploadWizardParaf(event.target.files?.[0]));
    $('btn-onb-remove-paraf')?.addEventListener('click', () => {
      $('onb-paraf-id').value = '';
      renderParafPreview();
    });

    $('btn-onb-next')?.addEventListener('click', () => {
      if (validateStep(currentStep)) setStep(currentStep + 1, true);
    });
    $('btn-onb-prev')?.addEventListener('click', () => setStep(currentStep - 1, true));
    $('btn-onb-skip')?.addEventListener('click', requestCloseOnboardingWizard);

    document.querySelectorAll('[data-onb-step]').forEach(btn => {
      btn.addEventListener('click', () => {
        const target = Number(btn.dataset.onbStep);
        if (!target || target === currentStep || target > maxReachedStep) return;
        if (target > currentStep && !validateStep(currentStep)) return;
        setStep(target, true);
      });
    });

    $('onb-summary')?.addEventListener('click', event => {
      const jump = event.target.closest('[data-onb-jump]');
      if (jump) setStep(Number(jump.dataset.onbJump), true);
    });

    $('btn-onb-import-backup')?.addEventListener('click', () => {
      initialSnapshot = '';
      closeOnboardingWizard();
      $('project-backup-file')?.click();
    });

    $('onb-bulan')?.addEventListener('change', updateStep5Preview);
    $('onb-tahun')?.addEventListener('input', updateStep5Preview);
    document.querySelectorAll('input[name="onb-day"]').forEach(cb => cb.addEventListener('change', updateStep5Preview));

    $('form-onboarding-wizard')?.addEventListener('keydown', event => {
      if (event.key !== 'Enter' || currentStep >= TOTAL_STEPS) return;
      const tag = event.target?.tagName;
      if (tag === 'INPUT' && event.target.type !== 'file') {
        event.preventDefault();
        if (validateStep(currentStep)) setStep(currentStep + 1, true);
      }
    });
    $('form-onboarding-wizard')?.addEventListener('submit', finishWizard);
  });
})();
