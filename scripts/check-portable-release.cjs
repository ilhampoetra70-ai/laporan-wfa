// Extract and open the exact delivery ZIP; all writes go to a temporary copy.
const fs = require('node:fs'), path = require('node:path'), os = require('node:os');
const assert = require('node:assert/strict'), crypto = require('node:crypto'), net = require('node:net');
const { spawn, spawnSync } = require('node:child_process');
const { chromium } = require(process.env.WFA_PLAYWRIGHT_PATH || 'C:/Users/Administrator/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright');
const root = path.resolve(__dirname, '..');
const release = JSON.parse(fs.readFileSync(path.join(root, '.impeccable/review/portable/release.json')));
const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'wfa-release-zip-'));
const python = process.env.WFA_PYTHON || 'python';
const hash = raw => crypto.createHash('sha256').update(raw).digest('hex');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const checks = [];
const check = (name, condition) => { assert.ok(condition, name); checks.push(name); console.log('PASS ' + name); };
let child, browser, state, app;
async function nativeSave(page, destination, action) {
  const helper = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', path.join(__dirname, 'save-desktop-dialog.ps1'), '-TargetProcessId', String(state.pid), '-Destination', destination], { windowsHide: true });
  let log = ''; helper.stdout.on('data', chunk => { log += chunk; }); helper.stderr.on('data', chunk => { log += chunk; });
  const finished = new Promise(resolve => helper.once('exit', resolve));
  await action();
  assert.equal(await finished, 0, log);
  for (let i = 0; i < 150 && !fs.existsSync(destination); i++) await sleep(100);
  assert.ok(fs.existsSync(destination), destination);
}
(async () => {
  try {
    assert.equal(hash(fs.readFileSync(release.zip)), release.zip_sha256);
    const extracted = spawnSync(python, ['-c', 'import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])', release.zip, temporary], { encoding: 'utf8', windowsHide: true });
    assert.equal(extracted.status, 0, extracted.stderr);
    app = path.join(temporary, path.basename(release.folder));
    const manifest = JSON.parse(fs.readFileSync(path.join(app, 'manifest.json')));
    for (const [name, digest] of Object.entries({ ...manifest.files, ...release.snapshot_files })) assert.equal(hash(fs.readFileSync(path.join(app, name))), digest, name);
    check('Exact delivery ZIP preserves all program and project-data checksums', true);
    const listener = net.createServer(); await new Promise(resolve => listener.listen(0, '127.0.0.1', resolve));
    const cdp = listener.address().port; await new Promise(resolve => listener.close(resolve));
    const env = { ...process.env, PATH: [process.env.SystemRoot, path.join(process.env.SystemRoot, 'System32'), path.join(process.env.SystemRoot, 'System32/WindowsPowerShell/v1.0')].join(path.delimiter) };
    for (const key of Object.keys(env)) if (key.startsWith('WFA_') || key.startsWith('PYTHON')) delete env[key];
    child = spawn(path.join(app, 'Laporan WFA.exe'), ['--test-mode', '--cdp-port', String(cdp)], { cwd: os.tmpdir(), env, windowsHide: true, stdio: 'ignore' });
    const stateFile = path.join(app, 'data/desktop-state.json');
    for (let i = 0; i < 150; i++) {
      if (fs.existsSync(stateFile)) { state = JSON.parse(fs.readFileSync(stateFile)); if (state.ready) break; }
      assert.equal(child.exitCode, null, 'Delivery EXE exited early'); await sleep(100);
    }
    assert.ok(state?.ready); assert.equal(state.pid, child.pid);
    browser = await chromium.connectOverCDP('http://127.0.0.1:' + cdp);
    const page = browser.contexts()[0].pages().find(page => page.url().startsWith(state.url));
    page.on('dialog', dialog => dialog.accept());
    await page.waitForFunction(() => diskReady && appState.ready);
    const period = await page.evaluate(() => activePeriod());
    const original = JSON.parse(fs.readFileSync(path.join(app, 'data/workspaces', period + '.json')));
    const loaded = await page.evaluate(() => ({ items: appState.items, pegawai: appState.pegawai }));
    assert.deepEqual(loaded.items, original.items); assert.deepEqual(loaded.pegawai, original.pegawai);
    check('ZIP-extracted desktop opens the original report, photos and paraf', loaded.items.length === 8 && !!loaded.pegawai.paraf_id);
    const backup = path.join(temporary, 'cadangan-asli.zip');
    await page.locator('#btn-module-settings').click();
    await nativeSave(page, backup, () => page.locator('#btn-backup-project').click());
    await page.locator('#btn-module-wfa').click();
    check('Desktop backup button saves ZIP through the native Windows dialog', fs.readFileSync(backup).subarray(0, 2).toString() === 'PK');
    const recovery = path.join(temporary, 'salinan-perubahan.json');
    await nativeSave(page, recovery, () => page.evaluate(() => { window.recoveryComplete = false; downloadRecovery().then(() => { window.recoveryComplete = true; }); }));
    await page.waitForFunction(() => window.recoveryComplete);
    assert.deepEqual(JSON.parse(fs.readFileSync(recovery)).items, original.items);
    check('Desktop recovery JSON preserves the original activity data', true);
    const payload = await page.evaluate(() => reportPayload(appState.items));
    const rendering = page.request.post(state.url + '/api/preview', { data: payload, timeout: 150000 });
    let busy = false;
    for (let i = 0; i < 100; i++) {
      busy = (await (await page.request.get(state.url + '/api/health')).json()).renderer.busy;
      if (busy) break; await sleep(20);
    }
    assert.ok(busy, 'Must observe actual Word processing before testing close');
    const attempted = spawnSync(python, [path.join(__dirname, 'close-desktop.py'), String(state.pid)], { windowsHide: true });
    assert.equal(attempted.status, 0); await sleep(300);
    check('Native close keeps the window open during actual Word processing', fs.existsSync(stateFile) && !page.isClosed());
    const previewResponse = await rendering;
    assert.ok(previewResponse.ok(), await previewResponse.text());
    const preview = await previewResponse.json();
    check('Original project report renders from the ZIP-extracted executable', preview.page_count > 0 && preview.pages.length === preview.page_count);
    const closed = spawnSync(python, [path.join(__dirname, 'close-desktop.py'), String(state.pid)], { windowsHide: true });
    assert.equal(closed.status, 0);
    for (let i = 0; i < 150 && child.exitCode === null; i++) await sleep(100);
    check('Delivery executable closes normally and stops its server', child.exitCode === 0 && !fs.existsSync(stateFile));
    browser = null;
    fs.writeFileSync(path.join(root, '.impeccable/review/portable/release-checks.json'), JSON.stringify({ checks, temporary, zip_sha256: release.zip_sha256, original_report_pages: preview.page_count, evergreen: state.evergreen }, null, 2));
    console.log('ARTIFACTS ' + temporary);
  } finally {
    if (child?.exitCode === null) {
      try { spawnSync(python, [path.join(__dirname, 'close-desktop.py'), String(state?.pid || child.pid)], { windowsHide: true }); await sleep(1500); } catch {}
      if (child.exitCode === null) child.kill();
    }
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
