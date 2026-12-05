/* Last-session recovery complements the committed report in DRAFT_KEY. */
let LAST_SESSION_KEY = 'wfa_last_session_v1';
let sessionRestoring = false;
let sessionScrollTimer;
const SESSION_FOCUS_IDS = ['input-search', 'gen-bulan', 'gen-tahun', 'peg-nama', 'peg-nip', 'peg-jabatan', 'peg-unit', 'peg-atasan', 'peg-jabatan-atasan', 'peg-kota', 'peg-link', 'edit-date', 'edit-rencana', 'edit-rincian', 'edit-output', 'edit-link'];

function sessionFocus() {
  const input = document.activeElement;
  if (!input) return null;
  const selection = { start: input.selectionStart, end: input.selectionEnd };
  if (input.matches('[data-inline-field]')) {
    const item = appState.items[Number(input.dataset.itemIndex)];
    return item ? { ...selection, itemDate: dateValue(item), field: input.dataset.inlineField } : null;
  }
  return SESSION_FOCUS_IDS.includes(input.id) ? { ...selection, id: input.id } : null;
}
function captureSessionEditor() {
  if (!$('modal-edit-dialog').open) return null;
  if (editingIndex !== null && !appState.items[editingIndex]) return null;
  return {
    isNew: editingIndex === null,
    itemDate: editingIndex === null ? null : dateValue(appState.items[editingIndex]),
    values: editorValues(),
    baseline: editorSnapshot,
    templates: structuredClone(editorTemplates), sourceDate: editorSourceDate,
  };
}
function saveLastSession() {
  if (sessionRestoring) return true;
  if (!appState.ready) return false;
  const manualPlans = [...document.querySelectorAll('#tbody-schedule-items [data-rencana-preset]')].filter(select => select.value === '').map(select => appState.items[Number(select.dataset.itemIndex)]).filter(Boolean).map(dateValue);
  const data = {
    version: 1, savedAt: new Date().toISOString(), year: appState.year, month: appState.month, resetId: appState.lastResetId || null,
    ui: { tab: appState.currentTab, view: appState.viewMode, search: $('input-search').value, filter: appState.filterDay, scroll: window.scrollY, tableScroll: $('wrapper-table-view').scrollLeft, manualPlans, focus: sessionFocus() },
    profile: Object.fromEntries(new FormData($('form-pegawai-settings'))),
    schedule: { month: $('gen-bulan').value, year: $('gen-tahun').value, weekdays: [...document.querySelectorAll('[name="wfa-day"]:checked')].map(input => Number(input.value)) },
    editor: captureSessionEditor(),
  };
  const saved = store(LAST_SESSION_KEY, data);
  if (saved && !draftSaveFailed && typeof refreshDiskStatus !== 'function') {
    const time = new Intl.DateTimeFormat('id-ID', { hour: '2-digit', minute: '2-digit' }).format(new Date(data.savedAt));
    setDraftStatus(`Sesi tersimpan di browser ini · ${time}`);
  }
  return saved && !draftSaveFailed;
}
function restoreLastSession(data) {
  if (data?.version !== 1 || data.year !== appState.year || data.month !== appState.month || (data.resetId || null) !== (appState.lastResetId || null)) return;
  sessionRestoring = true;
  try {
    const ui = data.ui || {};
    if (['table', 'cards'].includes(ui.view)) setViewMode(ui.view, false);
    if (typeof ui.search === 'string') { $('input-search').value = ui.search; appState.searchQuery = ui.search.toLowerCase().trim(); }
    if (ui.filter === 'ALL' || HARI.includes(ui.filter)) appState.filterDay = ui.filter;
    renderScheduleView();
    if (Array.isArray(ui.manualPlans)) document.querySelectorAll('#tbody-schedule-items [data-rencana-preset]').forEach(select => {
      const item = appState.items[Number(select.dataset.itemIndex)];
      if (item && ui.manualPlans.includes(dateValue(item))) { select.value = ''; syncTableRencanaInput(select); }
    });
    if (['schedule', 'generator', 'pegawai'].includes(ui.tab)) switchTab(ui.tab);
    if (data.profile && typeof data.profile === 'object') document.querySelectorAll('#form-pegawai-settings input[name], #form-pegawai-settings select[name]').forEach(input => {
      if (typeof data.profile[input.name] === 'string') input.value = data.profile[input.name];
    });
    if (typeof updatePegNipLabel === 'function') updatePegNipLabel();
    renderParaf();
    if (profileChanged()) $('profile-status').textContent = 'Isian profil dari sesi terakhir dipulihkan. Simpan profil untuk menerapkannya.';
    const settings = data.schedule;
    if (settings && typeof settings === 'object') {
      if (Number(settings.month) >= 1 && Number(settings.month) <= 12) $('gen-bulan').value = settings.month;
      if (typeof settings.year === 'string') $('gen-tahun').value = settings.year;
      if (Array.isArray(settings.weekdays)) document.querySelectorAll('[name="wfa-day"]').forEach(input => { input.checked = settings.weekdays.includes(Number(input.value)); });
      updateScheduleProjection();
    }
    const pending = data.editor;
    if (pending && Array.isArray(pending.values) && pending.values.length === 5 && pending.values.every(value => typeof value === 'string')) {
      const index = appState.items.findIndex(item => dateValue(item) === pending.itemDate);
      if (pending.isNew || index >= 0) {
        let initialDay = 1;
        try { initialDay = Number(JSON.parse(pending.baseline)[0].slice(-2)) || 1; } catch {}
        openEditor(pending.isNew ? null : index, initialDay);
        ['edit-date', 'edit-rencana', 'edit-rincian', 'edit-output', 'edit-link'].forEach((id, i) => { $(id).value = pending.values[i]; });
        editorTemplates = pending.templates && typeof pending.templates === 'object' ? pending.templates : {};
        editorSourceDate = pending.sourceDate || pending.itemDate || '';
        $('edit-rencana-preset').innerHTML = rencanaPresetOptions($('edit-rencana').value);
        updateEditorCaption();
        showToast('Isian editor dari sesi terakhir dipulihkan. Simpan kegiatan untuk menerapkannya.', 'info');
      }
    }
    requestAnimationFrame(() => {
      const focus = ui.focus;
      let input = focus && SESSION_FOCUS_IDS.includes(focus.id) ? $(focus.id) : null;
      if (focus?.itemDate && Object.hasOwn(AUTOFILL_FIELDS, focus.field)) {
        const index = appState.items.findIndex(item => dateValue(item) === focus.itemDate);
        input = document.querySelector(`[data-inline-field="${focus.field}"][data-item-index="${index}"]`);
      }
      if (input && !input.hidden && input.getClientRects().length) {
        input.focus({ preventScroll: true });
        if (Number.isInteger(focus.start) && Number.isInteger(focus.end) && ['text', 'search', 'url', 'textarea'].includes(input.type)) input.setSelectionRange(focus.start, focus.end);
        closeAutofill();
      }
      if (Number.isFinite(ui.scroll)) window.scrollTo(0, Math.max(0, ui.scroll));
      if (Number.isFinite(ui.tableScroll)) $('wrapper-table-view').scrollLeft = Math.max(0, ui.tableScroll);
    });
  } finally { sessionRestoring = false; }
}
function setupLastSession() {
  const affectsSession = input => input instanceof Element && (input.matches('[data-inline-field], [data-rencana-preset], #input-search, #select-filter-day') || input.closest('#form-edit-item, #form-pegawai-settings, #form-schedule-settings'));
  let inputTimer;
  const deferSession = () => { clearTimeout(inputTimer); inputTimer = setTimeout(saveLastSession, 180); };
  document.addEventListener('input', event => { if (affectsSession(event.target)) deferSession(); });
  document.addEventListener('change', event => { if (affectsSession(event.target)) saveLastSession(); });
  document.addEventListener('focusin', event => { if (affectsSession(event.target)) deferSession(); });
  document.addEventListener('click', event => {
    if (event.target.closest('[role="tab"], #btn-view-table, #btn-view-cards, #btn-back-to-schedule, #btn-profile-shortcut, #btn-period-shortcut, #btn-clear-filters')) saveLastSession();
  });
  $('modal-edit-dialog').addEventListener('close', saveLastSession);
  window.addEventListener('pagehide', saveLastSession);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') saveLastSession(); });
  document.addEventListener('scroll', () => { clearTimeout(sessionScrollTimer); sessionScrollTimer = setTimeout(saveLastSession, 120); }, true);
}
