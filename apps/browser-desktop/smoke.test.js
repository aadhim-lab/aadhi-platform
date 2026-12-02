const {test} = require('node:test');
const assert = require('node:assert/strict');
const {createServer} = require('node:http');
const {mkdtemp, rm, readFile} = require('node:fs/promises');
const {tmpdir} = require('node:os');
const path = require('node:path');
const {_electron: electron} = require('playwright');

test('browser renders a website and switches between isolated tabs', {timeout: 60000}, async t => {
  const server = createServer((_request, response) => {
    response.writeHead(200, {'Content-Type': 'text/html'});
    response.end('<!doctype html><title>AADHI local test page</title><h1>Browser rendering works</h1>');
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const profile = await mkdtemp(path.join(tmpdir(), 'aadhi-browser-'));
  const launch = () => electron.launch({args: ['.', '--user-data-dir=' + profile]});
  let browser;
  t.after(async () => {
    try { await browser?.close(); }
    finally { await rm(profile, {recursive: true, force: true}); }
  });
  browser = await launch();
  const window = await browser.firstWindow();
  await window.getByLabel('Website address').fill('http://127.0.0.1:' + server.address().port);
  await window.getByRole('button', {name: 'Go', exact: true}).click();
  const firstTab = window.getByRole('button', {name: 'AADHI local test page'});
  await firstTab.waitFor();
  const rendered = await browser.evaluate(async ({webContents}) => {
    const page = webContents.getAllWebContents().find(contents => contents.getTitle() === 'AADHI local test page');
    return page.executeJavaScript('[document.querySelector("h1").textContent, typeof require, typeof window.browser]');
  });
  assert.deepEqual(rendered, ['Browser rendering works', 'undefined', 'undefined']);
  await window.getByRole('button', {name: 'New tab', exact: true}).click();
  assert.equal(await window.getByLabel('Website address').inputValue(), '');
  await window.getByLabel('Browsing history').selectOption({label: 'AADHI local test page'});
  await window.waitForFunction(() => document.querySelector('#address').value.startsWith('http://127.0.0.1:'));
  assert.match(await window.getByLabel('Website address').inputValue(), /^http:\/\/127\.0\.0\.1:/);
  await firstTab.first().click();
  await window.waitForFunction(() => document.querySelector('#address').value.startsWith('http://127.0.0.1:'));
  assert.match(await window.getByLabel('Website address').inputValue(), /^http:\/\/127\.0\.0\.1:/);

  await browser.close();
  browser = await launch();
  const reopened = await browser.firstWindow();
  await reopened.locator('#history option', {hasText: 'AADHI local test page'}).waitFor({state: 'attached'});
  reopened.once('dialog', dialog => dialog.accept());
  await reopened.getByRole('button', {name: 'Clear history', exact: true}).click();
  await reopened.waitForFunction(() => document.querySelector('#history').options.length === 1);
  assert.deepEqual(JSON.parse(await readFile(path.join(profile, 'browsing-history.json'), 'utf8')), []);
});
