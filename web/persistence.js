/* Disk is authoritative; browser copies protect edits while a save is pending. */
let workspaceRevision = 0, settingsRevision = 0;
let diskReady = false, diskLoading = true, diskDirty = false, diskConflict = false;
let settingsDirty = false, settingsConflict = false, workspaceCheckpoint = false;
let diskGeneration = 0, settingsGeneration = 0, diskTimer, settingsTimer;
let diskSavePromise = null, settingsSavePromise = null, diskError = '', settingsError = '';
let defaultProfile = {}, startupSettings = null;
let startupPending = null;
let onboardingCompleted = false, lemburDefaults = {};
const EDITOR_FIELD_IDS = { rencana_kerja: 'edit-rencana', rincian_kerja: 'edit-rincian', output: 'edit-output' };

function activePeriod() { return `${appState.year}-${String(appState.month).padStart(2, '0')}`; }
function draftSnapshot() {
  const { year, month, weekdays, items, pegawai } = appState;
  return structuredClone({ version: 1, year, month, weekdays, items, pegawai, lastResetId: appState.lastResetId || null });
}
function setWorkspaceIdentity(data) {
  const key = `${data.year}-${String(data.month).padStart(2, '0')}`;
  const session = readStorage(LAST_SESSION_KEY, null), reset = readStorage(CLEAR_BACKUP_KEY, null);
  DRAFT_KEY = `wfa_workspace_${key}`; LAST_SESSION_KEY = `wfa_last_session_${key}`; CLEAR_BACKUP_KEY = `wfa_clear_backup_${key}`;
  workspaceRevision = data.revision || 0; diskDirty = false; diskConflict = false; diskError = '';
  if (session?.year === data.year && session.month === data.month && !readStorage(LAST_SESSION_KEY, null)) store(LAST_SESSION_KEY, session);
  if (reset?.year === data.year && reset.month === data.month && !readStorage(CLEAR_BACKUP_KEY, null)) store(CLEAR_BACKUP_KEY, reset);
  store('wfa_active_period', key);
}
function onBrowserStore(key) {
  if (!diskReady || diskLoading) return;
  if (key === DRAFT_KEY) queueWorkspaceSave();
  if (['wfa_custom_presets', RENCANA_PRESETS_KEY, AUTOFILL_KEY, 'wfa_pegawai'].includes(key)) {
    if (key === 'wfa_pegawai') defaultProfile = structuredClone(appState.pegawai);
    settingsDirty = true; settingsGeneration++;
    refreshDiskStatus();
    clearTimeout(settingsTimer); settingsTimer = setTimeout(flushSettings, 500);
  }
}
function queueWorkspaceSave() {
  if (!diskReady || diskLoading) return;
  diskDirty = true; diskGeneration++;
  cachePendingWorkspace();
  clearTimeout(diskTimer); diskTimer = setTimeout(flushWorkspace, 500);
  refreshDiskStatus();
}
function cachePendingWorkspace() {
  try { localStorage.setItem(`wfa_pending_${activePeriod()}`, JSON.stringify({ baseRevision: workspaceRevision, draft: draftSnapshot() })); } catch {}
}
function requestWorkspaceCheckpoint() { workspaceCheckpoint = true; }
function refreshDiskStatus() {
  if (!diskReady) return;
  const error = diskError || settingsError;
  const pending = diskDirty || settingsDirty || !!diskSavePromise || !!settingsSavePromise;
  setDraftStatus(error || (pending ? 'Menyimpan perubahan ke berkas lokal…' : `Tersimpan di laptop ini · revisi ${workspaceRevision}`), !!error);
  $('disk-recovery-actions').hidden = !error;
  $('disk-error-detail').textContent = error;
}
async function flushWorkspace() {
  clearTimeout(diskTimer);
  if (!diskReady || diskLoading) return true;
  if (diskConflict) return false;
  if (diskSavePromise) return diskSavePromise;
  diskSavePromise = (async () => {
    while (diskDirty && !diskConflict) {
      const generation = diskGeneration, key = activePeriod(), checkpoint = workspaceCheckpoint;
      const payload = { ...draftSnapshot(), revision: workspaceRevision, checkpoint };
      const saved = await fetchJSON(`/api/workspaces/${key}`, { ...postOptions(payload), method: 'PUT' });
      workspaceRevision = saved.revision;
      if (generation === diskGeneration) {
        diskDirty = false; workspaceCheckpoint = false;
        try { localStorage.removeItem(`wfa_pending_${key}`); } catch {}
      } else cachePendingWorkspace();
      diskError = '';
    }
    return !diskDirty;
  })().catch(error => {
    diskDirty = true; diskConflict = error.status === 409;
    diskError = `${error.message} Gunakan Simpan salinan perubahan untuk mengamankan isian.`;
    if (diskConflict) showToast(diskError, 'error', 20000);
    return false;
  }).finally(() => { diskSavePromise = null; refreshDiskStatus(); });
  refreshDiskStatus();
  return diskSavePromise;
}
function settingsSnapshot() {
  return { pegawai: defaultProfile, customPresets: appState.customPresets, rencanaPresets: appState.rencanaPresets, autofill: autofillState, onboardingCompleted, lemburDefaults };
}
async function flushSettings() {
  clearTimeout(settingsTimer);
  if (!diskReady || diskLoading) return true;
  if (settingsConflict) return false;
  if (settingsSavePromise) return settingsSavePromise;
  settingsSavePromise = (async () => {
    while (settingsDirty && !settingsConflict) {
      const generation = settingsGeneration;
      const saved = await fetchJSON('/api/settings', postOptions({ ...structuredClone(settingsSnapshot()), revision: settingsRevision }));
      settingsRevision = saved.revision;
      if (generation === settingsGeneration) settingsDirty = false;
      settingsError = '';
    }
    return !settingsDirty;
  })().catch(error => { settingsDirty = true; settingsConflict = error.status === 409; settingsError = error.message; return false; })
    .finally(() => { settingsSavePromise = null; refreshDiskStatus(); });
  refreshDiskStatus();
  return settingsSavePromise;
}
async function flushAllDiskChanges() {
  const ok = await flushWorkspace() && await flushSettings();
  if (!ok) showToast('Perubahan belum tersimpan. Selesaikan masalah penyimpanan atau simpan salinan perubahan dahulu.', 'error', 12000);
  return ok;
}
async function prepareForOnboardingCommit() {
  clearTimeout(diskTimer);
  clearTimeout(settingsTimer);
  diskDirty = false;
  settingsDirty = false;
  if (diskSavePromise) { try { await diskSavePromise; } catch {} }
  if (settingsSavePromise) { try { await settingsSavePromise; } catch {} }
  clearTimeout(diskTimer);
  clearTimeout(settingsTimer);
  diskDirty = false;
  settingsDirty = false;
}
async function getSavedWorkspace(key) {
  try { return await fetchJSON(`/api/workspaces/${key}`); }
  catch (error) { if (error.status === 404) return null; throw error; }
}
async function loadWorkspaceStartup() {
  diskLoading = true;
  const legacy = readStorage('wfa_workspace_v1', null);
  let legacyExists = false;
  try { legacyExists = localStorage.getItem('wfa_workspace_v1') !== null; } catch {}
  const legacySettings = { pegawai: readStorage('wfa_pegawai', legacy?.pegawai || {}), customPresets: readStorage('wfa_custom_presets', []), rencanaPresets: readStorage(RENCANA_PRESETS_KEY, []), autofill: readStorage(AUTOFILL_KEY, null), session: readStorage('wfa_last_session_v1', null) };
  startupSettings = await fetchJSON('/api/settings');
  settingsRevision = startupSettings.revision || 0; settingsConflict = false; settingsError = '';
  onboardingCompleted = Boolean(startupSettings.onboardingCompleted);
  lemburDefaults = startupSettings.lemburDefaults || {};
  if (settingsRevision) {
    defaultProfile = startupSettings.pegawai;
    appState.customPresets = startupSettings.customPresets;
    store('wfa_custom_presets', startupSettings.customPresets); store(RENCANA_PRESETS_KEY, startupSettings.rencanaPresets); store(AUTOFILL_KEY, startupSettings.autofill);
  }
  let data;
  if (!readStorage('wfa_disk_migrated_v1', false) && legacyExists) {
    if (!validDraft(legacy)) {
      $('disk-recovery-actions').hidden = false;
      throw new Error('Draf browser lama tidak valid dan belum diganti. Simpan salinan perubahan untuk pemulihan, lalu impor berkas kerja yang benar.');
    }
    const migrated = await fetchJSON('/api/migrate', postOptions({ workspace: legacy, legacySettings }));
    data = migrated.workspace;
    store('wfa_disk_migrated_v1', true);
    if (migrated.already_exists) showToast('Periode sudah ada di laptop. Versi lokal dipakai; salinan draf browser lama disimpan dalam cadangan migrasi.', 'info', 16000);
  }
  if (!data) {
    const list = await fetchJSON('/api/workspaces');
    const remembered = readStorage('wfa_active_period', null);
    const key = list.items.some(item => item.period === remembered) ? remembered : list.items[0]?.period;
    data = key ? await getSavedWorkspace(key) : await fetchJSON('/api/default-data');
  }
  if (!settingsRevision) defaultProfile = structuredClone(legacy?.pegawai || readStorage('wfa_pegawai', null) || data.pegawai);
  setWorkspaceIdentity(data);
  const pendingKey = `wfa_pending_${data.year}-${String(data.month).padStart(2, '0')}`;
  const pending = readStorage(pendingKey, null);
  startupPending = null;
  if (validDraft(pending?.draft)) {
    const same = JSON.stringify(pending.draft) === JSON.stringify({ ...data, revision: undefined, updatedAt: undefined });
    if (!same) {
      startupPending = { conflict: pending.baseRevision !== workspaceRevision };
      data = { ...pending.draft, revision: workspaceRevision };
    } else { try { localStorage.removeItem(pendingKey); } catch {} }
  }
  return data;
}
async function finishWorkspaceStartup(data) {
  diskLoading = false; diskReady = true;
  if (startupPending) {
    diskDirty = true; diskConflict = startupPending.conflict;
    if (diskConflict) diskError = 'Perubahan browser yang belum tersimpan berbeda dari revisi lokal terbaru. Simpan salinan perubahan atau muat versi terbaru.';
    showToast(diskConflict ? diskError : 'Perubahan yang tertunda dipulihkan dari browser dan disimpan ke laptop.', diskConflict ? 'error' : 'info', 16000);
    startupPending = null;
  }
  if (!data.revision) queueWorkspaceSave();
  if (!settingsRevision) { settingsDirty = true; settingsGeneration++; }
  await flushAllDiskChanges();
  await refreshPeriodLibrary();
  if (typeof window.maybeShowOnboardingWizard === 'function') window.maybeShowOnboardingWizard(startupSettings);
  fetchJSON('/api/health').then(health => {
    $('renderer-status').textContent = health.renderer.word_installed ? 'PDF dan pratinjau memakai Word di laptop ini.' : 'Word belum terdeteksi. Unduhan DOCX tetap tersedia; PDF dan pratinjau memerlukan Word.';
  }).catch(() => { $('renderer-status').textContent = 'Status Word belum dapat diperiksa. Unduhan DOCX tetap tersedia.'; });
}
async function activateWorkspace(data, force = false, options = {}) {
  const skipSessionRestore = Boolean(options && options.skipSessionRestore);
  if (!force && !await flushAllDiskChanges()) return;
  if (!force && profileChanged() && !confirm('Isian profil belum diterapkan. Buka periode lain dan tinggalkan isian tersebut?')) return;
  const previousSessionKey = LAST_SESSION_KEY;
  if (!skipSessionRestore) saveLastSession();
  diskLoading = true;
  setWorkspaceIdentity(data);
  if (skipSessionRestore) {
    try {
      localStorage.removeItem(previousSessionKey);
      localStorage.removeItem(LAST_SESSION_KEY);
    } catch {}
  }
  Object.assign(appState, { year: data.year, month: data.month, weekdays: data.weekdays, items: data.items, pegawai: data.pegawai, lastResetId: data.lastResetId || null, ready: true });
  clearFilters(false); populatePegawaiForm(); populateScheduleForm(); renderScheduleView();
  if (skipSessionRestore) {
    store('wfa_pegawai', appState.pegawai);
    saveLastSession();
  } else {
    restoreLastSession(readStorage(LAST_SESSION_KEY, null));
  }
  store(DRAFT_KEY, draftSnapshot()); diskLoading = false;
  refreshDiskStatus(); await refreshPeriodLibrary();
}
async function refreshPeriodLibrary() {
  const data = await fetchJSON('/api/workspaces');
  const select = $('saved-period');
  select.innerHTML = data.items.length ? data.items.map(entry => `<option value="${entry.period}">${NAMA_BULAN[Number(entry.period.slice(5))]} ${entry.period.slice(0, 4)} · ${entry.complete}/${entry.count} lengkap</option>`).join('') : '<option value="">Belum ada periode tersimpan</option>';
  if (data.items.some(entry => entry.period === activePeriod())) select.value = activePeriod();
  select.disabled = !data.items.length;
  if ($('btn-open-period')) $('btn-open-period').disabled = !data.items.length;
  await refreshRecoveryList();
}
async function refreshRecoveryList() {
  if (!diskReady) return;
  const data = await fetchJSON(`/api/recovery?period=${activePeriod()}`);
  $('recovery-snapshot').innerHTML = '<option value="">Pilih versi sebelum perubahan</option>' + data.items.map(entry => `<option value="${escapeHtml(entry.name)}">Revisi ${entry.revision} · ${entry.count} kegiatan · ${escapeHtml(new Date(entry.updatedAt).toLocaleString('id-ID'))}</option>`).join('');
  $('btn-restore-snapshot').disabled = !data.items.length;
}
function downloadData(blob, filename) {
  const url = URL.createObjectURL(blob), link = document.createElement('a');
  link.href = url; link.download = filename; document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
async function nativeDownload(filename, request) {
  if (!window.pywebview?.api?.save_download) return null;
  const result = await window.pywebview.api.save_download(filename, request);
  if (!result.ok) throw new Error(result.error || 'Berkas belum berhasil disimpan.');
  return result.saved;
}
async function downloadRecovery() {
  let raw = null; try { raw = localStorage.getItem('wfa_workspace_v1'); } catch {}
  const data = appState.ready ? { ...draftSnapshot(), settings: settingsSnapshot(), pendingEditor: captureSessionEditor(), pendingProfile: Object.fromEntries(new FormData($('form-pegawai-settings'))) } : readStorage('wfa_workspace_v1', raw);
  const filename = `PEMULIHAN_WFA_${appState.ready ? activePeriod() : 'browser'}.json`, content = JSON.stringify(data, null, 2);
  try {
    if (await nativeDownload(filename, { json: content }) !== null) return;
    downloadData(new Blob([content], { type: 'application/json' }), filename);
  } catch (error) { showToast(error.message, 'error', 16000); }
}
async function backupProject() {
  $('export-menu')?.removeAttribute('open');
  $('lembur-export-menu')?.removeAttribute('open');
  if (!await flushAllDiskChanges()) return;
  if (typeof lemburState !== 'undefined' && lemburState.ready && typeof flushLembur === 'function' && !await flushLembur()) return;
  const filename = `PROGRES_WFA_LEMBUR_${new Date().toISOString().slice(0, 10)}.zip`;
  const native = await nativeDownload(filename, { path: '/api/backup' });
  if (native !== null) {
    if (native) showToast('Seluruh progres WFA & Dokumen Lembur disimpan ke satu berkas ZIP untuk dipindahkan ke komputer lain.', 'success', 12000);
    return;
  }
  const response = await fetch('/api/backup');
  if (!response.ok) throw new Error((await response.json()).error);
  downloadData(await response.blob(), filename);
  showToast('Seluruh progres aplikasi diunduh (.zip): semua periode WFA & Lembur, foto, TTD/paraf, logo, preset, dan tarif ASN.', 'success', 12000);
}
async function restoreProject(file) {
  if (!file) return;
  $('export-menu')?.removeAttribute('open');
  $('lembur-export-menu')?.removeAttribute('open');
  if (file.size > 128 * 1024 * 1024) throw new Error('Ukuran cadangan maksimal 128 MB.');
  if (appState.ready && !await flushAllDiskChanges()) return;
  if (typeof lemburState !== 'undefined' && lemburState.ready && typeof flushLembur === 'function' && !await flushLembur()) return;
  if (!confirm('Impor progres aplikasi dari berkas ini? Periode WFA & Lembur yang cocok akan diperbarui setelah validasi, salinan keamanan dibuat otomatis, dan periode lain tetap dipertahankan.')) return;
  if (file.name.toLowerCase().endsWith('.json')) {
    const data = JSON.parse(await file.text());
    if (!validDraft(data)) throw new Error('Salinan JSON tidak sesuai format berkas kerja WFA.');
    const key = `${data.year}-${String(data.month).padStart(2, '0')}`, old = await getSavedWorkspace(key);
    const saved = await fetchJSON(`/api/workspaces/${key}`, { ...postOptions({ ...data, revision: old?.revision || 0, checkpoint: true }), method: 'PUT' });
    store('wfa_disk_migrated_v1', true); store('wfa_active_period', key);
    if (!diskReady) await initApp();
    await activateWorkspace(saved, true);
    if (data.settings) {
      const current = await fetchJSON('/api/settings');
      await fetchJSON('/api/settings', postOptions({ ...data.settings, revision: current.revision || 0 }));
      diskReady = false; await initApp();
      await activateWorkspace(saved, true);
    }
    if (data.pendingEditor || data.pendingProfile) {
      restoreLastSession({ version: 1, year: data.year, month: data.month, resetId: data.lastResetId || null, editor: data.pendingEditor, profile: data.pendingProfile });
      saveLastSession();
    }
  } else {
    await fetchJSON('/api/restore', { method: 'POST', headers: { 'Content-Type': 'application/zip' }, body: file }, 120000);
    store('wfa_disk_migrated_v1', true);
    try { localStorage.removeItem('wfa_lembur_active_period'); } catch {}
    const wasLemburReady = typeof lemburState !== 'undefined' && lemburState.ready;
    if (typeof lemburState !== 'undefined') {
      lemburState.rulesLoaded = false;
      if (wasLemburReady) {
        lemburState.ready = false;
        lemburState.loading = true;
      }
    }
    diskReady = false; await initApp();
    if (typeof lemburState !== 'undefined') {
      if (wasLemburReady && typeof initLembur === 'function') {
        await initLembur();
      } else {
        if (typeof loadLemburRules === 'function') await loadLemburRules();
        if (typeof refreshLemburPeriodSelector === 'function') await refreshLemburPeriodSelector();
      }
      if (typeof populateLemburRulesForm === 'function') populateLemburRulesForm();
    }
  }
  $('load-error').hidden = true;
  showToast('Impor progres selesai. Seluruh data Laporan WFA dan Dokumen Lembur telah dimuat.', 'success', 12000);
}
function setupDiskWorkspace() {
  for (const [field, id] of Object.entries(EDITOR_FIELD_IDS)) $(id).addEventListener('input', () => {
    if (editorTemplates[field] && $(id).value !== resolveDateTemplate(editorTemplates[field], new Date($('edit-date').value + 'T12:00:00'))) delete editorTemplates[field];
  });
  const run = callback => async event => { try { await callback(event); } catch (error) { showToast(error.message, 'error', 16000); } };
  const openSelectedPeriod = run(async () => {
    const select = $('saved-period');
    const targetPeriod = select.value;
    if (!targetPeriod || targetPeriod === activePeriod()) return;
    if (!await flushAllDiskChanges()) {
      select.value = activePeriod();
      return;
    }
    const data = await getSavedWorkspace(targetPeriod);
    if (!data) {
      select.value = activePeriod();
      return;
    }
    await activateWorkspace(data);
    if (activePeriod() !== targetPeriod) select.value = activePeriod();
  });
  $('saved-period').addEventListener('change', openSelectedPeriod);
  $('btn-open-period')?.addEventListener('click', openSelectedPeriod);
  $('btn-backup-project').addEventListener('click', run(backupProject));
  $('btn-import-project').addEventListener('click', () => $('project-backup-file').click());
  $('project-backup-file').addEventListener('change', run(async event => { try { await restoreProject(event.target.files[0]); } finally { event.target.value = ''; } }));
  $('btn-download-recovery').addEventListener('click', downloadRecovery);
  $('btn-retry-disk').addEventListener('click', run(async () => {
    if (!diskReady) { await initApp(); return; }
    if (diskConflict || settingsConflict) {
      if (!confirm('Muat versi terbaru dari laptop dan tinggalkan perubahan di halaman ini? Simpan salinan perubahan dahulu bila masih diperlukan.')) return;
      try { localStorage.removeItem(`wfa_pending_${activePeriod()}`); } catch {}
      diskDirty = settingsDirty = false; diskConflict = settingsConflict = false; await initApp();
    } else await flushAllDiskChanges();
  }));
  $('recovery-history').addEventListener('toggle', () => { if ($('recovery-history').open) refreshRecoveryList().catch(error => showToast(error.message, 'error')); });
  $('btn-restore-snapshot').addEventListener('click', run(async () => {
    const snapshot = $('recovery-snapshot').value;
    if (!snapshot || !await flushAllDiskChanges() || !confirm('Pulihkan versi ini? Versi sekarang juga disalin ke riwayat sebelum diganti.')) return;
    const data = await fetchJSON(`/api/workspaces/${activePeriod()}/recover`, postOptions({ snapshot, revision: workspaceRevision }));
    await activateWorkspace(data, true); showToast('Versi sebelumnya dipulihkan.', 'success');
  }));
  window.addEventListener('beforeunload', event => {
    if (diskDirty) cachePendingWorkspace();
    if (diskDirty || settingsDirty || diskSavePromise || settingsSavePromise) { event.preventDefault(); event.returnValue = ''; }
  });
}
function resolveDateTemplate(template, date) {
  return template.replace(/\{hari\}/g, dayName(date)).replace(/\{tanggal\}/g, `${String(date.getDate()).padStart(2, '0')} ${NAMA_BULAN[date.getMonth() + 1]} ${date.getFullYear()}`);
}
function hasOldDate(values, oldValue, currentValue) {
  if (!oldValue || oldValue === currentValue) return false;
  const date = new Date(oldValue + 'T12:00:00');
  if (Number.isNaN(date.getTime())) return false;
  const day = date.getDate(), month = date.getMonth() + 1, year = date.getFullYear();
  return values.some(value => [`${day} ${NAMA_BULAN[month]} ${year}`, `${String(day).padStart(2, '0')}-${String(month).padStart(2, '0')}-${year}`, oldValue].some(token => value.includes(token)));
}
function refreshEditorTemplates() {
  const date = new Date($('edit-date').value + 'T12:00:00');
  if (Number.isNaN(date.getTime())) return;
  for (const [field, template] of Object.entries(editorTemplates)) $(EDITOR_FIELD_IDS[field]).value = resolveDateTemplate(template, date);
}
function rememberFieldTemplate(input, template) {
  const field = autofillField(input);
  if (input.matches('[data-inline-field]')) {
    const item = appState.items[Number(input.dataset.itemIndex)];
    item.templates ||= {}; item.templates[field] = template; persistDraft();
  } else editorTemplates[field] = template;
}
