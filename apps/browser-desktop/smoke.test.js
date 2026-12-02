const {test} = require('node:test');
const assert = require('node:assert/strict');
const {createServer} = require('node:http');
const {_electron: electron} = require('playwright');

test('browser renders a website and switches between isolated tabs', {timeout: 60000}, async t => {
  const server = createServer((_request, response) => {
    response.writeHead(200, {'Content-Type': 'text/html'});
    response.end('<!doctype html><title>AADHI local test page</title><h1>Browser rendering works</h1>');
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const browser = await electron.launch({args: ['.']});
  t.after(() => browser.close());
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
  await window.getByLabel('Session history').selectOption({label: 'AADHI local test page'});
  await window.waitForFunction(() => document.querySelector('#address').value.startsWith('http://127.0.0.1:'));
  assert.match(await window.getByLabel('Website address').inputValue(), /^http:\/\/127\.0\.0\.1:/);
  await firstTab.first().click();
  await window.waitForFunction(() => document.querySelector('#address').value.startsWith('http://127.0.0.1:'));
  assert.match(await window.getByLabel('Website address').inputValue(), /^http:\/\/127\.0\.0\.1:/);
});
