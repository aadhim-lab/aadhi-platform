const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createServer} = require('node:http');
const {mkdtemp, rm, writeFile} = require('node:fs/promises');
const {tmpdir} = require('node:os');
const path = require('node:path');
const {fileURLToPath} = require('node:url');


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
    '--enable-logging=stderr', '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--user-data-dir=' + profile,
  ], {stdio: ['ignore', 'ignore', 'pipe']});
  const exited = Promise.race([once(child, 'exit'), once(child, 'error')]).catch(() => {});
  let socket;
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
    async function waitFor(read) {
      const until = Date.now() + 15000;
      while (Date.now() < until) {
        const result = await read();
        if (result) return result;
        await new Promise(resolve => setTimeout(resolve, 150));
      }
      throw new Error('Packaged browser did not reach the expected state');
    }

    const targets = 'http://' + new URL(debuggingURL).host + '/json/list';
    const toolbar = await waitFor(async () => {
      try {
        const response = await fetch(targets, {signal: AbortSignal.timeout(2000)});
        if (!response.ok) return undefined;
        return (await response.json()).find(target => target.url.startsWith('file:'));
      } catch (error) {
        if (error.name === 'TimeoutError' || error instanceof TypeError) return undefined;
        throw error;
      }
    });
    const resources = path.resolve(path.dirname(executable),
      process.platform === 'darwin' ? '../Resources' : 'resources');
    assert.equal(path.normalize(fileURLToPath(toolbar.url)), path.join(resources, 'app', 'index.html'));
    const toolbarDebugger = new URL(toolbar.webSocketDebuggerUrl);
    toolbarDebugger.host = new URL(debuggingURL).host;
    socket = new WebSocket(toolbarDebugger);
    try {
      await once(socket, 'open', {signal: AbortSignal.timeout(20000)});
    } catch (error) {
      throw new Error('Could not attach to the packaged toolbar: ' + output, {cause: error});
    }
    let sequence = 0;
    function command(method, params = {}) {
      const id = ++sequence;
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => {
          socket.removeEventListener('message', receive);
          reject(new Error('Timed out waiting for ' + method));
        }, 10000);
        function receive(event) {
          const reply = JSON.parse(event.data);
          if (reply.id !== id) return;
          clearTimeout(timer);
          socket.removeEventListener('message', receive);
          if (reply.error) reject(new Error(reply.error.message));
          else resolve(reply.result);
        }
        socket.addEventListener('message', receive);
        socket.send(JSON.stringify({id, method, params}));
      });
    }
    async function evaluate(expression) {
      const reply = await command('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
      if (reply.exceptionDetails) throw new Error(reply.exceptionDetails.exception?.description || reply.exceptionDetails.text);
      return reply.result.value;
    }
    await waitFor(() => evaluate("Boolean(window.browser && document.querySelector('#address'))"));
    assert.equal(await evaluate("document.querySelector('#start-title').textContent === 'AI Browser'"), true);
    assert.equal(await evaluate("document.fonts.load('500 14px Inter').then(faces => faces.some(face => face.family === 'Inter' && face.status === 'loaded'))"), true);
    if (process.platform === 'win32') {
      // Match the reference's content area when the CI desktop is smaller.
      await command('Emulation.setDeviceMetricsOverride', {
        width: 1672, height: 941, deviceScaleFactor: 1, mobile: false,
      });
      await command('Emulation.setEmulatedMedia', {
        features: [{name: 'prefers-color-scheme', value: 'light'}],
      });
    }
    assert.equal(await evaluate("document.querySelector('#mode-switch').textContent"), 'Switch to Adult Mode');
    assert.equal(await evaluate("document.querySelector('nav[aria-label=\"Quick access\"] h2').textContent"), 'Quick Access');
    const screenshot = await command('Page.captureScreenshot', {format: 'png'});
    await writeFile(process.env.AADHI_BROWSER_SCREENSHOT, Buffer.from(screenshot.data, 'base64'));
    await evaluate("document.querySelector('#start-assistant').click()");
    await waitFor(() => evaluate("document.querySelector('#assistant-toggle').getAttribute('aria-pressed') === 'true'"));
    assert.equal(await evaluate("document.querySelector('#assistant-panel').hidden"), false);
    await evaluate("document.querySelector('#assistant-close').click()");
    await waitFor(() => evaluate("document.querySelector('#assistant-panel').hidden"));
    assert.equal(await evaluate("document.querySelector('#assistant-toggle').getAttribute('aria-pressed')"), 'false');
    const beforeShortcut = await evaluate("window.browser.command('state').then(state => state.tabs.length)");
    await evaluate("document.querySelector('[data-command=workspace-agents]').click()");
    await waitFor(() => evaluate("window.browser.command('state').then(state => state.tabs.length)")
      .then(tabCount => tabCount === beforeShortcut + 1));
    const activeShortcut = await evaluate("window.browser.command('state').then(state => state.selected)");
    await evaluate("document.querySelector('.browser-tab:not(.active) .browser-tab-close').click()");
    await waitFor(() => evaluate("window.browser.command('state').then(state => state.tabs.length)")
      .then(tabCount => tabCount === beforeShortcut));
    assert.equal(await evaluate("window.browser.command('state').then(state => state.selected)"), activeShortcut);
    await evaluate("document.querySelector('.browser-tab.active .browser-tab-close').click()");
    await waitFor(() => evaluate("window.browser.command('state').then(state => state.selected !== " + activeShortcut + ")"));
    const address = JSON.stringify('http://127.0.0.1:' + fixture.address().port);
    assert.equal(await evaluate("window.browser.command('state').then(state => state.childMode)"), true);
    assert.equal(await evaluate("window.browser.command('navigate', " + address +
      ").then(() => false, error => error.message.includes('Child Mode'))"), true);
    await evaluate("window.browser.command('set-parent-pin', '602193')");
    assert.equal(await evaluate("window.browser.command('state').then(state => state.parentPinSet)"), true);
    assert.equal(await evaluate("window.browser.command('toggle-child-mode').then(() => false, error => error.message.includes('parent PIN'))"), true);
    assert.equal(await evaluate("window.browser.command('toggle-child-mode', '111111').then(() => false, error => error.message.includes('incorrect'))"), true);
    await waitFor(() => evaluate("window.browser.command('toggle-child-mode', '602193').then(state => !state.childMode, () => false)"));
    await evaluate("document.querySelector('#address').value = " + address + "; document.querySelector('#address-bar').requestSubmit()");
    await waitFor(async () => {
      const response = await fetch(targets, {signal: AbortSignal.timeout(2000)});
      return (await response.json()).some(target => target.title === 'Packaged browser fixture');
    });
    assert.equal(await evaluate("window.browser.command('toggle-child-mode').then(state => state.childMode && state.tabs.length === 1 && !state.tabs[0].url)"), true);
    console.log('Extracted archive rendered its bundled start page and navigated to the local fixture');
  } finally {
    socket?.close();
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGKILL');
    await exited;
    fixture.closeAllConnections();
    await new Promise(resolve => fixture.close(resolve));
    await rm(profile, {recursive: true, force: true, maxRetries: 10, retryDelay: 200});
  }
}

verifyArchive().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
