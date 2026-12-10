/* Workspace interactions. Official document markup remains in app.js. */
const $ = id => document.getElementById(id);
const HARI = ['Senin', 'Selasa', 'Rabu', 'Kamis', "Jum'at", 'Sabtu', 'Minggu'];
let DRAFT_KEY = 'wfa_workspace_v1';
const RENCANA_PRESETS_KEY = 'wfa_rencana_presets_v1';
let CLEAR_BACKUP_KEY = 'wfa_clear_backup_v1';
const appState = { pegawai: {}, year: 2026, month: 10, weekdays: [1, 4], items: [], customPresets: [], rencanaPresets: [], currentTab: 'schedule', viewMode: 'table', searchQuery: '', filterDay: 'ALL', ready: false };
let editingIndex = null;
let editingRencanaPreset = null;
let rencanaPresetSnapshot = '["",""]';
let editorSnapshot = '';
let profileSnapshot = '';
let exportBusy = false;
let draftSaveFailed = false;
let editorTemplates = {};
let editorSourceDate = '';

function escapeHtml(value) { return String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char])); }
function icon(name) { return `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`; }
function safeDocumentURL(value) { try { const url = new URL(value); return ['http:', 'https:'].includes(url.protocol) ? url.href : ''; } catch { return ''; } }
function dateValue(item) { return `${item.tahun}-${String(item.bulan).padStart(2, '0')}-${String(item.tanggal).padStart(2, '0')}`; }
function dayName(date) { return HARI[(date.getDay() + 6) % 7]; }
function isComplete(item) { return ['rencana_kerja', 'rincian_kerja', 'output'].every(key => String(item[key] || '').trim()); }

function readStorage(key, fallback) {
  try { const value = localStorage.getItem(key); return value === null ? fallback : JSON.parse(value); }
  catch { return fallback; }
}
function store(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); if (typeof onBrowserStore === 'function') onBrowserStore(key); return true; }
  catch {
    if (typeof diskReady !== 'undefined' && diskReady && [DRAFT_KEY, 'wfa_custom_presets', RENCANA_PRESETS_KEY, AUTOFILL_KEY, 'wfa_pegawai'].includes(key)) {
      onBrowserStore(key); return true;
    }
    setDraftStatus('Salinan browser tidak tersedia. Periksa status penyimpanan lokal sebelum menutup halaman.', true); return false;
  }
}
function setDraftStatus(message, error = false) {
  $('draft-status').classList.toggle('error', error);
  $('draft-status').innerHTML = `<span class="status-dot"></span>${escapeHtml(message)}`;
}
function persistDraft() {
  if (!appState.ready) return false;
  const { year, month, weekdays, items, pegawai } = appState;
  const ok = store(DRAFT_KEY, { version: 1, year, month, weekdays, items, pegawai, lastResetId: appState.lastResetId || null });
  draftSaveFailed = !ok;
  if (!ok && typeof queueWorkspaceSave === 'function') queueWorkspaceSave();
  return ok;
}
function validDraft(data) {
  return data?.version === 1 && Number.isInteger(data.year) && data.year >= 2024 && data.year <= 2035 && Number.isInteger(data.month) && data.month >= 1 && data.month <= 12 && Array.isArray(data.weekdays) && data.weekdays.length > 0 && new Set(data.weekdays).size === data.weekdays.length && data.weekdays.every(n => Number.isInteger(n) && n >= 0 && n <= 6) && data.pegawai && typeof data.pegawai === 'object' && !Array.isArray(data.pegawai) && Array.isArray(data.items) && data.items.length <= 31 && new Set(data.items.map(item => item?.tanggal)).size === data.items.length && data.items.every(item => item && item.bulan === data.month && item.tahun === data.year && Number.isInteger(item.tanggal) && item.tanggal >= 1 && item.tanggal <= new Date(data.year, data.month, 0).getDate() && typeof item.hari === 'string' && ['rencana_kerja', 'rincian_kerja', 'output'].every(field => typeof item[field] === 'string') && (item.documentation === undefined || Array.isArray(item.documentation)));
}
async function fetchJSON(url, options = {}, timeout = 30000) {
  const response = await fetch(url, { ...options, signal: AbortSignal.timeout(timeout) });
  let data;
  try { data = await response.json(); } catch { throw new Error('Respons server tidak valid. Coba lagi.'); }
  if (!response.ok) { const error = new Error(data.error || `Server mengembalikan status ${response.status}.`); error.status = response.status; error.code = data.code; throw error; }
  return data;
}
function postOptions(payload) { return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }; }
function reportPayload(items = appState.items) { return { items: items.map(item => ({ ...item, link_dok: item.link_dok || appState.pegawai.link_dok || '' })), pegawai: { ...appState.pegawai } }; }

document.addEventListener('DOMContentLoaded', () => {
  const presets = readStorage('wfa_custom_presets', []);
  appState.customPresets = Array.isArray(presets) ? presets.filter(p => p && typeof p.label === 'string' && typeof p.rincian === 'string' && typeof p.output === 'string') : [];
  const preference = readStorage('wfa_view_mode', null);
  setViewMode(['table', 'cards'].includes(preference) ? preference : matchMedia('(max-width: 760px)').matches ? 'cards' : 'table', false);
  setupEventListeners();
  initApp();
});

async function initApp(reset = false) {
  $('load-error').hidden = true;
  $('btn-retry-load').disabled = true;
  let data;
  try {
    data = await loadWorkspaceStartup(reset);
    const lastSession = reset ? null : readStorage(LAST_SESSION_KEY, null);
    appState.pegawai = data.pegawai;
    appState.year = data.year;
    appState.month = data.month;
    appState.weekdays = data.weekdays || [1, 4];
    appState.items = data.items;
    appState.lastResetId = reset ? null : data.lastResetId || null;
    appState.ready = true;
    loadRencanaPresets();
    initAutofill();
    clearFilters(false);
    populatePegawaiForm();
    populateScheduleForm();
    renderScheduleView();
    if (!reset) restoreLastSession(lastSession);
    persistDraft();
    await finishWorkspaceStartup(data);
  } catch (error) {
    $('load-error').hidden = false;
    $('disk-recovery-actions').hidden = false;
    $('disk-error-detail').textContent = error.message;
    setDraftStatus('Data belum dimuat. Coba muat ulang.', true);
    $('result-count').textContent = 'Data belum dimuat';
    $('tbody-schedule-items').innerHTML = `<tr><td colspan="6"><div class="empty-state"><strong>Kegiatan belum dapat ditampilkan</strong><p>Gunakan tombol Coba lagi untuk memuat data.</p></div></td></tr>`;
    showToast(error.message, 'error');
  } finally { $('btn-retry-load').disabled = false; }
}

function setupEventListeners() {
  setupAutofill();
  setupDocumentation();
  setupParaf();
  setupLastSession();
  ['schedule', 'generator', 'pegawai'].forEach(tab => $(`tab-btn-${tab}`).addEventListener('click', () => switchTab(tab)));
  document.querySelector('[role="tablist"]').addEventListener('keydown', event => {
    const tabs = [...document.querySelectorAll('[role="tab"]')];
    const current = tabs.indexOf(document.activeElement);
    if (current < 0 || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (current + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    tabs[next].click(); tabs[next].focus();
  });
  $('btn-back-to-schedule').addEventListener('click', () => switchTab('schedule'));
  $('btn-period-shortcut').addEventListener('click', () => { switchTab('generator'); $('gen-bulan').focus(); });
  $('btn-profile-shortcut').addEventListener('click', () => { switchTab('pegawai'); $('peg-nama').focus(); });
  $('btn-view-table').addEventListener('click', () => setViewMode('table'));
  $('btn-view-cards').addEventListener('click', () => setViewMode('cards'));
  $('input-search').addEventListener('input', event => { appState.searchQuery = event.target.value.toLowerCase().trim(); renderScheduleView(); });
  $('select-filter-day').addEventListener('change', event => { appState.filterDay = event.target.value; renderScheduleView(); });
  $('btn-clear-filters').addEventListener('click', () => clearFilters());
  $('btn-retry-load').addEventListener('click', () => initApp());
  $('btn-reset-default').addEventListener('click', async () => {
    populateScheduleForm(); await generateSchedule();
  });
  $('form-schedule-settings').addEventListener('submit', event => { event.preventDefault(); generateSchedule(); });
  $('form-schedule-settings').addEventListener('change', updateScheduleProjection);
  $('gen-tahun').addEventListener('input', updateScheduleProjection);
  $('btn-add-day-shortcut').addEventListener('click', addNewDayManual);
  $('btn-clear-items').addEventListener('click', clearAllItemFields);
  $('btn-undo-clear').addEventListener('click', undoClearItemFields);
  $('btn-manage-presets').addEventListener('click', () => openPresetModal());
  $('btn-close-preset-modal').addEventListener('click', closePresetModal);
  $('btn-cancel-new-preset').addEventListener('click', closePresetModal);
  $('form-new-preset').addEventListener('submit', event => { event.preventDefault(); saveNewPresetManual(); });
  $('select-preset-kind').addEventListener('change', () => switchPresetKind($('select-preset-kind').value));
  $('form-rencana-preset').addEventListener('submit', event => { event.preventDefault(); saveRencanaPreset(); });
  $('btn-cancel-rencana-edit').addEventListener('click', resetRencanaPresetForm);
  $('btn-finish-rencana').addEventListener('click', closePresetModal);
  $('tbody-schedule-items').addEventListener('input', event => {
    const input = event.target;
    if (input.matches('[data-inline-field]')) updateInlineItem(Number(input.dataset.itemIndex), input.dataset.inlineField, input.value);
  });
  $('tbody-schedule-items').addEventListener('change', event => {
    if (event.target.matches('[data-rencana-preset]')) applyRencanaPreset(event.target);
  });
  $('edit-rencana-preset').addEventListener('change', event => applyRencanaPreset(event.target));
  $('edit-rencana').addEventListener('input', () => { $('edit-rencana-preset').value = rencanaPresetValue($('edit-rencana').value); });
  $('form-edit-item').addEventListener('submit', event => { event.preventDefault(); saveEditor(); });
  $('edit-date').addEventListener('change', () => { $('edit-date').setCustomValidity(''); refreshEditorTemplates(); updateEditorCaption(); });
  $('edit-preset').addEventListener('change', applyEditorPreset);
  $('btn-copy-editor').addEventListener('click', copyIntoEditor);
  $('btn-delete-editor').addEventListener('click', () => { if (deleteDayItem(editingIndex)) closeEditor(true); });
  $('btn-save-editor-preset').addEventListener('click', saveEditorPreset);
  $('form-pegawai-settings').addEventListener('submit', event => { event.preventDefault(); saveProfile(); });
  $('form-pegawai-settings').addEventListener('input', () => { $('profile-status').textContent = 'Perubahan profil belum disimpan.'; });
  $('peg-status')?.addEventListener('change', () => { updatePegNipLabel(); $('profile-status').textContent = 'Perubahan profil belum disimpan.'; });
  $('btn-preview-all').addEventListener('click', openPreviewModal);
  $('btn-close-modal').addEventListener('click', closePreviewModal);
  $('preview-zoom').addEventListener('change', event => $('modal-sheets-body').classList.toggle('preview-actual-size', event.target.value === 'actual'));
  for (const [id, format] of [['btn-export-pdf', 'pdf'], ['btn-export-docx', 'docx'], ['btn-export-zip', 'zip'], ['btn-save-local', 'local']]) $(id).addEventListener('click', () => exportReport(format));
  document.addEventListener('click', event => { if (!$('export-menu').contains(event.target)) $('export-menu').open = false; });
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && $('export-menu').open) { $('export-menu').open = false; $('btn-export-menu').focus(); } });
  document.querySelectorAll('dialog').forEach(dialog => {
    dialog.addEventListener('click', event => { if (event.target === dialog && dialog.getAttribute('closedby') !== 'none') requestCloseDialog(dialog); });
    dialog.addEventListener('cancel', event => { event.preventDefault(); requestCloseDialog(dialog); });
    dialog.addEventListener('close', () => { dialog.returnValue = ''; document.body.style.overflow = document.querySelector('dialog[open]') ? 'hidden' : ''; });
  });
  window.addEventListener('beforeunload', event => {
    const saved = saveLastSession();
    if ((!saved && (draftSaveFailed || ($('modal-edit-dialog').open && editorChanged()) || profileChanged())) || ($('modal-preset-dialog').open && presetFormDirty())) { event.preventDefault(); event.returnValue = ''; }
  });
  setupDiskWorkspace();
}

function switchTab(name) {
  if (typeof diskDirty !== 'undefined' && diskDirty && typeof flushWorkspace === 'function') flushWorkspace();
  if (appState.currentTab === 'pegawai' && name !== 'pegawai' && profileChanged()) {
    if (!confirm('Perubahan profil belum disimpan. Tinggalkan perubahan?')) return;
    populatePegawaiForm();
  }
  appState.currentTab = name;
  ['schedule', 'generator', 'pegawai'].forEach(tab => {
    const active = tab === name;
    $(`tab-btn-${tab}`).classList.toggle('active', active);
    $(`tab-btn-${tab}`).setAttribute('aria-selected', String(active));
    $(`tab-btn-${tab}`).tabIndex = active ? 0 : -1;
    $(`tab-${tab}`).hidden = !active;
  });
}
function setViewMode(mode, save = true) {
  appState.viewMode = mode;
  if ($('workspace-mode-help')) $('workspace-mode-help').textContent = mode === 'table' ? 'Edit rencana, rincian, dan output langsung di tabel. Perubahan disimpan ke laptop ini.' : 'Gunakan Edit untuk mengisi kegiatan pada kartu. Perubahan yang diterapkan disimpan ke laptop ini.';
  $('wrapper-table-view').style.display = mode === 'table' ? 'block' : 'none';
  $('wrapper-card-view').style.display = mode === 'cards' ? 'grid' : 'none';
  ['table', 'cards'].forEach(view => { $(`btn-view-${view}`).classList.toggle('active', mode === view); $(`btn-view-${view}`).setAttribute('aria-pressed', String(mode === view)); });
  if (save) store('wfa_view_mode', mode);
}
function clearFilters(render = true) { appState.searchQuery = ''; appState.filterDay = 'ALL'; $('input-search').value = ''; $('select-filter-day').value = 'ALL'; if (render) renderScheduleView(); }
function updateOverviewStats() {
  const count = appState.items.length;
  $('stat-total-days').innerHTML = `${count} <small>hari</small>`;
  updateReportPageStats();
  $('stat-month-year').textContent = `${NAMA_BULAN[appState.month]} ${appState.year}`;
  const days = HARI.filter(day => appState.items.some(item => item.hari === day));
  $('stat-days-pattern').textContent = days.length ? days.map(day => day.replace("Jum'at", 'Jumat')).join(' · ') : 'Belum ada jadwal';
  $('stat-pegawai-name').textContent = appState.pegawai.nama || 'Nama belum diisi';
  $('stat-pegawai-role').textContent = appState.pegawai.jabatan || 'Lengkapi profil pegawai';
  if ($('brand-unit-label')) {
    const unit = String(appState.pegawai.unit_kerja || '').trim();
    $('brand-unit-label').textContent = (unit && unit !== 'Unit Kerja / Instansi') ? unit : 'Bawaslu Kabupaten Tojo Una-Una';
  }
  $('btn-profile-shortcut').textContent = (appState.pegawai.nama || 'Pegawai').split(/\s+/).filter(Boolean).slice(0, 2).map(word => word[0]).join('').toUpperCase();
  $('tab-badge-count').textContent = count;
  $('completeness-status').textContent = `${appState.items.filter(isComplete).length} dari ${count} kegiatan terisi lengkap`;
  $('save-folder-hint').textContent = 'exports · versi baru untuk setiap penyimpanan';
  const filter = $('select-filter-day');
  filter.innerHTML = '<option value="ALL">Semua hari</option>' + days.map(day => `<option value="${escapeHtml(day)}">${escapeHtml(day.replace("Jum'at", 'Jumat'))}</option>`).join('');
  if (days.includes(appState.filterDay)) filter.value = appState.filterDay;
  else { appState.filterDay = 'ALL'; filter.value = 'ALL'; }
}
function renderScheduleView() {
  updateOverviewStats();
  const filtered = appState.items.map((item, index) => ({ ...item, originalIndex: index })).filter(item => {
    if (appState.filterDay !== 'ALL' && item.hari !== appState.filterDay) return false;
    const text = `${item.hari} ${item.hari.replace("Jum'at", 'Jumat')} ${item.tanggal} ${NAMA_BULAN[item.bulan]} ${item.tahun} ${dateValue(item)} ${String(item.tanggal).padStart(2, '0')}-${String(item.bulan).padStart(2, '0')}-${item.tahun} ${item.rencana_kerja} ${item.rincian_kerja} ${item.output}`.toLowerCase();
    return !appState.searchQuery || text.includes(appState.searchQuery);
  });
  $('result-count').textContent = `${filtered.length} dari ${appState.items.length} kegiatan`;
  $('btn-clear-filters').hidden = !appState.searchQuery && appState.filterDay === 'ALL';
  const empty = `<div class="empty-state">${icon('search')}<strong>${appState.items.length ? 'Kegiatan tidak ditemukan' : 'Belum ada kegiatan'}</strong><p>${appState.items.length ? 'Coba kata lain atau hapus filter untuk melihat semua kegiatan.' : 'Tambahkan hari secara manual atau atur jadwal bulanan.'}</p><button class="btn btn-outline-secondary" onclick="${appState.items.length ? 'clearFilters()' : "switchTab('generator')"}">${appState.items.length ? 'Hapus filter' : 'Atur jadwal'}</button></div>`;
  $('tbody-schedule-items').innerHTML = filtered.length ? filtered.map(item => `<tr><td class="row-number">${String(item.originalIndex + 1).padStart(2, '0')}</td><td>${dateHtml(item)}</td><td><select class="form-control table-preset-select" data-rencana-preset data-item-index="${item.originalIndex}" aria-label="Preset rencana hasil kerja ${item.tanggal} ${NAMA_BULAN[item.bulan]}">${rencanaPresetOptions(item.rencana_kerja)}</select>${inlineTextarea(item, 'rencana_kerja', 'Rencana hasil kerja')}</td><td>${inlineTextarea(item, 'rincian_kerja', 'Rincian kerja harian')}</td><td>${inlineTextarea(item, 'output', 'Output kinerja')}</td><td>${rowActions(item)}</td></tr>`).join('') : `<tr><td colspan="6">${empty}</td></tr>`;
  $('wrapper-card-view').innerHTML = filtered.length ? filtered.map(item => `<article class="item-card" data-card-item="${item.originalIndex}"><div class="item-card-header"><div>${dateHtml(item)}</div>${rowActions(item)}</div><dl><dt>Rencana hasil kerja</dt><dd data-card-field="rencana_kerja">${escapeHtml(item.rencana_kerja) || 'Belum diisi'}</dd><dt>Rincian kerja harian</dt><dd data-card-field="rincian_kerja">${escapeHtml(item.rincian_kerja) || 'Belum diisi'}</dd><dt>Output kinerja</dt><dd data-card-field="output">${escapeHtml(item.output) || 'Belum diisi'}</dd></dl></article>`).join('') : empty;
  const backup = readStorage(CLEAR_BACKUP_KEY, null);
  $('btn-undo-clear').hidden = !appState.lastResetId || backup?.resetId !== appState.lastResetId || backup.year !== appState.year || backup.month !== appState.month;
}
function updateReportPageStats() {
  const actual = previewPageCounts.get(JSON.stringify(reportPayload()));
  $('stat-total-pages').innerHTML = `${actual ?? reportPageCount(appState.items)} <small>halaman</small>`;
  $('stat-pages-note').textContent = `${actual === undefined ? 'Perkiraan' : 'Jumlah aktual'} · Legal landscape`;
}
function clearAllItemFields() {
  $('btn-clear-items').closest('details').open = false;
  if (!appState.ready || !appState.items.length) return showToast('Belum ada kegiatan untuk dikosongkan.', 'info');
  if (!confirm(`Kosongkan rencana hasil kerja, rincian, dan output untuk seluruh ${appState.items.length} kegiatan ${NAMA_BULAN[appState.month]} ${appState.year}? Jadwal, profil pegawai, preset, dan saran tetap disimpan.`)) return;
  const resetId = crypto.randomUUID();
  const { year, month, weekdays, items, pegawai } = appState;
  const backup = { version: 1, resetId, year, month, weekdays, items: structuredClone(items), pegawai, savedAt: new Date().toISOString() };
  if (!store(CLEAR_BACKUP_KEY, backup)) return showToast('Reset dibatalkan karena cadangan isian belum berhasil disimpan.', 'error');
  const cleared = items.map(item => ({ ...item, rencana_kerja: '', rincian_kerja: '', output: '', templates: {} }));
  requestWorkspaceCheckpoint();
  // Commit storage first: a failed reset must leave the active report intact.
  if (!store(DRAFT_KEY, { version: 1, year, month, weekdays, items: cleared, pegawai, lastResetId: resetId })) return showToast('Reset dibatalkan karena sesi kosong belum berhasil disimpan.', 'error');
  closeAutofill(); appState.items = cleared; appState.lastResetId = resetId; draftSaveFailed = false;
  clearFilters(false); renderScheduleView(); persistDraft(); saveLastSession();
  showToast('Seluruh isian kegiatan dikosongkan. Gunakan Pulihkan isian untuk membatalkan reset.', 'success', 10000);
}
function undoClearItemFields() {
  const backup = readStorage(CLEAR_BACKUP_KEY, null);
  if (!validDraft(backup) || backup.resetId !== appState.lastResetId || backup.year !== appState.year || backup.month !== appState.month) return showToast('Cadangan reset tidak tersedia untuk periode ini.', 'error');
  if (!confirm('Pulihkan seluruh kegiatan ke keadaan sebelum reset? Perubahan isian setelah reset akan diganti.')) return;
  const restored = structuredClone(backup.items);
  requestWorkspaceCheckpoint();
  if (!store(DRAFT_KEY, { version: 1, year: appState.year, month: appState.month, weekdays: appState.weekdays, items: restored, pegawai: appState.pegawai, lastResetId: null })) return showToast('Pemulihan dibatalkan karena penyimpanan belum berhasil.', 'error');
  closeAutofill(); appState.items = restored; appState.lastResetId = null; draftSaveFailed = false;
  clearFilters(false); renderScheduleView(); persistDraft(); saveLastSession(); showToast('Isian sebelum reset dipulihkan.', 'success');
}
function inlineTextarea(item, field, label) {
  const hidden = field === 'rencana_kerja' && rencanaPresetValue(item[field]) ? ' hidden' : '';
  return `<textarea class="form-control table-editor" rows="5" data-inline-field="${field}" data-item-index="${item.originalIndex}" aria-label="${label} ${item.tanggal} ${NAMA_BULAN[item.bulan]}" placeholder="${label}…"${hidden}>${escapeHtml(item[field])}</textarea>`;
}
function updateInlineItem(index, field, value) {
  if (!appState.items[index] || !['rencana_kerja', 'rincian_kerja', 'output'].includes(field)) return;
  appState.items[index][field] = value;
  if (appState.items[index].templates) delete appState.items[index].templates[field];
  updateReportPageStats();
  persistDraft();
  $('completeness-status').textContent = `${appState.items.filter(isComplete).length} dari ${appState.items.length} kegiatan terisi lengkap`;
  const cardField = document.querySelector(`[data-card-item="${index}"] [data-card-field="${field}"]`);
  if (cardField) cardField.textContent = value || 'Belum diisi';
  // Do not re-render the table while typing: preserve caret, focus, and scroll.
  if (field === 'rencana_kerja') document.querySelector(`[data-rencana-preset][data-item-index="${index}"]`).value = '';
}
function dateHtml(item) { return `<span class="date-primary">${item.tanggal} ${NAMA_BULAN[item.bulan]} <span class="date-year">${item.tahun}</span></span><span class="day-label">${escapeHtml(item.hari.replace("Jum'at", 'Jumat'))}</span>`; }
function rowActions(item) { const index = item.originalIndex; const date = `${item.tanggal} ${NAMA_BULAN[item.bulan]}`; const count = item.documentation?.length || 0; return `<div class="row-actions"><button class="btn btn-outline-secondary btn-sm" onclick="openEditor(${index})" aria-label="Edit kegiatan ${date}">${icon('edit')} Edit</button><button class="btn btn-icon documentation-action" data-documentation-index="${index}" onclick="openDocumentation(${index})" aria-label="Dokumentasi kegiatan ${date}, ${count} gambar" title="Dokumentasi${count ? ` (${count} gambar)` : ''}">${icon('image')}${count ? `<span class="documentation-badge">${count}</span>` : ''}</button><button class="btn btn-icon" onclick="previewSingleItem(${index})" aria-label="Pratinjau kegiatan ${date}" title="Pratinjau">${icon('eye')}</button><button class="btn btn-icon" data-print-index="${index}" onclick="printSingleItem(${index})" aria-label="Cetak kegiatan ${date}" title="Cetak">${icon('printer')}</button></div>`; }

function updatePegNipLabel() {
  if ($('peg-nip-label')) $('peg-nip-label').textContent = $('peg-status')?.value === 'PPPK' ? 'NIPPPK' : 'NIP';
}
function populatePegawaiForm() {
  document.querySelectorAll('#form-pegawai-settings input[name], #form-pegawai-settings select[name]').forEach(input => {
    input.value = appState.pegawai[input.name] || (input.name === 'status_pegawai' ? 'PNS' : '');
  });
  updatePegNipLabel();
  resetParafUpload();
  profileSnapshot = JSON.stringify(Object.fromEntries(new FormData($('form-pegawai-settings'))));
  $('profile-status').textContent = 'Perubahan diterapkan setelah Anda menyimpan profil.';
}
function profileChanged() { return parafBusy || (!!profileSnapshot && profileSnapshot !== JSON.stringify(Object.fromEntries(new FormData($('form-pegawai-settings'))))); }
function saveProfile() {
  const form = $('form-pegawai-settings');
  if (parafBusy) return showToast('Tunggu unggahan paraf selesai sebelum menyimpan profil.', 'info');
  if (!appState.ready || !form.reportValidity()) return;
  const values = Object.fromEntries(new FormData(form));
  if (Object.entries(values).some(([key, value]) => !['link_dok', 'paraf_id'].includes(key) && !value.trim())) return showToast('Lengkapi identitas pegawai dan atasan.', 'error');
  const oldLink = appState.pegawai.link_dok || '';
  appState.pegawai = { ...appState.pegawai, ...Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value.trim()])) };
  // Old generated rows embed the profile URL; keep those following the common profile.
  appState.items.forEach(item => { if (item.link_dok === oldLink) item.link_dok = ''; });
  const savedProfile = store('wfa_pegawai', appState.pegawai);
  const savedDraft = persistDraft();
  profileSnapshot = JSON.stringify(values);
  renderScheduleView();
  $('profile-status').textContent = savedProfile && savedDraft ? 'Profil diterapkan. Status penyimpanan lokal tampil di atas.' : 'Profil diterapkan. Periksa status penyimpanan dan simpan salinan perubahan bila diperlukan.';
  showToast(savedProfile && savedDraft ? 'Profil pegawai dan atasan disimpan.' : 'Profil diterapkan. Penyimpanan gagal; segera ekspor laporan.', savedProfile && savedDraft ? 'success' : 'error');
}
function populateScheduleForm() { $('gen-bulan').value = appState.month; $('gen-tahun').value = appState.year; document.querySelectorAll('[name="wfa-day"]').forEach(input => { input.checked = appState.weekdays.includes(Number(input.value)); }); updateScheduleProjection(); }
function scheduleSelection() { return { month: Number($('gen-bulan').value), year: Number($('gen-tahun').value), weekdays: [...document.querySelectorAll('[name="wfa-day"]:checked')].map(input => Number(input.value)) }; }
function updateScheduleProjection() {
  const { month, year, weekdays } = scheduleSelection();
  if (!Number.isInteger(year) || year < 2024 || year > 2035 || !weekdays.length) { $('schedule-projection').textContent = 'Pilih tahun 2024–2035 dan minimal satu hari WFA.'; return; }
  let count = 0;
  for (let day = 1; day <= new Date(year, month, 0).getDate(); day++) if (weekdays.includes((new Date(year, month - 1, day).getDay() + 6) % 7)) count++;
  $('schedule-projection').textContent = `${count} hari WFA · ${count * 2} halaman laporan untuk ${NAMA_BULAN[month]} ${year}`;
}
async function generateSchedule() {
  if (!appState.ready) return showToast('Muat data terlebih dahulu.', 'error');
  const { month, year, weekdays } = scheduleSelection();
  if (!weekdays.length) return showToast('Pilih minimal satu hari WFA.', 'error');
  if (!$('form-schedule-settings').reportValidity()) return;
  if (!await flushAllDiskChanges()) return;
  const key = `${year}-${String(month).padStart(2, '0')}`;
  const button = $('btn-trigger-generate'); const label = button.innerHTML;
  button.disabled = true; button.textContent = 'Menghitung jadwal…';
  try {
    if (key !== activePeriod()) {
      const saved = await getSavedWorkspace(key);
      if (saved) { if (confirm('Periode ini sudah tersimpan. Buka laporan yang sudah ada?')) await activateWorkspace(saved); return; }
    } else if (appState.items.length && !confirm(`Buat ulang jadwal ${NAMA_BULAN[month]} ${year}? Versi sebelumnya disalin ke riwayat pemulihan; rincian dan output jadwal baru kosong.`)) return;
    const data = await fetchJSON('/api/generate-schedule', postOptions({ month, year, weekdays, pegawai: appState.pegawai }));
    if (key === activePeriod()) requestWorkspaceCheckpoint();
    else setWorkspaceIdentity({ ...data, revision: 0 });
    appState.month = data.month; appState.year = data.year; appState.weekdays = data.weekdays; appState.items = data.items;
    appState.lastResetId = null;
    clearFilters(false); renderScheduleView(); persistDraft(); switchTab('schedule'); await flushWorkspace(); await refreshPeriodLibrary(); showToast(`${data.items.length} tanggal disiapkan. Pilih preset atau isi pekerjaan yang dilakukan.`, 'success');
  } catch (error) { showToast(`Jadwal belum diubah. ${error.message}`, 'error'); }
  finally { button.disabled = false; button.innerHTML = label; }
}

function openDialog(id) { closeAutofill(); $(id).showModal(); document.body.style.overflow = 'hidden'; }
function requestCloseDialog(dialog) {
  if (dialog.id === 'modal-edit-dialog') closeEditor();
  else if (dialog.id === 'modal-documentation-dialog') closeDocumentation();
  else if (dialog.id === 'modal-preview-dialog') closePreviewModal();
  else if (dialog.id === 'modal-preset-dialog') closePresetModal();
  else if (dialog.id === 'modal-onboarding-wizard') {
    if (typeof window.requestCloseOnboardingWizard === 'function') window.requestCloseOnboardingWizard();
  } else dialog.close();
}
function editorValues() { return ['edit-date', 'edit-rencana', 'edit-rincian', 'edit-output', 'edit-link'].map(id => $(id).value); }
function editorChanged() { return JSON.stringify(editorValues()) !== editorSnapshot; }
function closeEditor(force = false) {
  if (!force && editorChanged() && !confirm('Perubahan kegiatan belum disimpan. Tutup dan abaikan perubahan?')) return;
  closeAutofill();
  $('modal-edit-dialog').close();
  // Rendering a saved row replaces its original trigger; restore a useful focus target.
  if (!document.activeElement || document.activeElement === document.body) $('btn-add-day-shortcut').focus();
}
function updateEditorCaption() {
  const date = new Date($('edit-date').value + 'T12:00:00');
  $('edit-date-caption').textContent = Number.isNaN(date.getTime()) ? 'Pilih tanggal kegiatan.' : `${dayName(date).replace("Jum'at", 'Jumat')}, ${date.getDate()} ${NAMA_BULAN[date.getMonth() + 1]} ${date.getFullYear()}`;
}
function openEditor(index = null, date = null) {
  if (!appState.ready) return;
  editingIndex = index;
  const item = index === null ? { tanggal: date, bulan: appState.month, tahun: appState.year, rencana_kerja: appState.pegawai.rencana_default || appState.items[0]?.rencana_kerja || '' } : appState.items[index];
  editorTemplates = structuredClone(item.templates || {}); editorSourceDate = index === null ? '' : dateValue(item);
  $('form-edit-item').reset();
  $('edit-date').setCustomValidity('');
  $('edit-date').min = `${appState.year}-${String(appState.month).padStart(2, '0')}-01`;
  $('edit-date').max = `${appState.year}-${String(appState.month).padStart(2, '0')}-${new Date(appState.year, appState.month, 0).getDate()}`;
  $('edit-date').value = dateValue(item);
  $('edit-rencana').value = item.rencana_kerja || '';
  $('edit-rencana-preset').innerHTML = rencanaPresetOptions(item.rencana_kerja);
  $('edit-rincian').value = item.rincian_kerja || '';
  $('edit-output').value = item.output || '';
  $('edit-link').value = item.link_dok === appState.pegawai.link_dok ? '' : item.link_dok || '';
  $('modal-edit-title').textContent = index === null ? 'Tambah hari WFA' : 'Edit kegiatan';
  $('btn-delete-editor').hidden = index === null;
  $('btn-copy-editor').disabled = index === 0 || !appState.items.length;
  $('editor-error').hidden = true;
  populateEditorPresets(); updateEditorCaption(); editorSnapshot = JSON.stringify(editorValues());
  openDialog('modal-edit-dialog');
}
function addNewDayManual() {
  if (!appState.ready) return showToast('Muat data terlebih dahulu.', 'error');
  const total = new Date(appState.year, appState.month, 0).getDate();
  const used = new Set(appState.items.map(item => item.tanggal));
  const afterLast = Math.max(0, ...used) + 1;
  const day = afterLast <= total ? afterLast : Array.from({ length: total }, (_, i) => i + 1).find(n => !used.has(n));
  if (!day) return showToast('Semua tanggal pada bulan ini sudah memiliki kegiatan.', 'info');
  openEditor(null, day);
}
function saveEditor() {
  const form = $('form-edit-item');
  if (!form.reportValidity()) return;
  const date = new Date($('edit-date').value + 'T12:00:00');
  const duplicate = appState.items.some((item, index) => index !== editingIndex && item.tanggal === date.getDate());
  if (duplicate) { $('edit-date').setCustomValidity('Tanggal ini sudah memiliki kegiatan. Pilih tanggal lain.'); $('edit-date').reportValidity(); return; }
  const fields = { rencana_kerja: $('edit-rencana').value.trim(), rincian_kerja: $('edit-rincian').value.trim(), output: $('edit-output').value.trim() };
  if (Object.values(fields).some(value => !value)) { $('editor-error').textContent = 'Rencana, rincian, dan output harus berisi teks.'; $('editor-error').hidden = false; return; }
  if (hasOldDate(Object.values(fields), editorSourceDate, $('edit-date').value) && !confirm('Teks masih menyebut tanggal kegiatan sebelumnya. Pertahankan rujukan tanggal tersebut? Pilih Batal untuk meninjaunya.')) return;
  const templates = Object.fromEntries(Object.entries(editorTemplates).filter(([field, template]) => resolveDateTemplate(template, date) === fields[field]));
  const item = { ...(editingIndex === null ? {} : appState.items[editingIndex]), ...fields, templates, tanggal: date.getDate(), bulan: appState.month, tahun: appState.year, hari: dayName(date), link_dok: $('edit-link').value.trim() };
  if (editingIndex === null) appState.items.push(item); else appState.items[editingIndex] = item;
  Object.entries(fields).forEach(([field, text]) => rememberAutofill(field, templates[field] || text));
  appState.items.sort((a, b) => a.tanggal - b.tanggal);
  clearFilters(false); renderScheduleView(); const saved = persistDraft(); closeEditor(true);
  showToast(saved ? 'Kegiatan disimpan.' : 'Kegiatan diterapkan. Penyimpanan gagal; segera ekspor laporan.', saved ? 'success' : 'error');
}
function deleteDayItem(index) {
  const item = appState.items[index];
  if (!item || !confirm(`Hapus kegiatan ${item.hari}, ${item.tanggal} ${NAMA_BULAN[item.bulan]}?`)) return false;
  requestWorkspaceCheckpoint(); appState.items.splice(index, 1); renderScheduleView(); persistDraft(); showToast('Hari kegiatan dihapus. Versi sebelumnya tersedia di Riwayat pemulihan setelah tersimpan.', 'info'); return true;
}
function copyIntoEditor() {
  const date = Number($('edit-date').value.slice(-2));
  const previous = appState.items.filter((item, index) => index !== editingIndex && item.tanggal < date).at(-1);
  if (!previous) return showToast('Belum ada kegiatan sebelum tanggal ini.', 'info');
  if (editorChanged() && !confirm('Ganti teks di editor dengan kegiatan sebelumnya?')) return;
  editorSourceDate = dateValue(previous); editorTemplates = structuredClone(previous.templates || {});
  const targetDate = new Date($('edit-date').value + 'T12:00:00');
  for (const [field, id] of Object.entries(EDITOR_FIELD_IDS)) $(id).value = editorTemplates[field] ? resolveDateTemplate(editorTemplates[field], targetDate) : previous[field] || '';
  if (hasOldDate(editorValues().slice(1, 4), editorSourceDate, $('edit-date').value)) showToast('Salinan memuat tanggal sebelumnya. Tinjau tanggal dalam teks sebelum menyimpan.', 'info', 12000);
  $('edit-rencana-preset').value = rencanaPresetValue($('edit-rencana').value);
}
function populateEditorPresets() { $('edit-preset').innerHTML = '<option value="">Pilih preset kegiatan</option><optgroup label="Preset Bawaslu">' + DEFAULT_PRESETS.map((p, i) => `<option value="std_${i}">${escapeHtml(p.label)}</option>`).join('') + '</optgroup><optgroup label="Preset tersimpan">' + appState.customPresets.map((p, i) => `<option value="custom_${i}">${escapeHtml(p.label)}</option>`).join('') + '</optgroup>'; }
function applyEditorPreset() {
  const value = $('edit-preset').value;
  if (!value) return;
  const [kind, index] = value.split('_');
  const preset = (kind === 'std' ? DEFAULT_PRESETS : appState.customPresets)[Number(index)];
  if (($('edit-rincian').value || $('edit-output').value) && !confirm('Ganti rincian dan output di editor dengan preset yang dipilih?')) { $('edit-preset').value = ''; return; }
  const date = new Date($('edit-date').value + 'T12:00:00');
  if (Number.isNaN(date.getTime())) return showToast('Pilih tanggal sebelum memakai preset.', 'error');
  const replace = text => text.replace(/\{hari\}/g, dayName(date)).replace(/\{tanggal\}/g, `${String(date.getDate()).padStart(2, '0')} ${NAMA_BULAN[date.getMonth() + 1]} ${date.getFullYear()}`);
  $('edit-rincian').value = replace(preset.rincian); $('edit-output').value = replace(preset.output);
  editorTemplates = { ...editorTemplates, rincian_kerja: preset.rincian, output: preset.output };
}
function saveEditorPreset() {
  if (!$('edit-rincian').value.trim() || !$('edit-output').value.trim()) return showToast('Isi rincian dan output sebelum menyimpan preset.', 'error');
  const label = prompt('Nama preset kegiatan:', $('edit-rincian').value.slice(0, 45));
  if (!label?.trim()) return;
  const presets = [...appState.customPresets, { label: label.trim(), rincian: editorTemplates.rincian_kerja || $('edit-rincian').value.trim(), output: editorTemplates.output || $('edit-output').value.trim() }];
  if (store('wfa_custom_presets', presets)) { appState.customPresets = presets; populateEditorPresets(); showToast('Preset kegiatan disimpan.', 'success'); }
  else showToast('Preset belum tersimpan. Penyimpanan browser tidak tersedia.', 'error');
}
function openPresetModal(kind = 'rencana', currentText = null) {
  renderCustomPresetsList(); renderRencanaPresetsList(); renderAutofillManager(); switchPresetKind(kind);
  if (currentText !== null) {
    resetRencanaPresetForm();
    $('input-rencana-text').value = currentText;
    $('input-rencana-label').value = currentText.slice(0, 55);
  }
  openDialog('modal-preset-dialog');
}
function presetFormDirty() { return ['input-preset-label', 'input-preset-rincian', 'input-preset-output'].some(id => $(id).value.trim()) || JSON.stringify(rencanaPresetFormValues()) !== rencanaPresetSnapshot || autofillFormDirty(); }
function closePresetModal() {
  if (presetFormDirty() && !confirm('Perubahan preset belum disimpan. Tutup dan abaikan perubahan?')) return;
  $('form-new-preset').reset(); resetRencanaPresetForm(); resetAutofillForm(); $('modal-preset-dialog').close();
}
function saveNewPresetManual() {
  const label = $('input-preset-label').value.trim(), rincian = $('input-preset-rincian').value.trim(), output = $('input-preset-output').value.trim();
  if (!label || !rincian || !output) return showToast('Isi nama, rincian, dan output preset.', 'error');
  const presets = [...appState.customPresets, { label, rincian, output }];
  if (!store('wfa_custom_presets', presets)) return showToast('Preset belum tersimpan. Penyimpanan browser tidak tersedia.', 'error');
  appState.customPresets = presets; $('form-new-preset').reset(); renderCustomPresetsList(); showToast('Preset kegiatan disimpan.', 'success');
}
function deleteCustomPreset(index) {
  if (!confirm(`Hapus preset "${appState.customPresets[index].label}"?`)) return;
  const presets = appState.customPresets.filter((_, i) => i !== index);
  if (store('wfa_custom_presets', presets)) { appState.customPresets = presets; renderCustomPresetsList(); showToast('Preset dihapus.', 'info'); }
  else showToast('Preset belum dihapus. Penyimpanan browser tidak tersedia.', 'error');
}
function renderCustomPresetsList() { $('list-custom-presets').innerHTML = appState.customPresets.length ? appState.customPresets.map((p, index) => `<div class="preset-item"><div><strong>${escapeHtml(p.label)}</strong><p>${escapeHtml(p.rincian)}</p></div><button class="btn btn-icon" onclick="deleteCustomPreset(${index})" aria-label="Hapus preset ${escapeHtml(p.label)}">${icon('trash')}</button></div>`).join('') : '<p class="form-help">Belum ada preset pribadi. Tambahkan melalui formulir di atas, atau simpan dari editor kegiatan.</p>'; }

function loadRencanaPresets() {
  const saved = diskLoading && startupSettings?.revision ? startupSettings.rencanaPresets : readStorage(RENCANA_PRESETS_KEY, null);
  if (Array.isArray(saved) && saved.every(p => p && typeof p.label === 'string' && typeof p.text === 'string')) {
    appState.rencanaPresets = saved;
    return;
  }
  // Seed once from real existing plans. An intentionally emptied catalog stays empty.
  const texts = [...new Set([appState.pegawai.rencana_default, ...appState.items.map(item => item.rencana_kerja)].filter(text => typeof text === 'string' && text.trim()))];
  appState.rencanaPresets = texts.map((text, index) => ({ label: index === 0 ? 'Rencana bawaan' : `Rencana ${index + 1}`, text }));
  if (!store(RENCANA_PRESETS_KEY, appState.rencanaPresets)) showToast('Preset awal belum tersimpan. Penyimpanan browser tidak tersedia.', 'error');
}
function rencanaPresetValue(text) {
  const index = appState.rencanaPresets.findIndex(preset => preset.text === text);
  return index < 0 ? '' : `plan_${index}`;
}
function rencanaPresetOptions(text) {
  const selected = rencanaPresetValue(text);
  return '<option value="">Tulis sendiri</option>' + appState.rencanaPresets.map((preset, index) => `<option value="plan_${index}"${selected === `plan_${index}` ? ' selected' : ''}>${escapeHtml(preset.label)}</option>`).join('') + '<optgroup label="Kelola rencana"><option value="__SAVE_CURRENT__">Simpan teks sebagai preset…</option><option value="__MANAGE__">Kelola preset rencana…</option></optgroup>';
}
function refreshRencanaPresetSelects() {
  document.querySelectorAll('[data-rencana-preset]').forEach(select => {
    const value = select.id === 'edit-rencana-preset' ? $('edit-rencana').value : appState.items[Number(select.dataset.itemIndex)]?.rencana_kerja || '';
    select.innerHTML = rencanaPresetOptions(value);
    if (select.id !== 'edit-rencana-preset') syncTableRencanaInput(select);
  });
}
function syncTableRencanaInput(select) {
  const input = document.querySelector(`[data-inline-field="rencana_kerja"][data-item-index="${select.dataset.itemIndex}"]`);
  if (input) input.hidden = select.value.startsWith('plan_');
  return input;
}
function applyRencanaPreset(select) {
  const editor = select.id === 'edit-rencana-preset';
  const index = Number(select.dataset.itemIndex);
  const current = editor ? $('edit-rencana').value : appState.items[index].rencana_kerja || '';
  const choice = select.value;
  if (choice === '__MANAGE__' || choice === '__SAVE_CURRENT__') {
    select.value = rencanaPresetValue(current);
    if (!editor) syncTableRencanaInput(select);
    openPresetModal('rencana', choice === '__SAVE_CURRENT__' ? current : null);
    return;
  }
  if (!choice) {
    if (editor) $('edit-rencana').focus();
    else syncTableRencanaInput(select)?.focus();
    return;
  }
  const preset = appState.rencanaPresets[Number(choice.replace('plan_', ''))];
  if (!preset) return;
  if (editor) $('edit-rencana').value = preset.text;
  else {
    document.querySelector(`[data-inline-field="rencana_kerja"][data-item-index="${index}"]`).value = preset.text;
    updateInlineItem(index, 'rencana_kerja', preset.text);
    select.value = choice;
    syncTableRencanaInput(select);
  }
}
function switchPresetKind(kind) {
  $('select-preset-kind').value = kind;
  $('preset-rencana-section').hidden = kind !== 'rencana';
  $('preset-kegiatan-section').hidden = kind !== 'kegiatan';
  $('preset-autofill-section').hidden = kind !== 'autofill';
}
function rencanaPresetFormValues() { return [$('input-rencana-label').value, $('input-rencana-text').value]; }
function resetRencanaPresetForm() {
  editingRencanaPreset = null;
  $('form-rencana-preset').reset();
  $('rencana-form-title').textContent = 'Tambah preset rencana';
  $('btn-save-rencana-preset').textContent = 'Simpan preset';
  $('btn-cancel-rencana-edit').hidden = true;
  $('rencana-preset-error').hidden = true;
  rencanaPresetSnapshot = JSON.stringify(rencanaPresetFormValues());
}
function saveRencanaPreset() {
  const [rawLabel, rawText] = rencanaPresetFormValues();
  const label = rawLabel.trim(), text = rawText.trim();
  const duplicate = appState.rencanaPresets.findIndex((preset, index) => index !== editingRencanaPreset && preset.text === text);
  if (!label || !text || duplicate >= 0) {
    $('rencana-preset-error').textContent = !label || !text ? 'Isi nama dan teks rencana hasil kerja.' : `Teks ini sudah tersimpan pada preset "${appState.rencanaPresets[duplicate].label}".`;
    $('rencana-preset-error').hidden = false;
    return;
  }
  const presets = [...appState.rencanaPresets];
  if (editingRencanaPreset === null) presets.push({ label, text });
  else presets[editingRencanaPreset] = { label, text };
  if (!store(RENCANA_PRESETS_KEY, presets)) { showToast('Preset belum tersimpan. Penyimpanan browser tidak tersedia.', 'error'); return; }
  appState.rencanaPresets = presets;
  resetRencanaPresetForm(); renderRencanaPresetsList(); refreshRencanaPresetSelects();
  showToast('Preset rencana hasil kerja disimpan.', 'success');
}
function editRencanaPreset(index) {
  if (JSON.stringify(rencanaPresetFormValues()) !== rencanaPresetSnapshot && !confirm('Abaikan perubahan formulir saat ini dan edit preset yang dipilih?')) return;
  const preset = appState.rencanaPresets[index];
  editingRencanaPreset = index;
  $('input-rencana-label').value = preset.label;
  $('input-rencana-text').value = preset.text;
  $('rencana-form-title').textContent = 'Ubah preset rencana';
  $('btn-save-rencana-preset').textContent = 'Simpan perubahan';
  $('btn-cancel-rencana-edit').hidden = false;
  $('rencana-preset-error').hidden = true;
  rencanaPresetSnapshot = JSON.stringify(rencanaPresetFormValues());
  $('input-rencana-label').focus();
}
function deleteRencanaPreset(index) {
  const preset = appState.rencanaPresets[index];
  if (!confirm(`Hapus preset "${preset.label}"? Isi kegiatan yang sudah menggunakan rencana ini tetap disimpan.`)) return;
  const presets = appState.rencanaPresets.filter((_, i) => i !== index);
  if (!store(RENCANA_PRESETS_KEY, presets)) { showToast('Preset belum dihapus. Penyimpanan browser tidak tersedia.', 'error'); return; }
  appState.rencanaPresets = presets;
  if (editingRencanaPreset === index) resetRencanaPresetForm();
  else if (editingRencanaPreset !== null && editingRencanaPreset > index) editingRencanaPreset--;
  renderRencanaPresetsList(); refreshRencanaPresetSelects(); showToast('Preset rencana dihapus.', 'info');
}
function renderRencanaPresetsList() {
  $('list-rencana-presets').innerHTML = appState.rencanaPresets.length ? appState.rencanaPresets.map((preset, index) => `<div class="preset-item"><div><strong>${escapeHtml(preset.label)}</strong><p>${escapeHtml(preset.text)}</p></div><div class="preset-item-actions"><button type="button" class="btn btn-icon" onclick="editRencanaPreset(${index})" aria-label="Ubah preset ${escapeHtml(preset.label)}">${icon('edit')}</button><button type="button" class="btn btn-icon" onclick="deleteRencanaPreset(${index})" aria-label="Hapus preset ${escapeHtml(preset.label)}">${icon('trash')}</button></div></div>`).join('') : '<p class="form-help">Belum ada preset rencana. Tambahkan melalui formulir di atas. Anda tetap bisa mengetik rencana langsung pada tabel.</p>';
}

async function exportReport(format) {
  if (exportBusy) return;
  if (!appState.ready || !appState.items.length) return showToast('Tambahkan kegiatan sebelum mengekspor laporan.', 'info');
  if (profileChanged()) return showToast('Simpan perubahan profil sebelum mengekspor laporan.', 'error');
  if (!await flushAllDiskChanges()) return;
  const incomplete = appState.items.filter(item => !isComplete(item));
  if (incomplete.length && !confirm(`${incomplete.length} kegiatan belum lengkap: tanggal ${incomplete.map(item => item.tanggal).join(', ')} ${NAMA_BULAN[appState.month]}. Tetap ekspor dengan kolom kosong?`)) return;
  if (format === 'local' && !confirm('Simpan seluruh dokumen sebagai versi baru di folder ekspor aplikasi? Hasil ekspor sebelumnya tetap disimpan.')) return;
  exportBusy = true; $('export-menu').open = false;
  const button = $('btn-export-menu'), label = button.innerHTML;
  button.setAttribute('aria-disabled', 'true'); button.setAttribute('aria-busy', 'true'); button.textContent = format === 'local' ? 'Menyimpan dokumen…' : 'Menyiapkan dokumen…';
  $('export-menu').ontoggle = () => { if (exportBusy) $('export-menu').open = false; };
  // The generator distinguishes a missing URL from an empty one. Resolve inheritance
  // here so browser preview and every export use the same documentation link.
  const payload = { ...reportPayload(), open_folder: true };
  const month = NAMA_BULAN[appState.month].toUpperCase(), year = appState.year;
  try {
    if (format === 'local') {
      // Saving writes files. Do not auto retry an uncertain result.
      const response = await fetch('/api/save-local', postOptions(payload));
      const result = await response.json();
      if (!response.ok || result.status !== 'success') throw new Error(result.error || 'Folder belum berhasil disimpan.');
      showToast(result.message, 'success', 16000);
    } else {
      const filename = format === 'pdf' ? `${month} ${year} LENGKAP.pdf` : format === 'docx' ? `LENGKAP ${month} ${year}.docx` : `LAPORAN_WFA_${month}_${year}.zip`;
      const native = await nativeDownload(filename, { path: `/api/export/${format}`, body: payload });
      if (native !== null) {
        if (native) showToast(`Dokumen ${format.toUpperCase()} disimpan di lokasi yang dipilih.`, 'success');
        return;
      }
      const response = await fetch(`/api/export/${format}`, postOptions(payload));
      if (!response.ok) { let detail; try { detail = (await response.json()).error; } catch {} throw new Error(detail || `Server mengembalikan status ${response.status}.`); }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob), link = document.createElement('a');
      link.href = url; link.download = filename; document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
      showToast(`Unduhan ${format.toUpperCase()} disiapkan. Periksa folder unduhan browser.`, 'success');
    }
  } catch (error) { showToast(format === 'local' ? `Penyimpanan belum terkonfirmasi. Periksa folder tujuan sebelum mencoba lagi. ${error.message}` : `Ekspor gagal. ${error.message}`, 'error', 16000); }
  finally { exportBusy = false; button.innerHTML = label; button.removeAttribute('aria-disabled'); button.removeAttribute('aria-busy'); }
}
function openPreviewModal() {
  if (!appState.ready || !appState.items.length) return showToast('Tambahkan kegiatan untuk melihat pratinjau.', 'info');
  if (profileChanged()) return showToast('Simpan perubahan profil sebelum membuka pratinjau.', 'error');
  renderPreviewSheets(appState.items); $('preview-caption').textContent = `${appState.items.length} kegiatan · ${reportPageCount(appState.items)} halaman · Legal landscape`; openDialog('modal-preview-dialog');
}
function previewSingleItem(index) { if (profileChanged()) return showToast('Simpan perubahan profil sebelum membuka pratinjau.', 'error'); renderPreviewSheets([appState.items[index]]); $('preview-caption').textContent = `${appState.items[index].tanggal} ${NAMA_BULAN[appState.month]} ${appState.year} · ${reportPageCount([appState.items[index]])} halaman · Geser mendatar untuk melihat seluruh dokumen`; openDialog('modal-preview-dialog'); }
async function printSingleItem(index) {
  const item = appState.items[index];
  if (!item) return;
  if (profileChanged()) return showToast('Simpan perubahan profil sebelum mencetak.', 'error');
  $('modal-preview-title').textContent = 'Pratinjau laporan';
  $('preview-caption').textContent = `${item.tanggal} ${NAMA_BULAN[appState.month]} ${appState.year} · ${reportPageCount([item])} halaman · Legal landscape`;
  openDialog('modal-preview-dialog');
  if (await renderPreviewSheets([item])) await printReport();
}
function closePreviewModal() { previewRequest++; previewPDFURL = ''; $('modal-preview-dialog').close(); }
function showToast(message, type = 'info', duration = 6000) {
  const container = $('toast-container'), toast = document.createElement('div');
  toast.className = `toast toast-${type}`; toast.setAttribute('role', type === 'error' ? 'alert' : 'status');
  toast.innerHTML = `${icon(type === 'success' ? 'check' : 'info')}<span>${escapeHtml(message)}</span><button class="toast-close" aria-label="Tutup pemberitahuan">${icon('close')}</button>`;
  toast.querySelector('button').addEventListener('click', () => toast.remove());
  // Dialogs occupy the top layer; place their feedback inside the active dialog.
  const activeDialog = [...document.querySelectorAll('dialog[open]')].at(-1);
  let host = container;
  if (activeDialog) { host = activeDialog.querySelector('.toast-container'); if (!host) { host = document.createElement('div'); host.className = 'toast-container'; host.setAttribute('aria-live', 'polite'); activeDialog.append(host); } }
  [...host.children].filter(item => item.dataset.message === message).forEach(item => item.remove());
  toast.dataset.message = message;
  while (host.children.length >= 3) host.firstElementChild.remove();
  host.append(toast); setTimeout(() => toast.remove(), duration);
}
