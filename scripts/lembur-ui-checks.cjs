// Isolated browser tests for WFA-style Dokumen Lembur UI + responsive viewport checks on both modules.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const assert = require('node:assert/strict');

let chromium;
for (const candidate of [process.env.WFA_PLAYWRIGHT_PATH, 'playwright', 'C:/Users/Administrator/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright'].filter(Boolean)) {
  try { ({ chromium } = require(candidate)); break; } catch {}
}
if (!chromium) throw new Error('Playwright Chromium tidak tersedia.');

const root = path.resolve(__dirname, '..');
const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'wfa-lembur-ui-'));
const child = spawn(process.env.WFA_PYTHON || 'python', ['-X', 'utf8', '-u', '-c', `
import server, logging
logging.basicConfig(filename=${JSON.stringify(path.join(temporary, 'server.log'))}, level=logging.INFO)
httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.WFAAppServer)
print(httpd.server_port, flush=True)
httpd.serve_forever()
`], { cwd: root, env: { ...process.env, WFA_DATA_DIR: path.join(temporary, 'data'), WFA_DOCUMENTATION_DIR: path.join(temporary, 'data', 'documentation'), WFA_EXPORT_DIR: path.join(temporary, 'exports') }, windowsHide: true });

let stderr = '';
child.stderr.on('data', data => { stderr += data; });
const portReady = new Promise((resolve, reject) => {
  child.stdout.once('data', data => resolve(Number(String(data).trim())));
  child.once('error', reject);
  child.once('exit', code => reject(new Error('Test server exited: ' + code + ' ' + stderr)));
});

(async () => {
  let browser, passed = 0;
  const errors = [];
  const check = (name, value) => { assert.ok(value, name); console.log('PASS ' + (++passed) + ': ' + name); };
  try {
    const port = await portReady, base = 'http://127.0.0.1:' + port;
    browser = await chromium.launch({ headless: true });
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(error.message));
    page.on('dialog', dialog => dialog.accept());

    await page.goto(base);
    await page.waitForFunction(() => appState.ready && diskReady);
    check('Default active module on fresh load is Laporan WFA', await page.locator('#module-wfa').isVisible() && await page.locator('#module-lembur').isHidden());

    // WFA documentation photo upload flushes to disk immediately across module switches, brand click, and full reload
    const pngBase64 = await page.evaluate(() => {
      const c = document.createElement('canvas'); c.width = 400; c.height = 240;
      const ctx = c.getContext('2d'); ctx.fillStyle = '#b42332'; ctx.fillRect(20, 20, 360, 200);
      return c.toDataURL('image/png').split(',')[1];
    });
    const imgBuf = Buffer.from(pngBase64, 'base64');
    await page.locator('[data-documentation-index="0"]').first().click();
    await page.waitForFunction(() => document.getElementById('modal-documentation-dialog').open);
    await page.locator('#documentation-file').setInputFiles({ name: 'wfa-foto.png', mimeType: 'image/png', buffer: imgBuf });
    await page.waitForFunction(() => !documentationBusy && documentationEntries.length === 1);
    await page.locator('#btn-save-documentation').click();
    await page.waitForFunction(() => !document.getElementById('modal-documentation-dialog').open);
    await page.locator('#btn-module-lembur').click();
    await page.locator('#btn-module-settings').click();
    await page.locator('.brand').click();
    await page.waitForFunction(() => !document.getElementById('module-wfa').hidden);
    await page.reload();
    await page.waitForFunction(() => appState.ready && diskReady);
    check('WFA documentation photo survives immediate module switches, brand click, and full reload', await page.evaluate(() => (
      appState.items[0]?.documentation?.length === 1 &&
      !diskDirty &&
      document.querySelector('[data-documentation-index="0"] .documentation-badge')?.textContent.trim() === '1'
    )));

    // WFA Pegawai & atasan supports PPPK status and NIPPPK label
    await page.locator('#tab-btn-pegawai').click();
    await page.locator('#peg-status').selectOption('PPPK');
    check('Selecting PPPK in WFA updates label to NIPPPK', (await page.locator('#peg-nip-label').textContent()).trim() === 'NIPPPK');
    await page.locator('#btn-save-pegawai').click();
    await page.evaluate(() => flushAllDiskChanges());
    await page.reload();
    await page.waitForFunction(() => appState.ready && diskReady);
    check('WFA PPPK status persists across reload', await page.evaluate(() => (
      appState.pegawai.status_pegawai === 'PPPK' &&
      document.getElementById('peg-status').value === 'PPPK' &&
      document.getElementById('peg-nip-label').textContent.trim() === 'NIPPPK'
    )));
    await page.locator('#peg-status').selectOption('PNS');
    await page.locator('#btn-save-pegawai').click();
    await page.evaluate(() => flushAllDiskChanges());
    await page.locator('#tab-btn-schedule').click();

    // App Zoom controls in unified Settings page persist across reload and reset cleanly
    await page.locator('#btn-module-settings').click();
    await page.waitForFunction(() => !document.getElementById('module-settings').hidden && lemburState.rulesLoaded);
    await page.locator('#btn-zoom-in').click();
    check('Zoom in sets 110% on document root', await page.evaluate(() => (
      document.getElementById('btn-zoom-reset').textContent.trim() === '110%' &&
      document.documentElement.style.zoom === '110%'
    )));
    await page.reload();
    await page.waitForFunction(() => appState.ready && diskReady && !document.getElementById('module-settings').hidden);
    check('App zoom level survives reload', await page.evaluate(() => document.documentElement.style.zoom === '110%'));
    await page.locator('#btn-zoom-reset').click();
    check('Zoom reset restores 100%', await page.evaluate(() => (
      document.getElementById('btn-zoom-reset').textContent.trim() === '100%' &&
      document.documentElement.style.zoom === ''
    )));

    // Direct in-app print + rotation option (normal vs rotate 90deg) + zoom restore guard
    check('Icon-only direct print buttons exist outside Export menus and per WFA/Lembur row', await page.evaluate(() => (
      !!document.getElementById('btn-wfa-direct-print') &&
      !document.getElementById('export-menu').contains(document.getElementById('btn-wfa-direct-print')) &&
      document.getElementById('btn-wfa-direct-print').textContent.trim() === '' &&
      !!document.querySelector('[data-print-index="0"]') &&
      !!document.getElementById('btn-lembur-print-menu') &&
      !document.getElementById('lembur-export-menu').contains(document.getElementById('btn-lembur-print-menu')) &&
      document.getElementById('btn-lembur-print-menu').textContent.trim() === '' &&
      !!document.getElementById('btn-lembur-print-laporan') &&
      !!document.getElementById('btn-lembur-print-spkl') &&
      !!document.getElementById('btn-open-pdf') &&
      !!document.getElementById('btn-print-report') &&
      document.getElementById('preview-print-rotate')?.value === 'normal'
    )));
    await page.locator('#btn-zoom-in').click();
    await page.evaluate(imgUrl => {
      document.getElementById('modal-sheets-body').innerHTML = `<section class="document-sheet"><img class="report-page-image" src="${imgUrl}" width="400" height="240"></section>`;
      document.getElementById('modal-sheets-body').dataset.ready = 'true';
      updatePreviewPageSpec([{ width: 1008, height: 612 }]);
      openDialog('modal-preview-dialog');
    }, 'data:image/png;base64,' + imgBuf.toString('base64'));
    await page.locator('#preview-print-rotate').selectOption('rotate');
    await page.evaluate(async () => {
      window.__printState = { count: 0, zoomDuringPrint: null };
      const origPrint = window.print;
      window.print = () => {
        window.__printState.count++;
        window.__printState.zoomDuringPrint = document.documentElement.style.zoom;
      };
      try {
        await printReport();
      } finally {
        window.print = origPrint;
      }
    });
    check('Direct print invokes window.print(), applies rotate(90deg) @page swap, and restores zoom', await page.evaluate(() => {
      const css = document.getElementById('dynamic-print-page-style')?.textContent || '';
      return window.__printState?.count === 1 &&
        window.__printState?.zoomDuringPrint === '' &&
        document.documentElement.style.zoom === '110%' &&
        css.includes('8.5000in 14.0000in') &&
        css.includes('rotate(90deg)');
    }));
    await page.locator('#btn-close-modal').click();
    await page.reload();
    await page.waitForFunction(() => appState.ready && diskReady);
    check('Print rotation choice survives browser reload', await page.evaluate(() => document.getElementById('preview-print-rotate')?.value === 'rotate'));
    await page.evaluate(() => {
      const sel = document.getElementById('preview-print-rotate');
      if (sel) { sel.value = 'normal'; sel.dispatchEvent(new Event('change')); }
    });
    await page.locator('#btn-module-settings').click();
    await page.locator('#btn-zoom-reset').click();

    // Switch to Dokumen Lembur
    await page.locator('#btn-module-lembur').click();
    await page.waitForFunction(() => lemburState.ready && !lemburState.loading);
    check('Switches to Dokumen Lembur and shows WFA-style Laporan table with per-row print icon', await page.locator('#lembur-laporan-table-wrap').isVisible() && await page.evaluate(() => lemburState.laporan.length === 1 && !!document.querySelector('[data-lap-print="0"]')));

    // Inline table typing preserves focus without re-rendering
    await page.locator('[data-lap-field="maksud_tujuan"]').first().fill('Pemeriksaan LPJ Keuangan Lembur');
    const prosesField = page.locator('[data-lap-field="proses_kegiatan"]').first();
    await prosesField.click();
    await prosesField.type('Proses verifikasi malam hari.');
    check('Inline Laporan typing keeps focus without re-rendering table', await prosesField.evaluate(el => document.activeElement === el));

    // Open Photo modal & upload photo
    await page.locator('[data-lap-photo="0"]').first().click();
    await page.waitForFunction(() => document.getElementById('modal-lembur-photo-dialog').open);
    await page.locator('#lembur-photo-file').setInputFiles({ name: 'lembur-foto.png', mimeType: 'image/png', buffer: imgBuf });
    await page.waitForFunction(() => !lemburPhotoBusy && lemburPhotoEntries.length === 1);
    await page.locator('#btn-save-lembur-photo').click();
    await page.waitForFunction(() => !document.getElementById('modal-lembur-photo-dialog').open);
    check('Laporan photo modal saves immediately to disk and displays red count badge', !await page.evaluate(() => lemburState.dirty) && (await page.locator('[data-lap-photo="0"] .documentation-badge').first().textContent()).trim() === '1');

    // Open Laporan Edit modal
    await page.locator('[data-lap-edit="0"]').first().click();
    await page.waitForFunction(() => document.getElementById('modal-lembur-laporan-edit').open);
    await page.locator('#lembur-edit-pelaksana').fill('Moh. Khairul Hs. Pandipa');
    await page.locator('#form-lembur-laporan-edit').evaluate(f => f.requestSubmit());
    await page.waitForFunction(() => !document.getElementById('modal-lembur-laporan-edit').open);
    check('Laporan Edit modal updates pelaksana name', await page.evaluate(() => lemburState.laporan[0].nama_pelaksana === 'Moh. Khairul Hs. Pandipa'));

    // Card view & search filter in Laporan
    await page.locator('#btn-lembur-lap-cards').click();
    check('Laporan Card view toggles cleanly', await page.locator('#lembur-laporan-cards').isVisible());
    await page.locator('#btn-lembur-lap-table').click();
    await page.locator('#lembur-laporan-search').fill('tidak-ada-kecocokan');
    check('Laporan search filter shows empty state when no match', (await page.locator('#lembur-laporan-count').textContent()).startsWith('0 dari'));
    await page.locator('#btn-lembur-laporan-clear-search').click();

    // Tab 2: Flat Daftar Hadir Lembur table
    await page.locator('#lembur-btn-hadir').click();
    const origDhDate = await page.evaluate(() => lemburState.daftar_hadir[0].tanggal_iso);
    await page.evaluate(() => {
      // Ensure row 0 is a weekday so workday threshold (3 jam) is deterministically tested
      const d = new Date(`${lemburState.daftar_hadir[0].tanggal_iso}T12:00:00`);
      if (d.getDay() === 0) d.setDate(d.getDate() + 1);
      else if (d.getDay() === 6) d.setDate(d.getDate() + 2);
      lemburState.daftar_hadir[0].tanggal_iso = d.toISOString().slice(0, 10);
      renderLemburMetrics();
    });
    const dhUraian = page.locator('[data-dh-field="uraian_kegiatan"]').first();
    await dhUraian.click();
    await dhUraian.fill('Verifikasi dokumen keuangan');
    check('Inline Daftar Hadir typing keeps focus', await dhUraian.evaluate(el => document.activeElement === el));

    // Floor rounding: 3h 06m -> 3 jam (no false 3.1 jam workday warning); 4h 55m -> 4 jam (warning starts collapsed)
    await page.locator('[data-dh-field="mulai"]').first().fill('16:00');
    await page.locator('[data-dh-field="selesai"]').first().fill('19:06');
    check('3h 06m floors to 3 jam with no false >3h workday warning', await page.evaluate(() => (
      document.getElementById('lembur-metric-hours').textContent.trim() === '3 jam' &&
      document.getElementById('lembur-threshold-warning').hidden === true
    )));

    await page.locator('[data-dh-field="mulai"]').first().fill('08:00');
    await page.locator('[data-dh-field="selesai"]').first().fill('12:55');
    check('4h 55m floors to 4 jam and shows collapsed warning details', await page.evaluate(() => (
      document.getElementById('lembur-metric-hours').textContent.trim() === '4 jam' &&
      document.getElementById('lembur-threshold-warning').hidden === false &&
      document.getElementById('lembur-threshold-warning').open === false
    )));

    await page.locator('[data-dh-field="mulai"]').first().fill('08:00');
    await page.locator('[data-dh-field="selesai"]').first().fill('17:00');
    check('Hours counter & ASN threshold warning update live on Daftar Hadir edit', await page.evaluate(() => (
      document.getElementById('lembur-metric-hours').textContent.includes('9') &&
      !document.getElementById('lembur-threshold-warning').hidden &&
      !document.getElementById('lembur-threshold-warning').open &&
      document.getElementById('lembur-metric-money').textContent.startsWith('Rp ')
    )));
    const payGol3 = await page.locator('#lembur-metric-money').textContent();
    await page.locator('#lembur-golongan-quick').selectOption('IV');
    await page.waitForFunction(() => lemburState.rules.golongan === 'IV');
    const payGol4 = await page.locator('#lembur-metric-money').textContent();
    check('Changing ASN Golongan updates overtime pay estimate', payGol3 !== payGol4 && (await page.locator('#lembur-money-gol-pill').textContent()).trim() === 'Gol. IV');
    await page.locator('#btn-lembur-scope-year').click();
    check('Yearly scope toggle displays yearly range label', (await page.locator('#lembur-metric-hours-detail').textContent()).includes('Tahun'));
    await page.locator('#btn-lembur-scope-month').click();
    await page.locator('#lembur-threshold-warning summary').click();
    await page.waitForFunction(() => document.getElementById('lembur-threshold-warning').open);
    await page.locator('#btn-lembur-warning-rules').click();
    await page.waitForFunction(() => !document.getElementById('module-settings').hidden);
    await page.locator('#rule-max-workday').fill('10');
    await page.locator('#rule-max-holiday').fill('10');
    await page.locator('#btn-save-lembur-rules').click();
    await page.waitForFunction(() => lemburState.rules.max_hours_workday === 10 && lemburState.rules.max_hours_holiday === 10);
    await page.locator('#btn-module-lembur').click();
    await page.evaluate(iso => { lemburState.daftar_hadir[0].tanggal_iso = iso; renderLemburMetrics(); }, origDhDate);
    check('Customizing threshold limits in Settings clears warning immediately', await page.locator('#lembur-threshold-warning').isHidden());
    await page.locator('[data-dh-add-entry="0"]').first().click();
    check('Can add second employee row under the same Daftar Hadir date', await page.evaluate(() => lemburState.daftar_hadir[0].entries.length === 2));
    await page.locator('#btn-lembur-add-hadir').click();
    check('Daftar Hadir can add additional date sheet', await page.evaluate(() => lemburState.daftar_hadir.length === 2));

    // Tab 3: SPKL (bulanan)
    await page.locator('#lembur-btn-spkl').click();
    check('Tab SPKL shows monthly SPKL and hides settings tab', await page.locator('#lembur-tab-spkl').isVisible() && await page.locator('#lembur-tab-settings').isHidden());
    check('SPKL badge matches employee count', (await page.locator('#lembur-badge-spkl').textContent()).trim() === await page.evaluate(() => String(lemburState.pegawai_lembur.length)));
    const origPeriod = await page.evaluate(() => ({
      year: lemburState.year,
      month: lemburState.month,
      key: lemburPeriodKey(),
      spklNo: `002/SPKL/TEST/${String(lemburState.month).padStart(2, '0')}/${lemburState.year}`,
    }));
    await page.locator('#lembur-nomor-spkl').fill(origPeriod.spklNo);
    await page.locator('[data-spkl-field="status_pegawai"]').first().selectOption('PPPK');
    check('SPKL PPPK selection updates NIPPPK placeholder cleanly', (await page.locator('[data-spkl-field="nip"]').first().getAttribute('placeholder')).includes('NIPPPK'));
    await page.locator('[data-spkl-field="uraian_spkl"]').first().fill('Penyelesaian verifikasi LPJ');

    // Tab 4: Instansi & Pengesahan (3 sections) + default/custom header logo + TTD
    await page.locator('#lembur-btn-settings').click();
    check('Tab Instansi & Pengesahan shows 3 sections and hides SPKL tab', (
      await page.locator('#lembur-tab-settings').isVisible() &&
      await page.locator('#lembur-tab-spkl').isHidden() &&
      await page.locator('.lembur-settings-section').count() === 3
    ));
    check('Default Bawaslu header logo loads cleanly', await page.evaluate(() => {
      const img = document.getElementById('lembur-header-logo-img');
      return !!img && img.src.includes('lembur-header-logo-default.png') && img.complete && img.naturalWidth > 0;
    }));
    await page.locator('#lembur-header-logo-file').setInputFiles({ name: 'logo-kustom.png', mimeType: 'image/png', buffer: imgBuf });
    await page.waitForFunction(() => !!lemburState.header.header_logo_id);
    await page.locator('#lembur-logo-align').selectOption('center');
    await page.locator('#lembur-logo-size').selectOption('large');
    check('Custom header logo uploads and reveals reset button', await page.locator('#btn-lembur-reset-logo').isVisible());
    await page.locator('#lembur-instansi-header').fill('BAWASLU KABUPATEN BANGGAI');
    await page.locator('#lembur-ttd-pelaksana-file').setInputFiles({ name: 'ttd.png', mimeType: 'image/png', buffer: imgBuf });
    await page.waitForFunction(() => !!lemburState.header.ttd_pelaksana_id);
    check('TTD Pelaksana uploads cleanly', await page.locator('#lembur-ttd-pelaksana-preview').isVisible());

    // Flush autosave & verify survival across reload
    check('Lembur workspace autosaves to local disk', await page.evaluate(() => flushLembur()));
    await page.reload();
    await page.waitForFunction(() => appState.ready && lemburState.ready);
    const savedLogoId = await page.evaluate(() => lemburState.header.header_logo_id);
    check('Lembur data, photo, custom logo, TTD, and active module survive reload', await page.evaluate(expectedSpklNo => (
      !document.getElementById('module-lembur').hidden &&
      lemburState.header.nomor_spkl === expectedSpklNo &&
      lemburState.header.instansi_header === 'BAWASLU KABUPATEN BANGGAI' &&
      lemburState.header.header_logo_align === 'center' &&
      lemburState.header.header_logo_size === 'large' &&
      lemburState.laporan[0].maksud_tujuan === 'Pemeriksaan LPJ Keuangan Lembur' &&
      lemburState.laporan[0].documentation.length === 1 &&
      !!lemburState.header.header_logo_id &&
      !!lemburState.header.ttd_pelaksana_id
    ), origPeriod.spklNo));

    // Sync from Daftar Hadir
    await page.locator('#lembur-btn-laporan').click();
    await page.locator('#btn-lembur-sync-from-hadir').click();
    check('Sync from Daftar Hadir creates missing Laporan entry', await page.evaluate(() => lemburState.laporan.length === 2));

    // Download Laporan DOCX & SPKL XLSX
    const docxWait = page.waitForEvent('download');
    await page.locator('#btn-lembur-export-menu').click();
    await page.locator('#btn-lembur-export-laporan-docx').click();
    const docxDl = await docxWait;
    const docxPath = path.join(temporary, 'lap.docx');
    await docxDl.saveAs(docxPath);
    check('Laporan DOCX downloads cleanly', fs.statSync(docxPath).size > 10000);

    const xlsxWait = page.waitForEvent('download');
    await page.locator('#btn-lembur-export-menu').click();
    await page.locator('#btn-lembur-export-spkl-xlsx').click();
    const xlsxDl = await xlsxWait;
    const xlsxPath = path.join(temporary, 'spkl.xlsx');
    await xlsxDl.saveAs(xlsxPath);
    check('SPKL & Daftar Hadir XLSX downloads cleanly', fs.statSync(xlsxPath).size > 4000);

    // Period switcher & "+ Buat periode baru" flow
    await page.evaluate(() => flushLembur());
    const expectedNext = await page.evaluate(() => suggestNextLemburPeriod());
    await page.locator('#btn-lembur-new-period').click();
    await page.waitForFunction(() => document.getElementById('modal-lembur-period').open);
    check('Create-period modal opens and defaults to suggested next month', await page.evaluate(exp => (
      Number(document.getElementById('lembur-create-month').value) === exp.month &&
      Number(document.getElementById('lembur-create-year').value) === exp.year &&
      document.getElementById('lembur-create-copy-settings').checked
    ), expectedNext));

    // Selecting an already-saved period switches modal to safe "Buka periode ini" mode
    await page.locator('#lembur-create-month').selectOption(String(origPeriod.month));
    await page.locator('#lembur-create-year').fill(String(origPeriod.year));
    await page.locator('#lembur-create-year').dispatchEvent('change');
    check('Existing period detection hides copy box and labels button Buka periode ini', await page.evaluate(() => (
      document.getElementById('lembur-create-copy-wrap').hidden &&
      document.getElementById('btn-lembur-create-submit').textContent.includes('Buka periode ini')
    )));

    // Switch back to next month and create new period with copied settings
    await page.locator('#lembur-create-month').selectOption(String(expectedNext.month));
    await page.locator('#lembur-create-year').fill(String(expectedNext.year));
    await page.locator('#lembur-create-year').dispatchEvent('change');
    check('New period shows copy option and labels button Buat periode', await page.evaluate(() => (
      !document.getElementById('lembur-create-copy-wrap').hidden &&
      document.getElementById('btn-lembur-create-submit').textContent.includes('Buat periode')
    )));
    await page.locator('#btn-lembur-create-submit').click();
    await page.waitForFunction(exp => (
      !document.getElementById('modal-lembur-period').open &&
      lemburState.year === exp.year &&
      lemburState.month === exp.month &&
      !lemburState.loading
    ), expectedNext);
    const nextPad = String(expectedNext.month).padStart(2, '0');
    const nextKey = `${expectedNext.year}-${nextPad}`;
    check('New period immediately saves to disk, carries over settings/employees, adapts SPKL date, and resets laporan', await page.evaluate(({ exp, nPad, nKey, logoId }) => (
      lemburState.revision >= 1 &&
      document.getElementById('lembur-saved-period').value === nKey &&
      lemburState.header.instansi_header === 'BAWASLU KABUPATEN BANGGAI' &&
      lemburState.header.header_logo_id === logoId &&
      lemburState.header.header_logo_align === 'center' &&
      lemburState.header.header_logo_size === 'large' &&
      !!lemburState.header.ttd_pelaksana_id &&
      lemburState.header.tanggal_penetapan === `${exp.year}-${nPad}-01` &&
      lemburState.header.nomor_spkl === `002/SPKL/TEST/${nPad}/${exp.year}` &&
      lemburState.pegawai_lembur[0].uraian_spkl === 'Penyelesaian verifikasi LPJ' &&
      lemburState.laporan.length === 1 &&
      lemburState.laporan[0].maksud_tujuan === ''
    ), { exp: expectedNext, nPad: nextPad, nKey: nextKey, logoId: savedLogoId }));

    // Newly created period stays selected across browser reload
    await page.reload();
    await page.waitForFunction(() => appState.ready && lemburState.ready);
    check('Active Lembur period persists across reload', await page.evaluate(nKey => (
      lemburPeriodKey() === nKey &&
      document.getElementById('lembur-saved-period').value === nKey
    ), nextKey));

    // Switch back to original period via dropdown
    await page.locator('#lembur-saved-period').selectOption(origPeriod.key);
    await page.waitForFunction(oKey => lemburPeriodKey() === oKey && !lemburState.loading, origPeriod.key);
    check('Switching back via dropdown restores original period data cleanly', await page.evaluate(oKey => (
      lemburPeriodKey() === oKey &&
      lemburState.laporan.length === 2 &&
      lemburState.laporan[0].maksud_tujuan === 'Pemeriksaan LPJ Keuangan Lembur' &&
      lemburState.laporan[0].documentation.length === 1
    ), origPeriod.key));

    // Reset header logo back to bundled default Bawaslu logo
    await page.locator('#lembur-btn-settings').click();
    await page.locator('#btn-lembur-reset-logo').click();
    await page.evaluate(() => flushLembur());
    check('Reset logo restores bundled Bawaslu default logo', await page.evaluate(() => (
      lemburState.header.header_logo_id === '' &&
      document.getElementById('lembur-header-logo-img').src.includes('lembur-header-logo-default.png') &&
      document.getElementById('btn-lembur-reset-logo').hidden
    )));

    // Overview period shortcut card opens create-period dialog
    await page.locator('#btn-lembur-period-shortcut').click();
    await page.waitForFunction(() => document.getElementById('modal-lembur-period').open);
    await page.locator('#btn-cancel-lembur-period').click();
    await page.waitForFunction(() => !document.getElementById('modal-lembur-period').open);
    check('Overview period button opens and closes period modal', true);

    // Responsive overflow check at 360, 390, 768, 1366 on both Lembur & WFA views
    const mobileContext = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    const phone = await mobileContext.newPage();
    phone.on('pageerror', error => errors.push(error.message));
    await phone.goto(base);
    await phone.waitForFunction(() => appState.ready && diskReady);
    await phone.locator('#btn-module-lembur').click();
    await phone.waitForFunction(() => lemburState.ready && !lemburState.loading);
    check('Mobile defaults Lembur Laporan to readable card view', await phone.locator('#lembur-laporan-cards').isVisible());
    for (const mod of ['lembur', 'wfa', 'settings']) {
      await phone.locator(`#btn-module-${mod}`).click();
      for (const width of [360, 390, 768, 1366]) {
        await phone.setViewportSize({ width, height: 900 });
        const ok = await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
        check(`No horizontal viewport overflow on ${mod} at ${width}px`, ok);
      }
      if (mod === 'lembur') {
        for (const tabSel of ['#lembur-btn-spkl', '#lembur-btn-settings']) {
          await phone.locator(tabSel).click();
          for (const width of [360, 768]) {
            await phone.setViewportSize({ width, height: 900 });
            const ok = await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
            check(`No horizontal viewport overflow on ${tabSel} at ${width}px`, ok);
          }
        }
      }
    }
    await mobileContext.close();

    // Unified Settings page: single Save Progress, single Import, inline ASN rules, single Reset
    await page.locator('#btn-module-settings').click();
    await page.waitForFunction(() => !document.getElementById('module-settings').hidden);
    check('Progress backup, import, and reset buttons exist once only in Settings', await page.evaluate(() => (
      document.querySelectorAll('#btn-backup-project').length === 1 &&
      document.querySelectorAll('#btn-import-project').length === 1 &&
      document.querySelectorAll('#btn-open-reset-data').length === 1 &&
      !document.getElementById('btn-lembur-backup-project') &&
      !document.getElementById('btn-wfa-menu-backup') &&
      !document.getElementById('btn-lembur-menu-backup')
    )));

    await page.locator('#rule-max-month').fill('52');
    await page.locator('#btn-save-lembur-rules').click();
    await page.waitForFunction(() => lemburState.rules.max_hours_month === 52);

    const lemburZipWait = page.waitForEvent('download');
    await page.locator('#btn-backup-project').click();
    const lemburZipDl = await lemburZipWait;
    const lemburZipPath = path.join(temporary, 'progres-pindah-pc.zip');
    await lemburZipDl.saveAs(lemburZipPath);
    check('Save progress (.zip) downloads cleanly from Settings page', fs.readFileSync(lemburZipPath).subarray(0, 2).toString() === 'PK' && fs.statSync(lemburZipPath).size > 4000);

    // Change rule on "new PC" before reset/import so restore proof includes lembur-rules.json
    await page.locator('#rule-max-month').fill('40');
    await page.locator('#btn-save-lembur-rules').click();
    await page.waitForFunction(() => lemburState.rules.max_hours_month === 40);

    // Reset data modal with WFA / Lembur / Both options + exact KONFIRMASI guard
    await page.locator('#btn-open-reset-data').click();
    await page.waitForFunction(() => document.getElementById('modal-reset-data').open);
    check('Reset modal pre-selects last active Lembur scope and disables button initially', await page.evaluate(() => (
      document.getElementById('reset-scope-lembur').checked &&
      document.getElementById('btn-confirm-reset-data').disabled
    )));
    await page.locator('#reset-confirm-input').fill('konfirmasi');
    check('Lowercase konfirmasi keeps Reset button disabled', await page.locator('#btn-confirm-reset-data').isDisabled());
    await page.locator('#reset-confirm-input').fill('KONFIRMASI');
    check('Exact KONFIRMASI enables Reset button', await page.locator('#btn-confirm-reset-data').isEnabled());
    await page.locator('#btn-confirm-reset-data').click();
    await page.waitForFunction(() => !document.getElementById('modal-reset-data').open && lemburState.ready && !lemburState.loading);
    const leftPeriods = await page.evaluate(async () => (await fetchJSON('/api/lembur/workspaces')).items.length);
    check('Confirmed Lembur reset wipes saved lembur periods and loads clean workspace', leftPeriods === 0 && await page.evaluate(() => lemburState.revision === 0));

    // Cross-PC import test: restore saved .zip from Settings without reloading the page
    await page.locator('#project-backup-file').setInputFiles(lemburZipPath);
    await page.waitForFunction(() => diskReady && !diskLoading && lemburState.ready && !lemburState.loading && lemburState.rules.max_hours_month === 52);
    check('Restoring .zip immediately updates inline ASN rules form on Settings page', await page.locator('#rule-max-month').inputValue() === '52');
    await page.locator('#btn-module-lembur').click();
    await page.locator('#lembur-saved-period').selectOption(origPeriod.key);
    await page.waitForFunction(oKey => lemburPeriodKey() === oKey && !lemburState.loading, origPeriod.key);
    check('Importing .zip restores Lembur periods, Laporan content, photos, and ASN rules immediately without page reload', await page.evaluate(oKey => (
      lemburState.savedPeriods.some(p => p.period === oKey) &&
      lemburState.rules.max_hours_month === 52 &&
      document.querySelector('[data-lap-field="maksud_tujuan"]')?.value === 'Pemeriksaan LPJ Keuangan Lembur' &&
      lemburState.laporan[0]?.documentation?.length === 1
    ), origPeriod.key));
    fs.rmSync(lemburZipPath, { force: true });

    check('Zero uncaught browser errors', errors.length === 0);
  } finally {
    if (browser) await browser.close();
    child.kill();
    if (stderr) console.log('SERVER STDERR ' + stderr);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
