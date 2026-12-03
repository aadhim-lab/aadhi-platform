const {test} = require('node:test');
const assert = require('node:assert/strict');
const {createServer} = require('node:http');
const {mkdtemp, rm, readFile} = require('node:fs/promises');
const {tmpdir} = require('node:os');
const path = require('node:path');
const {_electron: electron} = require('playwright');

test('browser renders a website and switches between isolated tabs', {timeout: 60000}, async t => {
  const server = createServer((request, response) => {
    if (request.url === '/fixture.txt') {
      response.writeHead(200, {
        'Content-Type': 'text/plain',
        'Content-Disposition': 'attachment; filename="fixture.txt"',
      });
      response.end('AADHI browser download fixture');
      return;
    }
    if (request.url === '/slow.txt') {
      response.writeHead(200, {
        'Content-Type': 'application/octet-stream',
        'X-Content-Type-Options': 'nosniff',
        'Content-Disposition': 'attachment; filename="slow.txt"',
        'Content-Length': '1000000',
      });
      response.write(Buffer.alloc(64 * 1024, 65));
      return;
    }
    response.writeHead(200, {'Content-Type': 'text/html'});
    response.end('<!doctype html><title>AADHI local test page</title><h1>Browser rendering works</h1><a href="/fixture.txt">Download fixture</a>');
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const profile = await mkdtemp(path.join(tmpdir(), 'aadhi-browser-'));
  const executablePath = process.env.AADHI_BROWSER_EXECUTABLE;
  const resources = executablePath && path.resolve(path.dirname(executablePath),
    process.platform === 'darwin' ? '../Resources' : 'resources');
  const launch = () => electron.launch({
    executablePath, args: [resources ? path.join(resources, 'app') : '.', '--user-data-dir=' + profile],
    timeout: 20000,
  });
  let browser;
  t.after(async () => {
    try { await browser?.close(); }
    finally { await rm(profile, {recursive: true, force: true}); }
  });
  browser = await launch();
  const window = await browser.firstWindow();
  const start = window.getByRole('region', {name: 'Search or browse'});
  await start.waitFor();
  if (executablePath) {
    const mainPath = await browser.evaluate(({app}) => app.getAppPath());
    assert.equal(mainPath, path.join(resources, 'app'));
  }
  const faceLoaded = await window.evaluate(async () => {
    const faces = await document.fonts.load('500 14px Inter');
    return faces.some(face => face.family === 'Inter' && face.status === 'loaded') &&
      getComputedStyle(document.body).fontFamily.startsWith('Inter');
  });
  assert.equal(faceLoaded, true);
  await window.getByLabel('Appearance').selectOption('dark');
  assert.equal(await window.locator('html').getAttribute('data-theme'), 'dark');
  if (process.env.AADHI_BROWSER_SCREENSHOT) {
    await window.screenshot({path: process.env.AADHI_BROWSER_SCREENSHOT});
  }
  await start.getByLabel('Search or enter an address').fill('http://127.0.0.1:' + server.address().port);
  await start.getByRole('button', {name: 'Go', exact: true}).click();
  await start.waitFor({state: 'hidden'});
  const firstTab = window.getByRole('button', {name: 'AADHI local test page'});
  await firstTab.waitFor();
  const rendered = await browser.evaluate(async ({webContents}) => {
    const page = webContents.getAllWebContents().find(contents => contents.getTitle() === 'AADHI local test page');
    return page.executeJavaScript('[document.querySelector("h1").textContent, typeof require, typeof window.browser]');
  });
  assert.deepEqual(rendered, ['Browser rendering works', 'undefined', 'undefined']);
  function startDownload(filename, fromPage = true) {
    return browser.evaluate(async ({session, webContents}, {filename, savePath, fromPage}) => {
      session.fromPartition('persist:aadhi-browser').once('will-download', (_event, item) => item.setSavePath(savePath));
      const page = webContents.getAllWebContents().find(contents => contents.getTitle() === 'AADHI local test page');
      if (fromPage) {
        await page.executeJavaScript(`document.querySelector('a[href="/${filename}"]').click()`, true);
      } else {
        page.downloadURL(new URL(filename, page.getURL()).href);
      }
    }, {filename, savePath: path.join(profile, filename), fromPage});
  }
  await startDownload('fixture.txt');
  await window.getByRole('button', {name: 'Bookmark this page'}).click();
  await window.getByRole('button', {name: 'Remove bookmark'}).waitFor();
  const downloads = window.getByRole('button', {name: /Downloads/});
  await downloads.click();
  const download = window.getByRole('listitem').filter({hasText: 'fixture.txt'});
  await download.getByText('Completed', {exact: true}).waitFor();
  assert.equal(await readFile(path.join(profile, 'fixture.txt'), 'utf8'), 'AADHI browser download fixture');
  await download.getByRole('button', {name: 'Show in folder'}).waitFor();
  await downloads.click();
  await window.getByRole('region', {name: 'Downloads'}).waitFor({state: 'hidden'});
  await startDownload('slow.txt', false);
  await downloads.click();
  const slow = window.getByRole('listitem').filter({hasText: 'slow.txt'});
  try {
    await slow.getByRole('button', {name: 'Cancel', exact: true}).click({timeout: 10000});
  } catch (error) {
    throw new Error('Download panel after starting the slow fixture: ' +
      await window.locator('#downloads').textContent(), {cause: error});
  }
  await slow.getByText('Canceled', {exact: true}).waitFor();
  await downloads.click();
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
  await reopened.waitForFunction(() => document.documentElement.dataset.theme === 'dark');
  await reopened.locator('#history option', {hasText: 'AADHI local test page'}).waitFor({state: 'attached'});
  await reopened.locator('#bookmarks option', {hasText: 'AADHI local test page'}).waitFor({state: 'attached'});
  await reopened.getByLabel('Bookmarks', {exact: true}).selectOption({label: 'AADHI local test page'});
  await reopened.getByRole('button', {name: 'Remove bookmark'}).click();
  await reopened.getByRole('button', {name: 'Bookmark this page'}).waitFor();
  assert.deepEqual(JSON.parse(await readFile(path.join(profile, 'bookmarks.json'), 'utf8')), []);
  reopened.once('dialog', dialog => dialog.accept());
  await reopened.getByRole('button', {name: 'Clear history', exact: true}).click();
  await reopened.waitForFunction(() => document.querySelector('#history').options.length === 1);
  assert.deepEqual(JSON.parse(await readFile(path.join(profile, 'browsing-history.json'), 'utf8')), []);

  await browser.evaluate(({session}) => {
    session.fromPartition('persist:aadhi-browser').webRequest.onBeforeRequest(
      {urls: ['https://duckduckgo.com/*']}, (details, respond) => {
        globalThis.capturedSearch = details.url;
        respond({cancel: true});
      });
  });
  await reopened.getByLabel('Website address').fill('C++ browser & tabs');
  await reopened.locator('#address-bar').getByRole('button', {name: 'Go', exact: true}).click();
  await reopened.getByRole('status').getByText('Browser action failed.', {exact: false}).waitFor();
  const search = new URL(await browser.evaluate(() => globalThis.capturedSearch));
  assert.equal(search.origin, 'https://duckduckgo.com');
  assert.equal(search.searchParams.get('q'), 'C++ browser & tabs');
});
