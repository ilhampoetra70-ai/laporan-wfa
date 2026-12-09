/* Local suggestions for multiline report fields; no network or UI dependency. */
const AUTOFILL_KEY = 'wfa_autofill_v1';
const AUTOFILL_FIELDS = { rencana_kerja: 'Rencana hasil kerja', rincian_kerja: 'Rincian kerja harian', output: 'Output kinerja' };
let autofillState = { version: 1, enabled: true, learn: true, items: [], blocked: [] };
let autofillEditingId = null;
let autofillFormSnapshot = '["rencana_kerja",""]';
let autofillTarget = null;
let autofillMatches = [];
let autofillActive = -1;
const autofillInitialValues = new WeakMap();

function autofillKey(field, text) { return field + ':' + text.trim().replace(/\s+/g, ' ').toLocaleLowerCase('id-ID'); }
function initAutofill() {
  const saved = diskLoading && startupSettings?.revision ? startupSettings.autofill : readStorage(AUTOFILL_KEY, null);
  if (saved?.version === 1 && Array.isArray(saved.items) && Array.isArray(saved.blocked)) {
    autofillState = { version: 1, enabled: saved.enabled !== false, learn: saved.learn !== false, items: saved.items.filter(item => item && typeof item.id === 'string' && Object.hasOwn(AUTOFILL_FIELDS, item.field) && typeof item.text === 'string').map(item => ({ ...item, enabled: item.enabled !== false })), blocked: saved.blocked.filter(key => typeof key === 'string') };
    return;
  }
  const items = [], seen = new Set();
  const add = (field, text) => {
    if (typeof text !== 'string' || text.trim().length < 3) return;
    const key = autofillKey(field, text);
    if (seen.has(key)) return;
    seen.add(key); items.push({ id: crypto.randomUUID(), field, text: text.trim(), enabled: true, source: 'preset' });
  };
  appState.items.forEach(item => Object.keys(AUTOFILL_FIELDS).forEach(field => add(field, item.templates?.[field] || item[field])));
  appState.rencanaPresets.forEach(preset => add('rencana_kerja', preset.text));
  [...DEFAULT_PRESETS, ...appState.customPresets].forEach(preset => { add('rincian_kerja', preset.rincian); add('output', preset.output); });
  autofillState = { version: 1, enabled: true, learn: true, items, blocked: [] };
  if (!store(AUTOFILL_KEY, autofillState)) showToast('Daftar saran belum tersimpan. Periksa penyimpanan browser.', 'error');
}
function saveAutofillState(next) {
  if (!store(AUTOFILL_KEY, next)) { showToast('Pengaturan saran belum tersimpan. Penyimpanan browser tidak tersedia.', 'error'); return false; }
  autofillState = next;
  return true;
}
function rememberAutofill(field, text) {
  if (!autofillState.learn || !Object.hasOwn(AUTOFILL_FIELDS, field) || text.trim().length < 3) return;
  const key = autofillKey(field, text);
  if (autofillState.blocked.includes(key) || autofillState.items.some(item => autofillKey(item.field, item.text) === key)) return;
  // Keep automatic history bounded; existing entries are never silently evicted.
  if (autofillState.items.length >= 300) return;
  saveAutofillState({ ...autofillState, items: [...autofillState.items, { id: crypto.randomUUID(), field, text: text.trim(), enabled: true, source: 'history' }] });
}
function autofillField(input) {
  if (!(input instanceof HTMLTextAreaElement)) return null;
  if (input.matches('[data-inline-field]')) return input.dataset.inlineField;
  return { 'edit-rencana': 'rencana_kerja', 'edit-rincian': 'rincian_kerja', 'edit-output': 'output' }[input.id] || null;
}
function resolveAutofillText(text, input) {
  const item = input.matches('[data-inline-field]') ? appState.items[Number(input.dataset.itemIndex)] : null;
  const date = item ? new Date(item.tahun, item.bulan - 1, item.tanggal, 12) : new Date($('edit-date').value + 'T12:00:00');
  if (Number.isNaN(date.getTime())) return text;
  const longDate = `${String(date.getDate()).padStart(2, '0')} ${NAMA_BULAN[date.getMonth() + 1]} ${date.getFullYear()}`;
  return text.replace(/\{hari\}/g, dayName(date)).replace(/\{tanggal\}/g, longDate);
}
function getAutofillMatches(input) {
  const field = autofillField(input), query = input.value.trim().toLocaleLowerCase('id-ID');
  if (!autofillState.enabled || !field || (query && query.length < 2)) return [];
  const seen = new Set();
  return [...autofillState.items].reverse().filter(item => item.enabled && item.field === field).map(item => ({ ...item, resolved: resolveAutofillText(item.text, input) })).filter(item => {
    const normalized = item.resolved.toLocaleLowerCase('id-ID');
    if (seen.has(normalized) || normalized.trim() === query || !normalized.includes(query)) return false;
    seen.add(normalized); return true;
  }).sort((a, b) => Number(b.resolved.toLocaleLowerCase('id-ID').startsWith(query)) - Number(a.resolved.toLocaleLowerCase('id-ID').startsWith(query))).slice(0, 5);
}
const AUTOFILL_SUPPORTS_ANCHOR = typeof CSS !== 'undefined' && typeof CSS.supports === 'function' && CSS.supports('position-area: block-end') && CSS.supports('anchor-name: --a');

function closeAutofill() {
  const popup = $('autofill-popup');
  if (popup?.matches(':popover-open')) popup.hidePopover();
  if (autofillTarget) {
    autofillTarget.classList.remove('autofill-anchor-target');
    autofillTarget.setAttribute('aria-expanded', 'false');
    autofillTarget.removeAttribute('aria-activedescendant');
  }
  autofillTarget = null; autofillMatches = []; autofillActive = -1;
}
function placeAutofill() {
  const popup = $('autofill-popup');
  if (!autofillTarget?.isConnected || autofillTarget.hidden) { closeAutofill(); return; }
  const rect = autofillTarget.getBoundingClientRect();
  if (rect.bottom < 0 || rect.top > innerHeight || rect.right < 0 || rect.left > innerWidth) { closeAutofill(); return; }
  if (AUTOFILL_SUPPORTS_ANCHOR) {
    popup.style.width = '';
    popup.style.left = '';
    popup.style.top = '';
    popup.style.maxHeight = '';
    return;
  }
  const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
  const vw = innerWidth / zoom, vh = innerHeight / zoom;
  const left = rect.left / zoom, top = rect.top / zoom, bottom = rect.bottom / zoom, rectWidth = rect.width / zoom;
  const width = Math.min(Math.max(rectWidth, 300), 460, vw - 24);
  popup.style.width = `${width}px`;
  popup.style.left = `${Math.max(12, Math.min(left, vw - width - 12))}px`;
  const below = vh - bottom - 18, above = top - 18;
  const openBelow = below >= 220 || below >= above;
  popup.style.maxHeight = `${Math.max(100, Math.min(320, openBelow ? below : above))}px`;
  popup.style.top = `${openBelow ? bottom + 6 : Math.max(12, top - popup.offsetHeight - 6)}px`;
}
function showAutofill(input) {
  const matches = getAutofillMatches(input);
  if (!matches.length || input.hidden) { closeAutofill(); return; }
  const popup = $('autofill-popup');
  if (autofillTarget && autofillTarget !== input) closeAutofill();
  autofillTarget = input; autofillMatches = matches; autofillActive = -1;
  input.classList.add('autofill-anchor-target');
  input.setAttribute('role', 'combobox'); input.setAttribute('aria-autocomplete', 'list'); input.setAttribute('aria-haspopup', 'listbox'); input.setAttribute('aria-controls', 'autofill-options'); input.setAttribute('aria-expanded', 'true'); input.removeAttribute('aria-activedescendant');
  $('autofill-options').innerHTML = matches.map((item, index) => `<div class="autofill-option-row"><button type="button" class="autofill-choice" role="option" aria-selected="false" tabindex="-1" id="autofill-option-${index}" data-autofill-choice="${index}">${escapeHtml(item.resolved)}</button><button type="button" class="autofill-delete" tabindex="-1" data-autofill-delete="${index}" aria-label="Hapus saran ${escapeHtml(item.resolved)}" title="Hapus saran (Shift+Delete saat dipilih)">${icon('trash')}</button></div>`).join('');
  $('autofill-popup-label').textContent = `Saran ${AUTOFILL_FIELDS[autofillField(input)].toLocaleLowerCase('id-ID')}`;
  const host = input.closest('dialog') || document.body;
  if (popup.parentElement !== host) { if (popup.matches(':popover-open')) popup.hidePopover(); host.append(popup); }
  if (!popup.matches(':popover-open')) popup.showPopover();
  placeAutofill();
}
function chooseAutofill(index) {
  const input = autofillTarget, item = autofillMatches[index];
  if (!input || !item) return;
  input.value = item.resolved;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  rememberFieldTemplate(input, item.text);
  autofillInitialValues.set(input, input.value);
  closeAutofill(); input.focus(); input.setSelectionRange(input.value.length, input.value.length);
}
function deleteAutofillSuggestion(index) {
  const input = autofillTarget, item = autofillMatches[index];
  if (input && item && deleteAutofillEntry(item.id)) showAutofill(input);
}
function setupAutofill() {
  document.body.insertAdjacentHTML('beforeend', '<div id="autofill-popup" class="autofill-popup" popover="manual"><div class="autofill-popup-heading" id="autofill-popup-label"></div><div role="listbox" id="autofill-options" aria-label="Saran isian"></div><div class="autofill-popup-footer"><span>↑↓ pilih · Enter isi · Esc tutup</span><button type="button" id="btn-manage-autofill-popup">Kelola saran</button></div></div>');
  const popup = $('autofill-popup');
  popup.addEventListener('pointerdown', event => { if (event.target.closest('button')) event.preventDefault(); });
  popup.addEventListener('click', event => {
    const remove = event.target.closest('[data-autofill-delete]');
    if (remove) { deleteAutofillSuggestion(Number(remove.dataset.autofillDelete)); return; }
    const option = event.target.closest('[data-autofill-choice]');
    if (option) chooseAutofill(Number(option.dataset.autofillChoice));
  });
  $('btn-manage-autofill-popup').addEventListener('click', () => { closeAutofill(); openPresetModal('autofill'); });
  document.addEventListener('focusin', event => {
    if (!autofillField(event.target)) return;
    autofillInitialValues.set(event.target, event.target.value); showAutofill(event.target);
  });
  document.addEventListener('input', event => { if (autofillField(event.target)) showAutofill(event.target); });
  document.addEventListener('focusout', event => {
    const input = event.target, field = autofillField(input);
    if (!field) return;
    if (input.matches('[data-inline-field]') && autofillInitialValues.get(input) !== input.value) rememberAutofill(field, appState.items[Number(input.dataset.itemIndex)]?.templates?.[field] || input.value);
    closeAutofill();
  });
  document.addEventListener('keydown', event => {
    if (!autofillTarget || event.target !== autofillTarget || !$('autofill-popup').matches(':popover-open')) return;
    if (event.isComposing) return;
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); closeAutofill(); }
    else if (event.key === 'Tab') closeAutofill();
    else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      autofillActive = (autofillActive + (event.key === 'ArrowDown' ? 1 : autofillActive < 0 ? 0 : -1) + autofillMatches.length) % autofillMatches.length;
      if (event.key === 'ArrowUp' && autofillActive < 0) autofillActive = autofillMatches.length - 1;
      document.querySelectorAll('#autofill-options [role="option"]').forEach((option, index) => option.setAttribute('aria-selected', String(index === autofillActive)));
      const option = $(`autofill-option-${autofillActive}`); autofillTarget.setAttribute('aria-activedescendant', option.id); option.scrollIntoView({ block: 'nearest' });
    } else if (event.key === 'Delete' && event.shiftKey && autofillActive >= 0) { event.preventDefault(); deleteAutofillSuggestion(autofillActive); }
    else if (event.key === 'Enter' && autofillActive >= 0) { event.preventDefault(); chooseAutofill(autofillActive); }
  }, true);
  window.addEventListener('resize', () => { if (autofillTarget) placeAutofill(); });
  document.addEventListener('scroll', () => { if (autofillTarget) placeAutofill(); }, true);
  $('autofill-enabled').addEventListener('change', event => { if (!saveAutofillState({ ...autofillState, enabled: event.target.checked })) event.target.checked = autofillState.enabled; closeAutofill(); });
  $('autofill-learn').addEventListener('change', event => { if (!saveAutofillState({ ...autofillState, learn: event.target.checked })) event.target.checked = autofillState.learn; });
  $('form-autofill').addEventListener('submit', event => { event.preventDefault(); saveAutofillEntry(); });
  $('btn-cancel-autofill-edit').addEventListener('click', resetAutofillForm);
  $('btn-finish-autofill').addEventListener('click', closePresetModal);
  $('autofill-filter').addEventListener('change', renderAutofillList);
  $('autofill-search').addEventListener('input', renderAutofillList);
  $('list-autofill').addEventListener('click', event => {
    const button = event.target.closest('[data-autofill-action]');
    if (button) { if (button.dataset.autofillAction === 'edit') editAutofillEntry(button.dataset.id); else deleteAutofillEntry(button.dataset.id); }
  });
  $('list-autofill').addEventListener('change', event => {
    if (!event.target.matches('[data-autofill-toggle]')) return;
    const id = event.target.dataset.id;
    if (!saveAutofillState({ ...autofillState, items: autofillState.items.map(item => item.id === id ? { ...item, enabled: event.target.checked } : item) })) event.target.checked = autofillState.items.find(item => item.id === id)?.enabled ?? false;
  });
}
function autofillFormValues() { return [$('autofill-field').value, $('autofill-text').value]; }
function autofillFormDirty() { return JSON.stringify(autofillFormValues()) !== autofillFormSnapshot; }
function resetAutofillForm() {
  autofillEditingId = null; $('form-autofill').reset();
  $('autofill-form-title').textContent = 'Tambah saran'; $('btn-save-autofill').textContent = 'Simpan saran'; $('btn-cancel-autofill-edit').hidden = true; $('autofill-error').hidden = true;
  autofillFormSnapshot = JSON.stringify(autofillFormValues());
}
function renderAutofillManager() { $('autofill-enabled').checked = autofillState.enabled; $('autofill-learn').checked = autofillState.learn; renderAutofillList(); }
function renderAutofillList() {
  const field = $('autofill-filter').value, query = $('autofill-search').value.trim().toLocaleLowerCase('id-ID');
  const items = autofillState.items.filter(item => (field === 'ALL' || item.field === field) && item.text.toLocaleLowerCase('id-ID').includes(query));
  $('autofill-count').textContent = `${items.length} dari ${autofillState.items.length} saran`;
  $('list-autofill').innerHTML = items.length ? items.map(item => `<div class="preset-item autofill-item"><div><span class="autofill-field-label">${AUTOFILL_FIELDS[item.field]}</span><p>${escapeHtml(item.text)}</p><label class="autofill-entry-toggle"><input type="checkbox" data-autofill-toggle data-id="${escapeHtml(item.id)}"${item.enabled ? ' checked' : ''}> Tampilkan saran ini</label></div><div class="preset-item-actions"><button type="button" class="btn btn-icon" data-autofill-action="edit" data-id="${escapeHtml(item.id)}" aria-label="Ubah saran ${escapeHtml(item.text.slice(0, 60))}">${icon('edit')}</button><button type="button" class="btn btn-icon" data-autofill-action="delete" data-id="${escapeHtml(item.id)}" aria-label="Hapus saran ${escapeHtml(item.text.slice(0, 60))}">${icon('trash')}</button></div></div>`).join('') : '<p class="form-help">Tidak ada saran pada pilihan ini. Tambahkan melalui formulir atau ubah filter.</p>';
}
function saveAutofillEntry() {
  const [field, raw] = autofillFormValues(), text = raw.trim(), key = autofillKey(field, text);
  if (!text || !Object.hasOwn(AUTOFILL_FIELDS, field)) { $('autofill-error').textContent = 'Pilih kolom dan isi teks saran.'; $('autofill-error').hidden = false; return; }
  if (autofillState.items.some(item => item.id !== autofillEditingId && autofillKey(item.field, item.text) === key)) { $('autofill-error').textContent = 'Saran yang sama sudah ada untuk kolom ini.'; $('autofill-error').hidden = false; return; }
  const old = autofillState.items.find(item => item.id === autofillEditingId);
  const entry = { id: autofillEditingId || crypto.randomUUID(), field, text, enabled: old?.enabled ?? true, source: 'manual' };
  const items = old ? autofillState.items.map(item => item.id === old.id ? entry : item) : [...autofillState.items, entry];
  const blocked = new Set(autofillState.blocked);
  if (old && autofillKey(old.field, old.text) !== key) blocked.add(autofillKey(old.field, old.text));
  blocked.delete(key);
  if (!saveAutofillState({ ...autofillState, items, blocked: [...blocked] })) return;
  resetAutofillForm(); renderAutofillList(); showToast('Saran isian disimpan.', 'success');
}
function editAutofillEntry(id) {
  if (autofillFormDirty() && !confirm('Abaikan perubahan formulir dan edit saran yang dipilih?')) return;
  const item = autofillState.items.find(entry => entry.id === id);
  if (!item) return;
  autofillEditingId = id; $('autofill-field').value = item.field; $('autofill-text').value = item.text;
  $('autofill-form-title').textContent = 'Ubah saran'; $('btn-save-autofill').textContent = 'Simpan perubahan'; $('btn-cancel-autofill-edit').hidden = false; $('autofill-error').hidden = true;
  autofillFormSnapshot = JSON.stringify(autofillFormValues()); $('autofill-text').focus();
}
function deleteAutofillEntry(id) {
  const item = autofillState.items.find(entry => entry.id === id);
  if (!item || !confirm('Hapus saran ini? Isi kegiatan tetap disimpan. Teks yang dihapus tidak dipelajari ulang secara otomatis.')) return false;
  const blocked = [...new Set([...autofillState.blocked, autofillKey(item.field, item.text)])];
  if (!saveAutofillState({ ...autofillState, items: autofillState.items.filter(entry => entry.id !== id), blocked })) return false;
  if (autofillEditingId === id) resetAutofillForm();
  renderAutofillList(); showToast('Saran dihapus.', 'info');
  return true;
}
