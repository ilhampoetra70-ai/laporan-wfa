module.exports = async function checkParaf(browser, check, output) {
  const fs = require('node:fs'), path = require('node:path');
  const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('dialog', dialog => dialog.accept());
  await page.goto(process.env.WFA_URL || 'http://127.0.0.1:8080'); await page.waitForFunction(() => appState.ready);
  await page.locator('#tab-btn-pegawai').click();
  check('Paraf upload is optional under Atasan & pengesahan', await page.locator('#peg-paraf-file').isVisible() && await page.locator('#paraf-empty').isVisible());
  const png = await page.evaluate(() => {
    const canvas = document.createElement('canvas'); canvas.width = 696; canvas.height = 402;
    const context = canvas.getContext('2d');
    for (const [color, x, y] of [['#e61e1e', 0, 0], ['#14b41e', 556, 0], ['#143ce6', 0, 322], ['#d214b4', 556, 322]]) { context.fillStyle = color; context.fillRect(x, y, 140, 80); }
    context.strokeStyle = '#16356c'; context.lineWidth = 8; context.beginPath(); context.moveTo(200, 270); context.lineTo(300, 120); context.lineTo(420, 270); context.stroke();
    return canvas.toDataURL('image/png').split(',')[1];
  });
  const fixture = { name: 'Paraf uji.png', mimeType: 'image/png', buffer: Buffer.from(png, 'base64') };
  await page.locator('#peg-paraf-file').setInputFiles({ name: 'Bukan gambar.txt', mimeType: 'text/plain', buffer: Buffer.from('invalid') });
  check('Paraf rejects unsupported files without changing the profile', (await page.locator('#paraf-error').innerText()).includes('JPG, PNG, atau WebP') && await page.locator('#peg-paraf-id').inputValue() === '');
  await page.route('**/api/paraf', route => route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"Simulasi unggahan gagal"}' }));
  await page.locator('#peg-paraf-file').setInputFiles(fixture); await page.waitForFunction(() => !parafBusy);
  check('Failed paraf upload keeps the profile intact and allows retry', await page.locator('#peg-paraf-id').inputValue() === '' && await page.locator('#btn-save-pegawai').isEnabled() && (await page.locator('#paraf-error').innerText()).includes('Simulasi unggahan gagal'));
  await page.unroute('**/api/paraf');
  await page.locator('#peg-paraf-file').setInputFiles(fixture); await page.waitForFunction(() => !parafBusy);
  const id = await page.locator('#peg-paraf-id').inputValue();
  check('Uploading paraf prepares a profile change without applying it prematurely', /^[a-f0-9]{64}$/.test(id) && await page.locator('#paraf-preview').isVisible() && await page.evaluate(() => !appState.pegawai.paraf_id && profileChanged()));
  await page.reload(); await page.waitForFunction(() => appState.ready);
  check('Pending paraf reference is recovered with the last profile session', await page.locator('#peg-paraf-id').inputValue() === id && await page.locator('#paraf-preview').isVisible() && await page.evaluate(() => !appState.pegawai.paraf_id));
  await page.locator('#btn-save-pegawai').click();
  check('Saving the profile applies and persists its paraf', await page.evaluate(expected => appState.pegawai.paraf_id === expected && JSON.parse(localStorage.getItem('wfa_pegawai')).paraf_id === expected && !profileChanged(), id));
  await page.reload(); await page.waitForFunction(() => appState.ready); await page.locator('#tab-btn-pegawai').click();
  await page.locator('#paraf-image').evaluate(image => image.decode());
  check('Paraf preview uses the enlarged signature area after reload', await page.locator('#paraf-image').evaluate(image => { const rect = image.getBoundingClientRect(); return rect.width > 200 && Math.abs(rect.height - 1.5 * 96) < .1; }));
  const original = await page.request.get(new URL(`/api/paraf/${id}.png`, page.url()).href);
  fs.writeFileSync(path.join(output, 'paraf-upload.png'), await original.body());
  await page.locator('.paraf-settings').scrollIntoViewIfNeeded(); await page.screenshot({ path: path.join(output, 'desktop-paraf.png') });
  await page.setViewportSize({ width: 390, height: 844 }); await page.locator('.paraf-settings').scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(output, 'mobile-paraf.png') });
  check('Paraf settings fit the mobile viewport', await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
  // Export just two dates in isolated browser data; real user reports stay untouched.
  await page.evaluate(() => { appState.items = appState.items.slice(0, 2); renderScheduleView(); persistDraft(); });
  await page.locator('#tab-btn-schedule').click();
  await page.locator('#btn-preview-all').click();
  await page.waitForFunction(() => $('modal-sheets-body').dataset.ready === 'true', null, { timeout: 150000 });
  check('Paraf appears in the canonical four-page report without an extra page', await page.locator('.document-sheet').count() === 4);
  const preview = await page.request.get(new URL(await page.evaluate(() => previewPDFURL), page.url()).href);
  fs.writeFileSync(path.join(output, 'paraf-preview.pdf'), await preview.body());
  await page.locator('#btn-close-modal').click();
  for (const format of ['pdf', 'docx', 'zip']) {
    await page.locator('#btn-export-menu').click();
    const pending = page.waitForEvent('download', { timeout: 150000 }); await page.locator(`#btn-export-${format}`).click();
    await (await pending).saveAs(path.join(output, `paraf-export.${format}`)); await page.waitForFunction(() => !exportBusy);
  }
  check('Paraf preview and exported PDF use the same document', fs.readFileSync(path.join(output, 'paraf-preview.pdf')).equals(fs.readFileSync(path.join(output, 'paraf-export.pdf'))));
  const payload = await page.evaluate(() => ({ ...reportPayload(), open_folder: false }));
  const saved = await page.request.post(new URL('/api/save-local', page.url()).href, { data: { ...payload, output_dir: path.join(output, 'paraf-save-local') }, timeout: 150000 });
  check('Local export includes the saved paraf profile', saved.ok() && (await saved.json()).result.total_pages === 4);
  const missing = await page.request.post(new URL('/api/export/pdf', page.url()).href, { data: { ...payload, pegawai: { ...payload.pegawai, paraf_id: '0'.repeat(64) } } });
  check('Missing paraf stops export with a recovery message', missing.status() === 400 && (await missing.json()).error.includes('Unggah ulang'));
  await page.locator('#tab-btn-pegawai').click(); await page.locator('#btn-remove-paraf').click();
  check('Removing paraf stays pending until the profile is saved', await page.locator('#paraf-empty').isVisible() && await page.evaluate(expected => appState.pegawai.paraf_id === expected && profileChanged(), id));
  await page.locator('#btn-save-pegawai').click(); await page.reload(); await page.waitForFunction(() => appState.ready);
  check('Saved paraf removal survives reload', await page.evaluate(() => !appState.pegawai.paraf_id) && await page.locator('#peg-paraf-id').inputValue() === '');
  const without = await page.request.post(new URL('/api/export/pdf', page.url()).href, { data: await page.evaluate(() => reportPayload()), timeout: 150000 });
  fs.writeFileSync(path.join(output, 'paraf-removed.pdf'), await without.body());
  check('Paraf workflows have no browser errors', errors.length === 0);
};
