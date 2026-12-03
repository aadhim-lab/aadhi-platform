const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createServer} = require('node:http');
const {mkdtemp, rm} = require('node:fs/promises');
const {tmpdir} = require('node:os');
const path = require('node:path');
const {chromium} = require('playwright');

async function verifyArchive() {
  const executable = process.env.AADHI_BROWSER_EXECUTABLE;
  assert.ok(executable, 'Set AADHI_BROWSER_EXECUTABLE to the extracted archive executable');
  const profile = await mkdtemp(path.join(tmpdir(), 'aadhi-archive-'));
  const fixture = createServer((_request, response) => {
    response.setHeader('Content-Type', 'text/html');
    response.end('<title>Packaged browser fixture</title><h1>AADHI preview navigation</h1>');
  });
  fixture.listen(0, '127.0.0.1');
  await once(fixture, 'listening');

  const child = spawn(executable, [
    '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--user-data-dir=' + profile,
  ], {stdio: ['ignore', 'ignore', 'pipe']});
  const exited = Promise.race([once(child, 'exit'), once(child, 'error')]).catch(() => {});
  let browser;
  try {
    let output = '';
    const debuggingURL = await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Packaged browser did not start: ' + output)), 25000);
      child.stderr.setEncoding('utf8');
      child.stderr.on('data', chunk => {
        output = (output + chunk).slice(-8192);
        const match = output.match(/DevTools listening on (ws:\/\/127\.0\.0\.1:\d+\/\S+)/);
        if (match) { clearTimeout(timer); resolve(match[1]); }
      });
      void exited.then(() => { clearTimeout(timer); reject(new Error('Packaged browser exited: ' + output)); });
    });
    browser = await chromium.connectOverCDP(debuggingURL, {timeout: 15000});
    let toolbar;
    const until = Date.now() + 15000;
    while (!toolbar && Date.now() < until) {
      toolbar = browser.contexts().flatMap(context => context.pages()).find(page => page.url().startsWith('file:'));
      if (!toolbar) await new Promise(resolve => setTimeout(resolve, 100));
    }
    assert.ok(toolbar, 'Packaged browser toolbar did not load');
    assert.match(decodeURIComponent(toolbar.url()), /\/extracted\/.*resources\/app\/index\.html$/i);
    const start = toolbar.getByRole('region', {name: 'Search or browse'});
    await start.waitFor({timeout: 10000});
    assert.equal(await toolbar.evaluate(async () => {
      const faces = await document.fonts.load('500 14px Inter');
      return faces.some(face => face.family === 'Inter' && face.status === 'loaded');
    }), true);
    await toolbar.getByLabel('Appearance').selectOption('dark', {timeout: 10000});
    await toolbar.screenshot({path: process.env.AADHI_BROWSER_SCREENSHOT, timeout: 10000});
    await start.getByLabel('Search or enter an address').fill('http://127.0.0.1:' + fixture.address().port);
    await start.getByRole('button', {name: 'Go', exact: true}).click({timeout: 10000});
    await toolbar.getByRole('button', {name: 'Packaged browser fixture'}).waitFor({timeout: 15000});
    console.log('Extracted archive rendered its bundled start page and navigated to the local fixture');
  } finally {
    await browser?.close().catch(() => {});
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGKILL');
    await exited;
    fixture.closeAllConnections();
    await new Promise(resolve => fixture.close(resolve));
    await rm(profile, {recursive: true, force: true});
  }
}

verifyArchive().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
