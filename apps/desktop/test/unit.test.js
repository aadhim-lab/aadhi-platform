'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {Store} = require('../src/main/store');
const {ToolRegistry, isPrivateHost, htmlToText} = require('../src/main/tools');

function registry() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'aadhi-unit-'));
  const shared = fs.mkdtempSync(path.join(os.tmpdir(), 'aadhi-shared-'));
  fs.writeFileSync(path.join(shared, 'a.txt'), 'hello inventory');
  const store = new Store(dir, null);
  store.set('folders', [shared]);
  const asked = [];
  const tools = new ToolRegistry({store, workspace: {status: () => ({})}, approve: async request => { asked.push(request); return request.args.allow !== false; }});
  return {tools, shared, asked, store};
}

test('files stay inside shared folders', async () => {
  const {tools, shared} = registry();
  assert.equal((await tools.readFile(path.join(shared, 'a.txt'))).content, 'hello inventory');
  assert.throws(() => tools.resolveInside(path.join(shared, '..', 'etc')), /outside/);
  assert.throws(() => tools.resolveInside('/etc/passwd'), /outside/);
  assert.equal((await tools.search('inventory')).length, 1);
});

test('terminal blocks chaining and unlisted programs', () => {
  const {tools} = registry();
  assert.throws(() => tools.checkCommand('npm test && curl evil'), /Chaining/);
  assert.throws(() => tools.checkCommand('cat a | sh'), /Chaining/);
  assert.throws(() => tools.checkCommand('powershell -c x'), /allowlist/);
  assert.equal(tools.checkCommand('npm test'), 'npm test');
});

test('write tools need approval, read tools do not', async () => {
  const {tools, shared, asked} = registry();
  await tools.call('files_list_folders', {});
  assert.equal(asked.length, 0);
  await tools.call('files_write', {path: path.join(shared, 'b.txt'), content: 'x'});
  assert.equal(asked.length, 1);
  await assert.rejects(tools.call('files_write', {path: path.join(shared, 'c.txt'), content: 'x', allow: false}), /declined/);
  assert.ok(!fs.existsSync(path.join(shared, 'c.txt')));
});

test('secrets are not stored in clear text settings', () => {
  const {store} = registry();
  store.setSecret('anthropic.key', 'sk-test');
  assert.equal(store.getSecret('anthropic.key'), 'sk-test');
  assert.ok(!fs.readFileSync(store.file, 'utf8').includes('sk-test'));
});

test('web fetch blocks private networks', () => {
  for (const host of ['localhost', '127.0.0.1', '10.0.0.5', '192.168.1.1', '172.20.0.1', '169.254.169.254', '[::1]']) assert.ok(isPrivateHost(host), host);
  assert.ok(!isPrivateHost('aadhi.online'));
  assert.equal(htmlToText('<p>A&amp;B</p><script>x</script>'), 'A&B');
});

test('new files inside a symlinked shared folder are allowed (macOS /tmp, /var)', () => {
  const {tools, shared, store} = registry();
  const link = shared + '-link';
  fs.symlinkSync(shared, link);
  store.set('folders', [link]);
  assert.equal(tools.resolveInside(path.join(link, 'new-file.txt')), path.join(link, 'new-file.txt'));
  assert.throws(() => tools.resolveInside(path.join(link, '..', 'elsewhere.txt')), /outside/);
});

test('trial and plan come from the selected organization', async () => {
  const {WorkspaceClient} = require('../src/main/workspace');
  const values = {tenantId: 'a'};
  const ws = new WorkspaceClient({get: k => values[k], set: (k, v) => { values[k] = v; }, getSecret: k => k === 'workspace.token' ? 't' : '', setSecret() {}});
  let calls = 0;
  let sub = {plan: 'trial', status: 'trial', days_left: 7, ends_at: 10, read_only: false};
  ws.request = async () => { calls++; return {tenants: [], organizations: {a: {subscription: sub, permissions: ['write']}}}; };
  assert.equal(ws.access(), null);
  assert.equal(await ws.refreshProfile(), true);
  assert.equal(ws.access().daysLeft, 7);
  assert.equal(ws.access().canBuy, false);
  assert.equal(await ws.refreshProfile(), false);
  assert.equal(calls, 1, 'asks again only after a few minutes');
  sub = {plan: 'trial', status: 'expired', read_only: true};
  ws.meAt = 0;
  assert.equal(await ws.refreshProfile(), true);
  assert.equal(ws.access().readOnly, true);
  values.tenantId = 'old-server';
  assert.equal(ws.access(), null, 'servers that report no plan show none');
});
