// Shared report presets and official document rendering.
const NAMA_BULAN = [
  "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
  "Juli", "Agustus", "September", "Oktober", "November", "Desember"
];

// Preset Standar Instansi Bawaslu
const DEFAULT_PRESETS = [
  {
    label: "Program OBESITAS Bawaslu Sulteng",
    rincian: "Mengikuti Program OBESITAS Bawaslu Provinsi Sulawesi Tengah",
    output: "Dokumentasi semasa mengikuti Program OBESITAS pada hari {hari} tanggal {tanggal}"
  },
  {
    label: "Zoom Koordinasi IKP (Indeks Kerawanan Pemilu)",
    rincian: "Mengikuti rapat online / Zoom koordinasi Indeks Kerawanan Pemilu (IKP) Bawaslu",
    output: "Laporan dan dokumentasi pelaksanaan Zoom koordinasi IKP Bawaslu tanggal {tanggal}"
  },
  {
    label: "Pengawasan Pemutakhiran Data Pemilih (PDPB)",
    rincian: "Menyusun rekapitulasi data hasil pengawasan pemutakhiran Daftar Pemilih Berkelanjutan (PDPB)",
    output: "Tersusunnya rekapitulasi data hasil pengawasan PDPB tanggal {tanggal}"
  },
  {
    label: "Konten Edukasi / Kehumasan Media Sosial",
    rincian: "Melakukan publikasi dan unggahan konten edukasi pengawasan partisipatif pemilih pada media sosial Bawaslu Tojo Una-Una",
    output: "Terunggahnya konten edukasi pengawasan partisipatif di kanal resmi media sosial Bawaslu Tojo Una-Una tanggal {tanggal}"
  },
  {
    label: "Monitoring & Evaluasi Alat Kerja Pengawasan (AKP)",
    rincian: "Melakukan monitoring dan evaluasi instrumen alat kerja pengawasan (AKP) pemutakhiran data pemilih berkelanjutan",
    output: "Terselesaikannya monitoring pengisian instrumen alat kerja pengawasan (AKP) PDPB tanggal {tanggal}"
  },
  {
    label: "Penyusunan Rekap Laporan Kinerja Bulanan",
    rincian: "Penyusunan rekapitulasi laporan kinerja harian pegawai yang melaksanakan WFA",
    output: "Tersusunnya rekapitulasi laporan kinerja WFA dan dokumentasi pendukung tanggal {tanggal}"
  }
];

// Preview displays rendered pages of the same PDF served by the export endpoint.
let previewRequest = 0;
let previewPDFURL = '';
let previewItems = [];
const previewPageCounts = new Map();
async function renderPreviewSheets(itemsToRender) {
  const request = ++previewRequest, container = $('modal-sheets-body');
  previewItems = structuredClone(itemsToRender); previewPDFURL = '';
  const payload = reportPayload(itemsToRender);
  container.dataset.ready = 'false'; container.setAttribute('aria-busy', 'true');
  $('btn-print-report').disabled = true;
  if ($('btn-open-pdf')) $('btn-open-pdf').disabled = true;
  container.innerHTML = '<div class="preview-state" role="status"><strong>Menyiapkan pratinjau dokumen…</strong><p>Tata letak yang sama digunakan untuk PDF dan Word. Proses pertama dapat memerlukan beberapa saat.</p></div>';
  try {
    const result = await fetchJSON('/api/preview', postOptions(payload), 150000);
    if (request !== previewRequest) return false;
    container.innerHTML = result.pages.map((page, index) => '<section class="document-sheet" aria-label="Halaman ' + (index + 1) + '"><img class="report-page-image" loading="lazy" decoding="async" src="' + escapeHtml(page.url) + '" alt="Pratinjau halaman ' + (index + 1) + ' dari ' + result.page_count + '" width="' + page.width * 1.5 + '" height="' + page.height * 1.5 + '"><div class="sr-only">' + escapeHtml(page.text) + '</div></section>').join('');
    container.querySelectorAll('img').forEach(image => image.addEventListener('error', () => {
      const message = document.createElement('p'); message.className = 'preview-state'; message.setAttribute('role', 'alert');
      message.textContent = `${image.alt} belum termuat. Buka ulang pratinjau untuk memuat halaman ini; tombol cetak membuka PDF.`;
      image.replaceWith(message);
    }, { once: true }));
    if (request !== previewRequest) return false;
    previewPDFURL = result.pdf_url;
    previewPageCounts.set(JSON.stringify(payload), result.page_count);
    if (previewPageCounts.size > 8) previewPageCounts.delete(previewPageCounts.keys().next().value);
    updateReportPageStats();
    container.dataset.ready = 'true';
    $('preview-caption').textContent = itemsToRender.length + ' kegiatan · ' + result.page_count + ' halaman · Sama dengan PDF dan Word';
    if (typeof updatePreviewPageSpec === 'function') updatePreviewPageSpec(result.pages);
    $('btn-print-report').disabled = false;
    if ($('btn-open-pdf')) $('btn-open-pdf').disabled = false;
    return true;
  } catch (error) {
    if (request !== previewRequest) return false;
    container.innerHTML = '<div class="preview-state" role="alert"><strong>Pratinjau belum dapat ditampilkan</strong><p>' + escapeHtml(error.message) + '</p><button type="button" class="btn btn-outline-secondary" onclick="renderPreviewSheets(previewItems)">Coba lagi</button></div>';
    return false;
  } finally { if (request === previewRequest) container.removeAttribute('aria-busy'); }
}

