// Real frozen application + real Evergreen; no active user files are used.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const net = require('node:net');
const { spawn, spawnSync } = require('node:child_process');
const assert = require('node:assert/strict');
let chromium;
for (const candidate of [process.env.WFA_PLAYWRIGHT_PATH, 'playwright', 'C:/Users/Administrator/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright'].filter(Boolean)) {
  try { ({ chromium } = require(candidate)); break; } catch {}
}
if (!chromium) throw new Error('Playwright belum tersedia untuk pemeriksaan.');
const root = path.resolve(__dirname, '..');
const build = JSON.parse(fs.readFileSync(path.join(root, '.build/last-portable-build.json')));
const sandbox = fs.mkdtempSync(path.join(os.tmpdir(), 'wfa-portable-acceptance-'));
const app = path.join(sandbox, 'Laporan WFA Uji ü');
const source = process.env.WFA_PORTABLE_FOLDER || build.app;
fs.mkdirSync(app);
// A candidate may already be in use by the user: copy program files from its manifest only.
const programManifest = JSON.parse(fs.readFileSync(path.join(source, 'manifest.json')));
for (const name of [...Object.keys(programManifest.files), 'manifest.json']) {
  const target = path.join(app, name); fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.copyFileSync(path.join(source, name), target);
}
const exe = path.join(app, 'Laporan WFA.exe');
const stateFile = path.join(app, 'data/desktop-state.json');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const temporaryPort = () => new Promise(resolve => { const server = net.createServer(); server.listen(0, '127.0.0.1', () => { const port = server.address().port; server.close(() => resolve(port)); }); });
const parentPython = process.env.WFA_PYTHON || 'python';
const env = { ...process.env, PATH: [process.env.SystemRoot, path.join(process.env.SystemRoot, 'System32'), path.join(process.env.SystemRoot, 'System32/WindowsPowerShell/v1.0')].join(path.delimiter) };
for (const key of Object.keys(env)) if (key.startsWith('WFA_') || key.startsWith('PYTHON')) delete env[key];
const results = [], errors = [];
const canonical = value => fs.realpathSync.native(value).toLowerCase();
const check = (name, value) => { assert.ok(value, name); results.push(name); console.log('PASS ' + results.length + ': ' + name); };
let child, browser, page, state, cdpPort;

async function launch() {
  cdpPort = await temporaryPort();
  child = spawn(exe, ['--test-mode', '--cdp-port', String(cdpPort)], { cwd: os.tmpdir(), env, windowsHide: true, stdio: 'ignore' });
  child.on('error', error => errors.push(error.message));
  for (let i = 0; i < 200; i++) {
    if (fs.existsSync(stateFile)) {
      try { state = JSON.parse(fs.readFileSync(stateFile)); if (state.ready) break; } catch {}
    }
    if (child.exitCode !== null) throw new Error('EXE exited ' + child.exitCode + '; ' + fs.readFileSync(path.join(app, 'data/logs/console.log'), 'utf8'));
    await sleep(150);
  }
  assert.ok(state?.ready, 'Desktop did not become ready');
  fs.writeFileSync(path.join(sandbox, 'test-process.json'), JSON.stringify({ state, cdpPort }));
  browser = await chromium.connectOverCDP('http://127.0.0.1:' + cdpPort);
  page = browser.contexts()[0].pages().find(page => page.url().startsWith(state.url));
  assert.ok(page, 'WebView2 must load the bundled application');
  page.on('pageerror', error => errors.push(error.message));
  page.on('dialog', dialog => dialog.accept(dialog.type() === 'prompt' ? 'Preset desktop' : undefined));
  await page.waitForFunction(() => appState.ready && diskReady);
  await page.evaluate(() => flushAllDiskChanges());
}
async function closeNormally() {
  const closed = spawnSync(parentPython, [path.join(__dirname, 'close-desktop.py'), String(state.pid)], { encoding: 'utf8', windowsHide: true });
  assert.equal(closed.status, 0, closed.stderr);
  for (let i = 0; i < 150 && fs.existsSync(stateFile); i++) await sleep(100);
  assert.ok(!fs.existsSync(stateFile), 'Window close must clean up its server');
  for (let i = 0; i < 50 && child.exitCode === null; i++) await sleep(100);
  assert.equal(child.exitCode, 0, 'Desktop process must exit normally');
  browser = null;
}
async function api(endpoint, data) {
  const response = data === undefined ? await page.request.get(state.url + endpoint) : await page.request.post(state.url + endpoint, { data, timeout: 150000 });
  assert.ok(response.ok(), endpoint + ': ' + response.status() + ' ' + (response.ok() ? '' : await response.text()));
  return response;
}

(async () => {
  try {
    await launch();
    check('Frozen EXE runs with no Python/Node on its PATH', !env.PATH.toLowerCase().includes('python') && fs.existsSync(path.join(app, '_internal/python314.dll')));
    check('Evergreen renders the actual application window', state.renderer === 'edgechromium' && !!state.evergreen && await page.title().then(title => title.includes('Laporan Kinerja WFA')));
    check('Writable data and exports are beside EXE, outside bundled resources', canonical(state.data_dir) === canonical(path.join(app, 'data')) && canonical(state.export_dir) === canonical(path.join(app, 'exports')));
    check('Fresh portable starts with blank report details', await page.evaluate(() => appState.items.every(item => !item.rincian_kerja && !item.output)));
    const duplicate = spawn(exe, ['--test-mode'], { cwd: os.tmpdir(), env, windowsHide: true, stdio: 'ignore' });
    const duplicateCode = await new Promise(resolve => duplicate.once('exit', resolve));
    check('Opening EXE twice keeps the original process and report', duplicateCode === 0 && fs.existsSync(stateFile) && JSON.parse(fs.readFileSync(stateFile)).pid === state.pid);
    await page.locator('[data-inline-field=rincian_kerja]').first().fill('Kegiatan uji paket portable');
    await page.locator('[data-inline-field=output]').first().fill('Disimpan saat jendela ditutup');
    const activeKey = await page.evaluate(() => activePeriod());
    await closeNormally();
    check('Native close flushes edits and stops its backend', JSON.parse(fs.readFileSync(path.join(app, 'data/workspaces', activeKey + '.json'))).items[0].output === 'Disimpan saat jendela ditutup');
    const originalURL = state.url;
    await launch();
    check('Restart preserves the saved report and origin', state.url === originalURL && await page.locator('[data-inline-field=output]').first().inputValue() === 'Disimpan saat jendela ditutup');
    await page.locator('#tbody-schedule-items button').first().click();
    await page.locator('#edit-rincian').fill('Draf editor desktop belum diterapkan');
    await closeNormally(); await launch();
    check('Persistent WebView2 profile recovers pending editor fields', await page.locator('#modal-edit-dialog').isVisible() && await page.locator('#edit-rincian').inputValue() === 'Draf editor desktop belum diterapkan');
    await page.evaluate(() => closeEditor(true));
    const imageData = await page.evaluate(() => {
      const canvas = document.createElement('canvas'); canvas.width = 696; canvas.height = 402;
      const ctx = canvas.getContext('2d'); ctx.strokeStyle = '#16356c'; ctx.lineWidth = 8; ctx.beginPath(); ctx.moveTo(200, 270); ctx.lineTo(300, 120); ctx.lineTo(420, 270); ctx.stroke();
      return canvas.toDataURL('image/png');
    });
    const png = Buffer.from(imageData.split(',')[1], 'base64');
    await page.locator('[data-documentation-index="0"]:visible').click();
    await page.locator('#documentation-file').setInputFiles({ name: 'Dokumentasi portable.png', mimeType: 'image/png', buffer: png });
    await page.waitForFunction(() => !documentationBusy && documentationEntries.length === 1);
    await page.locator('#btn-save-documentation').click();
    await page.waitForFunction(() => !document.getElementById('modal-documentation-dialog').open);
    check('Frozen Pillow accepts and persists photo upload', await page.evaluate(() => appState.items[0].documentation.length === 1));
    await page.locator('#tab-btn-pegawai').click();
    await page.locator('#peg-paraf-file').setInputFiles({ name: 'Paraf portable.png', mimeType: 'image/png', buffer: png });
    await page.waitForFunction(() => !parafBusy && !!document.getElementById('peg-paraf-id').value);
    await page.locator('#btn-save-pegawai').click(); await page.evaluate(() => flushAllDiskChanges());
    check('Frozen paraf upload applies to the saved profile', await page.evaluate(() => !!appState.pegawai.paraf_id));
    await page.locator('#tab-btn-schedule').click();
    spawnSync(parentPython, [path.join(__dirname, 'close-desktop.py'), String(state.pid), '--show'], { windowsHide: true });
    await sleep(500);
    const nativeCDP = await browser.contexts()[0].newCDPSession(page);
    await nativeCDP.send('Browser.setDownloadBehavior', { behavior: 'default' });
    const nativeDownload = path.join(sandbox, 'native-download.docx');
    const saver = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', path.join(__dirname, 'save-desktop-dialog.ps1'), '-TargetProcessId', String(state.pid), '-Destination', nativeDownload], { windowsHide: true });
    let saveLog = ''; saver.stdout.on('data', chunk => { saveLog += chunk; }); saver.stderr.on('data', chunk => { saveLog += chunk; });
    const savedDialog = new Promise(resolve => saver.once('exit', resolve));
    await page.locator('#btn-export-menu').click(); await page.locator('#btn-export-docx').click();
    const saveCode = await savedDialog;
    assert.equal(saveCode, 0, saveLog);
    for (let i = 0; i < 100 && (!fs.existsSync(nativeDownload) || fs.statSync(nativeDownload).size < 10000); i++) await sleep(100);
    check('Native Save As dialog completes an actual UI DOCX download', fs.readFileSync(nativeDownload).subarray(0, 2).toString() === 'PK');
    const payload = await page.evaluate(() => reportPayload(appState.items.slice(0, 2)));
    const word = await api('/api/export/docx', payload);
    const wordData = await word.body(); fs.writeFileSync(path.join(sandbox, 'portable.docx'), wordData);
    check('Frozen DOCX export finds its packaged template and image assets', wordData.subarray(0, 2).toString() === 'PK' && wordData.length > 10000);
    const preview = await (await api('/api/preview', payload)).json();
    check('Frozen Word worker and PDFium produce photo/paraf preview', preview.page_count === 5 && preview.pages.length === 5);
    const pdf = await api('/api/export/pdf', payload); const pdfData = await pdf.body();
    fs.writeFileSync(path.join(sandbox, 'portable.pdf'), pdfData);
    check('Preview and PDF download use identical bytes', pdfData.equals(await (await api(preview.pdf_url)).body()));
    const archive = await api('/api/export/zip', payload); fs.writeFileSync(path.join(sandbox, 'portable.zip'), await archive.body());
    check('ZIP document export succeeds from frozen package', (await archive.body()).subarray(0, 2).toString() === 'PK');
    const saved = await (await api('/api/save-local', payload)).json();
    check('Local export stays in the portable exports folder', canonical(saved.result.target_dir).startsWith(canonical(path.join(app, 'exports')) + path.sep) && fs.readdirSync(saved.result.target_dir).length === 7);
    const backup = await api('/api/backup'); const backupData = await backup.body(); fs.writeFileSync(path.join(sandbox, 'project-backup.zip'), backupData);
    check('Portable project backup includes editable state', backupData.subarray(0, 2).toString() === 'PK');
    await page.locator('[data-inline-field=output]').first().fill('Perubahan setelah backup'); await page.evaluate(() => flushAllDiskChanges());
    await page.locator('#project-backup-file').setInputFiles(path.join(sandbox, 'project-backup.zip'));
    await page.waitForFunction(() => diskReady && !diskLoading && appState.items[0].output === 'Disimpan saat jendela ditutup');
    check('Portable restore returns data, photo and paraf references', await page.evaluate(() => appState.items[0].documentation.length === 1 && !!appState.pegawai.paraf_id));
    await page.evaluate(() => { exportBusy = true; });
    spawnSync(parentPython, [path.join(__dirname, 'close-desktop.py'), String(state.pid)], { windowsHide: true });
    await sleep(700);
    check('Window close is blocked while export is active', fs.existsSync(stateFile) && !page.isClosed());
    await page.evaluate(() => { exportBusy = false; document.querySelectorAll('.toast').forEach(toast => toast.remove()); });
    spawnSync(parentPython, [path.join(__dirname, 'close-desktop.py'), String(state.pid), '--show'], { windowsHide: true });
    await sleep(500);
    await page.screenshot({ path: path.join(sandbox, 'desktop-webview2.png'), fullPage: true });
    check('No JavaScript exceptions in native WebView2', errors.length === 0);
    await closeNormally();
    // Move the complete folder; all persistent paths must follow the EXE.
    const moved = path.join(sandbox, 'WFA moved path'); fs.cpSync(app, moved, { recursive: true });
    const startMoved = spawn(path.join(moved, 'Laporan WFA.exe'), ['--serve-only', '--port', String(await temporaryPort())], { cwd: os.tmpdir(), env, windowsHide: true, stdio: 'ignore' });
    const movedState = path.join(moved, 'data/desktop-state.json');
    let restored;
    for (let i = 0; i < 100; i++) {
      if (fs.existsSync(movedState)) { restored = JSON.parse(fs.readFileSync(movedState)); if (restored.ready) break; }
      await sleep(100);
    }
    const response = await fetch(restored.url + '/api/workspaces/' + activeKey);
    const movedReport = await response.json();
    check('Moving folder preserves reports without Python installation', movedReport.items[0].output === 'Disimpan saat jendela ditutup');
    startMoved.kill();
    fs.writeFileSync(path.join(sandbox, 'results.json'), JSON.stringify({ passed: results.length, results, errors, sandbox, program: build.app, evergreen: state.evergreen }, null, 2));
    fs.writeFileSync(path.join(root, '.impeccable/review/portable/acceptance-path.txt'), sandbox);
    console.log('ARTIFACTS ' + sandbox);
  } finally {
    if (browser && fs.existsSync(stateFile)) {
      try { await closeNormally(); } catch { child?.kill(); }
    }
    console.log('ARTIFACTS ' + sandbox);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
