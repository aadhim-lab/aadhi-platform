(() => {
// Integrations & MCP: connector directory, connected systems, tool permissions, AI client access and audit.
const $ = id => document.getElementById(id);
let ctx = null, dirty = true, directory = null, serverInfo = null, lastToken = null, view = 'connected', connectedList = [];
const AUTH_LABEL = {none: 'no sign-in', bearer: 'token', api_key: 'API key', basic: 'user name and password'};

function h(tag, attrs = {}, ...children) {
 const el = document.createElement(tag);
 for (const [key, value] of Object.entries(attrs || {})) {
  if (value === undefined || value === null || value === false) continue;
  if (key === 'class') el.className = value;
  else if (key === 'text') el.textContent = value;
  else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
  else el.setAttribute(key, value === true ? '' : value);
 }
 for (const child of children.flat()) if (child !== null && child !== undefined && child !== false) el.append(child.nodeType ? child : document.createTextNode(String(child)));
 return el;
}
const isAdmin = () => ['owner', 'admin'].includes(ctx?.role);
const tenantPath = path => 'tenants/' + encodeURIComponent(ctx.tenant) + '/' + path;
const call = (path, method, body) => ctx.api(tenantPath(path), method, body);
const kindLabel = {mcp: 'MCP server', rest: 'Online service', builtin: 'Sample data'};
const AUTH_CHOICE = {none: 'No sign-in needed', bearer: 'Access token', api_key: 'API key', basic: 'User name and password'};
function hue(text) { let n = 0; for (const c of text) n = (n * 31 + c.charCodeAt(0)) % 360; return n; }
function monogram(name) {
 const el = h('span', {class: 'int-logo', 'aria-hidden': 'true'}, name.replace(/[^A-Za-z0-9 ]/g, '').split(' ').filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase());
 el.style.setProperty('--int-hue', hue(name));
 return el;
}
function when(seconds) { return seconds ? new Date(seconds * 1000).toLocaleString() : '—'; }
function copyButton(getText, label = 'Copy') {
 const button = h('button', {type: 'button', class: 'int-secondary'}, label);
 button.addEventListener('click', async () => {
  try { await navigator.clipboard.writeText(getText()); button.textContent = 'Copied'; }
  catch { button.textContent = 'Select and copy'; }
  setTimeout(() => { button.textContent = label; }, 1600);
 });
 return button;
}
function say(text, tone = '') { const s = $('int-status'); s.textContent = text; s.dataset.tone = tone; }
async function guard(fn, button) {
 if (button) button.disabled = true;
 try { return await fn(); }
 catch (e) { say(e.message, 'error'); }
 finally { if (button) button.disabled = false; }
}
function statusPill(connector) {
 if (connector.status === 'disabled') return h('span', {class: 'int-pill', 'data-state': 'off'}, 'Turned off');
 const s = connector.last_test?.status;
 if (s === 'ok') return h('span', {class: 'int-pill', 'data-state': 'ok'}, 'Connected');
 if (s) return h('span', {class: 'int-pill', 'data-state': 'warn'}, 'Needs attention');
 return h('span', {class: 'int-pill', 'data-state': 'idle'}, 'Not checked');
}

// ------------------------------------------------------------ directory
function needs(auth) {
 const real = auth.filter(a => a !== 'none').map(a => AUTH_LABEL[a] || a);
 return !real.length ? 'No sign-in needed' : (auth.includes('none') ? 'Sign-in optional: ' : 'You need: ') + real.join(' or ');
}

function renderDirectory(container) {
 const search = h('input', {type: 'search', placeholder: 'Search, for example Zoho or Gmail', 'aria-label': 'Search systems'});
 const categories = ['All', ...new Set(directory.map(t => t.category))];
 let category = 'All';
 const chips = h('div', {class: 'int-chips', role: 'group', 'aria-label': 'Filter by category'});
 const grid = h('div', {class: 'int-grid'});
 function draw() {
  const q = search.value.trim().toLowerCase();
  const mine = new Map();
  for (const c of connectedList) mine.set(c.template, (mine.get(c.template) || 0) + 1);
  grid.replaceChildren(...directory
   .filter(t => (category === 'All' || t.category === category) && (!q || (t.name + ' ' + t.description + ' ' + t.category).toLowerCase().includes(q)))
   .sort((a, b) => Number(Boolean(b.featured)) - Number(Boolean(a.featured)))
   .map(t => h('article', {class: 'int-card', 'data-connected': String(mine.has(t.id))},
    h('div', {class: 'int-card-head'}, monogram(t.name), h('div', {}, h('h3', {}, t.name), h('span', {class: 'int-kind', 'data-kind': t.kind}, kindLabel[t.kind]), ' ', h('span', {class: 'int-category'}, t.category))),
    h('p', {}, t.description),
    h('p', {class: 'int-needs'}, mine.has(t.id) ? '✓ Connected' + (mine.get(t.id) > 1 ? ' (' + mine.get(t.id) + ')' : '') + ' · ' : '',
     t.kind === 'builtin' ? 'Sample data, nothing to enter' : needs(t.auth || [])),
    t.operations.length ? h('p', {class: 'int-ops'}, t.operations.map(o => o.title + (o.access === 'write' ? ' (makes changes)' : '')).join(' · ')) : null,
    h('div', {class: 'int-actions'},
     isAdmin() ? h('button', {type: 'button', class: 'int-primary', onclick: () => openConfigure(t)}, mine.has(t.id) ? 'Connect another' : 'Connect') : h('span', {class: 'int-muted'}, 'An owner or admin can connect this'),
     t.docs_url ? h('a', {href: t.docs_url, target: '_blank', rel: 'noopener noreferrer'}, 'Docs') : null))));
  if (!grid.children.length) grid.append(h('p', {class: 'int-muted'}, 'Nothing matches your search. Any web app with a sign-in can be connected: ', h('a', {href: '/actions', 'data-page': ''}, 'connect it by its web address'), '.'));
 }
 for (const name of categories) {
  const chip = h('button', {type: 'button', 'aria-pressed': String(name === category)}, name);
  chip.addEventListener('click', () => { category = name; for (const c of chips.children) c.setAttribute('aria-pressed', String(c === chip)); draw(); });
  chips.append(chip);
 }
 search.addEventListener('input', draw);
 container.replaceChildren(h('div', {class: 'int-toolbar'}, search), chips, grid);
 draw();
}

function openConfigure(template, existing = null) {
 const dialog = $('int-dialog');
 const editable = template.base_url_editable;
 const form = h('form', {method: 'dialog', class: 'int-form'});
 const auth = h('select', {name: 'auth_type'}, template.auth.map(a => h('option', {value: a}, AUTH_CHOICE[a])));
 if (existing) auth.value = existing.auth_type;
 const header = h('input', {name: 'auth_header', maxlength: '64', value: existing?.auth_header || template.auth_header || 'X-API-Key'});
 const headerRow = h('label', {}, 'API key header name', header, h('span', {class: 'field-hint'}, 'Keep this unless the service tells you to use another name.'));
 const secret = h('input', {name: 'secret', type: 'password', autocomplete: 'off', maxlength: '8192', placeholder: existing?.has_secret ? 'Leave blank to keep the saved one' : ''});
 const secretName = h('span', {}, 'Access token');
 const secretRow = h('label', {}, secretName, secret, template.auth_hint ? h('span', {class: 'field-hint'}, template.auth_hint) : null);
 // A user name and password are two boxes here; the server stores them together as one credential.
 const user = h('input', {name: 'username', type: 'text', autocomplete: 'off', maxlength: '254', placeholder: existing?.has_secret ? 'Leave blank to keep the saved sign-in' : ''});
 const userRow = h('label', {}, 'User name or email', user);
 const sync = () => {
  headerRow.hidden = auth.value !== 'api_key'; secretRow.hidden = auth.value === 'none'; userRow.hidden = auth.value !== 'basic';
  secretName.textContent = {api_key: 'API key', basic: 'Password'}[auth.value] || 'Access token';
 };
 auth.addEventListener('change', sync);
 const error = h('p', {class: 'int-error', role: 'alert'});
 const save = h('button', {type: 'submit', class: 'int-primary'}, existing ? 'Save changes' : 'Connect');
 form.append(
  h('div', {class: 'int-dialog-head'}, monogram(template.name), h('div', {}, h('h2', {}, existing ? 'Edit ' + existing.name : 'Connect ' + template.name), h('p', {class: 'int-muted'}, template.description))),
  h('label', {}, 'Name', h('input', {name: 'name', required: true, maxlength: '80', value: existing?.name || template.name})),
  template.kind === 'builtin' ? h('p', {class: 'int-note'}, 'This is a made-up company to practise with. Nothing to enter, and nothing of yours is used.') :
   h('label', {}, template.kind === 'mcp' ? 'MCP server address' : 'Web address',
    h('input', {name: 'base_url', type: 'url', required: true, maxlength: '2048', value: existing?.base_url || template.base_url, readonly: !editable || null}),
    editable && !(template.base_url || '').startsWith('smtp') ? h('span', {class: 'field-hint'}, 'Starts with https://. It must be reachable from the internet; addresses that only work inside your office are blocked.') : null),
  template.kind === 'builtin' || template.auth.length < 2 ? null : h('label', {}, 'How do you sign in to it?', auth),
  template.kind === 'builtin' ? null : headerRow,
  template.kind === 'builtin' ? null : userRow,
  template.kind === 'builtin' ? null : secretRow,
  h('details', {class: 'int-advanced'}, h('summary', {}, 'Advanced'), h('label', {}, 'Most requests per minute', h('input', {name: 'rate_limit', type: 'number', min: '1', max: '600', value: String(existing?.rate_limit || 60)}))),
  error,
  h('div', {class: 'int-actions'}, save, h('button', {type: 'button', class: 'int-secondary', onclick: () => dialog.close()}, 'Cancel')));
 sync();
 form.addEventListener('submit', async event => {
  event.preventDefault();
  error.textContent = '';
  const data = Object.fromEntries(new FormData(form));
  const body = {name: data.name, rate_limit: Number(data.rate_limit) || 60};
  if (template.kind !== 'builtin') {
   body.base_url = data.base_url; body.auth_type = auth.value;
   if (auth.value === 'api_key') body.auth_header = data.auth_header;
   if (auth.value === 'basic') {
    if (Boolean(data.username) !== Boolean(data.secret)) { error.textContent = 'Enter both the user name and the password.'; return; }
    if (data.username) body.secret = data.username + ':' + data.secret;
   } else if (data.secret) body.secret = data.secret;
  }
  save.disabled = true; save.textContent = 'Connecting…';
  try {
   const connector = existing ? await call('connectors/' + existing.id, 'PATCH', body) : await call('connectors', 'POST', {template: template.id, ...body});
   const tested = await call('connectors/' + connector.id + '/test', 'POST');
   dialog.close();
   say(tested.name + ': ' + (tested.last_test.message || 'saved'), tested.last_test.status === 'ok' ? 'ok' : 'error');
   view = 'connected';
   await render();
  } catch (e) { error.textContent = e.message; }
  finally { save.disabled = false; save.textContent = existing ? 'Save changes' : 'Connect'; }
 });
 dialog.replaceChildren(form);
 dialog.showModal();
 form.querySelector('input[name=name]').focus();
}

// ------------------------------------------------------------ connected
function exampleArguments(schema) {
 const out = {};
 for (const [name, spec] of Object.entries(schema?.properties || {})) {
  if (!(schema.required || []).includes(name)) continue;
  out[name] = spec.enum ? spec.enum[0] : spec.type === 'integer' || spec.type === 'number' ? (spec.minimum ?? 1) : spec.type === 'boolean' ? false : spec.type === 'object' ? {} : spec.type === 'array' ? [] : '';
 }
 return out;
}

// Plain form fields for a tool whose inputs are all simple values; null when it needs lists or nested data.
function simpleFields(schema) {
 const entries = Object.entries(schema?.properties || {});
 if (entries.some(([, spec]) => !spec.enum && !['string', 'integer', 'number', 'boolean'].includes(spec.type))) return null;
 return entries.map(([name, spec]) => {
  const required = (schema.required || []).includes(name);
  const label = (spec.title || name.replaceAll('_', ' ')).replace(/^./, c => c.toUpperCase());
  const choices = spec.enum ? spec.enum : spec.type === 'boolean' ? [true, false] : null;
  const text = value => value === true ? 'Yes' : value === false ? 'No' : String(value);
  const input = choices
   ? h('select', {}, required ? null : h('option', {value: ''}, 'Any'), choices.map((value, i) => h('option', {value: String(i)}, text(value))))
   : h('input', {type: spec.type === 'string' ? 'text' : 'number', step: spec.type === 'number' ? 'any' : null, min: spec.minimum, max: spec.maximum});
  const read = () => input.value.trim() === '' ? undefined : choices ? choices[Number(input.value)] : spec.type === 'string' ? input.value : Number(input.value);
  return {name, label, required, read, row: h('label', {}, label + (required ? '' : ' (optional)'), input, spec.description ? h('span', {class: 'field-hint'}, spec.description) : null)};
 });
}

function toolRunner(connector, tool) {
 const fields = simpleFields(tool.input_schema);
 const args = fields ? null : h('textarea', {rows: '4', spellcheck: 'false', 'aria-label': 'Details for ' + tool.name}, JSON.stringify(exampleArguments(tool.input_schema), null, 1));
 const output = h('pre', {class: 'int-output', tabindex: '0', hidden: true});
 const run = h('button', {type: 'button', class: 'int-primary'}, tool.access === 'write' ? 'Run (this makes a real change)' : 'Run');
 run.addEventListener('click', () => guard(async () => {
  let parsed;
  if (fields) {
   const missing = fields.find(f => f.required && f.read() === undefined);
   if (missing) { output.hidden = false; output.dataset.error = 'true'; output.textContent = 'Fill in “' + missing.label + '” first.'; return; }
   parsed = Object.fromEntries(fields.map(f => [f.name, f.read()]).filter(([, value]) => value !== undefined));
  } else try { parsed = JSON.parse(args.value || '{}'); } catch { throw Error('The details are not valid JSON. Check the brackets and quotes.'); }
  output.hidden = false; output.textContent = 'Running…';
  try {
   const result = await call('connectors/' + connector.id + '/tools/' + encodeURIComponent(tool.name) + '/call', 'POST', {arguments: parsed});
   output.dataset.error = String(result.is_error);
   output.textContent = result.structured ? JSON.stringify(result.structured, null, 2) : result.content.map(c => c.text ?? JSON.stringify(c)).join('\n');
  } catch (e) { output.dataset.error = 'true'; output.textContent = e.message; }
 }, run));
 return h('div', {class: 'int-runner'}, fields ? fields.map(f => f.row) : h('label', {}, 'Details (JSON)', args), run, output);
}

async function toolPanel(connector, panel) {
 const detail = await call('connectors/' + connector.id);
 if (!detail.tools.length) {
  panel.replaceChildren(h('p', {class: 'int-muted'}, connector.kind === 'mcp' ? 'Nothing found yet. Select Check connection to look again.' : 'Nothing to show.'));
  return;
 }
 const rows = detail.tools.map(tool => {
  const toggle = h('input', {type: 'checkbox', role: 'switch', 'aria-label': 'Allow ' + tool.name, disabled: !isAdmin() || null});
  toggle.checked = tool.enabled;
  toggle.addEventListener('change', () => guard(async () => {
   await call('connectors/' + connector.id + '/tools/' + encodeURIComponent(tool.name), 'PUT', {enabled: toggle.checked});
   say((toggle.checked ? 'Allowed: ' : 'Turned off: ') + (tool.title || tool.name), 'ok');
  }, toggle));
  const tryBox = h('div', {hidden: true});
  const tryButton = h('button', {type: 'button', class: 'int-secondary', disabled: !tool.enabled || (tool.access === 'write' && !isAdmin()) || null}, 'Try');
  tryButton.addEventListener('click', () => { tryBox.hidden = !tryBox.hidden; if (!tryBox.firstChild) tryBox.append(toolRunner(connector, tool)); });
  toggle.addEventListener('change', () => { tryButton.disabled = !toggle.checked || (tool.access === 'write' && !isAdmin()); });
  return h('li', {class: 'int-tool'},
   h('div', {class: 'int-tool-row'},
    h('label', {class: 'int-switch'}, toggle, h('span', {class: 'int-switch-track', 'aria-hidden': 'true'})),
    h('div', {class: 'int-tool-text'}, h('strong', {}, tool.title || tool.name), ' ', h('span', {class: 'int-access', 'data-access': tool.access}, tool.access === 'write' ? 'Makes changes' : 'Only reads'), h('p', {}, tool.description || tool.name)),
    tryButton),
   tryBox);
 });
 panel.replaceChildren(h('p', {class: 'int-muted'}, 'Choose what agents may do here. Looking things up is allowed from the start. Anything that makes changes stays off until an owner or admin turns it on.'), h('ul', {class: 'int-tools'}, rows));
}

function renderConnected(container, connectors) {
 if (!connectors.length) {
  container.replaceChildren(h('div', {class: 'int-empty'},
   h('h2', {}, 'Connect your first system'),
   h('p', {}, 'Pick the software you use, sign in once, and your agents can work with it. Want to look around first? Use the sample company.'),
   isAdmin() ? h('div', {class: 'int-actions'},
    h('button', {type: 'button', class: 'int-secondary', onclick: () => openConfigure(directory.find(t => t.id === 'sample_erp'))}, 'Try with sample data'),
    h('button', {type: 'button', class: 'int-primary', onclick: () => { view = 'directory'; render(); }}, 'Choose your system')) : h('p', {class: 'int-muted'}, 'Ask an owner or admin to connect systems.')));
  return;
 }
 const failing = connectors.filter(c => c.status === 'active' && c.last_test.status && c.last_test.status !== 'ok');
 const testAll = h('button', {type: 'button', class: 'int-secondary'}, 'Check all connections');
 testAll.addEventListener('click', () => guard(async () => {
  testAll.textContent = 'Testing…';
  let ok = 0, bad = [];
  for (const c of connectors.filter(x => x.status === 'active')) {
   try { const r = await call('connectors/' + c.id + '/test', 'POST'); r.last_test.status === 'ok' ? ok++ : bad.push(c.name); }
   catch { bad.push(c.name); }
  }
  say(ok + ' connection' + (ok === 1 ? '' : 's') + ' OK' + (bad.length ? '. Needs attention: ' + bad.join(', ') : ''), bad.length ? 'error' : 'ok');
  await render();
 }, testAll));
 const head = h('div', {class: 'int-toolbar int-health'},
  h('p', {class: failing.length ? 'int-attention' : 'int-muted'}, failing.length ? failing.length + ' connection' + (failing.length === 1 ? ' needs' : 's need') + ' attention: ' + failing.map(c => c.name).join(', ') : 'Your passwords and keys are stored encrypted.'),
  isAdmin() ? testAll : null);
 container.replaceChildren(head, h('div', {class: 'int-grid'}, connectors.map(connector => {
  const template = directory.find(t => t.id === connector.template) || {name: connector.name, auth: [connector.auth_type], kind: connector.kind};
  const panel = h('div', {class: 'int-tool-panel', hidden: true});
  const toolsButton = h('button', {type: 'button', class: 'int-secondary', 'aria-expanded': 'false'}, 'What agents can do (' + connector.enabled_tool_count + ' of ' + connector.tool_count + ' on)');
  toolsButton.addEventListener('click', () => guard(async () => {
   const open = panel.hidden;
   panel.hidden = !open; toolsButton.setAttribute('aria-expanded', String(open));
   if (open) { panel.replaceChildren(h('p', {class: 'int-muted'}, 'Loading tools…')); await toolPanel(connector, panel); }
  }, toolsButton));
  const test = h('button', {type: 'button', class: 'int-secondary'}, 'Check connection');
  test.addEventListener('click', () => guard(async () => {
   test.textContent = 'Testing…';
   const result = await call('connectors/' + connector.id + '/test', 'POST');
   say(result.name + ': ' + result.last_test.message, result.last_test.status === 'ok' ? 'ok' : 'error');
   await render();
  }, test));
  const toggle = h('button', {type: 'button', class: 'int-secondary'}, connector.status === 'active' ? 'Turn off' : 'Turn on');
  toggle.addEventListener('click', () => guard(async () => {
   await call('connectors/' + connector.id, 'PATCH', {status: connector.status === 'active' ? 'disabled' : 'active'});
   await render();
  }, toggle));
  const remove = h('button', {type: 'button', class: 'int-danger'}, 'Remove');
  remove.addEventListener('click', () => guard(async () => {
   if (!confirm('Remove ' + connector.name + '? Agents and AI clients lose access to its tools. The audit history is kept.')) return;
   await call('connectors/' + connector.id, 'DELETE');
   say(connector.name + ' removed', 'ok');
   await render();
  }, remove));
  return h('article', {class: 'int-card int-connected'},
   h('div', {class: 'int-card-head'}, monogram(connector.name), h('div', {}, h('h3', {}, connector.name), h('span', {class: 'int-kind', 'data-kind': connector.kind}, kindLabel[connector.kind]), ' ', statusPill(connector))),
   h('dl', {class: 'int-facts'},
    h('div', {}, h('dt', {}, 'Address'), h('dd', {}, connector.base_url)),
    connector.server_info?.name ? h('div', {}, h('dt', {}, 'Server'), h('dd', {}, connector.server_info.name + ' ' + (connector.server_info.version || '') + ' · MCP ' + connector.server_info.protocol)) : null,
    h('div', {}, h('dt', {}, 'Sign-in'), h('dd', {}, (AUTH_CHOICE[connector.auth_type] || connector.auth_type) + (connector.has_secret ? ' · stored encrypted' : ''))),
    h('div', {}, h('dt', {}, 'Last check'), h('dd', {}, connector.last_test.message ? connector.last_test.message + ' · ' + when(connector.last_test.at) : 'Not checked yet'))),
   h('div', {class: 'int-actions'}, toolsButton, isAdmin() ? [test, h('button', {type: 'button', class: 'int-secondary', onclick: () => openConfigure(template, connector)}, 'Edit'), toggle, remove] : null),
   panel);
 })));
}

// ------------------------------------------------------------ AI clients
function snippets(endpoint, token) {
 const t = token || 'YOUR_AADHI_TOKEN';
 return [
  ['Claude Code', 'claude mcp add --transport http aadhi ' + endpoint + ' --header "Authorization: Bearer ' + t + '"'],
  ['Claude Desktop', JSON.stringify({mcpServers: {aadhi: {command: 'npx', args: ['-y', 'mcp-remote', endpoint, '--header', 'Authorization:${AADHI_TOKEN}'], env: {AADHI_TOKEN: 'Bearer ' + t}}}}, null, 2)],
  ['Cursor', JSON.stringify({mcpServers: {aadhi: {url: endpoint, headers: {Authorization: 'Bearer ' + t}}}}, null, 2)],
  ['VS Code', JSON.stringify({servers: {aadhi: {type: 'http', url: endpoint, headers: {Authorization: 'Bearer ' + t}}}}, null, 2)],
  ['OpenAI API', JSON.stringify({tools: [{type: 'mcp', server_label: 'aadhi', server_url: endpoint, headers: {Authorization: 'Bearer ' + t}, require_approval: 'always'}]}, null, 2)],
  ['Claude API', JSON.stringify({mcp_servers: [{type: 'url', url: endpoint, name: 'aadhi', authorization_token: t}]}, null, 2)],
  ['Aadhi Universe model', universeSnippet(endpoint, t)],
  ['curl', "curl -s " + endpoint + " \\\n  -H 'Authorization: Bearer " + t + "' \\\n  -H 'Content-Type: application/json' \\\n  -H 'Accept: application/json, text/event-stream' \\\n  -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}'"],
 ];
}

// Aadhi Universe as an OpenAI-compatible model for n8n, Onyx, marimo, Open WebUI, Goose, OpenCode and similar tools.
function universeSnippet(endpoint, t) {
 const base = endpoint.replace(/\/mcp\/?$/, '') + '/api/openai/v1';
 return '# Any tool with an "OpenAI-compatible" model setting (n8n, Onyx, marimo, Open WebUI, Goose, OpenCode...)\n' +
  'Base URL:  ' + base + '\nAPI key:   ' + t + '\nModel:     aadhi-universe\n\n' +
  "curl -s " + base + "/chat/completions \\\n  -H 'Authorization: Bearer " + t + "' \\\n  -H 'Content-Type: application/json' \\\n" +
  "  -d '{\"model\":\"aadhi-universe\",\"messages\":[{\"role\":\"user\",\"content\":\"Hello\"}]}'";
}

function renderClients(container, tokens) {
 const endpoint = serverInfo.endpoint;
 const snippetBox = h('pre', {class: 'int-code', tabindex: '0'});
 const tabs = h('div', {class: 'int-chips', role: 'tablist', 'aria-label': 'Client configuration'});
 let active = 0;
 function drawSnippet() {
  const list = snippets(endpoint, lastToken?.token);
  snippetBox.textContent = list[active][1];
  [...tabs.children].forEach((tab, i) => tab.setAttribute('aria-selected', String(i === active)));
 }
 snippets(endpoint).forEach(([name], i) => tabs.append(h('button', {type: 'button', role: 'tab', onclick: () => { active = i; drawSnippet(); }}, name)));
 drawSnippet();

 const form = h('form', {class: 'int-inline-form'},
  h('label', {}, 'Which app is it for?', h('input', {name: 'name', required: true, maxlength: '80', placeholder: 'Claude Desktop on my laptop'})),
  h('label', {}, 'Access', h('select', {name: 'scope'}, h('option', {value: 'read'}, 'Read only'), h('option', {value: 'write'}, 'Read and write'))),
  h('label', {}, 'Expires', h('select', {name: 'days'}, h('option', {value: '30'}, '30 days'), h('option', {value: '90', selected: true}, '90 days'), h('option', {value: '365'}, '1 year'))),
  h('button', {class: 'int-primary'}, 'Create token'));
 form.addEventListener('submit', event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  guard(async () => {
   lastToken = await call('mcp-tokens', 'POST', {name: data.name, scope: data.scope, days: Number(data.days)});
   say('Token created. Copy it now; it is shown only once.', 'ok');
   await render();
  }, form.querySelector('button'));
 });
 const reveal = lastToken ? h('div', {class: 'int-token-once', role: 'status'},
  h('strong', {}, 'New token for ' + lastToken.name), h('code', {}, lastToken.token), copyButton(() => lastToken.token, 'Copy token'),
  h('p', {class: 'int-muted'}, 'Store it in your AI client now. For your safety it cannot be shown again.')) : null;

 const rows = tokens.map(token => {
  const revoke = h('button', {type: 'button', class: 'int-danger', disabled: !token.active || null}, token.active ? 'Revoke' : (token.revoked_at ? 'Revoked' : 'Expired'));
  revoke.addEventListener('click', () => guard(async () => {
   if (!confirm('Revoke ' + token.name + '? Clients using it stop working immediately.')) return;
   await call('mcp-tokens/' + token.id, 'DELETE');
   if (lastToken?.id === token.id) lastToken = null;
   await render();
  }, revoke));
  return h('tr', {}, h('td', {}, h('strong', {}, token.name), h('br'), h('code', {}, token.prefix + '…')), h('td', {}, token.scope === 'write' ? 'Read and write' : 'Read only'),
   h('td', {}, token.owner || ''), h('td', {}, when(token.last_used_at)), h('td', {}, when(token.expires_at)), h('td', {}, revoke));
 });

 container.replaceChildren(
  h('section', {class: 'int-module'},
   h('h2', {}, 'Use Aadhi from Claude, Cursor and other AI apps'),
   h('p', {}, 'Already use another AI app? Let it start tasks, read results and use your connected systems through Aadhi. It can only do what you can do, and work still needs approval here. Three steps: 1. Create an access token. 2. Pick your app under “Set up your app” and copy the text. 3. Paste it into that app.'),
   h('div', {class: 'int-endpoint'}, h('span', {}, 'Address (MCP)'), h('code', {}, endpoint), copyButton(() => endpoint, 'Copy URL')),
   h('ul', {class: 'int-capabilities'}, serverInfo.tools.map(t => h('li', {}, h('strong', {}, t.title), ' ', h('span', {class: 'int-access', 'data-access': t.scope}, t.scope === 'write' ? 'Makes changes' : 'Only reads'))))),
  h('section', {class: 'int-module'}, h('h2', {}, 'Create an access token'), h('p', {class: 'int-muted'}, 'A token is like a password for one app. Create a separate one for each app so you can remove it later.'), form, reveal,
   tokens.length ? h('div', {class: 'int-table-wrap'}, h('table', {class: 'int-table'}, h('thead', {}, h('tr', {}, ['Token', 'Access', 'Owner', 'Last used', 'Expires', ''].map(x => h('th', {scope: 'col'}, x)))), h('tbody', {}, rows))) : h('p', {class: 'int-muted'}, 'No tokens yet.')),
  h('section', {class: 'int-module'}, h('h2', {}, 'Set up your app'), tabs, h('div', {class: 'int-code-wrap'}, snippetBox, copyButton(() => snippetBox.textContent)),
   h('p', {class: 'int-muted'}, 'Claude.ai and ChatGPT web connectors need a sign-in method Aadhi does not offer yet. Use Claude Code, Claude Desktop, Cursor, VS Code or the APIs above with a token.')));
}

function renderActivity(container, audit) {
 if (!audit) { container.replaceChildren(h('p', {class: 'int-muted'}, 'Only owners and admins can see this.')); return; }
 if (!audit.length) { container.replaceChildren(h('p', {class: 'int-muted'}, 'Nothing yet. When an agent uses a connected system, it is listed here.')); return; }
 container.replaceChildren(h('div', {class: 'int-table-wrap'}, h('table', {class: 'int-table'},
  h('thead', {}, h('tr', {}, ['Time', 'Who', 'From', 'What', 'System', 'Action', 'Result', 'Detail'].map(x => h('th', {scope: 'col'}, x)))),
  h('tbody', {}, audit.map(a => h('tr', {}, h('td', {}, when(a.occurred_at)), h('td', {}, a.actor || ''), h('td', {}, a.channel === 'mcp' ? 'AI app' : 'Aadhi'),
   h('td', {}, a.action), h('td', {}, a.connector_name || '—'), h('td', {}, a.tool || '—'), h('td', {}, h('span', {class: 'int-pill', 'data-state': a.outcome === 'ok' ? 'ok' : a.outcome === 'denied' ? 'off' : 'warn'}, a.outcome)),
   h('td', {}, (a.detail || '') + (a.duration_ms != null ? ' (' + a.duration_ms + ' ms)' : ''))))))));
}

// ------------------------------------------------------------ page
async function render() {
 const root = $('integrations-content');
 if (!ctx?.tenant) { root.replaceChildren(); return; }
 dirty = false;
 const mine = ctx;
 const [dir, connectors, tokens, info, audit] = await Promise.all([
  directory ? directory : fetch('/api/connectors/directory').then(r => r.json()),
  call('connectors'), call('mcp-tokens'),
  serverInfo ? serverInfo : fetch('/api/mcp-server').then(r => r.json()),
  isAdmin() ? call('connector-audit').catch(() => null) : null,
 ]);
 if (mine !== ctx) return;
 directory = dir; serverInfo = info; connectedList = connectors;
 const today = Math.floor(Date.now() / 86400000);
 const callsToday = (audit || []).filter(a => a.action === 'tool.call' && Math.floor(a.occurred_at / 86400) === today).length;
 $('int-metrics').replaceChildren(
  ...[['Connected systems', connectors.filter(c => c.status === 'active').length],
      ['Things agents can do', connectors.reduce((n, c) => n + (c.status === 'active' ? c.enabled_tool_count : 0), 0)],
      ['Linked AI apps', tokens.filter(t => t.active).length],
      ['Times used today', audit ? callsToday : '—']].map(([label, value]) => h('article', {}, h('strong', {}, String(value)), h('p', {}, label))));
 for (const tab of document.querySelectorAll('[data-int-view]')) tab.setAttribute('aria-selected', String(tab.dataset.intView === view));
 const body = $('int-body');
 if (view === 'directory') renderDirectory(body);
 else if (view === 'clients') renderClients(body, tokens);
 else if (view === 'activity') renderActivity(body, audit);
 else renderConnected(body, connectors);
 // Links such as /integrations?connect=rest_razorpayx (from Agent Builder) open that connector's setup.
 const wanted = new URLSearchParams(location.search).get('connect');
 if (wanted) {
  history.replaceState(null, '', '/integrations');
  const template = directory.find(t => t.id === wanted);
  if (template && isAdmin()) openConfigure(template);
  else if (template) say('Ask an owner or admin to connect ' + template.name + '.');
 }
}

function mount() {
 const root = $('integrations-content');
 if (!root || root.dataset.mounted) return;
 root.dataset.mounted = 'true';
 const tabs = [['connected', 'Connected'], ['directory', 'Add a system'], ['clients', 'Link AI apps (MCP)'], ['activity', 'History']];
 root.append(
  h('div', {class: 'control-metrics int-metrics', id: 'int-metrics'}),
  h('div', {class: 'int-tabs', role: 'tablist', 'aria-label': 'Integrations sections'},
   tabs.map(([id, label]) => h('button', {type: 'button', role: 'tab', 'data-int-view': id, onclick: () => { view = id; say(''); guard(render); }}, label))),
  h('p', {id: 'int-status', role: 'status', class: 'int-status'}),
  h('div', {id: 'int-body'}),
  h('dialog', {id: 'int-dialog', class: 'int-dialog', 'aria-label': 'Connection details'}));
}

document.addEventListener('aadhi-tenant', ({detail}) => {
 ctx = detail?.tenant ? detail : null;
 lastToken = null; dirty = true;
 mount();
 if (!ctx) { $('int-body')?.replaceChildren(); $('int-metrics')?.replaceChildren(); return; }
 if (document.body.dataset.page === '/integrations') guard(render);
});
document.addEventListener('aadhi-route', ({detail}) => {
 mount();
 if (detail.path === '/integrations' && ctx) guard(render);
});
})();
