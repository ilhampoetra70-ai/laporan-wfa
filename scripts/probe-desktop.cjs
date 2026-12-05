// Short source-host probe; full portable checks use the built executable separately.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { chromium } = require(process.env.WFA_PLAYWRIGHT_PATH || 'C:/Users/Administrator/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright');
(async () => {
  const info = JSON.parse(fs.readFileSync('.impeccable/review/portable/source-process.json'));
  const stateFile = path.join(info.sandbox, 'data', 'desktop-state.json');
  const state = JSON.parse(fs.readFileSync(stateFile));
  const browser = await chromium.connectOverCDP('http://127.0.0.1:' + info.cdp_port);
  const page = browser.contexts()[0].pages().find(page => page.url().startsWith(state.url));
  await page.waitForFunction(() => appState.ready && diskReady);
  await page.locator('[data-inline-field=output]').first().fill('Probe penutupan desktop');
  const result = spawnSync('python', ['scripts/close-desktop.py', String(state.pid)], { encoding: 'utf8' });
  assert.equal(result.status, 0, result.stderr);
  for (let i = 0; i < 100 && fs.existsSync(stateFile); i++) await new Promise(resolve => setTimeout(resolve, 100));
  assert.ok(!fs.existsSync(stateFile), 'Native close must stop the owned server');
  const reports = fs.readdirSync(path.join(info.sandbox, 'data', 'workspaces'));
  assert.ok(reports.some(name => fs.readFileSync(path.join(info.sandbox, 'data', 'workspaces', name), 'utf8').includes('Probe penutupan desktop')));
  console.log('PASS: real Evergreen window, CDP DOM, edit, native close, flush-to-disk and backend shutdown');
})().catch(error => { console.error(error); process.exitCode = 1; });
