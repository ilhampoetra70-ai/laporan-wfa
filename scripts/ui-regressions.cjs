// Own server, browser contexts, data, exports, and screenshots: never uses the active workspace.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const assert = require('node:assert/strict');
let chromium;
for (const candidate of [process.env.WFA_PLAYWRIGHT_PATH, 'playwright', 'C:/Users/Administrator/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright'].filter(Boolean)) {
  try { ({ chromium } = require(candidate)); break; } catch {}
}
if (!chromium) throw new Error('Pasang dependensi pengujian dengan npm install dan npx playwright install chromium.');
const root = path.resolve(__dirname, '..');
const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'wfa-ui-regressions-'));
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
    const open = async (target = base, owner = context) => {
      const page = await owner.newPage();
      page.on('pageerror', error => errors.push(error.message));
      page.on('dialog', dialog => dialog.accept(dialog.type() === 'prompt' ? 'Preset uji template' : undefined));
      await page.goto(target);
      await page.waitForFunction(() => appState.ready && diskReady);
      await page.evaluate(() => flushAllDiskChanges());
      return page;
    };
    let page = await open();
    const originalPeriod = await page.evaluate(() => activePeriod());
    check('First schedule has dates with blank details and outputs', await page.evaluate(() => appState.items.length > 0 && appState.items.every(i => !i.rincian_kerja && !i.output)));
    await page.locator('[data-inline-field=rincian_kerja]').first().fill('Kegiatan aktual untuk pemeriksaan');
    await page.locator('[data-inline-field=output]').first().fill('Hasil kerja tersimpan di laptop');
    check('Autosave reaches canonical file', await page.evaluate(() => flushAllDiskChanges()) && fs.readFileSync(path.join(temporary, 'data', 'workspaces', originalPeriod + '.json'), 'utf8').includes('Hasil kerja tersimpan di laptop'));
    await page.evaluate(() => localStorage.clear());
    await page.reload(); await page.waitForFunction(() => appState.ready && diskReady);
    check('Browser storage loss does not erase saved report', await page.locator('[data-inline-field=output]').first().inputValue() === 'Hasil kerja tersimpan di laptop');
    const anotherOrigin = await open('http://localhost:' + port);
    check('Localhost and 127.0.0.1 see the same saved period', await anotherOrigin.locator('[data-inline-field=output]').first().inputValue() === 'Hasil kerja tersimpan di laptop');
    const second = await open();
    await page.locator('[data-inline-field=output]').first().fill('Perubahan TAB A');
    check('Tab A commits its revision', await page.evaluate(() => flushWorkspace()));
    await second.locator('[data-inline-field=output]').nth(1).fill('Perubahan TAB B');
    check('Stale tab is rejected rather than overwriting newer work', !await second.evaluate(() => flushWorkspace()) && await second.locator('#disk-recovery-actions').isVisible());
    const committed = JSON.parse(fs.readFileSync(path.join(temporary, 'data', 'workspaces', originalPeriod + '.json'), 'utf8'));
    check('Latest committed edit survives the conflict', committed.items[0].output === 'Perubahan TAB A');
    const recoveryDownload = second.waitForEvent('download'); await second.locator('#btn-download-recovery').click();
    const recovery = await recoveryDownload; await recovery.saveAs(path.join(temporary, 'recovery.json'));
    check('Rejected changes can be downloaded for recovery', JSON.parse(fs.readFileSync(path.join(temporary, 'recovery.json'), 'utf8')).items[1].output === 'Perubahan TAB B');
    await second.close(); await anotherOrigin.close();
    await page.locator('#tab-btn-generator').click();
    const targetMonth = originalPeriod.endsWith('-12') ? '10' : '12';
    await page.locator('#gen-bulan').selectOption(targetMonth);
    await page.locator('#btn-trigger-generate').click();
    await page.waitForFunction(month => appState.month === Number(month) && !diskDirty && !diskSavePromise, targetMonth);
    check('New month is a separate blank workspace', await page.evaluate(() => appState.items.every(i => !i.rincian_kerja && !i.output)) && JSON.parse(fs.readFileSync(path.join(temporary, 'data', 'workspaces', originalPeriod + '.json'), 'utf8')).items[0].output === 'Perubahan TAB A');
    const data = await page.evaluate(() => ({ year: appState.year, month: appState.month, days: appState.items.map(i => i.tanggal) }));
    const freeDay = Array.from({ length: 28 }, (_, i) => i + 1).find(day => !data.days.includes(day));
    await page.locator('#tbody-schedule-items button').first().click();
    await page.locator('#edit-preset').selectOption('std_0');
    const newDate = data.year + '-' + String(data.month).padStart(2, '0') + '-' + String(freeDay).padStart(2, '0');
    await page.locator('#edit-date').fill(newDate);
    check('Template dates follow date changes in the editor', (await page.locator('#edit-output').inputValue()).includes(String(freeDay).padStart(2, '0') + ' '));
    await page.locator('#form-edit-item').evaluate(form => form.requestSubmit());
    await page.waitForFunction(() => !document.getElementById('modal-edit-dialog').open);
    check('Template provenance survives saving', await page.evaluate(day => !!appState.items.find(i => i.tanggal === day).templates?.output, freeDay));
    await page.locator('#tbody-schedule-items button').first().click();
    await page.locator('#edit-preset').selectOption('std_0'); await page.locator('#btn-save-editor-preset').click();
    check('Saving an editor preset keeps reusable date tokens', await page.evaluate(() => appState.customPresets.at(-1).output.includes('{tanggal}')));
    await page.evaluate(() => {
      const oldDate = document.getElementById('edit-date').value;
      document.getElementById('edit-output').value = 'Rujukan manual ' + resolveDateTemplate('{tanggal}', new Date(oldDate + 'T12:00:00'));
      delete editorTemplates.output;
      const unused = Array.from({ length: 28 }, (_, i) => i + 1).find(day => !appState.items.some(item => item.tanggal === day));
      document.getElementById('edit-date').value = `${appState.year}-${String(appState.month).padStart(2, '0')}-${String(unused).padStart(2, '0')}`;
      window._originalConfirm = window.confirm; window.confirm = message => { window.manualDateWarning = message; return false; };
      saveEditor(); window.confirm = window._originalConfirm;
    });
    check('Manually dated text requires confirmation before moving an activity', await page.evaluate(() => document.getElementById('modal-edit-dialog').open && manualDateWarning.includes('tanggal kegiatan sebelumnya')));
    await page.evaluate(() => closeEditor(true));
    await page.route('**/api/workspaces/*', route => route.request().method() === 'PUT' ? route.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"Simulasi disk penuh"}' }) : route.continue());
    await page.locator('[data-inline-field=output]').first().fill('Pulihkan isian saat disk gagal');
    check('Disk failure is visible and leaves edits in place', !await page.evaluate(() => flushWorkspace()) && await page.locator('#disk-recovery-actions').isVisible());
    await page.unroute('**/api/workspaces/*');
    await page.reload(); await page.waitForFunction(() => appState.ready && diskReady);
    check('Pending browser edits survive reload and reach local files', await page.evaluate(() => flushAllDiskChanges()) && await page.locator('[data-inline-field=output]').first().inputValue() === 'Pulihkan isian saat disk gagal');
    await page.locator('#tbody-schedule-items button').first().click();
    await page.locator('#edit-rincian').fill('Isian editor belum diterapkan');
    await page.locator('#edit-output').fill('Hasil editor sementara');
    await page.evaluate(() => saveLastSession()); await page.reload();
    await page.waitForFunction(() => appState.ready && diskReady && document.getElementById('modal-edit-dialog').open);
    check('Unsubmitted editor recovers without changing committed activity', await page.locator('#edit-rincian').inputValue() === 'Isian editor belum diterapkan' && await page.evaluate(() => appState.items[0].rincian_kerja !== 'Isian editor belum diterapkan'));
    await page.evaluate(() => closeEditor(true));
    await page.locator('#tab-btn-pegawai').click(); await page.locator('#peg-nama').fill('Profil belum diterapkan');
    await page.evaluate(() => saveLastSession()); await page.reload(); await page.waitForFunction(() => appState.ready && diskReady);
    check('Unsubmitted profile recovers without changing report identity', await page.locator('#peg-nama').inputValue() === 'Profil belum diterapkan' && await page.evaluate(() => appState.pegawai.nama !== 'Profil belum diterapkan'));
    await page.evaluate(() => { populatePegawaiForm(); switchTab('schedule'); saveLastSession(); });
    await page.evaluate(() => {
      saveAutofillState({ ...autofillState, items: [...autofillState.items, { id: crypto.randomUUID(), field: 'output', text: 'Hasil uji pada {tanggal}', enabled: true, source: 'manual' }] });
    });
    await page.locator('[data-inline-field=output]').first().fill('Hasil uji pada');
    await page.keyboard.press('ArrowDown'); await page.keyboard.press('Enter');
    check('Keyboard suggestion applies a date template and keeps focus', await page.locator('[data-inline-field=output]').first().evaluate(input => document.activeElement === input && input.value.includes('2026')) && await page.evaluate(() => appState.items[0].templates.output.includes('{tanggal}')));
    await page.evaluate(() => flushAllDiskChanges()); await page.evaluate(() => localStorage.clear());
    await page.reload(); await page.waitForFunction(() => appState.ready && diskReady);
    check('Suggestion library survives browser cache deletion', await page.evaluate(() => autofillState.items.some(item => item.text === 'Hasil uji pada {tanggal}')));
    const beforeClear = await page.evaluate(() => JSON.stringify(appState.items));
    await page.locator('.maintenance-menu summary').click(); await page.locator('#btn-clear-items').click();
    await page.evaluate(() => flushWorkspace());
    check('Clear action empties text while retaining dates', await page.evaluate(() => appState.items.length > 0 && appState.items.every(item => !item.rencana_kerja && !item.rincian_kerja && !item.output)));
    await page.locator('#btn-undo-clear').click(); await page.evaluate(() => flushWorkspace());
    check('Undo restores all fields after the clear action', await page.evaluate(original => JSON.stringify(appState.items) === original, beforeClear));
    await page.evaluate(() => { window._originalSetItem = Storage.prototype.setItem; Storage.prototype.setItem = function() { throw new Error('Browser storage disabled'); }; });
    await page.locator('[data-inline-field=output]').first().fill('Tetap tersimpan saat cache browser gagal');
    check('Local disk saving works when browser storage is unavailable', await page.evaluate(() => flushAllDiskChanges()));
    await page.evaluate(() => { Storage.prototype.setItem = window._originalSetItem; delete window._originalSetItem; saveLastSession(); });
    await page.evaluate(() => flushAllDiskChanges());
    const beforeDelete = await page.evaluate(() => appState.items.length);
    await page.evaluate(() => deleteDayItem(0)); await page.evaluate(() => flushWorkspace());
    await page.locator('#recovery-history summary').click();
    await page.waitForFunction(() => document.getElementById('recovery-snapshot').options.length > 1);
    await page.locator('#recovery-snapshot').selectOption({ index: 1 }); await page.locator('#btn-restore-snapshot').click();
    await page.waitForFunction(count => appState.items.length === count, beforeDelete);
    check('Deleted activity is recoverable from disk history', await page.evaluate(() => !diskDirty));
    await page.evaluate(() => {
      const canvas = document.createElement('canvas'); canvas.width = 400; canvas.height = 200;
      const context = canvas.getContext('2d'); context.fillStyle = '#b42332'; context.fillRect(50, 50, 300, 100);
      window.testPNG = canvas.toDataURL('image/png');
    });
    const png = Buffer.from(await page.evaluate(() => window.testPNG.split(',')[1]), 'base64');
    await page.locator('[data-documentation-index="0"]:visible').click();
    await page.locator('#documentation-file').setInputFiles({ name: 'Dokumentasi uji.png', mimeType: 'image/png', buffer: png });
    await page.waitForFunction(() => !documentationBusy && documentationEntries.length === 1);
    await page.locator('#btn-save-documentation').click();
    await page.waitForFunction(() => !document.getElementById('modal-documentation-dialog').open);
    check('Documentation upload is linked to its activity', await page.evaluate(() => appState.items[0].documentation.length === 1));
    await page.locator('#tab-btn-pegawai').click();
    await page.locator('#peg-paraf-file').setInputFiles({ name: 'Paraf uji.png', mimeType: 'image/png', buffer: png });
    await page.waitForFunction(() => !parafBusy && !!document.getElementById('peg-paraf-id').value);
    check('Paraf upload stays pending until profile is applied', await page.evaluate(() => !appState.pegawai.paraf_id && profileChanged()));
    await page.locator('#btn-save-pegawai').click(); await page.evaluate(() => flushAllDiskChanges());
    const parafId = await page.evaluate(() => appState.pegawai.paraf_id);
    await page.reload(); await page.waitForFunction(() => appState.ready && diskReady);
    check('Photos and applied paraf survive reload', await page.evaluate(id => appState.pegawai.paraf_id === id && appState.items[0].documentation.length === 1, parafId));
    await page.locator('#tab-btn-schedule').click();
    await page.evaluate(() => flushAllDiskChanges());
    await page.locator('#btn-module-settings').click();
    const backupWait = page.waitForEvent('download'); await page.locator('#btn-backup-project').click();
    const backup = await backupWait; const backupPath = path.join(temporary, 'project-backup.zip'); await backup.saveAs(backupPath);
    await page.locator('#btn-module-wfa').click();
    check('Project backup can be downloaded', fs.readFileSync(backupPath).subarray(0, 2).toString() === 'PK');
    const priorOutput = await page.locator('[data-inline-field=output]').first().inputValue();
    await page.locator('[data-inline-field=output]').first().fill('Perubahan setelah cadangan'); await page.evaluate(() => flushWorkspace());
    await page.locator('#project-backup-file').setInputFiles(backupPath);
    await page.waitForFunction(() => diskReady && !diskLoading);
    await page.waitForFunction(() => !appState.items[0].output.includes('Perubahan setelah cadangan'));
    check('Restored backup returns committed report data', await page.locator('[data-inline-field=output]').first().inputValue() === priorOutput);
    check('Backup restore retains photo and paraf references', await page.evaluate(id => appState.pegawai.paraf_id === id && appState.items[0].documentation.length === 1, parafId));
    await page.evaluate(() => flushAllDiskChanges());
    const wordWait = page.waitForEvent('download'); await page.locator('#btn-export-menu').click(); await page.locator('#btn-export-docx').click();
    const word = await wordWait; await word.saveAs(path.join(temporary, 'report.docx'));
    check('Actual DOCX download works without invoking PDF rendering', fs.statSync(path.join(temporary, 'report.docx')).size > 10000);
    await page.evaluate(() => document.querySelectorAll('.toast').forEach(toast => toast.remove()));
    await page.screenshot({ path: path.join(temporary, 'desktop.png'), fullPage: true });
    const mobileContext = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    const phone = await open(base, mobileContext);
    check('Mobile defaults to readable cards', await phone.locator('#wrapper-card-view').isVisible());
    for (const width of [360, 390, 768, 1366]) {
      await phone.setViewportSize({ width, height: 900 });
      check('No viewport overflow at ' + width, await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    await phone.setViewportSize({ width: 390, height: 844 }); await phone.screenshot({ path: path.join(temporary, 'mobile.png'), fullPage: true });
    const legacy = await page.evaluate(() => ({ ...draftSnapshot(), year: 2027, month: 1, items: appState.items.map(item => ({ ...item, tahun: 2027, bulan: 1, output: 'Isian dari browser lama' })) }));
    const legacyContext = await browser.newContext();
    await legacyContext.addInitScript(data => {
      localStorage.setItem('wfa_workspace_v1', JSON.stringify(data));
      localStorage.setItem('wfa_custom_presets', JSON.stringify([{ label: 'Preset migrasi tersimpan', rincian: 'Kerja lama', output: 'Hasil lama' }]));
    }, legacy);
    const legacyPage = await open(base, legacyContext);
    check('Valid legacy browser draft migrates to a monthly local file', await legacyPage.evaluate(() => appState.year === 2027 && appState.month === 1 && appState.items[0].output === 'Isian dari browser lama'));
    const migrationFiles = fs.readdirSync(path.join(temporary, 'data', 'backups')).filter(name => name.startsWith('migrasi-browser-'));
    check('Migration preserves a raw copy including legacy presets', migrationFiles.some(name => fs.readFileSync(path.join(temporary, 'data', 'backups', name), 'utf8').includes('Preset migrasi tersimpan')));
    await legacyContext.close();
    const badContext = await browser.newContext(); const bad = await badContext.newPage();
    bad.on('dialog', dialog => dialog.accept());
    await bad.addInitScript(() => { if (!localStorage.getItem('seeded')) { localStorage.setItem('wfa_workspace_v1', 'invalid JSON'); localStorage.setItem('seeded', 'true'); } });
    await bad.goto(base); await bad.locator('#load-error').waitFor({ state: 'visible' });
    check('Invalid legacy draft offers recovery without silent replacement', await bad.locator('#disk-recovery-actions').isVisible() && await bad.evaluate(() => localStorage.getItem('wfa_workspace_v1') === 'invalid JSON'));
    await bad.locator('#project-backup-file').setInputFiles({ name: 'pemulihan.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(legacy)) });
    await bad.waitForFunction(() => diskReady && appState.ready && appState.month === 1);
    check('A valid recovery file can reopen the app after a bad legacy draft', await bad.evaluate(() => appState.items[0].output === 'Isian dari browser lama'));
    await badContext.close();
    check('No browser exceptions', errors.length === 0);
    fs.writeFileSync(path.join(temporary, 'results.json'), JSON.stringify({ passed, errors, temporary }, null, 2));
    console.log('ARTIFACTS ' + temporary);
  } finally {
    if (browser) await browser.close();
    child.kill();
    if (stderr) console.log('SERVER STDERR ' + stderr);
  }
})().catch(error => { console.error(error); console.error('ARTIFACTS ' + temporary); process.exitCode = 1; });
