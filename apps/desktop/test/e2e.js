'use strict';
// End-to-end test of Aadhi Desktop with Playwright's Electron driver.
// Needs: the Aadhi API at AADHI_API (default http://127.0.0.1:18080), a display
// (xvfb-run on Linux), network access to npm for the MCP test connector.
// Usage: node test/e2e.js [screenshotDir]
const {_electron: electron} = require('playwright');
const http = require('node:http');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const {Client} = require('@modelcontextprotocol/sdk/client/index.js');
const {StreamableHTTPClientTransport} = require('@modelcontextprotocol/sdk/client/streamableHttp.js');
const {StdioClientTransport} = require('@modelcontextprotocol/sdk/client/stdio.js');

const ROOT = path.join(__dirname, '..');
const API = process.env.AADHI_API || 'http://127.0.0.1:18080';
const SHOTS = process.argv[2] || path.join(os.tmpdir(), 'aadhi-shots');
const PROJECT = process.env.AADHI_TEST_PROJECT || fs.mkdtempSync(path.join(os.tmpdir(), 'aadhi-project-'));
const PORT = 7833;
fs.mkdirSync(SHOTS, {recursive: true});
if (!fs.existsSync(path.join(PROJECT, 'app.js'))) fs.writeFileSync(path.join(PROJECT, 'app.js'), 'module.exports = {};\n');

// Mock OpenAI-compatible model: asks for a tool on the first turn, then answers.
function mockModel() {
  const server = http.createServer((req, res) => {
    let body = '';
    req.on('data', c => body += c);
    req.on('end', () => {
      if (req.url.endsWith('/page')) {
        res.writeHead(200, {'Content-Type': 'text/html'}).end('<html><head><title>Q4 Supplier Report</title></head><body><main><h1>Q4 Supplier Report</h1><p>Acme Steel delivered 96% on time. Bolt Supplies is 12 days late on PO-1002. Total spend was 2.6 million.</p><a href="/page">Refresh</a><input name="search" placeholder="Search"></main></body></html>');
        return;
      }
      const request = JSON.parse(body || '{}');
      const messages = request.messages || [];
      const last = messages[messages.length - 1];
      res.writeHead(200, {'Content-Type': 'text/event-stream'});
      const chunk = delta => res.write(`data: ${JSON.stringify({choices: [{index: 0, delta}]})}\n\n`);
      if (last.role === 'user' && /ERP/.test(last.content) && request.tools?.length) {
        chunk({tool_calls: [{index: 0, id: 'call_1', type: 'function', function: {name: 'aadhi_list_agents', arguments: ''}}]});
        chunk({tool_calls: [{index: 0, function: {arguments: '{"query":"ERP"}'}}]});
      } else if (last.role === 'tool') {
        const data = JSON.parse(last.content);
        for (const word of `I found **${data.count} ERP agents** in the Aadhi catalogue. The first is ${data.agents[0]?.name}.`.split(/(?= )/)) chunk({content: word});
      } else if (/Supplier Report/.test(last.content)) {
        chunk({content: '- Acme Steel: **96% on time**\n- Bolt Supplies: PO-1002 is 12 days late\n- Total spend: 2.6 million'});
      } else {
        chunk({content: 'ready'});
      }
      res.write('data: [DONE]\n\n');
      res.end();
    });
  });
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve(server)));
}

// Passes everything to the real API and adds the trial or plan the live server reports in
// /api/me, so each state can be shown. Like the live server, it refuses changes once ended.
function planProxy(plan) {
  const target = new URL(API);
  const server = http.createServer((req, res) => {
    if (plan.now.read_only && req.method !== 'GET' && req.url.startsWith('/api/tenants/')) {
      plan.refused++;
      res.writeHead(402, {'Content-Type': 'application/json'}).end(JSON.stringify({detail: 'read-only', code: 'subscription_expired'}));
      return;
    }
    const me = req.url === '/api/me';
    const headers = {...req.headers, host: target.host};
    if (me) delete headers['accept-encoding'];
    const upstream = http.request({host: target.hostname, port: target.port, path: req.url, method: req.method, headers}, reply => {
      if (!me || reply.statusCode !== 200) { res.writeHead(reply.statusCode, reply.headers); reply.pipe(res); return; }
      let text = '';
      reply.on('data', c => text += c);
      reply.on('end', () => {
        const data = JSON.parse(text);
        data.organizations = Object.fromEntries(data.tenants.map(t => [t.id, {subscription: plan.now, permissions: ['billing']}]));
        res.writeHead(200, {'Content-Type': 'application/json'}).end(JSON.stringify(data));
      });
    });
    upstream.on('error', () => res.writeHead(502).end());
    req.pipe(upstream);
  });
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve(server)));
}

async function main() {
  const inDays = n => Math.floor(Date.now() / 1000) + n * 86400;
  const plan = {now: {plan: 'trial', status: 'trial', days_left: 7, ends_at: inDays(7), read_only: false}, refused: 0};
  const proxy = await planProxy(plan);
  const model = await mockModel();
  const base = `http://127.0.0.1:${model.address().port}`;
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'aadhi-profile-'));
  fs.writeFileSync(path.join(profile, 'settings.json'), JSON.stringify({
    workspaceUrl: `http://127.0.0.1:${proxy.address().port}`, folders: [PROJECT],
    model: {provider: 'compatible', compatibleBaseUrl: base + '/v1', compatibleModel: 'mock-model'},
    mcpServer: {enabled: true, port: PORT, exposeConnectors: true},
  }));
  const app = await electron.launch({
    executablePath: require('electron'), args: [ROOT, '--no-sandbox'],
    env: {...process.env, AADHI_USER_DATA: profile, NODE_OPTIONS: ''},
  });
  const page = await app.firstWindow();
  await app.evaluate(({BrowserWindow}) => BrowserWindow.getAllWindows()[0].setBounds({x: 0, y: 0, width: 1440, height: 900}));
  const shot = async name => {
    const file = path.join(SHOTS, name + '.png');
    await page.waitForTimeout(400);
    // Capture the whole X display so embedded browser pages are included.
    if (process.env.DISPLAY && require('node:child_process').spawnSync('import', ['-window', 'root', file]).status === 0) return;
    await page.screenshot({path: file});
  };
  const nav = async view => { await page.click(`.nav-item[data-view="${view}"]`); await page.waitForTimeout(400); };
  const results = [];
  const step = async (name, fn) => {
    try { await fn(); results.push(['PASS', name]); console.log('PASS', name); }
    catch (error) { results.push(['FAIL', name, error.message]); console.log('FAIL', name, error.message); await shot('fail-' + name.replace(/\W+/g, '-')).catch(() => {}); }
  };

  await page.waitForSelector('.nav-item');
  await step('browser is the first page, Home is next', async () => {
    await page.waitForSelector('.start-page');
    assert.equal(await page.getAttribute('.nav-item.active', 'data-view'), 'browser');
    assert.deepEqual(await page.$$eval('.nav-item', els => els.slice(0, 2).map(e => e.dataset.view)), ['browser', 'home']);
    await page.waitForSelector('.start-page .access-note:has-text("free for 7 days")');
    await shot('00-first-page');
  });
  await step('home renders', async () => { await nav('home'); await page.waitForSelector('text=AI workforce'); await shot('01-home'); });

  const email = `demo${Date.now()}@aadhi.test`;
  await step('workspace account + sign in', async () => {
    await nav('settings');
    await page.click('.tabs-inline button:has-text("Workspace")');
    await page.waitForSelector('text=Server address');
    await page.click('.tabs-inline button:has-text("Create free account")');
    await page.waitForSelector('input[name=terms]');
    await page.fill('input[type=email]', email);
    await page.fill('input[type=password]', 'Demo-Passw0rd!2026');
    await page.fill('input[placeholder="Optional"]', 'Aadhi Demo Co');
    await page.check('input[name=terms]');
    await page.click('button:has-text("Create account")');
    await page.waitForSelector('text=Sign out', {timeout: 15000});
    await page.waitForSelector('select.field option:has-text("Aadhi Demo Co")', {state: 'attached'});
    assert.ok(!/null|\[object/.test(await page.textContent('#view')));
    await shot('02-workspace');
  });

  await step('agents catalogue + ERP task', async () => {
    await nav('agents');
    await page.waitForSelector('.agent-card');
    await page.fill('input[placeholder^="Search 150+"]', 'ERP');
    await page.waitForTimeout(300);
    await shot('03-agents');
    await page.locator('.agent-card button:has-text("Run task")').first().click();
    await page.waitForSelector('.modal textarea');
    await page.click('.modal button:has-text("Create plan")');
    await page.waitForSelector('text=Tasks & Approvals >> nth=1', {timeout: 15000}).catch(() => {});
    await page.waitForSelector('.table', {timeout: 15000});
    await shot('04-tasks');
    const approve = page.locator('button:has-text("Approve")').first();
    if (await approve.count()) {
      await approve.click();
      await page.waitForTimeout(1200);
      const run = page.locator('button:has-text("▷ Run")').first();
      if (await run.count()) { await run.click(); await page.waitForTimeout(4000); await page.click('button:has-text("Refresh")'); await page.waitForTimeout(1500); }
    }
    await shot('05-tasks-run');
    await page.click('button:has-text("View result")', {timeout: 15000});
    await page.waitForSelector('.result-view .kpi', {timeout: 10000});
    await page.waitForTimeout(300);
    await shot('05b-result');
    await page.keyboard.press('Escape');
  });

  await step('chat with tool use', async () => {
    await nav('chat');
    await page.fill('.composer textarea', 'Find the ERP agents');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.tool-call:has-text("Find Aadhi agents")', {timeout: 20000});
    await page.waitForSelector('.md:has-text("ERP agents")', {timeout: 20000});
    await page.waitForTimeout(500);
    await shot('06-chat');
    // Attach a file: it is read locally and sent with the question.
    const csv = path.join(os.tmpdir(), 'aadhi-sales.csv');
    fs.writeFileSync(csv, 'month,revenue\nJan,120\nFeb,135\nMar,160\n');
    await page.setInputFiles('.composer input[type=file]', csv);
    await page.waitForSelector('.attach-chip:not(.loading):has-text("aadhi-sales.csv")', {timeout: 10000});
    await page.fill('.composer textarea', 'What is the revenue trend?');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.msg.user:has-text("aadhi-sales.csv")', {timeout: 10000});
    await page.waitForFunction(() => !document.querySelector('.composer .send')?.disabled, null, {timeout: 20000});
    await shot('06b-chat-attachment');
  });

  await step('AI browser reads page', async () => {
    await nav('browser');
    await page.fill('.omnibox input', base + '/page');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.querySelector('.tab.active')?.textContent.includes('Supplier'), null, {timeout: 15000});
    await page.click('.ai-panel button:has-text("Summarise")');
    await page.waitForSelector('.ai-panel .md:has-text("96% on time")', {timeout: 20000});
    await page.waitForTimeout(600);
    await shot('07-browser');
    // Chrome-style chrome: bookmark star, bookmarks bar, find bar, new tab page.
    await page.click('.omnibox .omni-btn[title^="Bookmark"]');
    await page.waitForSelector('.bookmarks-bar .bm:has-text("Supplier")', {timeout: 10000});
    await page.waitForSelector('.omnibox .omni-btn.on');
    await page.keyboard.press('Control+f');
    await page.fill('.find-bar input', 'Steel');
    await page.waitForFunction(() => /1\/1/.test(document.querySelector('.find-bar')?.textContent || ''), null, {timeout: 10000});
    await page.keyboard.press('Escape');
    await page.click('.tabstrip .new-tab');
    await page.waitForSelector('.start-page .shortcut:has-text("Supplier")', {timeout: 10000});
    if (await page.locator('.tabstrip .tab').count() !== 2) throw new Error('expected two tabs');
    await page.waitForTimeout(400);
    await shot('07b-new-tab');
    // Aadhi Search is the default engine: a search opens the results page with an AI answer.
    await page.fill('.omnibox input', 'aadhi purchase approvals');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.querySelector('.tabstrip .tab.active')?.textContent.includes('Aadhi Search'), null, {timeout: 15000});
    if (await page.inputValue('.omnibox input') !== 'aadhi purchase approvals') throw new Error('omnibox should show the search terms');
    await page.waitForTimeout(2500);
    await shot('07c-aadhi-search');
    // Safe Browsing blocks adult sites by default.
    await page.fill('.omnibox input', 'https://www.pornhub.com/');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.page-error:has-text("Blocked by Safe Browsing")', {timeout: 10000});
    await shot('07d-safe-browsing');
    // Tab groups and drag to reorder.
    await page.evaluate(async () => { const s = await window.aadhi.invoke('browser:state'); await window.aadhi.invoke('browser:command', {name: 'group-new', input: s.tabs[0].id}); });
    await page.waitForSelector('.modal input[placeholder="Name this group"]');
    await page.fill('.modal input[placeholder="Name this group"]', 'Suppliers');
    await page.click('.modal button:has-text("Done")');
    await page.waitForSelector('.tab-group:has-text("Suppliers")');
    const before = await page.$$eval('.tabstrip .tab .title', els => els.map(e => e.textContent));
    await page.dragAndDrop('.tabstrip .tab:not(.grouped) >> nth=-1', '.tabstrip .tab-group');
    await page.waitForTimeout(500);
    const grouped = await page.$$eval('.tabstrip .tab.grouped', els => els.length);
    if (grouped < 2) throw new Error('drag to group did not work: ' + before.join(' | '));
    await shot('07e-tab-groups');
    await page.click('.tabstrip .tab.active .x');
  });

  await step('files + code editor save', async () => {
    await nav('files');
    await page.waitForSelector('.file-table');
    await page.waitForSelector('.tour-bubble', {timeout: 5000});
    await shot('08a-files-tour');
    for (let i = 0; i < 10 && await page.$('.tour-bubble'); i++) await page.click('.tour-bubble .btn.primary');
    assert.equal(await page.evaluate(() => localStorage.getItem('aadhi-tour-files')), '1');
    await shot('08-files');
    await page.click('.file-table td:has-text("app.js")');
    await page.waitForSelector('.cm-editor', {timeout: 10000});
    await page.waitForSelector('.tour-bubble', {timeout: 5000});
    await page.keyboard.press('Escape');
    await page.waitForSelector('.tour-bubble', {state: 'detached'});
    await page.click('.cm-content');
    await page.keyboard.press('Control+End');
    await page.keyboard.type('\n// edited by Aadhi test');
    await page.keyboard.press('Control+s');
    await page.waitForTimeout(600);
    assert.match(fs.readFileSync(path.join(PROJECT, 'app.js'), 'utf8'), /edited by Aadhi test/);
    await shot('09-code');
  });

  await step('sandboxed terminal', async () => {
    await nav('terminal');
    await page.waitForSelector('.tour-bubble', {timeout: 5000});
    await shot('10a-terminal-tour');
    await page.click('.tour-bubble .btn.ghost');
    await page.waitForSelector('.tour-bubble', {state: 'detached'});
    await page.click('[data-tour-help="terminal"]');
    await page.waitForSelector('.tour-bubble');
    await page.keyboard.press('Escape');
    await page.fill('.term-input input', 'node --version');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.term:has-text("[exit 0]")', {timeout: 15000});
    await page.fill('.term-input input', 'node -e "1" && echo hacked');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.term:has-text("Chaining, pipes")', {timeout: 5000});
    await shot('10-terminal');
  });

  await step('MCP connector (reference server)', async () => {
    await nav('connectors');
    await page.click('.tabs-inline button:has-text("Add connectors")');
    await page.waitForSelector('text=MCP Test Server');
    await shot('11-catalogue');
    await page.locator('.card:has-text("MCP Test Server") button:has-text("Connect")').click();
    await page.waitForSelector('.connector .pill:has-text("connected")', {timeout: 120000});
    await shot('12-connected');
  });

  await step('Aadhi MCP server: list + read tool + approval', async () => {
    const token = JSON.parse(fs.readFileSync(path.join(profile, 'settings.json'), 'utf8')).mcpServer.token;
    const client = new Client({name: 'Claude Desktop (test)', version: '1.0.0'});
    await client.connect(new StreamableHTTPClientTransport(new URL(`http://127.0.0.1:${PORT}/mcp`), {requestInit: {headers: {Authorization: 'Bearer ' + token}}}));
    const {tools} = await client.listTools();
    assert.ok(tools.some(t => t.name === 'aadhi_create_task'));
    assert.ok(tools.some(t => t.name.startsWith('mcp_test_server__')), 'connector tools are re-exposed');
    const folders = await client.callTool({name: 'files_list_folders', arguments: {}});
    assert.match(folders.content[0].text, new RegExp(path.basename(PROJECT)));
    const pending = client.callTool({name: 'files_write', arguments: {path: path.join(PROJECT, 'from-claude.txt'), content: 'hello from MCP'}});
    await page.waitForSelector('.approval', {timeout: 10000});
    await shot('13-approval');
    await page.click('.approval button:has-text("Allow once")');
    const written = await pending;
    assert.ok(!written.isError, JSON.stringify(written));
    assert.equal(fs.readFileSync(path.join(PROJECT, 'from-claude.txt'), 'utf8'), 'hello from MCP');
    const unauth = await fetch(`http://127.0.0.1:${PORT}/mcp`, {method: 'POST', body: '{}'});
    assert.equal(unauth.status, 401);
    await client.close();
    await nav('connectors');
    await page.click('.tabs-inline button:has-text("Use Aadhi in other AI apps")');
    await page.waitForSelector('text=Claude Desktop');
    await shot('14-mcp-server');
  });

  await step('stdio bridge for Claude Desktop', async () => {
    const token = JSON.parse(fs.readFileSync(path.join(profile, 'settings.json'), 'utf8')).mcpServer.token;
    const client = new Client({name: 'bridge-test', version: '1.0.0'});
    await client.connect(new StdioClientTransport({command: require('electron'), args: [path.join(ROOT, 'src/main/mcp-bridge.js')],
      env: {...process.env, ELECTRON_RUN_AS_NODE: '1', AADHI_MCP_URL: `http://127.0.0.1:${PORT}/mcp`, AADHI_MCP_TOKEN: token}}));
    const {tools} = await client.listTools();
    assert.ok(tools.length > 15);
    const status = await client.callTool({name: 'aadhi_status', arguments: {}});
    assert.match(status.content[0].text, /signedIn/);
    await client.close();
  });

  await step('trial days show; an ended trial explains itself', async () => {
    await nav('agents');
    await page.waitForSelector('.access-note:has-text("Free trial · 7 days left")');
    await page.waitForSelector('.plan-line:has-text("7 days left")');
    await nav('browser');
    await page.click('.tabstrip .new-tab');
    await page.waitForSelector('.start-page .access-note:has-text("7 days left")');
    await shot('17-trial');
    plan.now = {plan: 'trial', status: 'expired', days_left: null, ends_at: inDays(-1), read_only: true, reset_on: inDays(2)};
    // The server refuses a change first; the app then refreshes the plan and explains it.
    await page.evaluate(() => window.aadhi.invoke('workspace:create-task', {description: 'late task'}).catch(() => {}));
    await page.evaluate(() => window.aadhi.invoke('app:info'));
    await page.waitForSelector('.start-page .access-note.bad:has-text("Free trial ended")', {timeout: 10000});
    await shot('18-trial-ended');
    const refused = plan.refused;
    await nav('tasks');
    await page.waitForSelector('.access-note.bad button:has-text("Request for quote")');
    await page.click('button:has-text("New task")');
    await page.waitForSelector('.modal:has-text("This needs a plan")');
    await shot('19-needs-plan');
    await page.click('.modal button:has-text("Not now")');
    assert.equal(plan.refused, refused, 'the app does not send a change the server would refuse');
  });

  await step('command palette + settings', async () => {
    await page.keyboard.press('Control+k');
    await page.waitForSelector('.palette input');
    await page.keyboard.type('connect');
    await shot('15-palette');
    await page.keyboard.press('Escape');
    await nav('settings');
    await shot('16-settings');
  });

  await app.close();
  model.close();
  proxy.close();
  const failed = results.filter(r => r[0] === 'FAIL');
  console.log(`\n${results.length - failed.length}/${results.length} steps passed. Screenshots: ${SHOTS}`);
  process.exit(failed.length ? 1 : 0);
}

main().catch(error => { console.error(error); process.exit(1); });
