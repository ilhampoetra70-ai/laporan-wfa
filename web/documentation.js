/* Images stay on the local server; only small references enter the browser draft. */
const PRINT_ROTATE_KEY = 'wfa_print_rotate_v1';
let documentationItem = null;
let documentationEntries = [];
let documentationBaseline = '';
let documentationBusy = false;
let previewPageSpec = { widthIn: 14, heightIn: 8.5 };

function documentationURL(entry) { return /^[a-f0-9]{64}$/.test(entry?.id) ? `/api/documentation/${entry.id}.jpg` : ''; }
function reportPageCount(items) { return items.reduce((total, item) => total + 2 + (item.documentation?.length || 0), 0); }
function updatePreviewPageSpec(pages) {
  const first = Array.isArray(pages) && pages[0];
  if (first && Number(first.width) > 0 && Number(first.height) > 0) {
    previewPageSpec = { widthIn: Number(first.width) / 72, heightIn: Number(first.height) / 72 };
  } else {
    previewPageSpec = { widthIn: 14, heightIn: 8.5 };
  }
  applyPrintLayout();
}
function applyPrintLayout() {
  const rotate = $('preview-print-rotate')?.value === 'rotate';
  const w = previewPageSpec.widthIn.toFixed(4);
  const h = previewPageSpec.heightIn.toFixed(4);
  let styleEl = document.getElementById('dynamic-print-page-style');
  if (!styleEl) {
    styleEl = document.createElement('style');
    styleEl.id = 'dynamic-print-page-style';
    document.head.appendChild(styleEl);
  }
  styleEl.textContent = rotate
    ? `@media print {
  @page { size: ${h}in ${w}in; margin: 0; }
  #modal-preview-dialog .document-sheet, #modal-preview-dialog .preview-actual-size .document-sheet { position: relative !important; width: ${h}in !important; height: ${w}in !important; overflow: hidden !important; }
  #modal-preview-dialog .report-page-image { position: absolute !important; top: 50% !important; left: 50% !important; width: ${w}in !important; height: ${h}in !important; max-width: none !important; object-fit: contain !important; transform: translate(-50%, -50%) rotate(90deg) !important; transform-origin: center center !important; }
}`
    : `@media print {
  @page { size: ${w}in ${h}in; margin: 0; }
  #modal-preview-dialog .document-sheet, #modal-preview-dialog .preview-actual-size .document-sheet { width: ${w}in !important; height: ${h}in !important; overflow: hidden !important; }
  #modal-preview-dialog .report-page-image { width: 100% !important; height: 100% !important; object-fit: contain !important; transform: none !important; }
}`;
  const caption = $('preview-caption');
  if (caption) {
    const baseText = caption.textContent.replace(/\s· Mode cetak diputar 90°$/, '');
    caption.textContent = rotate ? `${baseText} · Mode cetak diputar 90°` : baseText;
  }
}
function openPreviewPDF() {
  if (!previewPDFURL) return;
  const viewer = window.open(previewPDFURL, '_blank');
  if (viewer) viewer.opener = null;
  else showToast('Izinkan tab baru untuk membuka PDF, lalu gunakan tombol cetak pada penampil PDF.', 'error');
}
async function loadDocumentationImages() {
  const images = [...document.querySelectorAll('#modal-sheets-body img')];
  images.forEach(img => { img.loading = 'eager'; });
  await Promise.all(images.map(image => {
    if (image.complete) return image.decode().catch(() => {});
    return new Promise(resolve => {
      image.addEventListener('load', () => image.decode().catch(() => {}).finally(resolve), { once: true });
      image.addEventListener('error', resolve, { once: true });
    });
  }));
}
async function printReport() {
  const body = $('modal-sheets-body');
  if (!$('modal-preview-dialog')?.open || body?.dataset.ready !== 'true') {
    showToast('Tunggu pratinjau selesai disiapkan sebelum mencetak.', 'info');
    return;
  }
  const btn = $('btn-print-report');
  if (btn) btn.disabled = true;
  try {
    applyPrintLayout();
    await loadDocumentationImages();
    const prevZoom = document.documentElement.style.zoom;
    document.documentElement.style.zoom = '';
    let restored = false;
    const restoreZoom = () => {
      if (restored) return;
      restored = true;
      document.documentElement.style.zoom = prevZoom;
    };
    window.addEventListener('afterprint', restoreZoom, { once: true });
    setTimeout(restoreZoom, 1500);
    window.print();
    restoreZoom();
  } finally {
    if (btn && body?.dataset.ready === 'true') btn.disabled = false;
  }
}
function documentationDirty() { return JSON.stringify(documentationEntries) !== documentationBaseline; }
function documentationError(message = '') { $('documentation-error').textContent = message; $('documentation-error').hidden = !message; }
function renderDocumentation() {
  $('documentation-count').textContent = `${documentationEntries.length} dari 5 gambar`;
  $('documentation-list').innerHTML = documentationEntries.length ? documentationEntries.map((entry, index) => `<figure class="documentation-entry"><img src="${escapeHtml(entry.data || documentationURL(entry))}" alt="${escapeHtml(entry.name)}"><figcaption><strong>${escapeHtml(entry.name)}</strong><span>${(3.3 * entry.width / entry.height).toLocaleString('id-ID', { maximumFractionDigits: 2 })} × 3,3 inci · Rasio terkunci</span></figcaption><button type="button" class="btn btn-icon" data-remove-documentation="${index}" aria-label="Lepas gambar ${escapeHtml(entry.name)}" title="Lepas dari kegiatan">${icon('trash')}</button></figure>`).join('') : '<div class="documentation-empty">Belum ada gambar dokumentasi.<span>Pilih gambar hasil kerja untuk kegiatan ini.</span></div>';
  $('documentation-file').disabled = documentationBusy || documentationEntries.length >= 5;
  $('btn-save-documentation').disabled = documentationBusy;
  $('btn-save-documentation').textContent = documentationBusy ? 'Menyimpan gambar…' : 'Simpan dokumentasi';
  $('documentation-list').querySelectorAll('button').forEach(button => { button.disabled = documentationBusy; });
  $('form-documentation').setAttribute('aria-busy', String(documentationBusy));
}
function openDocumentation(index) {
  if (!appState.items[index]) return;
  documentationItem = appState.items[index];
  documentationEntries = structuredClone(documentationItem.documentation || []);
  documentationBaseline = JSON.stringify(documentationEntries);
  $('documentation-caption').textContent = `${documentationItem.tanggal} ${NAMA_BULAN[documentationItem.bulan]} ${documentationItem.tahun} · ${documentationItem.hari.replace("Jum'at", 'Jumat')}`;
  $('documentation-file').value = ''; documentationError(); renderDocumentation(); openDialog('modal-documentation-dialog');
}
function closeDocumentation() {
  if (documentationBusy) return;
  if (documentationDirty() && !confirm('Dokumentasi belum disimpan. Tutup dan abaikan perubahan gambar?')) return;
  const index = appState.items.indexOf(documentationItem);
  $('modal-documentation-dialog').close();
  document.querySelector(`[data-documentation-index="${index}"]`)?.focus({ preventScroll: true });
  documentationItem = null; documentationEntries = [];
}
async function prepareDocumentation(file) {
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) throw new Error(`${file.name}: pilih JPG, PNG, atau WebP maksimal 10 MB.`);
  const url = URL.createObjectURL(file), image = new Image();
  try {
    image.src = url; await image.decode();
    if (image.naturalWidth * image.naturalHeight > 40000000) throw new Error(`${file.name}: gambar terlalu besar. Gunakan gambar maksimal 40 megapiksel.`);
    if (image.naturalWidth / image.naturalHeight > 3.8) throw new Error(`${file.name}: gambar terlalu lebar untuk tinggi 3,3 inci. Rasio maksimal 3,8:1.`);
    const scale = Math.min(1, 2400 / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement('canvas'); canvas.width = Math.max(1, Math.round(image.naturalWidth * scale)); canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const context = canvas.getContext('2d'); context.fillStyle = 'white'; context.fillRect(0, 0, canvas.width, canvas.height); context.drawImage(image, 0, 0, canvas.width, canvas.height);
    return { name: file.name.slice(0, 180), width: canvas.width, height: canvas.height, data: canvas.toDataURL('image/jpeg', .92) };
  } catch (error) { throw new Error(error.message.includes(file.name) ? error.message : `${file.name}: file gambar tidak dapat dibaca. Pilih gambar lain.`); }
  finally { URL.revokeObjectURL(url); }
}
async function addDocumentationFiles(files) {
  if (!files.length || documentationBusy) return;
  documentationError();
  if (documentationEntries.length + files.length > 5) return documentationError('Maksimal 5 gambar per kegiatan. Pilih lebih sedikit gambar atau lepas gambar yang tidak diperlukan.');
  documentationBusy = true; renderDocumentation();
  try {
    // Prepare the whole selection first; one unreadable image leaves the list intact.
    const prepared = [];
    for (const file of files) prepared.push(await prepareDocumentation(file));
    documentationEntries.push(...prepared);
  } catch (error) { documentationError(error.message); }
  finally { documentationBusy = false; $('documentation-file').value = ''; renderDocumentation(); }
}
async function saveDocumentation() {
  if (documentationBusy || !documentationItem) return;
  documentationBusy = true; documentationError(); renderDocumentation();
  try {
    for (let index = 0; index < documentationEntries.length; index++) {
      const entry = documentationEntries[index];
      if (entry.data) documentationEntries[index] = await fetchJSON('/api/documentation', postOptions({ name: entry.name, data: entry.data }));
    }
    if (!appState.items.includes(documentationItem)) throw new Error('Kegiatan sudah berubah. Buka kembali dokumentasi pada kegiatan yang sesuai.');
    const prevItems = appState.items, prevItem = documentationItem;
    const items = prevItems.map(item => item === prevItem ? { ...item, documentation: structuredClone(documentationEntries) } : item);
    appState.items = items;
    documentationItem = items[prevItems.indexOf(prevItem)];
    const stored = persistDraft();
    saveLastSession();
    if (typeof flushWorkspace === 'function') {
      const flushed = await flushWorkspace();
      if (!flushed) throw new Error((typeof diskError !== 'undefined' && diskError) || 'Perubahan belum tersimpan ke berkas lokal. Coba Simpan dokumentasi lagi.');
    } else if (!stored) {
      throw new Error('Gambar sudah diunggah, tetapi kaitan dengan kegiatan belum tersimpan. Coba Simpan dokumentasi lagi.');
    }
    draftSaveFailed = false;
    documentationBaseline = JSON.stringify(documentationEntries);
    renderScheduleView();
    documentationBusy = false; closeDocumentation(); showToast('Dokumentasi disimpan. Gambar akan dicetak setinggi 3,3 inci dengan rasio asli.', 'success');
  } catch (error) { documentationError(`Dokumentasi belum tersimpan. ${error.message}`); }
  finally { documentationBusy = false; renderDocumentation(); }
}
function setupDocumentation() {
  $('documentation-file').addEventListener('change', event => addDocumentationFiles([...event.target.files]));
  $('form-documentation').addEventListener('submit', event => { event.preventDefault(); saveDocumentation(); });
  $('btn-close-documentation').addEventListener('click', closeDocumentation);
  $('btn-cancel-documentation').addEventListener('click', closeDocumentation);
  const rotateSel = $('preview-print-rotate');
  if (rotateSel) {
    const savedRotate = readStorage(PRINT_ROTATE_KEY, 'normal');
    rotateSel.value = savedRotate === 'rotate' ? 'rotate' : 'normal';
    rotateSel.addEventListener('change', () => {
      store(PRINT_ROTATE_KEY, rotateSel.value === 'rotate' ? 'rotate' : 'normal');
      applyPrintLayout();
    });
    applyPrintLayout();
  }
  $('documentation-list').addEventListener('click', event => {
    const button = event.target.closest('[data-remove-documentation]');
    if (button && !documentationBusy) { documentationEntries.splice(Number(button.dataset.removeDocumentation), 1); documentationError(); renderDocumentation(); $('documentation-file').focus(); }
  });
  window.addEventListener('beforeunload', event => {
    if ($('modal-documentation-dialog').open && (documentationDirty() || documentationBusy)) { event.preventDefault(); event.returnValue = ''; }
  });
}
