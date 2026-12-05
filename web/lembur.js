/* Dokumen Lembur workspace: practical WFA-style inline tables, cards, and native dialogs. */
const LEMBUR_MODULE_KEY = 'wfa_active_module';
const LEMBUR_PERIOD_KEY = 'wfa_lembur_active_period';
const LEMBUR_LAP_VIEW_KEY = 'wfa_lembur_lap_view_v1';
const LEMBUR_DH_VIEW_KEY = 'wfa_lembur_dh_view_v1';
const APP_ZOOM_KEY = 'wfa_ui_zoom_v1';
const LEMBUR_SCOPE_KEY = 'wfa_lembur_metric_scope_v1';
const LEMBUR_DEFAULT_PENUTUP = 'Demikian laporan kegiatan lembur ini sebagai bagian dari pertanggungjawaban untuk diketahui.';
const LEMBUR_DEFAULT_RULES = {
  version: 1,
  golongan: 'III',
  calc_target: 'pelaksana',
  apply_pph: true,
  holiday_multiplier: 2.0,
  min_hours_for_overtime: 1.0,
  min_hours_for_meal: 2.0,
  min_hours_for_double_meal: 8.0,
  max_hours_workday: 3.0,
  max_hours_holiday: 8.0,
  max_hours_week: 14.0,
  max_hours_month: 40.0,
  max_hours_year: 480.0,
  rates: {
    I: { hourly: 18000, meal: 35000, pph_percent: 0 },
    II: { hourly: 24000, meal: 35000, pph_percent: 0 },
    III: { hourly: 30000, meal: 37000, pph_percent: 5 },
    IV: { hourly: 36000, meal: 41000, pph_percent: 15 },
  },
};

const lemburState = {
  ready: false,
  loading: false,
  year: 2026,
  month: 11,
  revision: 0,
  header: {},
  pegawai_lembur: [],
  daftar_hadir: [],
  laporan: [],
  savedPeriods: [],
  yearDocs: [],
  rules: structuredClone(LEMBUR_DEFAULT_RULES),
  rulesLoaded: false,
  metricScope: 'month',
  appZoom: 100,
  lastDocModule: 'wfa',
  currentTab: 'laporan',
  lapViewMode: 'table',
  hadirViewMode: 'table',
  lapSearch: '',
  hadirSearch: '',
  hadirDateFilter: 'ALL',
  dirty: false,
  conflict: false,
  error: '',
  generation: 0,
  savePromise: null,
  saveTimer: null,
  exportBusy: false,
};

let lemburEditingLapIndex = null;
let lemburPhotoLapIndex = null;
let lemburPhotoEntries = [];
let lemburPhotoBusy = false;
let lemburEditingDh = null; // { dhIdx, entryIdx }

function lemburPeriodKey(year = lemburState.year, month = lemburState.month) {
  return `${year}-${String(month).padStart(2, '0')}`;
}

function lemburFormatTanggalId(iso) {
  if (!iso || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso || '';
  const [y, m, d] = iso.split('-').map(Number);
  return `${String(d).padStart(2, '0')} ${NAMA_BULAN[m] || ''} ${y}`.trim();
}

function lemburUid(prefix) {
  return `${prefix}-${Math.random().toString(36).slice(2, 10)}`;
}

function lemburPayload() {
  return {
    version: 1,
    year: lemburState.year,
    month: lemburState.month,
    header: structuredClone(lemburState.header),
    pegawai_lembur: structuredClone(lemburState.pegawai_lembur),
    daftar_hadir: structuredClone(lemburState.daftar_hadir),
    laporan: structuredClone(lemburState.laporan),
  };
}

function setLemburStatus(message, isError = false) {
  const el = $('lembur-draft-status');
  if (!el) return;
  el.classList.toggle('error', isError);
  el.innerHTML = `<span class="status-dot"></span>${escapeHtml(message)}`;
  const errBox = $('lembur-disk-error');
  if (errBox) {
    errBox.hidden = !lemburState.conflict && !isError;
    if ($('lembur-disk-error-detail')) $('lembur-disk-error-detail').textContent = message;
  }
}

function refreshLemburStatus() {
  if (!lemburState.ready) return;
  if (lemburState.error) return setLemburStatus(lemburState.error, true);
  if (lemburState.dirty || lemburState.savePromise) return setLemburStatus('Menyimpan dokumen lembur ke berkas lokal…');
  setLemburStatus(`Tersimpan di laptop ini · revisi ${lemburState.revision}`);
}

function queueLemburSave() {
  if (!lemburState.ready || lemburState.loading) return;
  lemburState.dirty = true;
  lemburState.generation++;
  clearTimeout(lemburState.saveTimer);
  lemburState.saveTimer = setTimeout(flushLembur, 500);
  refreshLemburStatus();
}

async function flushLembur() {
  clearTimeout(lemburState.saveTimer);
  if (!lemburState.ready || lemburState.loading) return true;
  if (lemburState.conflict) return false;
  if (lemburState.savePromise) return lemburState.savePromise;
  lemburState.savePromise = (async () => {
    while (lemburState.dirty && !lemburState.conflict) {
      const gen = lemburState.generation;
      const key = lemburPeriodKey();
      const saved = await fetchJSON(`/api/lembur/workspaces/${key}`, {
        ...postOptions({ ...lemburPayload(), revision: lemburState.revision }),
        method: 'PUT',
      });
      lemburState.revision = saved.revision;
      if (gen === lemburState.generation) lemburState.dirty = false;
      lemburState.error = '';
    }
    await refreshLemburPeriodSelector();
    return !lemburState.dirty;
  })().catch(error => {
    lemburState.dirty = true;
    lemburState.conflict = error.status === 409;
    lemburState.error = error.message;
    if (lemburState.conflict) showToast(error.message, 'error', 15000);
    return false;
  }).finally(() => {
    lemburState.savePromise = null;
    refreshLemburStatus();
  });
  refreshLemburStatus();
  return lemburState.savePromise;
}

function switchModule(name) {
  const target = ['wfa', 'lembur', 'settings'].includes(name) ? name : 'wfa';
  if (typeof diskDirty !== 'undefined' && diskDirty && typeof flushWorkspace === 'function') flushWorkspace();
  if (lemburState.ready && lemburState.dirty) flushLembur();
  if (target === 'wfa' || target === 'lembur') lemburState.lastDocModule = target;
  ['wfa', 'lembur', 'settings'].forEach(mod => {
    const active = mod === target;
    const panel = $(`module-${mod}`);
    const btn = $(`btn-module-${mod}`);
    if (panel) panel.hidden = !active;
    if (btn) {
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
    }
  });
  store(LEMBUR_MODULE_KEY, target);
  if (target === 'lembur' && !lemburState.ready && !lemburState.loading) {
    initLembur();
  }
  if (target === 'settings') {
    (lemburState.rulesLoaded ? Promise.resolve() : loadLemburRules()).then(() => populateLemburRulesForm());
  }
}

function switchLemburTab(name) {
  lemburState.currentTab = name;
  ['laporan', 'hadir', 'spkl', 'settings'].forEach(tab => {
    const active = tab === name;
    $(`lembur-btn-${tab}`).classList.toggle('active', active);
    $(`lembur-btn-${tab}`).setAttribute('aria-selected', String(active));
    $(`lembur-btn-${tab}`).tabIndex = active ? 0 : -1;
    $(`lembur-tab-${tab}`).hidden = !active;
  });
}

function setLemburLapViewMode(mode, save = true) {
  lemburState.lapViewMode = mode;
  $('lembur-laporan-table-wrap').style.display = mode === 'table' ? 'block' : 'none';
  $('lembur-laporan-cards').style.display = mode === 'cards' ? 'grid' : 'none';
  $('lembur-lap-mode-help').textContent = mode === 'table'
    ? 'Edit maksud dan proses langsung di tabel. Klik Edit untuk tanggal & penutup, atau ikon gambar untuk foto dokumentasi.'
    : 'Gunakan tombol Edit untuk mengisi laporan pada kartu.';
  [['table', 'btn-lembur-lap-table'], ['cards', 'btn-lembur-lap-cards']].forEach(([v, id]) => {
    $(id).classList.toggle('active', mode === v);
    $(id).setAttribute('aria-pressed', String(mode === v));
  });
  if (save) store(LEMBUR_LAP_VIEW_KEY, mode);
}

function setLemburHadirViewMode(mode, save = true) {
  lemburState.hadirViewMode = mode;
  $('lembur-hadir-table-wrap').style.display = mode === 'table' ? 'block' : 'none';
  $('lembur-hadir-cards').style.display = mode === 'cards' ? 'grid' : 'none';
  $('lembur-hadir-mode-help').textContent = mode === 'table'
    ? 'Edit nama, jam mulai–selesai, dan uraian langsung di tabel. Setiap tanggal dicetak pada lembar terpisah.'
    : 'Kelola daftar hadir lembur per tanggal melalui kartu.';
  [['table', 'btn-lembur-hadir-table'], ['cards', 'btn-lembur-hadir-cards']].forEach(([v, id]) => {
    $(id).classList.toggle('active', mode === v);
    $(id).setAttribute('aria-pressed', String(mode === v));
  });
  if (save) store(LEMBUR_DH_VIEW_KEY, mode);
}

function resetLemburFilters() {
  lemburState.lapSearch = '';
  lemburState.hadirSearch = '';
  lemburState.hadirDateFilter = 'ALL';
  if ($('lembur-laporan-search')) $('lembur-laporan-search').value = '';
  if ($('lembur-hadir-search')) $('lembur-hadir-search').value = '';
  if ($('lembur-hadir-date-filter')) $('lembur-hadir-date-filter').value = 'ALL';
}

function applyLemburData(data) {
  lemburState.year = data.year;
  lemburState.month = data.month;
  lemburState.revision = data.revision || 0;
  lemburState.header = data.header || {};
  lemburState.pegawai_lembur = data.pegawai_lembur || [];
  lemburState.daftar_hadir = data.daftar_hadir || [];
  lemburState.laporan = data.laporan || [];
  lemburState.dirty = false;
  lemburState.conflict = false;
  lemburState.error = '';
  resetLemburFilters();
  store(LEMBUR_PERIOD_KEY, lemburPeriodKey());
  renderLemburAll();
  lemburState.ready = true;
}

async function refreshLemburPeriodSelector() {
  try {
    const res = await fetchJSON('/api/lembur/workspaces');
    const select = $('lembur-saved-period');
    const items = res.items || [];
    lemburState.savedPeriods = items;
    if (!select) return items;
    const options = items.map(entry => {
      const [y, m] = entry.period.split('-').map(Number);
      const label = `${NAMA_BULAN[m] || m} ${y} · ${entry.laporan_count} lap · ${entry.hadir_count} hadir`;
      return `<option value="${escapeHtml(entry.period)}">${escapeHtml(label)}</option>`;
    });
    const activeKey = lemburPeriodKey();
    if (lemburState.ready && !items.some(i => i.period === activeKey)) {
      const draftLabel = `${NAMA_BULAN[lemburState.month] || lemburState.month} ${lemburState.year} (draf belum tersimpan)`;
      options.unshift(`<option value="${escapeHtml(activeKey)}">${escapeHtml(draftLabel)}</option>`);
    }
    if (!options.length) {
      select.innerHTML = '<option value="">Belum ada periode tersimpan</option>';
      return items;
    }
    select.innerHTML = options.join('');
    if (lemburState.ready) {
      select.value = activeKey;
    }
    return items;
  } catch {
    return lemburState.savedPeriods || [];
  }
}

async function initLembur(year = null, month = null, opts = {}) {
  lemburState.loading = true;
  setLemburStatus('Memuat dokumen lembur…');
  try {
    if (!lemburState.rulesLoaded) await loadLemburRules();
    const savedList = await refreshLemburPeriodSelector();
    let data = null;
    if (year && month) {
      const key = lemburPeriodKey(year, month);
      try {
        data = await fetchJSON(`/api/lembur/workspaces/${key}`);
      } catch (err) {
        if (err.status !== 404) throw err;
        data = await fetchJSON(`/api/lembur/default?year=${year}&month=${month}`);
      }
    } else {
      const storedPeriod = readStorage(LEMBUR_PERIOD_KEY, '');
      const target = savedList.find(i => i.period === storedPeriod) || savedList[0];
      if (target) {
        data = await fetchJSON(`/api/lembur/workspaces/${target.period}`);
      } else {
        const y = appState.year || new Date().getFullYear();
        const m = appState.month || (new Date().getMonth() + 1);
        data = await fetchJSON(`/api/lembur/default?year=${y}&month=${m}`);
      }
    }
    applyLemburData(data);
    refreshLemburStatus();
    await Promise.all([
      refreshLemburPeriodSelector(),
      loadLemburYearSummary(lemburState.year),
    ]);
    renderLemburMetrics();
    if (opts.toast) showToast(opts.toast, 'success');
  } catch (error) {
    lemburState.error = error.message;
    setLemburStatus(error.message, true);
    showToast(`Gagal memuat dokumen lembur: ${error.message}`, 'error');
  } finally {
    lemburState.loading = false;
  }
}

async function switchLemburPeriod(year, month) {
  if (lemburState.loading) return;
  if (lemburPeriodKey(year, month) === lemburPeriodKey()) return;
  const ok = await flushLembur();
  if (!ok) {
    if ($('lembur-saved-period')) $('lembur-saved-period').value = lemburPeriodKey();
    return;
  }
  await initLembur(year, month, { toast: `Periode ${NAMA_BULAN[month] || month} ${year} dibuka.` });
}

function suggestNextLemburPeriod() {
  let y = lemburState.year || new Date().getFullYear();
  let m = lemburState.month || (new Date().getMonth() + 1);
  const existing = new Set((lemburState.savedPeriods || []).map(i => i.period));
  for (let step = 1; step <= 24; step++) {
    m++;
    if (m > 12) { m = 1; y++; }
    if (y > 2035) break;
    if (!existing.has(lemburPeriodKey(y, m))) return { year: y, month: m };
  }
  let nextM = (lemburState.month || 1) + 1;
  let nextY = lemburState.year || new Date().getFullYear();
  if (nextM > 12) { nextM = 1; nextY = Math.min(2035, nextY + 1); }
  return { year: nextY, month: nextM };
}

function updateLemburCreateModalState() {
  const m = Number($('lembur-create-month').value);
  const y = Number($('lembur-create-year').value);
  const statusEl = $('lembur-create-status');
  const copyWrap = $('lembur-create-copy-wrap');
  const submitBtn = $('btn-lembur-create-submit');
  const errEl = $('lembur-create-error');
  if (errEl) errEl.hidden = true;
  if (!Number.isInteger(y) || y < 2024 || y > 2035 || !Number.isInteger(m) || m < 1 || m > 12) {
    statusEl.classList.remove('exists');
    statusEl.textContent = 'Pilih bulan dan tahun antara 2024 hingga 2035.';
    copyWrap.hidden = false;
    submitBtn.innerHTML = `${icon('plus')} Buat periode`;
    return;
  }
  const key = lemburPeriodKey(y, m);
  const label = `${NAMA_BULAN[m]} ${y}`;
  const exists = (lemburState.savedPeriods || []).some(i => i.period === key);
  if (exists) {
    statusEl.classList.add('exists');
    statusEl.textContent = `Periode ${label} sudah tersimpan. Tombol di bawah akan membuka data yang sudah ada tanpa menimpanya.`;
    copyWrap.hidden = true;
    submitBtn.innerHTML = `${icon('folder')} Buka periode ini`;
  } else {
    statusEl.classList.remove('exists');
    statusEl.textContent = `Periode ${label} belum ada dan akan langsung disimpan sebagai berkas baru.`;
    copyWrap.hidden = false;
    submitBtn.innerHTML = `${icon('plus')} Buat periode`;
  }
}

async function openLemburPeriodDialog() {
  try {
    await refreshLemburPeriodSelector();
  } catch {}
  const next = suggestNextLemburPeriod();
  $('lembur-create-month').value = String(next.month);
  $('lembur-create-year').value = String(next.year);
  $('lembur-create-copy-settings').checked = true;
  $('lembur-create-error').hidden = true;
  updateLemburCreateModalState();
  openDialog('modal-lembur-period');
}

function adaptSpklNumberForPeriod(prevNomor, year, month, fallbackNomor) {
  const raw = String(prevNomor || '').trim();
  if (!raw) return fallbackNomor;
  const suffix = `/${String(month).padStart(2, '0')}/${year}`;
  if (/\/\d{2}\/\d{4}$/.test(raw)) {
    return raw.replace(/\/\d{2}\/\d{4}$/, suffix);
  }
  return raw;
}

async function submitLemburCreatePeriod() {
  const m = Number($('lembur-create-month').value);
  const y = Number($('lembur-create-year').value);
  const errEl = $('lembur-create-error');
  errEl.hidden = true;
  if (!Number.isInteger(m) || m < 1 || m > 12 || !Number.isInteger(y) || y < 2024 || y > 2035) {
    errEl.textContent = 'Pilih bulan yang valid dan tahun antara 2024 hingga 2035.';
    errEl.hidden = false;
    return;
  }

  const submitBtn = $('btn-lembur-create-submit');
  const prevLabel = submitBtn.innerHTML;
  submitBtn.disabled = true;
  try {
    const flushed = await flushLembur();
    if (!flushed) {
      errEl.textContent = lemburState.error || 'Simpan perubahan periode aktif terlebih dahulu.';
      errEl.hidden = false;
      return;
    }

    const savedList = await refreshLemburPeriodSelector();
    const key = lemburPeriodKey(y, m);
    const label = `${NAMA_BULAN[m]} ${y}`;
    if (savedList.some(i => i.period === key)) {
      $('modal-lembur-period').close();
      await initLembur(y, m, { toast: `Periode ${label} dibuka.` });
      return;
    }

    const starter = await fetchJSON(`/api/lembur/default?year=${y}&month=${m}`);
    if ($('lembur-create-copy-settings').checked && lemburState.ready) {
      const staticKeys = [
        'instansi_header', 'instansi_lengkap', 'satuan_kerja', 'kota_ttd',
        'unit_ttd_baris1', 'unit_ttd_baris2', 'jabatan_atasan', 'nama_atasan',
        'status_atasan', 'nip_atasan', 'paraf_atasan_id', 'nama_pelaksana', 'ttd_pelaksana_id',
        'header_logo_id', 'show_header_logo', 'header_logo_align', 'header_logo_size',
      ];
      staticKeys.forEach(field => {
        if (lemburState.header[field] !== undefined) {
          starter.header[field] = lemburState.header[field];
        }
      });
      starter.header.nomor_spkl = adaptSpklNumberForPeriod(
        lemburState.header.nomor_spkl,
        y,
        m,
        starter.header.nomor_spkl,
      );

      if (lemburState.pegawai_lembur.length) {
        const lastDay = new Date(y, m, 0).getDate();
        const rangeStr = `01 s.d ${String(lastDay).padStart(2, '0')}`;
        starter.pegawai_lembur = lemburState.pegawai_lembur.map(emp => ({
          id: lemburUid('peg'),
          nama: emp.nama || '',
          status_pegawai: emp.status_pegawai === 'PPPK' ? 'PPPK' : 'PNS',
          nip: emp.nip || '',
          tanggal_penugasan: rangeStr,
          uraian_spkl: emp.uraian_spkl || '',
        }));
        if (starter.daftar_hadir.length) {
          starter.daftar_hadir[0].entries = starter.pegawai_lembur.map(emp => ({
            nama: emp.nama || '',
            status_pegawai: emp.status_pegawai === 'PPPK' ? 'PPPK' : 'PNS',
            nip: emp.nip || '',
            mulai: '17:00',
            selesai: '20:00',
            uraian_kegiatan: '',
          }));
        }
      }
      if (starter.laporan.length) {
        starter.laporan[0].nama_pelaksana = starter.header.nama_pelaksana || '';
      }
    }

    const saved = await fetchJSON(`/api/lembur/workspaces/${key}`, {
      ...postOptions({ ...starter, revision: 0 }),
      method: 'PUT',
    });
    applyLemburData(saved);
    refreshLemburStatus();
    await Promise.all([
      refreshLemburPeriodSelector(),
      loadLemburYearSummary(lemburState.year),
    ]);
    renderLemburMetrics();
    $('modal-lembur-period').close();
    showToast(`Periode ${label} berhasil dibuat.`, 'success');
  } catch (error) {
    errEl.textContent = error.message || 'Gagal membuat periode lembur baru.';
    errEl.hidden = false;
  } finally {
    submitBtn.disabled = false;
    updateLemburCreateModalState();
    if (!submitBtn.innerHTML) submitBtn.innerHTML = prevLabel;
  }
}

function updateLemburStats() {
  const monthName = NAMA_BULAN[lemburState.month] || '';
  const totalPhotos = lemburState.laporan.reduce((acc, item) => acc + (item.documentation?.length || 0), 0);
  const completeLap = lemburState.laporan.filter(item => (item.maksud_tujuan || '').trim() && (item.proses_kegiatan || '').trim()).length;
  $('lembur-stat-period').textContent = `${monthName} ${lemburState.year}`;
  $('lembur-stat-spkl-no').textContent = lemburState.header.nomor_spkl || 'Nomor SPKL belum diisi';
  $('lembur-stat-hadir').textContent = String(lemburState.daftar_hadir.length);
  $('lembur-stat-laporan').textContent = String(lemburState.laporan.length);
  $('lembur-stat-photos').textContent = `${totalPhotos} foto dokumentasi`;
  $('lembur-stat-pegawai').textContent = lemburState.header.nama_pelaksana || lemburState.pegawai_lembur[0]?.nama || 'Belum diisi';
  $('lembur-stat-atasan').textContent = `${lemburState.pegawai_lembur.length} pegawai SPKL · Pengesah: ${lemburState.header.nama_atasan || '—'}`;
  $('lembur-badge-laporan').textContent = String(lemburState.laporan.length);
  $('lembur-badge-hadir').textContent = String(lemburState.daftar_hadir.length);
  if ($('lembur-badge-spkl')) {
    $('lembur-badge-spkl').textContent = String(lemburState.pegawai_lembur.length);
  }
  if ($('lembur-spkl-footer-summary')) {
    $('lembur-spkl-footer-summary').textContent = `${lemburState.pegawai_lembur.length} pegawai diperintahkan`;
  }
  if ($('lembur-completeness-status')) {
    $('lembur-completeness-status').textContent = `${completeLap} dari ${lemburState.laporan.length} laporan terisi lengkap`;
  }
  if ($('lembur-footer-summary')) {
    const totalEntries = lemburState.daftar_hadir.reduce((sum, dh) => sum + (dh.entries?.length || 0), 0);
    $('lembur-footer-summary').textContent = `${lemburState.daftar_hadir.length} tanggal · ${totalEntries} baris hadir`;
  }
  renderLemburMetrics();
}

function applyAppZoom(percent, save = true) {
  const num = Math.round(Number(percent) / 10) * 10;
  const clamped = Number.isFinite(num) ? Math.min(130, Math.max(80, num)) : 100;
  lemburState.appZoom = clamped;
  document.documentElement.style.zoom = clamped === 100 ? '' : `${clamped}%`;
  if ($('btn-zoom-reset')) {
    $('btn-zoom-reset').textContent = `${clamped}%`;
    $('btn-zoom-reset').setAttribute('aria-pressed', String(clamped !== 100));
  }
  if ($('btn-zoom-out')) $('btn-zoom-out').disabled = clamped <= 80;
  if ($('btn-zoom-in')) $('btn-zoom-in').disabled = clamped >= 130;
  if (save) store(APP_ZOOM_KEY, String(clamped));
}

async function loadLemburRules() {
  try {
    const rules = await fetchJSON('/api/lembur/rules');
    lemburState.rules = rules;
    lemburState.rulesLoaded = true;
  } catch {
    lemburState.rules = lemburState.rules || structuredClone(LEMBUR_DEFAULT_RULES);
  }
  if ($('rule-max-workday')) populateLemburRulesForm(lemburState.rules);
}

async function loadLemburYearSummary(year = lemburState.year) {
  try {
    const res = await fetchJSON(`/api/lembur/summary?year=${year}`);
    lemburState.yearDocs = res.months || [];
  } catch {
    lemburState.yearDocs = [];
  }
}

async function saveLemburRulesPayload(nextRules) {
  const saved = await fetchJSON('/api/lembur/rules', { ...postOptions(nextRules), method: 'PUT' });
  lemburState.rules = saved;
  lemburState.rulesLoaded = true;
  renderLemburMetrics();
  return saved;
}

function setLemburMetricScope(scope, save = true) {
  lemburState.metricScope = scope === 'year' ? 'year' : 'month';
  [['month', 'btn-lembur-scope-month'], ['year', 'btn-lembur-scope-year']].forEach(([val, id]) => {
    const btn = $(id);
    if (!btn) return;
    btn.classList.toggle('active', lemburState.metricScope === val);
    btn.setAttribute('aria-pressed', String(lemburState.metricScope === val));
  });
  if (save) store(LEMBUR_SCOPE_KEY, lemburState.metricScope);
  renderLemburMetrics();
  if (lemburState.metricScope === 'year' && lemburState.ready) {
    loadLemburYearSummary(lemburState.year).then(renderLemburMetrics);
  }
}

function parseLemburDurationHours(mulai, selesai) {
  const m1 = /^(\d{1,2}):(\d{2})(?::\d{2})?$/.exec(String(mulai || '').trim());
  const m2 = /^(\d{1,2}):(\d{2})(?::\d{2})?$/.exec(String(selesai || '').trim());
  if (!m1 || !m2) return 0;
  const sh = Number(m1[1]), sm = Number(m1[2]);
  const eh = Number(m2[1]), em = Number(m2[2]);
  if (sh > 23 || sm > 59 || eh > 23 || em > 59) return 0;
  let diff = (eh * 60 + em) - (sh * 60 + sm);
  if (diff < 0 && diff + 1440 <= 960) diff += 1440;
  return diff > 0 ? diff / 60 : 0;
}

function isWeekendIso(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso || '')) return false;
  const day = new Date(`${iso}T12:00:00`).getDay();
  return day === 0 || day === 6;
}

function isoWeekKey(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso || '')) return '';
  const d = new Date(`${iso}T12:00:00`);
  const dayNum = d.getDay() || 7;
  d.setDate(d.getDate() + 4 - dayNum);
  const yearStart = new Date(d.getFullYear(), 0, 1);
  const weekNo = Math.ceil((((d - yearStart) / 86400000) + 1) / 7);
  return `${d.getFullYear()}-W${String(weekNo).padStart(2, '0')}`;
}

function formatHoursId(hours) {
  const rounded = Math.round((hours || 0) * 10) / 10;
  return Number.isInteger(rounded)
    ? String(rounded)
    : rounded.toLocaleString('id-ID', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

function formatRupiah(amount) {
  return 'Rp ' + Math.round(amount || 0).toLocaleString('id-ID');
}

function computeLemburMetrics() {
  const rules = lemburState.rules || LEMBUR_DEFAULT_RULES;
  const gol = ['I', 'II', 'III', 'IV'].includes(rules.golongan) ? rules.golongan : 'III';
  const rate = (rules.rates && rules.rates[gol]) || LEMBUR_DEFAULT_RULES.rates[gol];
  const activeKey = lemburPeriodKey();
  const activeMonthRec = {
    period: activeKey,
    month: lemburState.month,
    daftar_hadir: lemburState.daftar_hadir || [],
    nama_pelaksana: lemburState.header.nama_pelaksana || '',
  };

  let monthRecs = [activeMonthRec];
  if (lemburState.metricScope === 'year') {
    const byPeriod = new Map((lemburState.yearDocs || []).map(item => [item.period, item]));
    byPeriod.set(activeKey, activeMonthRec);
    monthRecs = [...byPeriod.values()].sort((a, b) => String(a.period).localeCompare(String(b.period)));
  }

  let totalRawHours = 0;
  let totalPayableHours = 0;
  let totalRawRows = 0;
  let matchedRows = 0;
  let overtimePay = 0;
  let mealPay = 0;
  let mealCount = 0;
  let holidayHours = 0;

  const dayMap = new Map();
  const weekMap = new Map();
  const monthMap = new Map();
  const yearMap = new Map();
  const empNames = new Map();

  monthRecs.forEach(mRec => {
    const targetPelaksana = (mRec.nama_pelaksana || lemburState.header.nama_pelaksana || '').trim().toLowerCase();
    (mRec.daftar_hadir || []).forEach((dh, dhIdx) => {
      const iso = dh.tanggal_iso || '';
      const weekend = isWeekendIso(iso);
      const dateLabel = dh.tanggal_label || lemburFormatTanggalId(iso) || `Tanggal #${dhIdx + 1}`;
      const dateKey = iso || `row-${mRec.period}-${dhIdx}`;
      const wk = isoWeekKey(iso);
      (dh.entries || []).forEach(ent => {
        totalRawRows++;
        const empLabel = (ent.nama || '').trim() || 'Pegawai';
        const empNorm = empLabel.toLowerCase();
        if (rules.calc_target === 'pelaksana' && targetPelaksana && empNorm !== targetPelaksana) {
          return;
        }
        matchedRows++;
        const hrs = parseLemburDurationHours(ent.mulai, ent.selesai);
        if (hrs <= 0) return;
        if (!empNames.has(empNorm)) empNames.set(empNorm, empLabel);

        totalRawHours += hrs;

        const dKey = `${empNorm}|${mRec.period}|${dateKey}`;
        const prevDay = dayMap.get(dKey) || {
          empNorm,
          empLabel,
          dateLabel,
          weekend,
          wk,
          period: mRec.period,
          month: mRec.month || Number(String(mRec.period).split('-')[1]),
          rawHours: 0,
        };
        prevDay.rawHours += hrs;
        dayMap.set(dKey, prevDay);
      });
    });
  });

  const warnings = [];
  dayMap.forEach(item => {
    // Pembulatan ke bawah per hari (contoh: 4 jam 55 menit -> 4 jam; 3 jam 6 menit -> 3 jam)
    const flooredHours = Math.floor(item.rawHours);
    const countedHours = flooredHours >= rules.min_hours_for_overtime ? flooredHours : 0;
    totalPayableHours += countedHours;
    if (item.weekend) holidayHours += countedHours;
    const mult = item.weekend ? rules.holiday_multiplier : 1;
    overtimePay += countedHours * rate.hourly * mult;

    let dayMeals = 0;
    if (flooredHours >= rules.min_hours_for_meal) {
      dayMeals = (rules.min_hours_for_double_meal > 0 && flooredHours >= rules.min_hours_for_double_meal) ? 2 : 1;
    }
    mealCount += dayMeals;
    mealPay += dayMeals * rate.meal;

    if (item.wk && countedHours > 0) {
      const wKey = `${item.empNorm}|${item.wk}`;
      const prevW = weekMap.get(wKey) || { empLabel: item.empLabel, wk: item.wk, hours: 0 };
      prevW.hours += countedHours;
      weekMap.set(wKey, prevW);
    }

    if (countedHours > 0) {
      const moKey = `${item.empNorm}|${item.period}`;
      const prevM = monthMap.get(moKey) || { empLabel: item.empLabel, period: item.period, month: item.month, hours: 0 };
      prevM.hours += countedHours;
      monthMap.set(moKey, prevM);

      const prevY = yearMap.get(item.empNorm) || { empLabel: item.empLabel, hours: 0 };
      prevY.hours += countedHours;
      yearMap.set(item.empNorm, prevY);
    }

    const limit = item.weekend ? rules.max_hours_holiday : rules.max_hours_workday;
    if (countedHours > limit) {
      warnings.push(`${item.weekend ? 'Akhir pekan' : 'Hari kerja'} ${item.dateLabel} (${item.empLabel}): ${countedHours} jam melebihi batas ${formatHoursId(limit)} jam.`);
    }
  });

  weekMap.forEach(item => {
    if (item.hours > rules.max_hours_week) {
      warnings.push(`Minggu ${item.wk} (${item.empLabel}): ${item.hours} jam melebihi batas ${formatHoursId(rules.max_hours_week)} jam/minggu.`);
    }
  });
  monthMap.forEach(item => {
    if (item.hours > rules.max_hours_month) {
      const mName = NAMA_BULAN[item.month] || item.period;
      warnings.push(`Bulan ${mName} (${item.empLabel}): ${item.hours} jam melebihi batas ${formatHoursId(rules.max_hours_month)} jam/bulan.`);
    }
  });
  if (lemburState.metricScope === 'year') {
    yearMap.forEach(item => {
      if (item.hours > rules.max_hours_year) {
        warnings.push(`Akumulasi ${lemburState.year} (${item.empLabel}): ${item.hours} jam melebihi batas ${formatHoursId(rules.max_hours_year)} jam/tahun.`);
      }
    });
  }

  const grossPay = overtimePay + mealPay;
  const pphAmount = rules.apply_pph ? Math.round(grossPay * (rate.pph_percent / 100)) : 0;
  const netPay = Math.max(0, grossPay - pphAmount);

  return {
    rules,
    gol,
    rate,
    scope: lemburState.metricScope,
    monthCount: monthRecs.length,
    totalRawHours,
    totalPayableHours,
    holidayHours,
    totalRawRows,
    matchedRows,
    overtimePay,
    mealPay,
    mealCount,
    grossPay,
    pphAmount,
    netPay,
    warnings,
  };
}

function renderLemburMetrics() {
  if (!$('lembur-metrics-panel')) return;
  const m = computeLemburMetrics();
  if ($('lembur-golongan-quick')) $('lembur-golongan-quick').value = m.gol;
  if ($('lembur-calc-target-quick')) $('lembur-calc-target-quick').value = m.rules.calc_target || 'pelaksana';

  $('lembur-metric-hours').textContent = `${m.totalPayableHours} jam`;
  const scopeLabel = m.scope === 'year'
    ? `Tahun ${lemburState.year} (${m.monthCount} bulan)`
    : `${NAMA_BULAN[lemburState.month] || lemburState.month} ${lemburState.year}`;
  if (m.rules.calc_target === 'pelaksana' && m.totalRawRows > 0 && m.matchedRows === 0) {
    $('lembur-metric-hours-detail').textContent = `${scopeLabel} · Nama pelaksana belum cocok di Daftar Hadir`;
  } else {
    $('lembur-metric-hours-detail').textContent = `${scopeLabel} · Pembulatan ke bawah · maks. ${formatHoursId(m.scope === 'year' ? m.rules.max_hours_year : m.rules.max_hours_month)} jam`;
  }

  const hasWarning = m.warnings.length > 0;
  $('lembur-card-hours').classList.toggle('is-warning', hasWarning);
  const pill = $('lembur-hours-status-pill');
  pill.classList.toggle('warning', hasWarning);
  pill.textContent = hasWarning ? `${m.warnings.length} melebihi batas` : 'Sesuai batas';

  $('lembur-money-gol-pill').textContent = `Gol. ${m.gol}`;
  $('lembur-metric-money').textContent = formatRupiah(m.netPay);
  const pphNote = m.rules.apply_pph
    ? `− PPh ${m.rate.pph_percent}% (${formatRupiah(m.pphAmount)})`
    : 'tanpa potongan PPh';
  $('lembur-metric-money-detail').textContent = `Lembur ${formatRupiah(m.overtimePay)} + Makan ${m.mealCount}x (${formatRupiah(m.mealPay)}) ${pphNote}`;

  const warnBox = $('lembur-threshold-warning');
  warnBox.hidden = !hasWarning;
  if (hasWarning) {
    if ($('lembur-warning-summary-label')) {
      $('lembur-warning-summary-label').textContent = `${m.warnings.length} catatan batas jam lembur ASN`;
    }
    $('lembur-warning-list').innerHTML = m.warnings.map(msg => `<li>${escapeHtml(msg)}</li>`).join('');
  } else {
    warnBox.open = false;
    $('lembur-warning-list').innerHTML = '';
  }
}

function populateLemburRulesForm(rules = lemburState.rules || LEMBUR_DEFAULT_RULES) {
  $('rule-max-workday').value = String(rules.max_hours_workday);
  $('rule-max-holiday').value = String(rules.max_hours_holiday);
  $('rule-max-week').value = String(rules.max_hours_week);
  $('rule-max-month').value = String(rules.max_hours_month);
  $('rule-max-year').value = String(rules.max_hours_year);
  $('rule-holiday-mult').value = String(rules.holiday_multiplier);
  $('rule-min-ot').value = String(rules.min_hours_for_overtime);
  $('rule-min-meal').value = String(rules.min_hours_for_meal);
  $('rule-min-double-meal').value = String(rules.min_hours_for_double_meal);
  $('rule-apply-pph').checked = Boolean(rules.apply_pph);
  ['I', 'II', 'III', 'IV'].forEach(gol => {
    const r = (rules.rates && rules.rates[gol]) || LEMBUR_DEFAULT_RULES.rates[gol];
    $(`rule-rate-${gol}`).value = String(r.hourly);
    $(`rule-meal-${gol}`).value = String(r.meal);
    $(`rule-pph-${gol}`).value = String(r.pph_percent);
  });
  $('lembur-rules-error').hidden = true;
}

function openLemburRulesSection() {
  switchModule('settings');
  populateLemburRulesForm(lemburState.rules || LEMBUR_DEFAULT_RULES);
  $('settings-lembur-rules')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

async function saveLemburRulesForm() {
  const errEl = $('lembur-rules-error');
  errEl.hidden = true;
  const submitBtn = $('btn-save-lembur-rules');
  submitBtn.disabled = true;
  try {
    const payload = {
      ...(lemburState.rules || LEMBUR_DEFAULT_RULES),
      version: 1,
      golongan: $('lembur-golongan-quick')?.value || lemburState.rules.golongan || 'III',
      calc_target: $('lembur-calc-target-quick')?.value || lemburState.rules.calc_target || 'pelaksana',
      apply_pph: $('rule-apply-pph').checked,
      holiday_multiplier: Number($('rule-holiday-mult').value),
      min_hours_for_overtime: Number($('rule-min-ot').value),
      min_hours_for_meal: Number($('rule-min-meal').value),
      min_hours_for_double_meal: Number($('rule-min-double-meal').value),
      max_hours_workday: Number($('rule-max-workday').value),
      max_hours_holiday: Number($('rule-max-holiday').value),
      max_hours_week: Number($('rule-max-week').value),
      max_hours_month: Number($('rule-max-month').value),
      max_hours_year: Number($('rule-max-year').value),
      rates: Object.fromEntries(['I', 'II', 'III', 'IV'].map(gol => [gol, {
        hourly: Math.round(Number($(`rule-rate-${gol}`).value)),
        meal: Math.round(Number($(`rule-meal-${gol}`).value)),
        pph_percent: Number($(`rule-pph-${gol}`).value),
      }])),
    };
    const saved = await saveLemburRulesPayload(payload);
    populateLemburRulesForm(saved);
    showToast('Aturan batas jam dan tarif lembur ASN disimpan.', 'success');
  } catch (error) {
    errEl.textContent = error.message || 'Gagal menyimpan aturan lembur.';
    errEl.hidden = false;
  } finally {
    submitBtn.disabled = false;
  }
}

function openResetDataDialog(defaultScope = 'lembur') {
  const scopeVal = ['wfa', 'lembur', 'both'].includes(defaultScope) ? defaultScope : 'lembur';
  const radio = $(`reset-scope-${scopeVal}`);
  if (radio) radio.checked = true;
  if ($('reset-confirm-input')) $('reset-confirm-input').value = '';
  if ($('btn-confirm-reset-data')) $('btn-confirm-reset-data').disabled = true;
  if ($('reset-modal-error')) $('reset-modal-error').hidden = true;
  openDialog('modal-reset-data');
}

function clearWfaLocalCacheKeys() {
  if (typeof diskTimer !== 'undefined') clearTimeout(diskTimer);
  if (typeof diskDirty !== 'undefined') diskDirty = false;
  if (typeof diskConflict !== 'undefined') diskConflict = false;
  if (typeof diskError !== 'undefined') diskError = '';
  try {
    const toRemove = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && (
        k === 'wfa_active_period' ||
        k.startsWith('wfa_workspace_') ||
        k.startsWith('wfa_pending_') ||
        k.startsWith('wfa_last_session_') ||
        k.startsWith('wfa_clear_backup_')
      )) {
        toRemove.push(k);
      }
    }
    toRemove.forEach(k => localStorage.removeItem(k));
  } catch {}
}

async function submitResetDataForm() {
  const errEl = $('reset-modal-error');
  const submitBtn = $('btn-confirm-reset-data');
  const scope = document.querySelector('input[name="reset-scope"]:checked')?.value || 'lembur';
  const confirmation = ($('reset-confirm-input')?.value || '').trim();
  errEl.hidden = true;
  if (confirmation !== 'KONFIRMASI') {
    errEl.textContent = 'Ketik KONFIRMASI dengan huruf kapital untuk melanjutkan.';
    errEl.hidden = false;
    return;
  }
  submitBtn.disabled = true;
  try {
    const res = await fetchJSON('/api/reset-data', postOptions({ scope, confirmation }), 60000);
    if (scope === 'wfa' || scope === 'both') {
      clearWfaLocalCacheKeys();
      if (typeof diskReady !== 'undefined') diskReady = false;
      if (typeof initApp === 'function') await initApp();
    }
    if (scope === 'lembur' || scope === 'both') {
      clearTimeout(lemburState.saveTimer);
      lemburState.dirty = false;
      lemburState.conflict = false;
      lemburState.error = '';
      lemburState.yearDocs = [];
      try { localStorage.removeItem(LEMBUR_PERIOD_KEY); } catch {}
      if (lemburState.ready) {
        await initLembur();
      } else {
        await refreshLemburPeriodSelector();
      }
    }
    $('modal-reset-data').close();
    showToast(res.message || 'Dokumen berhasil direset.', 'success', 10000);
  } catch (error) {
    errEl.textContent = error.message || 'Gagal mereset dokumen.';
    errEl.hidden = false;
  } finally {
    submitBtn.disabled = (($('reset-confirm-input')?.value || '').trim() !== 'KONFIRMASI');
  }
}

function populateLemburSpklForm() {
  const h = lemburState.header;
  $('lembur-instansi-header').value = h.instansi_header || '';
  $('lembur-instansi-lengkap').value = h.instansi_lengkap || '';
  $('lembur-satuan-kerja').value = h.satuan_kerja || '';
  $('lembur-nomor-spkl').value = h.nomor_spkl || '';
  $('lembur-kota-ttd').value = h.kota_ttd || '';
  $('lembur-tanggal-penetapan').value = h.tanggal_penetapan || '';
  $('lembur-unit1').value = h.unit_ttd_baris1 || '';
  $('lembur-unit2').value = h.unit_ttd_baris2 || '';
  $('lembur-jabatan-atasan').value = h.jabatan_atasan || '';
  $('lembur-nama-atasan').value = h.nama_atasan || '';
  if ($('lembur-status-atasan')) $('lembur-status-atasan').value = h.status_atasan === 'PPPK' ? 'PPPK' : 'PNS';
  $('lembur-nip-atasan').value = h.nip_atasan || '';
  $('lembur-nama-pelaksana').value = h.nama_pelaksana || '';
  if ($('lembur-show-header-logo')) $('lembur-show-header-logo').checked = h.show_header_logo !== false;
  if ($('lembur-logo-align')) $('lembur-logo-align').value = h.header_logo_align || 'left';
  if ($('lembur-logo-size')) $('lembur-logo-size').value = h.header_logo_size || 'medium';
  renderLemburLogoPreview();
  renderLemburSignaturePreviews();
}

function renderLemburLogoPreview() {
  const showLogo = lemburState.header.show_header_logo !== false;
  const controls = $('lembur-logo-controls');
  if (controls) controls.hidden = !showLogo;
  const logoId = lemburState.header.header_logo_id || '';
  const img = $('lembur-header-logo-img');
  if (img) img.src = logoId ? `/api/logo/${logoId}.png` : '/lembur-header-logo-default.png';
  const statusEl = $('lembur-header-logo-status');
  if (statusEl) statusEl.textContent = logoId ? 'Menggunakan logo kustom.' : 'Menggunakan logo bawaan Bawaslu.';
  const resetBtn = $('btn-lembur-reset-logo');
  if (resetBtn) resetBtn.hidden = !logoId;
}

function renderLemburSignaturePreviews() {
  const parafId = lemburState.header.paraf_atasan_id || '';
  const parafUrl = parafId ? `/api/paraf/${parafId}.png` : '';
  $('lembur-paraf-atasan-preview').hidden = !parafUrl;
  $('lembur-paraf-atasan-empty').hidden = !!parafUrl;
  $('btn-lembur-remove-paraf').hidden = !parafUrl;
  if (parafUrl) $('lembur-paraf-atasan-img').src = parafUrl;
  else $('lembur-paraf-atasan-img').removeAttribute('src');

  const ttdId = lemburState.header.ttd_pelaksana_id || '';
  const ttdUrl = ttdId ? `/api/paraf/${ttdId}.png` : '';
  $('lembur-ttd-pelaksana-preview').hidden = !ttdUrl;
  $('lembur-ttd-pelaksana-empty').hidden = !!ttdUrl;
  $('btn-lembur-remove-ttd').hidden = !ttdUrl;
  if (ttdUrl) $('lembur-ttd-pelaksana-img').src = ttdUrl;
  else $('lembur-ttd-pelaksana-img').removeAttribute('src');
}

function renderLemburSpklEmployees() {
  const datalist = $('lembur-spkl-datalist');
  if (datalist) {
    datalist.innerHTML = lemburState.pegawai_lembur
      .filter(p => (p.nama || '').trim())
      .map(p => `<option value="${escapeHtml(p.nama)}">${escapeHtml(p.nip || '')}</option>`)
      .join('');
  }
  const tbody = $('lembur-spkl-tbody');
  if (!lemburState.pegawai_lembur.length) {
    tbody.innerHTML = '<tr><td colspan="5"><div class="empty-state"><strong>Belum ada pegawai di SPKL</strong><p>Tambahkan pegawai yang diperintahkan lembur atau impor profil dari WFA.</p></div></td></tr>';
    return;
  }
  tbody.innerHTML = lemburState.pegawai_lembur.map((emp, idx) => {
    const isPppk = emp.status_pegawai === 'PPPK';
    return `
    <tr>
      <td class="row-number">${String(idx + 1).padStart(2, '0')}</td>
      <td>
        <input class="form-control table-input-compact" aria-label="Nama pegawai ${idx + 1}" placeholder="Nama lengkap" value="${escapeHtml(emp.nama)}" data-spkl-idx="${idx}" data-spkl-field="nama">
        <div class="nip-status-row">
          <select class="form-control table-input-compact status-mini" aria-label="Status kepegawaian pegawai ${idx + 1}" data-spkl-idx="${idx}" data-spkl-field="status_pegawai">
            <option value="PNS"${!isPppk ? ' selected' : ''}>PNS</option>
            <option value="PPPK"${isPppk ? ' selected' : ''}>PPPK</option>
          </select>
          <input class="form-control table-input-compact nip-mini" aria-label="${isPppk ? 'NIPPPK' : 'NIP'} pegawai ${idx + 1}" placeholder="${isPppk ? 'NIPPPK (opsional)' : 'NIP (opsional)'}" value="${escapeHtml(emp.nip)}" data-spkl-idx="${idx}" data-spkl-field="nip">
        </div>
      </td>
      <td>
        <input class="form-control table-input-compact" aria-label="Tanggal penugasan ${idx + 1}" placeholder="01 s.d 30" value="${escapeHtml(emp.tanggal_penugasan)}" data-spkl-idx="${idx}" data-spkl-field="tanggal_penugasan">
      </td>
      <td>
        <textarea class="form-control table-editor" rows="3" aria-label="Uraian kegiatan SPKL ${idx + 1}" placeholder="Uraian pekerjaan yang ditugaskan selama lembur…" data-spkl-idx="${idx}" data-spkl-field="uraian_spkl">${escapeHtml(emp.uraian_spkl)}</textarea>
      </td>
      <td class="text-right">
        <div class="row-actions">
          <button type="button" class="btn btn-icon" data-spkl-delete="${idx}" aria-label="Hapus pegawai ${escapeHtml(emp.nama || String(idx + 1))}" title="Hapus pegawai">${icon('trash')}</button>
        </div>
      </td>
    </tr>`;
  }).join('');
}

function lemburDateMetaHtml(label, sub) {
  return `<span class="date-primary">${escapeHtml(label || 'Tanggal belum diisi')}</span><span class="day-label">${escapeHtml(sub)}</span>`;
}

function renderLemburLaporan() {
  const q = lemburState.lapSearch;
  const filtered = lemburState.laporan
    .map((item, index) => ({ ...item, originalIndex: index }))
    .filter(item => {
      if (!q) return true;
      const hay = `${item.tanggal_label} ${item.tanggal_iso} ${item.maksud_tujuan} ${item.proses_kegiatan} ${item.nama_pelaksana}`.toLowerCase();
      return hay.includes(q);
    });

  $('lembur-laporan-count').textContent = `${filtered.length} dari ${lemburState.laporan.length} laporan`;
  $('btn-lembur-laporan-clear-search').hidden = !q;

  const empty = `<div class="empty-state">${icon('search')}<strong>${lemburState.laporan.length ? 'Laporan tidak ditemukan' : 'Belum ada laporan lembur'}</strong><p>${lemburState.laporan.length ? 'Coba kata lain atau hapus pencarian.' : 'Klik Tambah laporan atau Sinkronkan dari Daftar Hadir.'}</p></div>`;

  const rowActionsHtml = item => {
    const idx = item.originalIndex;
    const label = item.tanggal_label || lemburFormatTanggalId(item.tanggal_iso) || `Laporan ${idx + 1}`;
    const count = item.documentation?.length || 0;
    return `<div class="row-actions"><button type="button" class="btn btn-outline-secondary btn-sm" data-lap-edit="${idx}" aria-label="Edit laporan ${escapeHtml(label)}">${icon('edit')} Edit</button><button type="button" class="btn btn-icon documentation-action" data-lap-photo="${idx}" aria-label="Foto dokumentasi ${escapeHtml(label)}, ${count} foto" title="Dokumentasi foto${count ? ` (${count} foto)` : ''}">${icon('image')}${count ? `<span class="documentation-badge">${count}</span>` : ''}</button><button type="button" class="btn btn-icon" data-lap-preview="${idx}" aria-label="Pratinjau laporan ${escapeHtml(label)}" title="Pratinjau">${icon('eye')}</button><button type="button" class="btn btn-icon" data-lap-print="${idx}" aria-label="Cetak laporan ${escapeHtml(label)}" title="Cetak">${icon('printer')}</button></div>`;
  };

  $('lembur-laporan-tbody').innerHTML = filtered.length ? filtered.map(item => {
    const idx = item.originalIndex;
    const tgl = item.tanggal_label || lemburFormatTanggalId(item.tanggal_iso) || 'Belum bertanggal';
    const pelaksana = (item.nama_pelaksana || lemburState.header.nama_pelaksana || 'Pelaksana').trim();
    return `<tr>
      <td class="row-number">${String(idx + 1).padStart(2, '0')}</td>
      <td>${lemburDateMetaHtml(tgl, pelaksana)}</td>
      <td><textarea class="form-control table-editor" rows="4" data-lap-field="maksud_tujuan" data-lap-idx="${idx}" aria-label="Maksud dan tujuan ${escapeHtml(tgl)}" placeholder="Maksud dan tujuan…">${escapeHtml(item.maksud_tujuan || '')}</textarea></td>
      <td><textarea class="form-control table-editor" rows="4" data-lap-field="proses_kegiatan" data-lap-idx="${idx}" aria-label="Proses kegiatan ${escapeHtml(tgl)}" placeholder="Proses kegiatan lembur…">${escapeHtml(item.proses_kegiatan || '')}</textarea></td>
      <td>${rowActionsHtml(item)}</td>
    </tr>`;
  }).join('') : `<tr><td colspan="5">${empty}</td></tr>`;

  $('lembur-laporan-cards').innerHTML = filtered.length ? filtered.map(item => {
    const idx = item.originalIndex;
    const tgl = item.tanggal_label || lemburFormatTanggalId(item.tanggal_iso) || 'Belum bertanggal';
    const pelaksana = (item.nama_pelaksana || lemburState.header.nama_pelaksana || 'Pelaksana').trim();
    return `<article class="item-card" data-lap-card="${idx}">
      <div class="item-card-header"><div>${lemburDateMetaHtml(tgl, pelaksana)}</div>${rowActionsHtml(item)}</div>
      <dl>
        <dt>Maksud dan tujuan</dt>
        <dd data-lap-card-field="maksud_tujuan">${escapeHtml(item.maksud_tujuan) || 'Belum diisi'}</dd>
        <dt>Proses kegiatan</dt>
        <dd data-lap-card-field="proses_kegiatan">${escapeHtml(item.proses_kegiatan) || 'Belum diisi'}</dd>
      </dl>
    </article>`;
  }).join('') : empty;

  updateLemburStats();
}

function renderLemburDaftarHadir() {
  const dateFilter = $('lembur-hadir-date-filter');
  const prevFilter = lemburState.hadirDateFilter;
  dateFilter.innerHTML = '<option value="ALL">Semua tanggal</option>' + lemburState.daftar_hadir.map((dh, i) => {
    const lbl = dh.tanggal_label || lemburFormatTanggalId(dh.tanggal_iso) || `Tanggal #${i + 1}`;
    return `<option value="${escapeHtml(dh.id)}">${escapeHtml(lbl)}</option>`;
  }).join('');
  if (lemburState.daftar_hadir.some(dh => dh.id === prevFilter)) dateFilter.value = prevFilter;
  else { lemburState.hadirDateFilter = 'ALL'; dateFilter.value = 'ALL'; }

  const q = lemburState.hadirSearch;
  const flatRows = [];
  let totalAllEntries = 0;

  lemburState.daftar_hadir.forEach((dh, dhIdx) => {
    const label = dh.tanggal_label || lemburFormatTanggalId(dh.tanggal_iso) || `Tanggal #${dhIdx + 1}`;
    const entries = dh.entries || [];
    totalAllEntries += entries.length;
    if (lemburState.hadirDateFilter !== 'ALL' && dh.id !== lemburState.hadirDateFilter) return;
    let firstInDate = true;
    entries.forEach((ent, entryIdx) => {
      const hay = `${label} ${dh.tanggal_iso} ${ent.nama} ${ent.nip} ${ent.mulai} ${ent.selesai} ${ent.uraian_kegiatan}`.toLowerCase();
      if (q && !hay.includes(q)) return;
      flatRows.push({ dhIdx, entryIdx, dh, ent, label, totalInDate: entries.length, isFirstInDate: firstInDate });
      firstInDate = false;
    });
  });

  $('lembur-hadir-count').textContent = `${flatRows.length} dari ${totalAllEntries} baris hadir`;
  $('btn-lembur-hadir-clear-filter').hidden = !q && lemburState.hadirDateFilter === 'ALL';

  const empty = `<div class="empty-state">${icon('search')}<strong>${totalAllEntries ? 'Baris tidak ditemukan' : 'Belum ada daftar hadir'}</strong><p>${totalAllEntries ? 'Ubah kata kunci atau hapus filter tanggal.' : 'Klik Tambah tanggal lembur untuk mencatat kehadiran.'}</p></div>`;

  $('lembur-hadir-tbody').innerHTML = flatRows.length ? flatRows.map((row, seq) => {
    const { dhIdx, entryIdx, ent, label, totalInDate, isFirstInDate } = row;
    const dateCell = isFirstInDate
      ? lemburDateMetaHtml(label, `${totalInDate} pegawai`)
      : `<span class="dh-date-repeat">↳ ${escapeHtml(label)}</span>`;
    return `<tr class="${isFirstInDate && seq > 0 ? 'dh-date-group-start' : ''}">
      <td class="row-number">${String(seq + 1).padStart(2, '0')}</td>
      <td>${dateCell}</td>
      <td>
        <input class="form-control table-input-compact" list="lembur-spkl-datalist" aria-label="Nama pegawai ${seq + 1}" placeholder="Nama pegawai" value="${escapeHtml(ent.nama || '')}" data-dh-idx="${dhIdx}" data-dh-entry="${entryIdx}" data-dh-field="nama">
        <div class="nip-status-row">
          <select class="form-control table-input-compact status-mini" aria-label="Status kepegawaian ${seq + 1}" data-dh-idx="${dhIdx}" data-dh-entry="${entryIdx}" data-dh-field="status_pegawai">
            <option value="PNS"${ent.status_pegawai !== 'PPPK' ? ' selected' : ''}>PNS</option>
            <option value="PPPK"${ent.status_pegawai === 'PPPK' ? ' selected' : ''}>PPPK</option>
          </select>
          <input class="form-control table-input-compact nip-mini" aria-label="${ent.status_pegawai === 'PPPK' ? 'NIPPPK' : 'NIP'} pegawai ${seq + 1}" placeholder="${ent.status_pegawai === 'PPPK' ? 'NIPPPK (opsional)' : 'NIP (opsional)'}" value="${escapeHtml(ent.nip || '')}" data-dh-idx="${dhIdx}" data-dh-entry="${entryIdx}" data-dh-field="nip">
        </div>
      </td>
      <td>
        <div class="time-pair">
          <input class="form-control table-input-compact" aria-label="Jam mulai ${seq + 1}" placeholder="17:00" value="${escapeHtml(ent.mulai || '')}" data-dh-idx="${dhIdx}" data-dh-entry="${entryIdx}" data-dh-field="mulai">
          <input class="form-control table-input-compact" aria-label="Jam selesai ${seq + 1}" placeholder="20:00" value="${escapeHtml(ent.selesai || '')}" data-dh-idx="${dhIdx}" data-dh-entry="${entryIdx}" data-dh-field="selesai">
        </div>
      </td>
      <td>
        <textarea class="form-control table-editor" rows="3" aria-label="Uraian kegiatan ${seq + 1}" placeholder="Uraian kegiatan lembur…" data-dh-idx="${dhIdx}" data-dh-entry="${entryIdx}" data-dh-field="uraian_kegiatan">${escapeHtml(ent.uraian_kegiatan || '')}</textarea>
      </td>
      <td>
        <div class="row-actions">
          <button type="button" class="btn btn-icon" data-dh-add-entry="${dhIdx}" aria-label="Tambah pegawai pada ${escapeHtml(label)}" title="Tambah pegawai di tanggal ini">${icon('plus')}</button>
          <button type="button" class="btn btn-outline-secondary btn-sm" data-dh-edit="${dhIdx}:${entryIdx}" aria-label="Edit baris ${escapeHtml(ent.nama || String(seq + 1))}">${icon('edit')} Edit</button>
          <button type="button" class="btn btn-icon" data-dh-del-entry="${dhIdx}:${entryIdx}" aria-label="Hapus baris ${escapeHtml(ent.nama || String(seq + 1))}" title="Hapus baris">${icon('trash')}</button>
        </div>
      </td>
    </tr>`;
  }).join('') : `<tr><td colspan="6">${empty}</td></tr>`;

  // Cards view grouped per date
  const visibleDates = lemburState.daftar_hadir
    .map((dh, dhIdx) => ({ dh, dhIdx, label: dh.tanggal_label || lemburFormatTanggalId(dh.tanggal_iso) || `Tanggal #${dhIdx + 1}` }))
    .filter(({ dh, label }) => {
      if (lemburState.hadirDateFilter !== 'ALL' && dh.id !== lemburState.hadirDateFilter) return false;
      if (!q) return true;
      return `${label} ${(dh.entries || []).map(e => `${e.nama} ${e.uraian_kegiatan}`).join(' ')}`.toLowerCase().includes(q);
    });

  $('lembur-hadir-cards').innerHTML = visibleDates.length ? visibleDates.map(({ dh, dhIdx, label }) => `
    <article class="item-card" data-dh-card="${dhIdx}">
      <div class="item-card-header">
        <div>${lemburDateMetaHtml(label, `${(dh.entries || []).length} pegawai`)}</div>
        <div class="row-actions">
          <button type="button" class="btn btn-outline-secondary btn-sm" data-dh-add-entry="${dhIdx}">${icon('plus')} Pegawai</button>
          <button type="button" class="btn btn-icon" data-dh-delete="${dhIdx}" aria-label="Hapus tanggal ${escapeHtml(label)}" title="Hapus tanggal">${icon('trash')}</button>
        </div>
      </div>
      <dl>
        ${(dh.entries || []).map((ent, eIdx) => `
          <dt>${escapeHtml(ent.nama || `Pegawai ${eIdx + 1}`)} · ${escapeHtml(ent.mulai || '—')}–${escapeHtml(ent.selesai || '—')}</dt>
          <dd>${escapeHtml(ent.uraian_kegiatan || 'Belum ada uraian')} <button type="button" class="btn btn-text btn-sm" data-dh-edit="${dhIdx}:${eIdx}">Edit</button></dd>
        `).join('')}
      </dl>
    </article>
  `).join('') : empty;

  updateLemburStats();
}

function renderLemburAll() {
  populateLemburSpklForm();
  renderLemburSpklEmployees();
  renderLemburLaporan();
  renderLemburDaftarHadir();
}

// ==========================================
// MODAL CONTROLLERS (Laporan, Foto, Daftar Hadir)
// ==========================================

function openLemburLaporanEditor(idx) {
  const item = lemburState.laporan[idx];
  if (!item) return;
  lemburEditingLapIndex = idx;
  $('lembur-edit-date').value = item.tanggal_iso || '';
  $('lembur-edit-label').value = item.tanggal_label || lemburFormatTanggalId(item.tanggal_iso) || '';
  $('lembur-edit-pelaksana').value = item.nama_pelaksana || '';
  $('lembur-edit-maksud').value = item.maksud_tujuan || '';
  $('lembur-edit-proses').value = item.proses_kegiatan || '';
  $('lembur-edit-penutup').value = item.penutup || LEMBUR_DEFAULT_PENUTUP;
  $('lembur-edit-caption').textContent = `Laporan #${idx + 1} · ${item.tanggal_label || lemburFormatTanggalId(item.tanggal_iso)}`;
  $('btn-lembur-edit-copy').disabled = idx === 0;
  openDialog('modal-lembur-laporan-edit');
}

function saveLemburLaporanEditor() {
  const item = lemburState.laporan[lemburEditingLapIndex];
  if (!item) return;
  item.tanggal_iso = $('lembur-edit-date').value;
  item.tanggal_label = $('lembur-edit-label').value.trim() || lemburFormatTanggalId(item.tanggal_iso);
  item.nama_pelaksana = $('lembur-edit-pelaksana').value.trim();
  item.maksud_tujuan = $('lembur-edit-maksud').value.trim();
  item.proses_kegiatan = $('lembur-edit-proses').value.trim();
  item.penutup = $('lembur-edit-penutup').value.trim() || LEMBUR_DEFAULT_PENUTUP;
  $('modal-lembur-laporan-edit').close();
  renderLemburLaporan();
  queueLemburSave();
  showToast('Laporan lembur diperbarui.', 'success');
}

function renderLemburPhotoDialog() {
  $('lembur-photo-count').textContent = `${lemburPhotoEntries.length} dari 5 foto`;
  $('lembur-photo-list').innerHTML = lemburPhotoEntries.length
    ? lemburPhotoEntries.map((entry, idx) => `
      <figure class="documentation-entry">
        <img src="${escapeHtml(entry.data || `/api/documentation/${entry.id}.jpg`)}" alt="${escapeHtml(entry.name)}">
        <figcaption><strong>${escapeHtml(entry.name)}</strong><span>${entry.width} × ${entry.height} px</span></figcaption>
        <button type="button" class="btn btn-icon" data-lembur-remove-photo="${idx}" aria-label="Hapus foto ${escapeHtml(entry.name)}">${icon('trash')}</button>
      </figure>
    `).join('')
    : '<div class="documentation-empty">Belum ada foto dokumentasi.<span>Pilih 1–5 foto kegiatan lembur.</span></div>';
  $('lembur-photo-file').disabled = lemburPhotoBusy || lemburPhotoEntries.length >= 5;
  $('btn-save-lembur-photo').disabled = lemburPhotoBusy;
  $('btn-save-lembur-photo').textContent = lemburPhotoBusy ? 'Menyimpan foto…' : 'Simpan foto';
}

function openLemburPhotoDialog(idx) {
  const item = lemburState.laporan[idx];
  if (!item) return;
  lemburPhotoLapIndex = idx;
  lemburPhotoEntries = structuredClone(item.documentation || []);
  $('lembur-photo-caption').textContent = item.tanggal_label || lemburFormatTanggalId(item.tanggal_iso) || `Laporan #${idx + 1}`;
  $('lembur-photo-file').value = '';
  $('lembur-photo-error').hidden = true;
  renderLemburPhotoDialog();
  openDialog('modal-lembur-photo-dialog');
}

async function addLemburPhotoFiles(files) {
  if (!files.length || lemburPhotoBusy) return;
  $('lembur-photo-error').hidden = true;
  if (lemburPhotoEntries.length + files.length > 5) {
    $('lembur-photo-error').textContent = 'Maksimal 5 foto per laporan lembur.';
    $('lembur-photo-error').hidden = false;
    return;
  }
  lemburPhotoBusy = true;
  renderLemburPhotoDialog();
  try {
    const prepared = [];
    for (const file of files) prepared.push(await prepareDocumentation(file));
    lemburPhotoEntries.push(...prepared);
  } catch (error) {
    $('lembur-photo-error').textContent = error.message;
    $('lembur-photo-error').hidden = false;
  } finally {
    lemburPhotoBusy = false;
    $('lembur-photo-file').value = '';
    renderLemburPhotoDialog();
  }
}

async function saveLemburPhotos() {
  if (lemburPhotoBusy || lemburPhotoLapIndex === null) return;
  const item = lemburState.laporan[lemburPhotoLapIndex];
  if (!item) return;
  lemburPhotoBusy = true;
  $('lembur-photo-error').hidden = true;
  renderLemburPhotoDialog();
  try {
    for (let i = 0; i < lemburPhotoEntries.length; i++) {
      if (lemburPhotoEntries[i].data) {
        lemburPhotoEntries[i] = await fetchJSON('/api/documentation', postOptions({
          name: lemburPhotoEntries[i].name,
          data: lemburPhotoEntries[i].data,
        }));
      }
    }
    item.documentation = structuredClone(lemburPhotoEntries);
    lemburState.dirty = true;
    lemburState.generation++;
    const flushed = await flushLembur();
    if (!flushed) {
      throw new Error(lemburState.error || 'Foto sudah diunggah, tetapi perubahan belum tersimpan ke berkas lokal. Coba Simpan foto lagi.');
    }
    lemburPhotoBusy = false;
    $('modal-lembur-photo-dialog').close();
    renderLemburLaporan();
    showToast('Foto dokumentasi lembur disimpan.', 'success');
  } catch (error) {
    $('lembur-photo-error').textContent = error.message;
    $('lembur-photo-error').hidden = false;
    lemburPhotoBusy = false;
    renderLemburPhotoDialog();
  }
}

function openLemburHadirEditor(dhIdx, entryIdx) {
  const dh = lemburState.daftar_hadir[dhIdx];
  const ent = dh?.entries?.[entryIdx];
  if (!dh || !ent) return;
  lemburEditingDh = { dhIdx, entryIdx };
  $('lembur-dh-edit-date').value = dh.tanggal_iso || '';
  $('lembur-dh-edit-label').value = dh.tanggal_label || lemburFormatTanggalId(dh.tanggal_iso) || '';
  $('lembur-dh-edit-nama').value = ent.nama || '';
  if ($('lembur-dh-edit-status')) $('lembur-dh-edit-status').value = ent.status_pegawai === 'PPPK' ? 'PPPK' : 'PNS';
  $('lembur-dh-edit-nip').value = ent.nip || '';
  $('lembur-dh-edit-mulai').value = ent.mulai || '';
  $('lembur-dh-edit-selesai').value = ent.selesai || '';
  $('lembur-dh-edit-uraian').value = ent.uraian_kegiatan || '';
  $('lembur-dh-edit-caption').textContent = `${dh.tanggal_label || lemburFormatTanggalId(dh.tanggal_iso)} · Baris ${entryIdx + 1}`;
  openDialog('modal-lembur-hadir-edit');
}

function saveLemburHadirEditor() {
  if (!lemburEditingDh) return;
  const dh = lemburState.daftar_hadir[lemburEditingDh.dhIdx];
  const ent = dh?.entries?.[lemburEditingDh.entryIdx];
  if (!dh || !ent) return;
  dh.tanggal_iso = $('lembur-dh-edit-date').value;
  dh.tanggal_label = $('lembur-dh-edit-label').value.trim() || lemburFormatTanggalId(dh.tanggal_iso);
  ent.nama = $('lembur-dh-edit-nama').value.trim();
  if ($('lembur-dh-edit-status')) ent.status_pegawai = $('lembur-dh-edit-status').value === 'PPPK' ? 'PPPK' : 'PNS';
  ent.nip = $('lembur-dh-edit-nip').value.trim();
  ent.mulai = $('lembur-dh-edit-mulai').value.trim();
  ent.selesai = $('lembur-dh-edit-selesai').value.trim();
  ent.uraian_kegiatan = $('lembur-dh-edit-uraian').value.trim();
  $('modal-lembur-hadir-edit').close();
  renderLemburDaftarHadir();
  queueLemburSave();
  showToast('Baris daftar hadir diperbarui.', 'success');
}

function deleteLemburHadirEntry(dhIdx, entryIdx) {
  const dh = lemburState.daftar_hadir[dhIdx];
  if (!dh) return;
  if (dh.entries.length <= 1) {
    if (!confirm(`Hapus seluruh tanggal Daftar Hadir "${dh.tanggal_label || dh.tanggal_iso}"?`)) return;
    lemburState.daftar_hadir.splice(dhIdx, 1);
  } else {
    dh.entries.splice(entryIdx, 1);
  }
  renderLemburDaftarHadir();
  queueLemburSave();
}

async function uploadLemburImageFile(file, endpoint) {
  if (!file) return null;
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) {
    throw new Error('Pilih gambar JPG, PNG, atau WebP maksimal 10 MB.');
  }
  const dataUrl = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('File gambar tidak dapat dibaca.'));
    reader.readAsDataURL(file);
  });
  return fetchJSON(endpoint, postOptions({ name: file.name, data: dataUrl }));
}

async function uploadLemburSignature(file, headerKey) {
  if (!file) return;
  try {
    const res = await uploadLemburImageFile(file, '/api/paraf');
    if (!res) return;
    lemburState.header[headerKey] = res.id;
    renderLemburSignaturePreviews();
    queueLemburSave();
    showToast('Gambar tanda tangan berhasil diunggah dan disimpan.', 'success');
  } catch (error) {
    showToast(error.message, 'error');
  }
}

async function uploadLemburLogo(file) {
  if (!file) return;
  try {
    const res = await uploadLemburImageFile(file, '/api/logo');
    if (!res) return;
    lemburState.header.header_logo_id = res.id;
    lemburState.header.show_header_logo = true;
    if ($('lembur-show-header-logo')) $('lembur-show-header-logo').checked = true;
    renderLemburLogoPreview();
    queueLemburSave();
    showToast('Logo header kustom berhasil diunggah.', 'success');
  } catch (error) {
    showToast(error.message, 'error');
  }
}

async function previewLembur(docType, singleLaporanIdx = null) {
  if (!lemburState.ready) return false;
  if (lemburState.dirty && !(await flushLembur())) return false;
  $('lembur-preview-menu').open = false;
  const payload = lemburPayload();
  if (singleLaporanIdx !== null && payload.laporan[singleLaporanIdx]) {
    payload.laporan = [payload.laporan[singleLaporanIdx]];
  }
  const request = ++previewRequest;
  const container = $('modal-sheets-body');
  previewPDFURL = '';
  container.dataset.ready = 'false';
  container.setAttribute('aria-busy', 'true');
  $('btn-print-report').disabled = true;
  if ($('btn-open-pdf')) $('btn-open-pdf').disabled = true;
  $('modal-preview-title').textContent = docType === 'laporan' ? 'Pratinjau Laporan Pelaksanaan Lembur' : 'Pratinjau SPKL & Daftar Hadir Lembur';
  $('preview-caption').textContent = 'Menyiapkan pratinjau Word/PDF…';
  container.innerHTML = '<div class="preview-state" role="status"><strong>Menyiapkan pratinjau dokumen lembur…</strong><p>Tata letak dirender langsung melalui Microsoft Word agar identik dengan hasil cetak.</p></div>';
  openDialog('modal-preview-dialog');
  try {
    const result = await fetchJSON('/api/lembur/preview', postOptions({ doc_type: docType, data: payload }), 150000);
    if (request !== previewRequest) return false;
    container.innerHTML = result.pages.map((page, index) => `
      <section class="document-sheet" aria-label="Halaman ${index + 1}">
        <img class="report-page-image" loading="lazy" decoding="async" src="${escapeHtml(page.url)}" alt="Pratinjau halaman ${index + 1} dari ${result.page_count}" width="${page.width * 1.5}" height="${page.height * 1.5}">
        <div class="sr-only">${escapeHtml(page.text)}</div>
      </section>
    `).join('');
    previewPDFURL = result.pdf_url;
    container.dataset.ready = 'true';
    $('preview-caption').textContent = `${result.page_count} halaman · Sama dengan berkas PDF dan Word`;
    if (typeof updatePreviewPageSpec === 'function') updatePreviewPageSpec(result.pages);
    $('btn-print-report').disabled = false;
    if ($('btn-open-pdf')) $('btn-open-pdf').disabled = false;
    return true;
  } catch (error) {
    if (request !== previewRequest) return false;
    container.innerHTML = `<div class="preview-state" role="alert"><strong>Pratinjau belum dapat ditampilkan</strong><p>${escapeHtml(error.message)}</p></div>`;
    return false;
  } finally {
    if (request === previewRequest) container.removeAttribute('aria-busy');
  }
}

async function exportLembur(kind) {
  if (!lemburState.ready || lemburState.exportBusy) return;
  if (lemburState.dirty && !(await flushLembur())) return;
  $('lembur-export-menu').open = false;
  lemburState.exportBusy = true;
  const payload = lemburPayload();
  const monthName = (NAMA_BULAN[lemburState.month] || '').toUpperCase();
  const year = lemburState.year;

  const map = {
    'laporan-pdf': { url: '/api/lembur/export/pdf', body: { doc_type: 'laporan', data: payload }, filename: `LAPORAN PELAKSANAAN LEMBUR ${monthName} ${year}.pdf` },
    'laporan-docx': { url: '/api/lembur/export/docx', body: { doc_type: 'laporan', data: payload }, filename: `LAPORAN PELAKSANAAN LEMBUR ${monthName} ${year}.docx` },
    'spkl-xlsx': { url: '/api/lembur/export/xlsx', body: { data: payload }, filename: `SPKL & DAFTAR HADIR LEMBUR ${monthName} ${year}.xlsx` },
    'spkl-pdf': { url: '/api/lembur/export/pdf', body: { doc_type: 'spkl', data: payload }, filename: `SPKL & DAFTAR HADIR LEMBUR ${monthName} ${year}.pdf` },
    'spkl-docx': { url: '/api/lembur/export/docx', body: { doc_type: 'spkl', data: payload }, filename: `SPKL & DAFTAR HADIR LEMBUR ${monthName} ${year}.docx` },
    'zip': { url: '/api/lembur/export/zip', body: { data: payload }, filename: `DOKUMEN_LEMBUR_${monthName}_${year}.zip` },
    'local': { url: '/api/lembur/save-local', body: { data: payload, open_folder: true }, filename: null },
  };
  const spec = map[kind];
  if (!spec) { lemburState.exportBusy = false; return; }

  showToast('Memproses dokumen lembur…', 'info');
  try {
    if (kind !== 'local' && typeof nativeDownload === 'function') {
      const saved = await nativeDownload(spec.filename, { path: spec.url, body: spec.body });
      if (saved !== null) {
        if (saved) showToast(`${spec.filename} berhasil disimpan.`, 'success');
        return;
      }
    }
    const response = await fetch(spec.url, { ...postOptions(spec.body), signal: AbortSignal.timeout(150000) });
    if (!response.ok) {
      let msg = `Ekspor gagal (status ${response.status}).`;
      try { msg = (await response.json()).error || msg; } catch {}
      throw new Error(msg);
    }
    if (kind === 'local') {
      const res = await response.json();
      showToast(res.message || 'Dokumen lembur tersimpan di folder komputer.', 'success');
    } else {
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = spec.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      showToast(`${spec.filename} siap diunduh.`, 'success');
    }
  } catch (error) {
    showToast(error.message, 'error', 10000);
  } finally {
    lemburState.exportBusy = false;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const savedZoom = Number(readStorage(APP_ZOOM_KEY, '100'));
  applyAppZoom(savedZoom, false);
  $('btn-zoom-out')?.addEventListener('click', () => applyAppZoom(lemburState.appZoom - 10));
  $('btn-zoom-in')?.addEventListener('click', () => applyAppZoom(lemburState.appZoom + 10));
  $('btn-zoom-reset')?.addEventListener('click', () => applyAppZoom(100));

  const savedScope = readStorage(LEMBUR_SCOPE_KEY, 'month');
  setLemburMetricScope(savedScope === 'year' ? 'year' : 'month', false);
  $('btn-lembur-scope-month')?.addEventListener('click', () => setLemburMetricScope('month'));
  $('btn-lembur-scope-year')?.addEventListener('click', () => setLemburMetricScope('year'));
  $('lembur-golongan-quick')?.addEventListener('change', event => {
    saveLemburRulesPayload({ ...(lemburState.rules || LEMBUR_DEFAULT_RULES), golongan: event.target.value }).catch(err => showToast(err.message, 'error'));
  });
  $('lembur-calc-target-quick')?.addEventListener('change', event => {
    saveLemburRulesPayload({ ...(lemburState.rules || LEMBUR_DEFAULT_RULES), calc_target: event.target.value }).catch(err => showToast(err.message, 'error'));
  });
  $('btn-lembur-warning-rules')?.addEventListener('click', () => openLemburRulesSection());
  $('form-lembur-rules')?.addEventListener('submit', event => {
    event.preventDefault();
    saveLemburRulesForm();
  });
  $('btn-lembur-rules-reset')?.addEventListener('click', () => {
    populateLemburRulesForm(LEMBUR_DEFAULT_RULES);
    showToast('Nilai standar ASN (PMK) dimuat ke formulir. Klik Simpan aturan untuk menerapkan.', 'info');
  });

  $('btn-open-reset-data')?.addEventListener('click', () => openResetDataDialog(lemburState.lastDocModule || 'lembur'));
  $('btn-close-reset-modal')?.addEventListener('click', () => $('modal-reset-data').close());
  $('btn-cancel-reset-modal')?.addEventListener('click', () => $('modal-reset-data').close());
  $('reset-confirm-input')?.addEventListener('input', event => {
    const ok = event.target.value.trim() === 'KONFIRMASI';
    if ($('btn-confirm-reset-data')) $('btn-confirm-reset-data').disabled = !ok;
    if (ok && $('reset-modal-error')) $('reset-modal-error').hidden = true;
  });
  $('form-reset-data')?.addEventListener('submit', event => {
    event.preventDefault();
    submitResetDataForm();
  });

  const defaultView = () => (matchMedia('(max-width: 760px)').matches ? 'cards' : 'table');
  const lapPref = readStorage(LEMBUR_LAP_VIEW_KEY, null);
  const dhPref = readStorage(LEMBUR_DH_VIEW_KEY, null);
  setLemburLapViewMode(['table', 'cards'].includes(lapPref) ? lapPref : defaultView(), false);
  setLemburHadirViewMode(['table', 'cards'].includes(dhPref) ? dhPref : defaultView(), false);

  $('btn-module-wfa')?.addEventListener('click', () => switchModule('wfa'));
  $('btn-module-lembur')?.addEventListener('click', () => switchModule('lembur'));
  $('btn-module-settings')?.addEventListener('click', () => switchModule('settings'));
  document.querySelector('.brand')?.addEventListener('click', event => {
    event.preventDefault();
    switchModule('wfa');
    if (typeof switchTab === 'function') switchTab('schedule');
  });
  $('btn-profile-shortcut')?.addEventListener('click', () => {
    if ($('module-wfa')?.hidden) switchModule('wfa');
  }, true);

  ['laporan', 'hadir', 'spkl', 'settings'].forEach(tab => {
    $(`lembur-btn-${tab}`)?.addEventListener('click', () => switchLemburTab(tab));
  });
  $('form-lembur-settings')?.addEventListener('submit', event => event.preventDefault());

  const lemburTablist = $('module-lembur')?.querySelector('[role="tablist"]');
  lemburTablist?.addEventListener('keydown', event => {
    const tabs = [...lemburTablist.querySelectorAll('[role="tab"]')];
    const idx = tabs.indexOf(document.activeElement);
    if (idx < 0 || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (idx + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    tabs[next].click();
    tabs[next].focus();
  });

  document.addEventListener('click', event => {
    ['lembur-print-menu', 'lembur-preview-menu', 'lembur-export-menu'].forEach(id => {
      const el = $(id);
      if (el && !el.contains(event.target)) el.open = false;
    });
  });

  // View switches & search/filters
  $('btn-lembur-lap-table')?.addEventListener('click', () => setLemburLapViewMode('table'));
  $('btn-lembur-lap-cards')?.addEventListener('click', () => setLemburLapViewMode('cards'));
  $('lembur-laporan-search')?.addEventListener('input', event => {
    lemburState.lapSearch = event.target.value.toLowerCase().trim();
    renderLemburLaporan();
  });
  $('btn-lembur-laporan-clear-search')?.addEventListener('click', () => {
    lemburState.lapSearch = '';
    $('lembur-laporan-search').value = '';
    renderLemburLaporan();
  });

  $('btn-lembur-hadir-table')?.addEventListener('click', () => setLemburHadirViewMode('table'));
  $('btn-lembur-hadir-cards')?.addEventListener('click', () => setLemburHadirViewMode('cards'));
  $('lembur-hadir-search')?.addEventListener('input', event => {
    lemburState.hadirSearch = event.target.value.toLowerCase().trim();
    renderLemburDaftarHadir();
  });
  $('lembur-hadir-date-filter')?.addEventListener('change', event => {
    lemburState.hadirDateFilter = event.target.value;
    renderLemburDaftarHadir();
  });
  $('btn-lembur-hadir-clear-filter')?.addEventListener('click', () => {
    lemburState.hadirSearch = '';
    lemburState.hadirDateFilter = 'ALL';
    $('lembur-hadir-search').value = '';
    $('lembur-hadir-date-filter').value = 'ALL';
    renderLemburDaftarHadir();
  });

  // Period controls
  $('btn-lembur-period-shortcut')?.addEventListener('click', () => openLemburPeriodDialog());
  $('btn-lembur-new-period')?.addEventListener('click', () => openLemburPeriodDialog());
  $('lembur-saved-period')?.addEventListener('change', event => {
    const val = event.target.value;
    if (!val) return;
    const [y, m] = val.split('-').map(Number);
    if (y && m) switchLemburPeriod(y, m);
  });
  $('lembur-create-month')?.addEventListener('change', updateLemburCreateModalState);
  $('lembur-create-year')?.addEventListener('input', updateLemburCreateModalState);
  $('lembur-create-year')?.addEventListener('change', updateLemburCreateModalState);
  $('form-lembur-create-period')?.addEventListener('submit', event => {
    event.preventDefault();
    submitLemburCreatePeriod();
  });
  $('btn-close-lembur-period')?.addEventListener('click', () => $('modal-lembur-period').close());
  $('btn-cancel-lembur-period')?.addEventListener('click', () => $('modal-lembur-period').close());
  $('btn-lembur-reload')?.addEventListener('click', () => initLembur(lemburState.year, lemburState.month));

  // Header & SPKL settings
  const headerFieldMap = {
    'lembur-instansi-header': 'instansi_header',
    'lembur-instansi-lengkap': 'instansi_lengkap',
    'lembur-satuan-kerja': 'satuan_kerja',
    'lembur-nomor-spkl': 'nomor_spkl',
    'lembur-kota-ttd': 'kota_ttd',
    'lembur-tanggal-penetapan': 'tanggal_penetapan',
    'lembur-unit1': 'unit_ttd_baris1',
    'lembur-unit2': 'unit_ttd_baris2',
    'lembur-jabatan-atasan': 'jabatan_atasan',
    'lembur-nama-atasan': 'nama_atasan',
    'lembur-nip-atasan': 'nip_atasan',
    'lembur-nama-pelaksana': 'nama_pelaksana',
  };
  Object.entries(headerFieldMap).forEach(([id, key]) => {
    $(id)?.addEventListener('input', event => {
      lemburState.header[key] = event.target.value;
      updateLemburStats();
      queueLemburSave();
    });
  });

  $('lembur-status-atasan')?.addEventListener('change', event => {
    lemburState.header.status_atasan = event.target.value === 'PPPK' ? 'PPPK' : 'PNS';
    queueLemburSave();
  });

  $('lembur-show-header-logo')?.addEventListener('change', event => {
    lemburState.header.show_header_logo = event.target.checked;
    renderLemburLogoPreview();
    queueLemburSave();
  });
  $('lembur-logo-align')?.addEventListener('change', event => {
    lemburState.header.header_logo_align = event.target.value;
    queueLemburSave();
  });
  $('lembur-logo-size')?.addEventListener('change', event => {
    lemburState.header.header_logo_size = event.target.value;
    queueLemburSave();
  });
  $('lembur-header-logo-file')?.addEventListener('change', event => {
    const file = event.target.files[0];
    event.target.value = '';
    uploadLemburLogo(file);
  });
  $('btn-lembur-reset-logo')?.addEventListener('click', () => {
    lemburState.header.header_logo_id = '';
    renderLemburLogoPreview();
    queueLemburSave();
    showToast('Logo header dikembalikan ke logo bawaan Bawaslu.', 'info');
  });

  $('lembur-paraf-atasan-file')?.addEventListener('change', event => {
    const file = event.target.files[0];
    event.target.value = '';
    uploadLemburSignature(file, 'paraf_atasan_id');
  });
  $('btn-lembur-remove-paraf')?.addEventListener('click', () => {
    lemburState.header.paraf_atasan_id = '';
    renderLemburSignaturePreviews();
    queueLemburSave();
  });
  $('lembur-ttd-pelaksana-file')?.addEventListener('change', event => {
    const file = event.target.files[0];
    event.target.value = '';
    uploadLemburSignature(file, 'ttd_pelaksana_id');
  });
  $('btn-lembur-remove-ttd')?.addEventListener('click', () => {
    lemburState.header.ttd_pelaksana_id = '';
    renderLemburSignaturePreviews();
    queueLemburSave();
  });

  $('btn-lembur-import-wfa')?.addEventListener('click', () => {
    const wfa = appState.pegawai || {};
    if (wfa.kota_ttd) lemburState.header.kota_ttd = wfa.kota_ttd;
    if (wfa.nama) lemburState.header.nama_pelaksana = wfa.nama;
    if (wfa.paraf_id) lemburState.header.paraf_atasan_id = wfa.paraf_id;
    if (wfa.nama && !lemburState.pegawai_lembur.some(p => p.nama.trim().toLowerCase() === wfa.nama.trim().toLowerCase())) {
      const lastDay = new Date(lemburState.year, lemburState.month, 0).getDate();
      lemburState.pegawai_lembur.push({
        id: lemburUid('peg'),
        nama: wfa.nama,
        status_pegawai: wfa.status_pegawai === 'PPPK' ? 'PPPK' : 'PNS',
        nip: wfa.nip || '',
        tanggal_penugasan: `01 s.d ${String(lastDay).padStart(2, '0')}`,
        uraian_spkl: '',
      });
    }
    renderLemburAll();
    queueLemburSave();
    showToast('Profil pegawai dan paraf diimpor dari pengaturan WFA.', 'success');
  });

  $('btn-lembur-add-emp')?.addEventListener('click', () => {
    const lastDay = new Date(lemburState.year, lemburState.month, 0).getDate();
    lemburState.pegawai_lembur.push({
      id: lemburUid('peg'),
      nama: '',
      status_pegawai: 'PNS',
      nip: '',
      tanggal_penugasan: `01 s.d ${String(lastDay).padStart(2, '0')}`,
      uraian_spkl: '',
    });
    renderLemburSpklEmployees();
    updateLemburStats();
    queueLemburSave();
  });

  $('btn-lembur-auto-range')?.addEventListener('click', () => {
    const days = lemburState.daftar_hadir
      .map(dh => (dh.tanggal_iso || '').split('-')[2])
      .map(Number)
      .filter(n => n >= 1 && n <= 31)
      .sort((a, b) => a - b);
    const rangeStr = days.length
      ? `${String(days[0]).padStart(2, '0')} s.d ${String(days[days.length - 1]).padStart(2, '0')}`
      : `01 s.d ${String(new Date(lemburState.year, lemburState.month, 0).getDate()).padStart(2, '0')}`;
    lemburState.pegawai_lembur.forEach(emp => { emp.tanggal_penugasan = rangeStr; });
    renderLemburSpklEmployees();
    queueLemburSave();
    showToast(`Rentang tanggal penugasan diperbarui ke "${rangeStr}".`, 'success');
  });

  const handleSpklFieldUpdate = event => {
    const t = event.target;
    if (!t.matches('[data-spkl-field]')) return;
    const emp = lemburState.pegawai_lembur[Number(t.dataset.spklIdx)];
    if (!emp) return;
    emp[t.dataset.spklField] = t.value;
    if (t.dataset.spklField === 'status_pegawai') {
      const nipEl = t.parentElement?.querySelector('[data-spkl-field="nip"]');
      if (nipEl) nipEl.placeholder = t.value === 'PPPK' ? 'NIPPPK (opsional)' : 'NIP (opsional)';
    }
    updateLemburStats();
    queueLemburSave();
  };
  $('lembur-spkl-tbody')?.addEventListener('input', handleSpklFieldUpdate);
  $('lembur-spkl-tbody')?.addEventListener('change', handleSpklFieldUpdate);
  $('lembur-spkl-tbody')?.addEventListener('click', event => {
    const btn = event.target.closest('[data-spkl-delete]');
    if (!btn) return;
    lemburState.pegawai_lembur.splice(Number(btn.dataset.spklDelete), 1);
    renderLemburSpklEmployees();
    updateLemburStats();
    queueLemburSave();
  });

  // Tab 1 Laporan inline editing & action buttons (NO re-render on input!)
  $('lembur-laporan-tbody')?.addEventListener('input', event => {
    const t = event.target;
    if (!t.matches('[data-lap-field]')) return;
    const idx = Number(t.dataset.lapIdx);
    const item = lemburState.laporan[idx];
    if (!item) return;
    item[t.dataset.lapField] = t.value;
    const cardMirror = document.querySelector(`[data-lap-card="${idx}"] [data-lap-card-field="${t.dataset.lapField}"]`);
    if (cardMirror) cardMirror.textContent = t.value || 'Belum diisi';
    updateLemburStats();
    queueLemburSave();
  });

  $('lembur-tab-laporan')?.addEventListener('click', async event => {
    const editBtn = event.target.closest('[data-lap-edit]');
    if (editBtn) return openLemburLaporanEditor(Number(editBtn.dataset.lapEdit));
    const photoBtn = event.target.closest('[data-lap-photo]');
    if (photoBtn) return openLemburPhotoDialog(Number(photoBtn.dataset.lapPhoto));
    const prevBtn = event.target.closest('[data-lap-preview]');
    if (prevBtn) return previewLembur('laporan', Number(prevBtn.dataset.lapPreview));
    const printBtn = event.target.closest('[data-lap-print]');
    if (printBtn && await previewLembur('laporan', Number(printBtn.dataset.lapPrint))) await printReport();
  });

  $('btn-lembur-add-laporan')?.addEventListener('click', () => {
    const dayNum = Math.min(28, lemburState.laporan.length + 1);
    const iso = `${lemburState.year}-${String(lemburState.month).padStart(2, '0')}-${String(dayNum).padStart(2, '0')}`;
    lemburState.laporan.push({
      id: lemburUid('lap'),
      tanggal_iso: iso,
      tanggal_label: lemburFormatTanggalId(iso),
      maksud_tujuan: '',
      proses_kegiatan: '',
      penutup: LEMBUR_DEFAULT_PENUTUP,
      nama_pelaksana: lemburState.header.nama_pelaksana || '',
      ttd_id: '',
      documentation: [],
    });
    renderLemburLaporan();
    queueLemburSave();
  });

  $('btn-lembur-sync-from-hadir')?.addEventListener('click', () => {
    let added = 0;
    lemburState.daftar_hadir.forEach(dh => {
      const exists = lemburState.laporan.some(l => (l.tanggal_iso && l.tanggal_iso === dh.tanggal_iso) || (l.tanggal_label && l.tanggal_label === dh.tanggal_label));
      if (exists) return;
      const uraianGabungan = (dh.entries || []).map(e => e.uraian_kegiatan).filter(Boolean).join('\n');
      lemburState.laporan.push({
        id: lemburUid('lap'),
        tanggal_iso: dh.tanggal_iso,
        tanggal_label: dh.tanggal_label || lemburFormatTanggalId(dh.tanggal_iso),
        maksud_tujuan: '',
        proses_kegiatan: uraianGabungan,
        penutup: LEMBUR_DEFAULT_PENUTUP,
        nama_pelaksana: lemburState.header.nama_pelaksana || '',
        ttd_id: '',
        documentation: [],
      });
      added++;
    });
    if (added) {
      renderLemburLaporan();
      queueLemburSave();
      showToast(`${added} laporan baru disinkronkan dari Daftar Hadir.`, 'success');
    } else {
      showToast('Seluruh tanggal Daftar Hadir sudah memiliki Laporan Pelaksanaan.', 'info');
    }
  });

  // Tab 2 Daftar Hadir inline editing & action buttons (NO re-render on input!)
  const handleDhFieldUpdate = event => {
    const t = event.target;
    if (!t.matches('[data-dh-field]')) return;
    const dh = lemburState.daftar_hadir[Number(t.dataset.dhIdx)];
    const ent = dh?.entries?.[Number(t.dataset.dhEntry)];
    if (!ent) return;
    ent[t.dataset.dhField] = t.value;
    if (t.dataset.dhField === 'status_pegawai') {
      const nipInput = t.parentElement?.querySelector('[data-dh-field="nip"]');
      if (nipInput) nipInput.placeholder = t.value === 'PPPK' ? 'NIPPPK (opsional)' : 'NIP (opsional)';
    }
    if (t.dataset.dhField === 'nama') {
      const match = lemburState.pegawai_lembur.find(p => p.nama.trim().toLowerCase() === t.value.trim().toLowerCase());
      if (match) {
        if (!ent.nip && match.nip) {
          ent.nip = match.nip;
          const nipInput = t.closest('td')?.querySelector('[data-dh-field="nip"]');
          if (nipInput) nipInput.value = ent.nip;
        }
        if (match.status_pegawai) {
          ent.status_pegawai = match.status_pegawai === 'PPPK' ? 'PPPK' : 'PNS';
          const stSelect = t.closest('td')?.querySelector('[data-dh-field="status_pegawai"]');
          const nipInput = t.closest('td')?.querySelector('[data-dh-field="nip"]');
          if (stSelect) stSelect.value = ent.status_pegawai;
          if (nipInput) nipInput.placeholder = ent.status_pegawai === 'PPPK' ? 'NIPPPK (opsional)' : 'NIP (opsional)';
        }
      }
    }
    if (['mulai', 'selesai', 'nama'].includes(t.dataset.dhField)) {
      renderLemburMetrics();
    }
    queueLemburSave();
  };
  $('lembur-hadir-tbody')?.addEventListener('input', handleDhFieldUpdate);
  $('lembur-hadir-tbody')?.addEventListener('change', handleDhFieldUpdate);

  $('lembur-tab-hadir')?.addEventListener('click', event => {
    const addEntryBtn = event.target.closest('[data-dh-add-entry]');
    if (addEntryBtn) {
      const dh = lemburState.daftar_hadir[Number(addEntryBtn.dataset.dhAddEntry)];
      if (dh) {
        dh.entries.push({ nama: '', status_pegawai: 'PNS', nip: '', mulai: '17:00', selesai: '20:00', uraian_kegiatan: '' });
        renderLemburDaftarHadir();
        queueLemburSave();
      }
      return;
    }
    const editBtn = event.target.closest('[data-dh-edit]');
    if (editBtn) {
      const [dIdx, eIdx] = editBtn.dataset.dhEdit.split(':').map(Number);
      return openLemburHadirEditor(dIdx, eIdx);
    }
    const delEntryBtn = event.target.closest('[data-dh-del-entry]');
    if (delEntryBtn) {
      const [dIdx, eIdx] = delEntryBtn.dataset.dhDelEntry.split(':').map(Number);
      return deleteLemburHadirEntry(dIdx, eIdx);
    }
    const delDateBtn = event.target.closest('[data-dh-delete]');
    if (delDateBtn) {
      const idx = Number(delDateBtn.dataset.dhDelete);
      if (confirm('Hapus tanggal Daftar Hadir Lembur ini?')) {
        lemburState.daftar_hadir.splice(idx, 1);
        renderLemburDaftarHadir();
        queueLemburSave();
      }
    }
  });

  $('btn-lembur-add-hadir')?.addEventListener('click', () => {
    const prefix = `${lemburState.year}-${String(lemburState.month).padStart(2, '0')}-`;
    const usedDays = new Set(lemburState.daftar_hadir.map(d => (d.tanggal_iso || '').startsWith(prefix) ? Number(d.tanggal_iso.slice(8, 10)) : 0).filter(Boolean));
    const maxDay = new Date(lemburState.year, lemburState.month, 0).getDate();
    let dayNum = Math.max(0, ...usedDays) + 1;
    if (dayNum > maxDay) dayNum = Array.from({ length: maxDay }, (_, i) => i + 1).find(n => !usedDays.has(n)) || maxDay;
    const iso = `${prefix}${String(dayNum).padStart(2, '0')}`;
    const entries = lemburState.pegawai_lembur.length
      ? lemburState.pegawai_lembur.map(emp => ({ nama: emp.nama, status_pegawai: emp.status_pegawai === 'PPPK' ? 'PPPK' : 'PNS', nip: emp.nip, mulai: '17:00', selesai: '20:00', uraian_kegiatan: '' }))
      : [{ nama: lemburState.header.nama_pelaksana || '', status_pegawai: 'PNS', nip: '', mulai: '17:00', selesai: '20:00', uraian_kegiatan: '' }];
    lemburState.daftar_hadir.push({ id: lemburUid('dh'), tanggal_iso: iso, tanggal_label: lemburFormatTanggalId(iso), entries });
    renderLemburDaftarHadir();
    queueLemburSave();
  });

  $('btn-lembur-hadir-fill-all')?.addEventListener('click', () => {
    let added = 0;
    lemburState.daftar_hadir.forEach(dh => {
      lemburState.pegawai_lembur.forEach(emp => {
        if (emp.nama && !dh.entries.some(e => (e.nama || '').trim().toLowerCase() === emp.nama.trim().toLowerCase())) {
          dh.entries.push({ nama: emp.nama, nip: emp.nip, mulai: '17:00', selesai: '20:00', uraian_kegiatan: emp.uraian_spkl || '' });
          added++;
        }
      });
    });
    if (added) {
      renderLemburDaftarHadir();
      queueLemburSave();
      showToast(`${added} baris pegawai SPKL ditambahkan ke Daftar Hadir.`, 'success');
    } else {
      showToast('Seluruh pegawai SPKL sudah tercantum pada Daftar Hadir.', 'info');
    }
  });

  // Modals: Laporan Edit
  $('lembur-edit-date')?.addEventListener('change', event => {
    $('lembur-edit-label').value = lemburFormatTanggalId(event.target.value);
  });
  $('form-lembur-laporan-edit')?.addEventListener('submit', event => { event.preventDefault(); saveLemburLaporanEditor(); });
  $('btn-close-lembur-edit')?.addEventListener('click', () => $('modal-lembur-laporan-edit').close());
  $('btn-cancel-lembur-edit')?.addEventListener('click', () => $('modal-lembur-laporan-edit').close());
  $('btn-lembur-edit-copy')?.addEventListener('click', () => {
    const prev = lemburState.laporan[lemburEditingLapIndex - 1];
    if (!prev) return;
    $('lembur-edit-maksud').value = prev.maksud_tujuan || '';
    $('lembur-edit-proses').value = prev.proses_kegiatan || '';
    $('lembur-edit-penutup').value = prev.penutup || LEMBUR_DEFAULT_PENUTUP;
    showToast('Teks disalin dari laporan sebelumnya.', 'info');
  });
  $('btn-lembur-edit-delete')?.addEventListener('click', () => {
    if (lemburEditingLapIndex === null) return;
    if (confirm('Hapus laporan pelaksanaan lembur ini?')) {
      lemburState.laporan.splice(lemburEditingLapIndex, 1);
      $('modal-lembur-laporan-edit').close();
      renderLemburLaporan();
      queueLemburSave();
    }
  });

  // Modals: Photo Upload
  $('lembur-photo-file')?.addEventListener('change', event => {
    const files = [...event.target.files];
    event.target.value = '';
    addLemburPhotoFiles(files);
  });
  $('lembur-photo-list')?.addEventListener('click', event => {
    const btn = event.target.closest('[data-lembur-remove-photo]');
    if (btn && !lemburPhotoBusy) {
      lemburPhotoEntries.splice(Number(btn.dataset.lemburRemovePhoto), 1);
      $('lembur-photo-error').hidden = true;
      renderLemburPhotoDialog();
    }
  });
  $('form-lembur-photo')?.addEventListener('submit', event => { event.preventDefault(); saveLemburPhotos(); });
  $('btn-close-lembur-photo')?.addEventListener('click', () => { if (!lemburPhotoBusy) $('modal-lembur-photo-dialog').close(); });
  $('btn-cancel-lembur-photo')?.addEventListener('click', () => { if (!lemburPhotoBusy) $('modal-lembur-photo-dialog').close(); });

  // Modals: Daftar Hadir Edit
  $('lembur-dh-edit-date')?.addEventListener('change', event => {
    $('lembur-dh-edit-label').value = lemburFormatTanggalId(event.target.value);
  });
  $('form-lembur-hadir-edit')?.addEventListener('submit', event => { event.preventDefault(); saveLemburHadirEditor(); });
  $('btn-close-lembur-dh-edit')?.addEventListener('click', () => $('modal-lembur-hadir-edit').close());
  $('btn-cancel-lembur-dh-edit')?.addEventListener('click', () => $('modal-lembur-hadir-edit').close());
  $('btn-lembur-dh-edit-delete')?.addEventListener('click', () => {
    if (!lemburEditingDh) return;
    const { dhIdx, entryIdx } = lemburEditingDh;
    $('modal-lembur-hadir-edit').close();
    deleteLemburHadirEntry(dhIdx, entryIdx);
  });

  // Preview & Export & Direct Print
  $('btn-lembur-preview-laporan')?.addEventListener('click', () => previewLembur('laporan'));
  $('btn-lembur-preview-spkl')?.addEventListener('click', () => previewLembur('spkl'));
  $('btn-wfa-direct-print')?.addEventListener('click', async () => {
    $('export-menu')?.removeAttribute('open');
    if (!appState.ready || !appState.items.length) return showToast('Tambahkan kegiatan untuk mencetak.', 'info');
    if (profileChanged()) return showToast('Simpan perubahan profil sebelum mencetak.', 'error');
    $('modal-preview-title').textContent = 'Pratinjau laporan';
    $('preview-caption').textContent = `${appState.items.length} kegiatan · ${reportPageCount(appState.items)} halaman · Legal landscape`;
    openDialog('modal-preview-dialog');
    if (await renderPreviewSheets(appState.items)) await printReport();
  });
  $('btn-lembur-print-laporan')?.addEventListener('click', async () => {
    $('lembur-print-menu')?.removeAttribute('open');
    if (await previewLembur('laporan')) await printReport();
  });
  $('btn-lembur-print-spkl')?.addEventListener('click', async () => {
    $('lembur-print-menu')?.removeAttribute('open');
    if (await previewLembur('spkl')) await printReport();
  });
  [
    ['btn-lembur-export-laporan-pdf', 'laporan-pdf'],
    ['btn-lembur-export-laporan-docx', 'laporan-docx'],
    ['btn-lembur-export-spkl-xlsx', 'spkl-xlsx'],
    ['btn-lembur-export-spkl-pdf', 'spkl-pdf'],
    ['btn-lembur-export-spkl-docx', 'spkl-docx'],
    ['btn-lembur-export-zip', 'zip'],
    ['btn-lembur-save-local', 'local'],
  ].forEach(([id, kind]) => $(id)?.addEventListener('click', () => exportLembur(kind)));

  window.addEventListener('beforeunload', event => {
    if (lemburState.dirty || lemburState.savePromise) {
      event.preventDefault();
      event.returnValue = '';
    }
  });

  const savedModule = readStorage(LEMBUR_MODULE_KEY, 'wfa');
  if (savedModule === 'lembur' || savedModule === 'settings') {
    switchModule(savedModule);
  }
});
