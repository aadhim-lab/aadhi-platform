// Aadhi Desktop renderer. Talks to the main process only through window.aadhi.
import {marked} from 'marked';
import DOMPurify from 'dompurify';
import {createEditor} from './editor.js';

const api = (channel, ...args) => window.aadhi.invoke(channel, ...args);
const $ = (sel, root = document) => root.querySelector(sel);

// ---------- tiny DOM helper ----------
function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key === 'style' && typeof value === 'object') for (const [k, v] of Object.entries(value)) k.startsWith('--') ? el.style.setProperty(k, v) : (el.style[k] = v);
    else if (key.startsWith('on')) el.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === 'html') el.innerHTML = value;
    else if (value === true) el.setAttribute(key, '');
    else el.setAttribute(key, value);
  }
  return add(el, ...children);
}
// Appends like h() does: skips empty values and flattens lists, which Element.append does not.
function add(el, ...children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}
const md = text => {
  const el = h('div', {class: 'md'});
  el.innerHTML = DOMPurify.sanitize(marked.parse(text || '', {breaks: true, gfm: true}));
  el.querySelectorAll('pre').forEach(pre => pre.append(h('button', {class: 'copy-code', onclick: () => { api('clipboard:write', pre.innerText.replace(/Copy$/, '')); toast('Copied'); }}, 'Copy')));
  el.querySelectorAll('a').forEach(a => a.addEventListener('click', event => { event.preventDefault(); openLink(a.href); }));
  return el;
};
function toast(message, kind = '') {
  const el = h('div', {class: 'toast ' + kind}, message);
  $('#toasts').append(el);
  setTimeout(() => el.remove(), kind === 'bad' ? 7000 : 3500);
}
const fail = error => toast(String(error?.message || error).replace(/^Error invoking remote method 'aadhi': (Error: )?/, ''), 'bad');
const fmtBytes = n => n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : (n / 1048576).toFixed(1) + ' MB';
const ago = t => { const s = (Date.now() - t) / 1000; return s < 60 ? 'just now' : s < 3600 ? Math.floor(s / 60) + 'm ago' : s < 86400 ? Math.floor(s / 3600) + 'h ago' : new Date(t).toLocaleDateString(); };

// ---------- state ----------
const state = {
  view: 'browser', info: null, settings: null, chats: [], chatId: null, chat: null, streaming: new Set(),
  browser: {tabs: [], selected: null}, browserChatId: null, aiPanel: true, connectors: [], presets: [], downloads: [],
  files: {dir: null, selected: null}, editor: {file: null, dirty: false, instance: null}, overlays: 0, termHistory: [],
  pendingApprovals: [],
};

const NAV = [
  {group: 'Workspace'},
  {id: 'browser', icon: '◎', label: 'AI Browser'},
  {id: 'home', icon: '⌂', label: 'Home'},
  {id: 'chat', icon: '✦', label: 'Chat'},
  {id: 'agents', icon: '◇', label: 'Agents'},
  {id: 'tasks', icon: '☑', label: 'Tasks & Approvals'},
  {group: 'Build'},
  {id: 'files', icon: '▤', label: 'Projects & Files'},
  {id: 'code', icon: '⟨⟩', label: 'Code Editor'},
  {id: 'terminal', icon: '›_', label: 'Terminal'},
  {group: 'Platform'},
  {id: 'connectors', icon: '⚡', label: 'Connectors & MCP'},
  {id: 'settings', icon: '⚙', label: 'Settings'},
];

// ---------- overlays (hide native browser view while open) ----------
function overlay(content, {onClose, className = 'modal'} = {}) {
  state.overlays++;
  syncBrowserBounds();
  const box = h('div', {class: className}, content);
  const backdrop = h('div', {class: 'modal-backdrop', onclick: e => { if (e.target === backdrop) close(); }}, box);
  const keys = e => { if (e.key === 'Escape') close(); };
  let closed = false;
  function close() {
    if (closed) return;
    closed = true;
    backdrop.remove();
    document.removeEventListener('keydown', keys);
    state.overlays--;
    syncBrowserBounds();
    onClose?.();
  }
  document.addEventListener('keydown', keys);
  $('#overlay-root').append(backdrop);
  return {close, box};
}

function prompt({title, body, fields, submit = 'Save'}) {
  return new Promise(resolve => {
    const inputs = fields.map(f => f.type === 'select'
      ? h('select', {class: 'field', name: f.name}, f.options.map(o => h('option', {value: o.value, selected: o.value === f.value}, o.label)))
      : f.type === 'textarea' ? h('textarea', {class: 'field', name: f.name, rows: f.rows || 5, placeholder: f.placeholder || ''}, f.value || '')
      : h('input', {class: 'field', name: f.name, type: f.type || 'text', value: f.value || '', placeholder: f.placeholder || '', autocomplete: 'off'}));
    let done = false;
    const form = h('form', {onsubmit: e => {
      e.preventDefault();
      done = true;
      resolve(Object.fromEntries(inputs.map(i => [i.name, i.value])));
      modal.close();
    }}, h('h2', {}, title), body ? h('p', {class: 'muted small'}, body) : null,
    fields.map((f, i) => [h('label', {class: 'lbl'}, f.label), inputs[i], f.hint ? h('div', {class: 'faint small', style: {marginTop: '4px'}}, f.hint) : null]),
    h('div', {class: 'foot'}, h('button', {type: 'button', class: 'btn', onclick: () => modal.close()}, 'Cancel'), h('button', {class: 'btn primary'}, submit)));
    const modal = overlay(form, {onClose: () => { if (!done) resolve(null); }});
    setTimeout(() => inputs[0]?.focus(), 30);
  });
}

// ---------- approvals ----------
const RISK = {read: ['Read only', 'ok'], write: ['Makes changes', 'warn'], exec: ['Runs a command', 'warn'], external: ['External action', 'bad']};
window.aadhi.on('approval:request', request => {
  const [riskLabel, riskClass] = RISK[request.risk] || ['Action', 'warn'];
  let modal;
  const decide = decision => { api('approval:respond', {id: request.id, decision}); modal.close(); };
  const args = JSON.stringify(request.args, null, 2);
  modal = overlay(h('div', {class: 'approval'},
    h('div', {class: 'row'}, h('span', {style: {fontSize: '22px'}}, '🛡️'), h('h2', {}, 'Approve this action?')),
    h('p', {class: 'muted'}, h('b', {}, request.origin), ' wants to use ', h('b', {}, request.tool), '.'),
    h('div', {class: 'row wrap', style: {marginBottom: '10px'}}, h('span', {class: 'pill ' + riskClass + ' risk'}, riskLabel),
      h('span', {class: 'pill'}, request.source?.startsWith('connector') ? 'Connector tool' : 'Aadhi tool')),
    h('div', {class: 'codeblock'}, args),
    h('div', {class: 'foot'},
      h('button', {class: 'btn danger', onclick: () => decide('deny')}, 'Deny'),
      h('button', {class: 'btn', onclick: () => decide('always')}, 'Always allow this session'),
      h('button', {class: 'btn primary', onclick: () => decide('allow')}, 'Allow once'))),
  {onClose: () => api('approval:respond', {id: request.id, decision: 'deny'})});
  state.pendingApprovals.push({id: request.id, close: modal.close});
});
window.aadhi.on('approval:closed', ({id}) => state.pendingApprovals.find(p => p.id === id)?.close());

// ---------- navigation ----------
function renderNav() {
  const nav = $('#nav');
  nav.replaceChildren(...NAV.map(item => item.group ? h('div', {class: 'nav-label'}, item.group)
    : h('button', {class: 'nav-item' + (state.view === item.id ? ' active' : ''), 'data-view': item.id, title: item.label, onclick: () => go(item.id)},
      h('span', {class: 'ico'}, item.icon), h('span', {class: 'label'}, item.label),
      item.id === 'connectors' && state.connectors.filter(c => c.status === 'connected').length ? h('span', {class: 'badge'}, state.connectors.filter(c => c.status === 'connected').length) : null)));
}

function renderConnection() {
  const info = state.info;
  if (!info) return;
  const ws = info.workspace;
  const model = info.model;
  $('#connection-card').replaceChildren(...[
    h('div', {class: 'row'}, h('span', {class: 'dot ' + (model.provider === 'none' ? 'bad' : 'ok')}), h('span', {class: 'label'}, h('b', {}, model.provider === 'none' ? 'No model' : 'AI ready'))),
    h('div', {class: 'faint label', style: {margin: '2px 0 8px 18px'}}, model.label),
    h('div', {class: 'row'}, h('span', {class: 'dot ' + (ws.signedIn ? 'ok' : 'warn')}), h('span', {class: 'label'}, ws.signedIn ? 'Aadhi workspace' : 'Workspace offline')),
    h('div', {class: 'faint label', style: {margin: '2px 0 0 18px', overflow: 'hidden', textOverflow: 'ellipsis'}}, ws.signedIn ? ws.email : 'Sign in from Settings'),
    ws.signedIn && planLabel(ws.access) ? h('button', {class: 'plan-line' + (ws.access.readOnly ? ' bad' : ws.access.status === 'trial' && ws.access.daysLeft <= 2 ? ' warn' : ''), title: 'Plan & billing', onclick: openPlans}, planLabel(ws.access)) : null].filter(Boolean));
  $('#titlebar-status').replaceChildren(
    h('span', {class: 'pill ' + (info.mcp.running ? 'brand' : '')}, h('span', {class: 'dot ' + (info.mcp.running ? 'ok' : '')}), 'MCP ' + (info.mcp.running ? 'on :' + info.mcp.port : 'off')));
}

async function refreshInfo() {
  state.info = await api('app:info');
  state.settings = state.info.settings;
  document.documentElement.dataset.platform = state.info.platform;
  const theme = state.settings.theme === 'system' ? (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark') : state.settings.theme;
  if (document.documentElement.dataset.theme !== theme || !state.overlaySynced) { document.documentElement.dataset.theme = theme; state.overlaySynced = true; setChromeOverlay(); }
  renderConnection();
  const account = JSON.stringify([state.info.workspace.signedIn, state.info.workspace.access]);
  if (account !== state.account) { state.account = account; state.onAccount?.(); }
}

// ---------- free trial and plans ----------
// Browsing is free and needs no account. Agents, tasks and approvals run on the
// Aadhi server, which gives a new account a free trial and then needs a plan.
const TRIAL_DAYS = 7;
const PLAN_NAME = {pro: 'Professional', business: 'Business', enterprise: 'Enterprise'};
const dayOf = seconds => new Date(seconds * 1000).toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'});
const daysLeft = n => `${n} ${n === 1 ? 'day' : 'days'} left`;
function planLabel(access) {
  if (!access) return '';
  if (access.readOnly) return access.plan === 'trial' ? 'Free trial ended' : 'Plan ended';
  if (access.status === 'trial') return access.daysLeft === null ? 'Free trial' : `Free trial · ${daysLeft(access.daysLeft)}`;
  if (access.status === 'active') return `${PLAN_NAME[access.plan] || 'Paid'} plan`;
  return '';
}
const openPlans = () => api('workspace:open-web', '/billing').catch(fail);
const openAccount = mode => go('settings', {tab: 'workspace', mode});
const planEnded = access => `${access.plan === 'trial' ? 'Your free trial has ended.' : 'Your plan has ended.'} Agents, schedules and tasks are paused, so nothing runs or costs money. You can still browse and read past results.`
  + (access.resetOn ? ` Workspace data is kept until ${dayOf(access.resetOn)}.` : '');
const planButton = access => access.canBuy ? h('button', {class: 'btn sm primary', onclick: openPlans}, 'Request for quote') : h('span', {class: 'faint small'}, 'Ask your organization owner to request a plan.');

// One line that says what the person can use now and what comes next, or null when there is nothing to say.
function accessNotice() {
  const ws = state.info.workspace;
  if (!ws.signedIn) return h('div', {class: 'access-note'},
    h('div', {}, h('b', {}, `Agents, tasks and approvals: free for ${TRIAL_DAYS} days`), h('span', {}, 'Browsing is always free. Create an account to start the trial. No card needed.')),
    h('button', {class: 'btn sm primary', onclick: () => openAccount('register')}, 'Create free account'), h('button', {class: 'btn sm', onclick: () => openAccount('login')}, 'Sign in'));
  const access = ws.access;
  if (access?.readOnly) return h('div', {class: 'access-note bad', role: 'alert'}, h('div', {}, h('b', {}, planLabel(access)), h('span', {}, planEnded(access))), planButton(access));
  if (access?.status === 'trial') return h('div', {class: 'access-note' + (access.daysLeft <= 2 ? ' warn' : '')},
    h('div', {}, h('b', {}, planLabel(access)), h('span', {}, `Agents, tasks and approvals are included${access.endsAt ? ` until ${dayOf(access.endsAt)}` : ''}. After that they need a plan. Browsing stays free.`)),
    access.canBuy ? h('button', {class: 'btn sm', onclick: openPlans}, 'See plans') : null);
  return null;
}

// Stops an action the server would refuse, and says why. Returns true when it was stopped.
function needsPlan() {
  const access = state.info.workspace.access;
  if (!access?.readOnly) return false;
  const m = overlay(h('div', {class: 'stack'}, h('h2', {}, 'This needs a plan'), h('p', {class: 'muted'}, planEnded(access)),
    h('div', {class: 'row'}, planButton(access), h('button', {class: 'btn sm ghost', onclick: () => m.close()}, 'Not now'))));
  return true;
}

let cleanupView = null;
async function go(view, options = {}) {
  if (state.view === 'code' && view !== 'code' && state.editor.dirty && !confirmLeave()) return;
  cleanupView?.();
  cleanupView = null;
  state.onAccount = null;
  tourCleanup?.();
  state.view = view;
  renderNav();
  const main = $('#view');
  main.replaceChildren();
  main.scrollTop = 0;
  if (view !== 'browser') api('browser:bounds', {bounds: null, visible: false});
  try {
    await (VIEWS[view] || VIEWS.home)(main, options);
  } catch (error) {
    main.replaceChildren(h('div', {class: 'page'}, h('div', {class: 'card empty'}, h('div', {class: 'big'}, '⚠️'), h('p', {}, error.message))));
  }
}
function confirmLeave() { return window.confirm('You have unsaved changes in the editor. Leave anyway?'); }

// ---------- Home ----------
async function viewHome(main) {
  const name = state.info.workspace.email ? state.info.workspace.email.split('@')[0] : '';
  const input = h('input', {placeholder: 'Ask or give a task to Aadhi…', 'aria-label': 'Ask Aadhi'});
  const start = () => { const text = input.value.trim(); if (text) go('chat', {newChat: true, prompt: text, send: true}); };
  input.addEventListener('keydown', e => { if (e.key === 'Enter') start(); });
  const stats = h('div', {class: 'grid cols-4', style: {marginTop: '18px'}});
  main.append(h('div', {class: 'page'},
    h('section', {class: 'hero'},
      h('img', {src: 'assets/aadhi-wordmark.png', alt: 'Aadhi'}),
      h('h1', {}, name ? `Welcome back, ${name}` : 'Your ', !name ? h('b', {}, 'AI workforce') : null, !name ? ' on your computer' : ''),
      h('p', {}, 'Chat, browse, build and run business agents, with every connector in one place.'),
      h('div', {class: 'prompt-box'}, input, h('button', {class: 'send', title: 'Send', onclick: start}, '➤')),
      h('div', {class: 'quick'},
        quick('✦', 'Chat with Aadhi', 'Ask, plan and act with tools', () => go('chat', {newChat: true})),
        quick('◎', 'Browse with AI', 'Summarise, research and act on pages', () => go('browser')),
        quick('◇', 'Run an ERP agent', 'Purchase orders, inventory, finance', () => go('agents', {query: 'ERP'})),
        quick('🚀', 'Build & deploy an app', 'Application factory and deploy agents', () => go('chat', {newChat: true, prompt: 'Build and deploy a web app that '})),
        quick('⟨⟩', 'Code', 'Edit projects with AI help', () => go('code')),
        quick('⚡', 'Connect apps', 'GitHub, Slack, Notion, Stripe and more via MCP', () => go('connectors')))),
    stats));
  input.focus();
  const ws = state.info.workspace;
  const connected = state.connectors.filter(c => c.status === 'connected');
  stats.append(
    statCard('AI model', state.info.model.label, state.info.model.provider === 'none' ? 'Set up in Settings' : (state.info.model.tools ? 'Tools enabled' : 'Text only')),
    statCard('Connectors', `${connected.length} connected`, `${connected.reduce((n, c) => n + c.tools.length, 0)} connector tools`),
    statCard('Aadhi MCP server', state.info.mcp.running ? 'Running' : 'Stopped', state.info.mcp.running ? state.info.mcp.url : 'Enable in Connectors'),
    statCard('Workspace', ws.signedIn ? 'Connected' : 'Not signed in', ws.signedIn ? ws.url.replace(/^https?:\/\//, '') : 'Sign in to run cloud agents'));
  if (ws.signedIn) {
    try {
      const runs = await api('workspace:runs');
      stats.append(statCard('Recent runs', String(runs.length), `${runs.filter(r => r.status === 'succeeded').length} succeeded · ${runs.filter(r => ['queued', 'running'].includes(r.status)).length} active`));
    } catch {}
  }
}
const quick = (icon, title, text, onclick) => h('button', {onclick}, h('div', {class: 'q-ico'}, icon), h('b', {}, title), h('span', {}, text));
const statCard = (label, value, sub) => h('div', {class: 'card stat'}, h('span', {}, label), h('b', {style: {fontSize: '17px'}}, value), h('span', {class: 'faint small'}, sub));

// ---------- Chat ----------
const SUGGESTIONS = [
  'Find the ERP agent and review these purchase orders for overdue items',
  'Plan a web app for inventory tracking and how to deploy it',
  'Search the web for the latest on MCP and summarise it',
  'List the files in my project folder and explain the structure',
];

function chatPane({conversationId, compact = false, includePage = false, onNew}) {
  const messages = h('div', {class: 'messages'});
  const textarea = h('textarea', {rows: 1, placeholder: compact ? 'Ask about this page…' : 'Message Aadhi…  (Shift+Enter for a new line)'});
  const pageToggle = compact ? h('label', {class: 'row small muted', style: {gap: '6px'}}, h('input', {type: 'checkbox', checked: includePage}), 'Use page') : null;
  const sendBtn = h('button', {class: 'send', style: {width: '34px', height: '34px', fontSize: '15px'}, title: 'Send'}, '➤');
  const stopBtn = h('button', {class: 'btn sm', hidden: true}, '■ Stop');
  const modelLabel = h('span', {class: 'faint small model-label'}, state.info.model.label);
  const modeSelect = h('select', {class: 'mode-select', title: 'Speed or quality for answers', onchange: async e => { await api('settings:patch', {model: {routing: e.target.value}}); await refreshInfo(); }},
    [['smart', '✦ Smart'], ['fast', '⚡ Fast'], ['quality', '◆ Best quality']].map(([v, l]) => h('option', {value: v, selected: (state.settings.model?.routing || 'smart') === v}, l)));
  let files = [];
  const chips = h('div', {class: 'attach-chips'});
  const picker = h('input', {type: 'file', multiple: true, hidden: true, onchange: e => { addFiles([...e.target.files]); e.target.value = ''; }});
  const attachBtn = h('button', {class: 'icon-btn', title: 'Attach files: PDF, Word, text, CSV, code or images (or drop them here)', 'aria-label': 'Attach files', onclick: () => picker.click()}, '📎');
  const composerBox = h('div', {class: 'composer-box'}, chips, textarea, h('div', {class: 'bar'}, attachBtn, picker, modeSelect, pageToggle, modelLabel, h('span', {class: 'spacer'}), stopBtn, sendBtn));
  const pane = h('div', {class: 'chat-main'}, messages, h('div', {class: 'composer'}, composerBox));
  function renderChips() {
    chips.replaceChildren(...files.map((f, i) => h('span', {class: 'attach-chip' + (f.loading ? ' loading' : '') + (f.error ? ' bad' : ''), title: f.error || f.name},
      f.kind === 'image' && f.dataUrl ? h('img', {src: f.dataUrl, alt: ''}) : h('span', {}, f.loading ? '…' : f.error ? '⚠' : '📄'),
      h('span', {class: 'n'}, f.name), h('button', {title: 'Remove', onclick: () => { files.splice(i, 1); renderChips(); }}, '×'))));
  }
  async function addFiles(list) {
    for (const file of list.slice(0, 10 - files.length)) {
      const entry = {name: file.name, loading: true};
      files.push(entry); renderChips();
      try {
        if (file.size > 20 * 1024 * 1024) throw new Error(`${file.name} is larger than 20 MB.`);
        const data = await new Promise((resolve, reject) => { const r = new FileReader(); r.onload = () => resolve(String(r.result).split(',')[1] || ''); r.onerror = () => reject(r.error); r.readAsDataURL(file); });
        Object.assign(entry, await api('chat:extract', {name: file.name, data}), {loading: false});
      } catch (e) { Object.assign(entry, {loading: false, error: String(e.message || e).replace(/^.*?Error: /, '')}); }
      renderChips();
    }
  }
  composerBox.addEventListener('dragover', e => { e.preventDefault(); composerBox.classList.add('drop'); });
  composerBox.addEventListener('dragleave', () => composerBox.classList.remove('drop'));
  composerBox.addEventListener('drop', e => { e.preventDefault(); composerBox.classList.remove('drop'); addFiles([...e.dataTransfer.files]); });
  textarea.addEventListener('paste', e => { const pasted = [...(e.clipboardData?.files || [])]; if (pasted.length) { e.preventDefault(); addFiles(pasted); } });
  let id = conversationId;
  let live = null;

  function bubble(message) {
    if (message.role === 'user') return h('div', {class: 'msg user'}, h('div', {class: 'avatar'}, 'You'), h('div', {class: 'body'},
      (message.images || []).length ? h('div', {class: 'msg-images'}, message.images.map(src => h('img', {src, alt: ''}))) : null,
      h('div', {class: 'bubble'}, message.content),
      (message.attachments || []).filter(a => a.kind !== 'image').length ? h('div', {class: 'faint small'}, '📎 ' + message.attachments.filter(a => a.kind !== 'image').map(a => a.name).join(', ')) : null,
      message.links ? h('div', {class: 'faint small'}, `🔗 read ${message.links} web page${message.links > 1 ? 's' : ''}`) : null,
      message.page ? h('div', {class: 'faint small'}, '◎ with current page') : null));
    const body = h('div', {class: 'body'});
    const tools = h('div');
    const text = h('div');
    body.append(tools, text);
    (message.tools || []).forEach(t => tools.append(toolView(t)));
    text.append(md(message.content));
    if (message.error) body.append(h('div', {class: 'pill bad', style: {marginTop: '6px'}}, message.error));
    if (message.model) body.append(h('div', {class: 'faint small', style: {marginTop: '4px'}}, message.model));
    body.append(msgActions(() => message.content));
    return h('div', {class: 'msg assistant'}, h('div', {class: 'avatar'}, h('img', {src: 'assets/mark.png', alt: ''})), body);
  }
  function msgActions(getText) {
    return h('div', {class: 'msg-actions'},
      h('button', {title: 'Copy answer', onclick: () => { navigator.clipboard.writeText(getText() || ''); toast('Copied', 'ok'); }}, '⧉ Copy'),
      h('button', {title: 'Ask again', onclick: () => { const last = [...messages.querySelectorAll('.msg.user .bubble')].pop(); if (last) send(last.textContent); }}, '↻ Retry'),
      h('button', {title: 'Save answer as a file', onclick: () => api('result:save', {name: 'aadhi-answer.md', content: getText() || ''}).then(p => p && toast('Saved ' + p, 'ok')).catch(fail)}, '⤓ Save'));
  }
  function toolView(t) {
    return h('details', {class: 'tool-call', 'data-id': t.id},
      h('summary', {}, t.status === 'running' ? h('span', {class: 'spinner'}) : h('span', {}, t.status === 'error' ? '⚠️' : '✓'), h('b', {}, t.title || t.name), h('span', {class: 'faint mono'}, t.name)),
      h('pre', {}, 'Input: ' + JSON.stringify(t.args, null, 1) + (t.result ? '\n\nResult: ' + t.result : '')));
  }
  function welcome() {
    if (compact) {
      messages.append(h('div', {class: 'empty small'}, h('div', {class: 'big'}, '◎'), 'Ask Aadhi about the page you are viewing, or use a quick action above.'));
      return;
    }
    messages.append(h('div', {class: 'chat-welcome'}, h('img', {src: 'assets/mark.png', alt: ''}), h('h2', {}, 'How can Aadhi help today?'),
      h('p', {class: 'muted'}, 'Aadhi can use your shared folders, the web, the AI browser, Aadhi agents and your connectors.')),
    h('div', {class: 'suggestions', style: {marginTop: '24px'}}, SUGGESTIONS.map(s => h('button', {onclick: () => { textarea.value = s; textarea.focus(); autosize(); }}, s))));
  }
  async function load() {
    messages.replaceChildren();
    if (!id) return welcome();
    const conversation = await api('chat:get', id);
    if (!conversation || !conversation.messages.length) return welcome();
    conversation.messages.forEach(m => messages.append(bubble(m)));
    messages.scrollTop = messages.scrollHeight;
    if (state.streaming.has(id)) setBusy(true);
  }
  function setBusy(busy) { stopBtn.hidden = !busy; sendBtn.disabled = busy; }
  function autosize() { textarea.style.height = 'auto'; textarea.style.height = Math.min(220, textarea.scrollHeight) + 'px'; }
  async function send(textOverride) {
    let text = (textOverride ?? textarea.value).trim();
    if (files.some(f => f.loading)) return toast('Still reading your files…');
    const ready = files.filter(f => !f.error && !f.loading);
    if (!text && ready.length) text = ready.some(f => f.kind === 'image') ? 'Describe and analyse the attached image.' : 'Summarise and analyse the attached file.';
    if (!text || state.streaming.has(id)) return;
    if (!id) { id = crypto.randomUUID(); onNew?.(id); }
    if (!messages.querySelector('.msg')) messages.replaceChildren();
    textarea.value = '';
    autosize();
    messages.append(bubble({role: 'user', content: text, page: pageToggle ? pageToggle.querySelector('input').checked : false,
      attachments: ready, images: ready.filter(f => f.kind === 'image').map(f => f.dataUrl), links: (text.match(/https?:\/\//g) || []).length || undefined}));
    const view = bubble({role: 'assistant', content: ''});
    messages.append(view);
    live = {view, text: '', textEl: view.querySelector('.body > div:nth-child(2)'), toolsEl: view.querySelector('.body > div:first-child')};
    live.textEl.classList.add('typing');
    messages.scrollTop = messages.scrollHeight;
    state.streaming.add(id);
    setBusy(true);
    const sending = ready;
    files = []; renderChips();
    await api('chat:send', {conversationId: id, text, includePage: pageToggle ? pageToggle.querySelector('input').checked : false, files: sending}).catch(fail);
  }
  let renderTimer = null;
  const off = window.aadhi.on('chat:event', event => {
    if (event.conversationId !== id) return;
    if (event.type === 'start' && !compact) refreshChatList();
    if (!live) {
      // A reply finished while this pane was not the one that sent it (for
      // example after switching views): unlock the composer and show it.
      if (event.type === 'done' || event.type === 'error') { state.streaming.delete(id); setBusy(false); load(); }
      return;
    }
    if (event.type === 'model') { modelLabel.textContent = event.model; return; }
    if (event.type === 'text') {
      live.text += event.text;
      if (!renderTimer) renderTimer = setTimeout(() => {
        renderTimer = null;
        if (!live) return;
        const nearBottom = messages.scrollHeight - messages.scrollTop - messages.clientHeight < 120;
        live.textEl.replaceChildren(md(live.text));
        if (nearBottom) messages.scrollTop = messages.scrollHeight;
      }, 50);
    }
    if (event.type === 'tool') {
      const existing = live.toolsEl.querySelector(`[data-id="${CSS.escape(event.tool.id)}"]`);
      const view = toolView(event.tool);
      existing ? existing.replaceWith(view) : live.toolsEl.append(view);
      messages.scrollTop = messages.scrollHeight;
    }
    if (event.type === 'done' || event.type === 'error') {
      clearTimeout(renderTimer); renderTimer = null;
      live.textEl.classList.remove('typing');
      live.textEl.replaceChildren(md(live.text || (event.type === 'error' ? '' : '_No response._')));
      if (event.type === 'error') live.view.querySelector('.body').append(h('div', {class: 'pill bad', style: {marginTop: '6px', whiteSpace: 'normal'}}, event.error));
      if (event.model) live.view.querySelector('.body').append(h('div', {class: 'faint small', style: {marginTop: '4px'}}, event.model));
      const answer = live.text;
      live.view.querySelector('.body').append(msgActions(() => answer));
      state.streaming.delete(id);
      live = null;
      setBusy(false);
      if (!compact) refreshChatList();
      messages.scrollTop = messages.scrollHeight;
    }
  });
  textarea.addEventListener('input', autosize);
  textarea.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
  sendBtn.addEventListener('click', () => send());
  stopBtn.addEventListener('click', () => api('chat:stop', id));
  load();
  return {el: pane, send, focus: () => textarea.focus(), setText: t => { textarea.value = t; autosize(); textarea.focus(); }, destroy: off, get id() { return id; }};
}

async function refreshChatList() {
  state.chats = await api('chat:list');
  const list = $('#chat-items');
  if (!list) return;
  list.replaceChildren(...state.chats.map(c => h('div', {class: 'item' + (c.id === state.chatId ? ' active' : ''), onclick: () => go('chat', {id: c.id})},
    h('span', {}, c.title || 'New chat'),
    h('button', {class: 'icon-btn', style: {width: '22px', height: '22px', fontSize: '12px'}, title: 'Delete chat', onclick: async e => {
      e.stopPropagation();
      if (!window.confirm('Delete this chat?')) return;
      await api('chat:delete', c.id);
      if (c.id === state.chatId) go('chat', {newChat: true}); else refreshChatList();
    }}, '🗑'))));
  if (!state.chats.length) list.append(h('div', {class: 'faint small', style: {padding: '10px'}}, 'No chats yet'));
}

async function viewChat(main, options) {
  if (options.newChat) state.chatId = null;
  else if (options.id) state.chatId = options.id;
  const pane = chatPane({conversationId: state.chatId, onNew: id => { state.chatId = id; }});
  main.append(h('div', {class: 'chat-layout'},
    h('aside', {class: 'chat-list'},
      h('div', {style: {padding: '10px'}}, h('button', {class: 'btn primary', style: {width: '100%', justifyContent: 'center'}, onclick: () => go('chat', {newChat: true})}, '＋ New chat')),
      h('div', {class: 'list', id: 'chat-items'})),
    pane.el));
  cleanupView = pane.destroy;
  refreshChatList();
  if (options.prompt) options.send ? pane.send(options.prompt) : pane.setText(options.prompt);
  else pane.focus();
}

// ---------- AI Browser ----------
const BROWSER_ACTIONS = [
  ['Summarise', 'Summarise this page in a few bullet points, then give the key takeaway.'],
  ['Key facts', 'Extract the key facts, numbers, names and dates from this page as a table.'],
  ['Explain', 'Explain this page simply, as if to a new team member.'],
  ['Translate', 'Translate the main content of this page into English (or into Hindi if it is already English).'],
  ['Action items', 'List any actions, deadlines or next steps mentioned on this page.'],
  ['Draft reply', 'Draft a professional reply or response based on this page.'],
];

let browserViewport = null;
function syncBrowserBounds() {
  if (state.view !== 'browser' || !browserViewport || !document.body.contains(browserViewport)) {
    api('browser:bounds', {bounds: null, visible: false});
    return;
  }
  const r = browserViewport.getBoundingClientRect();
  api('browser:bounds', {bounds: {x: r.left, y: r.top, width: r.width, height: r.height}, visible: state.overlays === 0});
}

// Chrome-style toolbar icons (24px viewBox).
const ICON_PATHS = {
  back: 'M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z',
  forward: 'M12 4l-1.41 1.41L16.17 11H4v2h12.17l-5.58 5.59L12 20l8-8z',
  reload: 'M17.65 6.35A7.96 7.96 0 0 0 12 4a8 8 0 1 0 7.73 10h-2.08A6 6 0 1 1 12 6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z',
  close: 'M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z',
  home: 'M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z',
  star: 'M22 9.24l-7.19-.62L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21 12 17.27 18.18 21l-1.63-7.03L22 9.24zM12 15.4l-3.76 2.27 1-4.28-3.32-2.88 4.38-.38L12 6.1l1.71 4.04 4.38.38-3.32 2.88 1 4.28L12 15.4z',
  starFill: 'M12 17.27 18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z',
  download: 'M19 9h-4V3H9v6H5l7 7 7-7zM5 18v2h14v-2H5z',
  more: 'M12 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm0 2a2 2 0 1 0 0 4 2 2 0 0 0 0-4zm0 6a2 2 0 1 0 0 4 2 2 0 0 0 0-4z',
  add: 'M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z',
  lock: 'M18 8h-1V6A5 5 0 0 0 7 6v2H6a2 2 0 0 0-2 2v10c0 1.1.9 2 2 2h12a2 2 0 0 0 2-2V10a2 2 0 0 0-2-2zm-6 9a2 2 0 1 1 0-4 2 2 0 0 1 0 4zm3.1-9H8.9V6a3.1 3.1 0 0 1 6.2 0v2z',
  info: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm1 15h-2v-6h2v6zm0-8h-2V7h2v2z',
  search: 'M15.5 14h-.79l-.28-.27A6.47 6.47 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9z',
  sparkle: 'M19 9l1.25-2.75L23 5l-2.75-1.25L19 1l-1.25 2.75L15 5l2.75 1.25L19 9zm-7.5.5L9 4 6.5 9.5 1 12l5.5 2.5L9 20l2.5-5.5L17 12l-5.5-2.5zM19 15l-1.25 2.75L15 19l2.75 1.25L19 23l1.25-2.75L23 19l-2.75-1.25L19 15z',
  globe: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1 17.93A8 8 0 0 1 4.21 10.21L9 15v1a2 2 0 0 0 2 2v1.93zm6.9-2.54A2 2 0 0 0 16 16h-1v-3a1 1 0 0 0-1-1H8v-2h2a1 1 0 0 0 1-1V7h2a2 2 0 0 0 2-2v-.41A8 8 0 0 1 17.9 17.39z',
  up: 'M7.41 15.41 12 10.83l4.59 4.58L18 14l-6-6-6 6z',
  down: 'M7.41 8.59 12 13.17l4.59-4.58L18 10l-6 6-6-6z',
};
function icon(name, size = 18) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('width', size); svg.setAttribute('height', size); svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(ns, 'path');
  path.setAttribute('d', ICON_PATHS[name]); path.setAttribute('fill', 'currentColor');
  svg.append(path);
  return svg;
}
const hostOf = url => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return url; } };
const faviconFor = url => { try { return new URL(url).origin + '/favicon.ico'; } catch { return ''; } };

async function viewBrowser(main) {
  document.body.classList.add('browsing');
  const tabstrip = h('div', {class: 'tabstrip', role: 'tablist'});
  $('.titlebar').insertBefore(tabstrip, $('#palette-open'));
  const tbtn = (name, title, onclick, extra = {}) => h('button', {class: 'tb-btn', title, 'aria-label': title, onclick, ...extra}, icon(name));
  const address = h('input', {placeholder: 'Search or type a web address', 'aria-label': 'Address and search bar', spellcheck: 'false'});
  const siteInfo = h('span', {class: 'site-info'});
  const back = tbtn('back', 'Back (Alt+Left)', () => api('browser:command', {name: 'back'}));
  const fwd = tbtn('forward', 'Forward (Alt+Right)', () => api('browser:command', {name: 'forward'}));
  const reload = tbtn('reload', 'Reload (Ctrl+R)', () => api('browser:command', {name: reload.dataset.loading ? 'stop' : 'reload'}));
  const home = tbtn('home', 'Home', () => api('browser:command', {name: 'home'}));
  const star = h('button', {class: 'omni-btn', title: 'Bookmark this tab (Ctrl+D)', onclick: () => api('browser:command', {name: 'bookmark'})}, icon('star', 18));
  const zoomBadge = h('button', {class: 'omni-btn zoom', title: 'Reset zoom', hidden: true, onclick: () => api('browser:command', {name: 'zoom-reset'})});
  const aiToggle = h('button', {class: 'tb-btn ai', title: 'Aadhi AI side panel', 'aria-label': 'Aadhi AI side panel', onclick: () => { state.aiPanel = !state.aiPanel; renderPanel(); requestAnimationFrame(syncBrowserBounds); }}, icon('sparkle'), h('span', {}, 'Aadhi AI'));
  const dl = tbtn('download', 'Downloads (Ctrl+J)', () => showDownloads());
  const menu = tbtn('more', 'Customize and control Aadhi Browser', e => { const r = e.currentTarget.getBoundingClientRect(); api('browser:menu', {x: r.left, y: r.bottom + 4}); });
  const progress = h('div', {class: 'load-bar'});
  const bookmarksBar = h('div', {class: 'bookmarks-bar'});
  const findInput = h('input', {placeholder: 'Find in page', 'aria-label': 'Find in page'});
  const findCount = h('span', {class: 'faint small'});
  const findBar = h('div', {class: 'find-bar', hidden: true}, icon('search', 16), findInput, findCount,
    h('button', {class: 'tb-btn sm', title: 'Previous', onclick: () => doFind(false, true)}, icon('up')),
    h('button', {class: 'tb-btn sm', title: 'Next', onclick: () => doFind(true, true)}, icon('down')),
    h('button', {class: 'tb-btn sm', title: 'Close find bar (Esc)', onclick: () => closeFind()}, icon('close')));
  const viewport = h('div', {class: 'viewport'});
  browserViewport = viewport;
  const panelHost = h('div', {style: {display: 'contents'}});
  main.append(h('div', {class: 'browser'},
    h('div', {class: 'toolbar'}, back, fwd, reload, home,
      h('form', {class: 'omnibox', onsubmit: e => { e.preventDefault(); if (!address.value.trim()) return; api('browser:open', {url: address.value}).catch(fail); address.blur(); }}, siteInfo, address, zoomBadge, star),
      aiToggle, dl, menu, progress),
    bookmarksBar, findBar,
    h('div', {class: 'browser-body'}, viewport, panelHost)));

  function doFind(forward = true, next = false) {
    const text = findInput.value;
    if (text) api('browser:command', {name: 'find', input: {text, forward, next}});
    else findCount.textContent = '';
  }
  function openFind() { findBar.hidden = false; requestAnimationFrame(syncBrowserBounds); findInput.focus(); findInput.select(); }
  function closeFind() { findBar.hidden = true; findInput.value = ''; findCount.textContent = ''; api('browser:command', {name: 'find', input: ''}); requestAnimationFrame(syncBrowserBounds); }
  findInput.addEventListener('input', () => doFind(true, false));
  findInput.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); doFind(!e.shiftKey, true); } if (e.key === 'Escape') closeFind(); });

  let pane = null;
  function renderPanel() {
    pane?.destroy();
    pane = null;
    panelHost.replaceChildren();
    aiToggle.classList.toggle('on', state.aiPanel);
    if (!state.aiPanel) return;
    pane = chatPane({conversationId: state.browserChatId, compact: true, includePage: true, onNew: id => { state.browserChatId = id; }});
    panelHost.append(h('aside', {class: 'ai-panel'},
      h('div', {class: 'head'}, h('img', {src: 'assets/mark.png', alt: '', style: {height: '20px'}}), h('b', {}, 'Aadhi AI'), h('span', {class: 'spacer'}),
        h('button', {class: 'btn sm ghost', title: 'New conversation', onclick: () => { state.browserChatId = null; renderPanel(); }}, '＋ New'),
        h('button', {class: 'tb-btn sm', title: 'Close side panel', onclick: () => { state.aiPanel = false; renderPanel(); requestAnimationFrame(syncBrowserBounds); }}, icon('close', 16))),
      h('div', {class: 'actions'}, BROWSER_ACTIONS.map(([label, text]) => h('button', {class: 'btn sm', onclick: () => askAi(text)}, label))),
      pane.el));
  }
  function askAi(text) {
    if (!state.aiPanel) { state.aiPanel = true; renderPanel(); requestAnimationFrame(syncBrowserBounds); }
    const box = pane.el.querySelector('input[type=checkbox]');
    if (box) box.checked = true;
    pane.send(text);
  }
  renderPanel();

  function render(s) {
    state.browser = s;
    const groups = new Map((s.groups || []).map(g => [g.id, g]));
    const strip = [];
    let lastGroup = null;
    s.tabs.forEach((t, index) => {
      const g = t.group ? groups.get(t.group) : null;
      if (g && g.id !== lastGroup) {
        strip.push(h('button', {class: 'tab-group' + (g.collapsed ? ' collapsed' : ''), style: {'--gc': g.color}, title: (g.name || 'Unnamed group') + (g.collapsed ? ' (collapsed, click to expand)' : ' (click to collapse)'),
          onclick: () => api('browser:command', {name: 'group-update', input: {id: g.id, collapsed: !g.collapsed}}),
          ondblclick: () => editGroup(g.id), oncontextmenu: e => { e.preventDefault(); editGroup(g.id); },
          ondragover: e => { e.preventDefault(); }, ondrop: e => { e.preventDefault(); const id = Number(e.dataTransfer.getData('aadhi/tab')); if (id) api('browser:command', {name: 'group-add', input: {tab: id, group: g.id}}); }},
          g.name || '\u00a0', g.collapsed ? h('span', {class: 'count'}, s.tabs.filter(x => x.group === g.id).length) : null));
      }
      lastGroup = g ? g.id : null;
      if (g?.collapsed && t.id !== s.selected) return;
      const el = h('div', {class: 'tab' + (t.id === s.selected ? ' active' : '') + (g ? ' grouped' : ''), style: g ? {'--gc': g.color} : {}, role: 'tab', 'aria-selected': String(t.id === s.selected), title: t.title + (t.url ? '\n' + hostOf(t.url) : ''), tabindex: '0', draggable: 'true',
        onclick: () => api('browser:command', {name: 'select', input: t.id}),
        onauxclick: e => { if (e.button === 1) api('browser:command', {name: 'close', input: t.id}); },
        oncontextmenu: e => { e.preventDefault(); api('browser:tab-menu', {id: t.id, x: e.clientX, y: e.clientY}); },
        ondragstart: e => { e.dataTransfer.setData('aadhi/tab', String(t.id)); e.dataTransfer.effectAllowed = 'move'; el.classList.add('dragging'); },
        ondragend: () => el.classList.remove('dragging'),
        ondragover: e => { e.preventDefault(); const r = el.getBoundingClientRect(); el.classList.toggle('drop-before', e.clientX < r.left + r.width / 2); el.classList.toggle('drop-after', e.clientX >= r.left + r.width / 2); },
        ondragleave: () => el.classList.remove('drop-before', 'drop-after'),
        ondrop: e => {
          e.preventDefault();
          const after = el.classList.contains('drop-after');
          el.classList.remove('drop-before', 'drop-after');
          const id = Number(e.dataTransfer.getData('aadhi/tab'));
          if (!id || id === t.id) return;
          const order = s.tabs.map(x => x.id).filter(x => x !== id);
          const target = order.indexOf(t.id) + (after ? 1 : 0);
          api('browser:command', {name: 'move', input: {id, index: target, group: t.group || null}});
        }},
        h('span', {class: 'fav'}, t.loading ? h('span', {class: 'spinner'}) : t.favicon ? h('img', {src: t.favicon, alt: '', onerror: e => e.target.replaceWith(icon('globe', 16))}) : t.url ? icon('globe', 16) : h('img', {src: 'assets/mark.png', alt: ''})),
        h('span', {class: 'title'}, t.title || 'New tab'),
        h('button', {class: 'x', title: 'Close tab (Ctrl+W)', 'aria-label': 'Close tab', onclick: e => { e.stopPropagation(); api('browser:command', {name: 'close', input: t.id}); }}, icon('close', 14)));
      strip.push(el);
    });
    tabstrip.replaceChildren(...strip, h('button', {class: 'new-tab', title: 'New tab (Ctrl+T)', 'aria-label': 'New tab', onclick: () => api('browser:command', {name: 'new'}),
      ondragover: e => e.preventDefault(), ondrop: e => { e.preventDefault(); const id = Number(e.dataTransfer.getData('aadhi/tab')); if (id) api('browser:command', {name: 'move', input: {id, index: s.tabs.length, group: null}}); }}, icon('add', 18)));
    const tab = s.tabs.find(t => t.id === s.selected);
    const searchQuery = /^aadhi-search:/.test(tab?.url || '') ? (() => { try { return new URL(tab.url).searchParams.get('q') || ''; } catch { return ''; } })() : null;
    if (document.activeElement !== address) address.value = searchQuery ?? (tab?.url || '');
    siteInfo.replaceChildren(!tab?.url || searchQuery !== null ? icon('search', 16) : tab.error?.startsWith('blocked:') ? h('span', {}, '🛡️') : tab.secure ? icon('lock', 15) : icon('info', 16));
    siteInfo.title = !tab?.url ? '' : tab.secure ? 'Connection is secure' : 'Not secure';
    siteInfo.classList.toggle('insecure', Boolean(tab?.url && !tab.secure));
    star.replaceChildren(icon(tab?.bookmarked ? 'starFill' : 'star', 18));
    star.classList.toggle('on', Boolean(tab?.bookmarked));
    star.hidden = !tab?.url;
    zoomBadge.hidden = !tab?.url || !tab.zoom || tab.zoom === 100;
    zoomBadge.textContent = (tab?.zoom || 100) + '%';
    back.disabled = !tab?.back; fwd.disabled = !tab?.forward;
    reload.replaceChildren(icon(tab?.loading ? 'close' : 'reload'));
    reload.title = tab?.loading ? 'Stop loading' : 'Reload (Ctrl+R)';
    if (tab?.loading) reload.dataset.loading = '1'; else delete reload.dataset.loading;
    progress.classList.toggle('on', Boolean(tab?.loading));
    findCount.textContent = tab?.find && findInput.value ? `${tab.find.active}/${tab.find.matches}` : '';
    const showBar = s.bookmarksBar && s.bookmarks.length;
    bookmarksBar.hidden = !showBar;
    bookmarksBar.replaceChildren(...(s.bookmarks || []).map(b => h('button', {class: 'bm', title: b.url, onclick: e => api('browser:open', {url: b.url, newTab: e.ctrlKey || e.metaKey}).catch(fail),
      onauxclick: e => { if (e.button === 1) api('browser:open', {url: b.url, newTab: true}); }},
      h('img', {src: faviconFor(b.url), alt: '', onerror: e => e.target.replaceWith(icon('globe', 14))}), h('span', {}, b.title || hostOf(b.url)))));
    viewport.replaceChildren();
    if (tab && !tab.url) viewport.append(startPage(s));
    else if (tab?.error?.startsWith('blocked:')) viewport.append(h('div', {class: 'page-error'}, h('div', {style: {maxWidth: '460px'}}, h('div', {class: 'err-ico', style: {fontSize: '52px'}}, '🛡️'),
      h('h3', {}, 'Blocked by Safe Browsing'), h('p', {class: 'small'}, `${tab.error.slice(8)} looks like adult content, so Aadhi Browser did not open it.`),
      h('p', {class: 'faint small'}, 'Safe Browsing is on by default. Adults can switch to Explicit mode in Settings → Security.'),
      h('div', {class: 'row', style: {justifyContent: 'center'}}, h('button', {class: 'btn primary', onclick: () => api('browser:command', {name: tab.back ? 'back' : 'home'})}, tab.back ? 'Go back' : 'Home'),
        h('button', {class: 'btn', onclick: () => go('settings', {tab: 'security'})}, 'Settings')))));
    else if (tab?.error) viewport.append(h('div', {class: 'page-error'}, h('div', {}, h('div', {class: 'err-ico'}, icon('globe', 56)), h('h3', {}, 'This site can’t be reached'), h('p', {class: 'small'}, tab.error),
      h('button', {class: 'btn primary', onclick: () => api('browser:open', {url: tab.error.match(/\((.*)\)$/)?.[1] || ''})}, 'Reload'))));
    requestAnimationFrame(syncBrowserBounds);
  }
  async function editGroup(id) {
    const g = (state.browser.groups || []).find(x => x.id === id) || ((await api('browser:state')).groups || []).find(x => x.id === id);
    if (!g) return;
    const COLORS = ['#8ab4f8', '#f28b82', '#fdd663', '#81c995', '#ff8bcb', '#c58af9', '#78d9ec', '#fcad70'];
    const name = h('input', {class: 'field', value: g.name, placeholder: 'Name this group'});
    let color = g.color;
    const swatches = h('div', {class: 'row', style: {gap: '8px'}}, COLORS.map(c => h('button', {class: 'swatch' + (c === color ? ' on' : ''), style: {background: c}, title: c, onclick: e => { color = c; swatches.querySelectorAll('.swatch').forEach(x => x.classList.toggle('on', x === e.currentTarget)); }})));
    const m = overlay(h('div', {class: 'stack'}, h('h2', {}, 'Tab group'), name, swatches,
      h('div', {class: 'row'}, h('button', {class: 'btn danger sm', onclick: () => { m.close(); api('browser:command', {name: 'group-close', input: id}); }}, 'Close group'),
        h('button', {class: 'btn sm', onclick: () => { m.close(); api('browser:command', {name: 'group-ungroup', input: id}); }}, 'Ungroup'),
        h('span', {class: 'spacer'}), h('button', {class: 'btn primary', onclick: () => { m.close(); api('browser:command', {name: 'group-update', input: {id, name: name.value.trim(), color}}); }}, 'Done'))));
    setTimeout(() => name.focus(), 30);
    name.addEventListener('keydown', e => { if (e.key === 'Enter') { m.close(); api('browser:command', {name: 'group-update', input: {id, name: name.value.trim(), color}}); } });
  }
  function startPage(s) {
    const q = h('input', {placeholder: 'Search the web or type a URL', 'aria-label': 'Search'});
    const go2 = () => q.value.trim() && api('browser:open', {url: q.value}).catch(fail);
    const ask = () => q.value.trim() && go('chat', {newChat: true, prompt: q.value.trim(), send: true});
    q.addEventListener('keydown', e => { if (e.key === 'Enter') e.shiftKey ? ask() : go2(); });
    setTimeout(() => { if (document.activeElement !== address) q.focus(); }, 50);
    const defaults = [{title: 'Aadhi', url: state.info.workspace.url || 'https://aadhi.online'}, {title: 'DuckDuckGo', url: 'https://duckduckgo.com'}, {title: 'News', url: 'https://news.google.com'},
      {title: 'GitHub', url: 'https://github.com'}, {title: 'Markets', url: 'https://www.google.com/finance'}, {title: 'Wikipedia', url: 'https://en.wikipedia.org'}, {title: 'YouTube', url: 'https://www.youtube.com'}, {title: 'Gmail', url: 'https://mail.google.com'}];
    const seen = new Set();
    const shortcuts = [...(s.bookmarks || []), ...defaults].filter(b => { const k = hostOf(b.url); if (seen.has(k)) return false; seen.add(k); return true; }).slice(0, 10);
    const tile = b => h('button', {class: 'shortcut', title: b.url, onclick: () => api('browser:open', {url: b.url}).catch(fail)},
      h('span', {class: 'sc-ico'}, h('img', {src: faviconFor(b.url), alt: '', onerror: e => { e.target.replaceWith(h('b', {}, (b.title || hostOf(b.url))[0].toUpperCase())); }})),
      h('span', {class: 'sc-title'}, b.title || hostOf(b.url)));
    return h('div', {class: 'start-page'}, h('div', {class: 'inner'},
      h('div', {class: 'ntp-logo'}, h('img', {src: 'assets/mark.png', alt: ''}), h('span', {}, 'Aadhi')),
      h('div', {class: 'ntp-search'}, icon('search', 20), q,
        h('button', {class: 'ntp-ai', title: 'Ask Aadhi AI (Shift+Enter)', onclick: ask}, icon('sparkle', 16), 'Ask AI')),
      h('div', {class: 'shortcuts'}, shortcuts.map(tile)),
      h('div', {class: 'ntp-work'}, ['home', 'agents', 'tasks'].map(id => NAV.find(n => n.id === id)).map(n => h('button', {class: 'btn', onclick: () => go(n.id)}, h('span', {}, n.icon), n.label))),
      accessNotice(),
      h('p', {class: 'faint small', style: {marginTop: '26px'}}, `Trackers blocked: ${s.blocked || 0} · Press Enter to search, Shift+Enter to ask Aadhi AI`)));
  }
  address.addEventListener('focus', () => address.select());
  address.addEventListener('keydown', e => { if (e.key === 'Escape') { address.value = state.browser.tabs.find(t => t.id === state.browser.selected)?.url || ''; address.blur(); } });
  const keys = e => {
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === 'l') { e.preventDefault(); address.focus(); }
    if ((e.ctrlKey || e.metaKey) && k === 'f') { e.preventDefault(); openFind(); }
    if ((e.ctrlKey || e.metaKey) && k === 'd') { e.preventDefault(); api('browser:command', {name: 'bookmark'}); }
    if ((e.ctrlKey || e.metaKey) && k === 'j') { e.preventDefault(); showDownloads(); }
    if ((e.ctrlKey || e.metaKey) && k === 'w') { e.preventDefault(); api('browser:command', {name: 'close'}); }
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && k === 'b') { e.preventDefault(); api('browser:command', {name: 'bookmarks-bar'}); }
    if (e.altKey && e.key === 'ArrowLeft') api('browser:command', {name: 'back'});
    if (e.altKey && e.key === 'ArrowRight') api('browser:command', {name: 'forward'});
  };
  document.addEventListener('keydown', keys);
  const offState = window.aadhi.on('browser:state', render);
  const ro = new ResizeObserver(syncBrowserBounds);
  ro.observe(viewport);
  window.addEventListener('resize', syncBrowserBounds);
  const offEvent = window.aadhi.on('app:event', e => {
    if (e.type === 'focus-address') address.focus();
    if (e.type === 'find') openFind();
    if (e.type === 'downloads') showDownloads();
    if (e.type === 'ask-ai' && e.text) askAi(e.text);
    if (e.type === 'group-edit') editGroup(e.id);
  });
  setChromeOverlay();
  cleanupView = () => {
    offState(); offEvent(); ro.disconnect(); pane?.destroy(); browserViewport = null;
    document.removeEventListener('keydown', keys);
    window.removeEventListener('resize', syncBrowserBounds);
    tabstrip.remove(); document.body.classList.remove('browsing'); setChromeOverlay();
    api('browser:bounds', {bounds: null, visible: false});
  };
  render(await api('browser:state'));
  state.onAccount = () => { if (viewport.querySelector('.start-page')) render(state.browser); };
}

// Keep the native window buttons the same colour as the title bar.
function setChromeOverlay() {
  const css = getComputedStyle($('.titlebar'));
  const rgb = css.backgroundColor.match(/\d+/g);
  if (!rgb) return;
  const hex = '#' + rgb.slice(0, 3).map(n => Number(n).toString(16).padStart(2, '0')).join('');
  api('window:overlay', {color: hex, symbolColor: document.documentElement.dataset.theme === 'light' ? '#3c4043' : '#c7cdf5'}).catch(() => {});
}

function showDownloads() {
  const list = h('div', {class: 'stack'});
  const render = items => list.replaceChildren(...(items.length ? items.map(d => h('div', {class: 'card row', style: {padding: '10px 12px'}},
    h('div', {style: {flex: 1, minWidth: 0}}, h('div', {style: {overflow: 'hidden', textOverflow: 'ellipsis'}}, d.name), h('div', {class: 'faint small'}, d.status, d.total ? ` · ${fmtBytes(d.received)} of ${fmtBytes(d.total)}` : '')),
    d.status === 'Downloading' ? h('button', {class: 'btn sm', onclick: () => api('downloads:cancel', d.id)}, 'Cancel') : null,
    d.path ? h('button', {class: 'btn sm', onclick: () => api('downloads:open', d.id)}, 'Open') : null,
    d.path ? h('button', {class: 'btn sm', onclick: () => api('downloads:reveal', d.id)}, 'Show') : null)) : [h('div', {class: 'empty small'}, 'No downloads yet')]));
  const off = window.aadhi.on('downloads', render);
  overlay(h('div', {}, h('h2', {}, 'Downloads'), list), {onClose: off});
  api('downloads:list').then(render);
}

// ---------- Agents ----------
const CATEGORY_ICON = {erp: '🏭', crm: '🤝', finance: '💰', hr: '👥', sales: '📈', marketing: '📣', development: '💻', application: '🧱', deploy: '🚀', security: '🛡️', data: '📊', support: '🎧', legal: '⚖️', core: '🧠'};
const iconFor = text => { const t = String(text || '').toLowerCase(); for (const [k, v] of Object.entries(CATEGORY_ICON)) if (t.includes(k)) return v; return '◇'; };

async function viewAgents(main, options) {
  const search = h('input', {class: 'field', placeholder: 'Search 150+ agents: ERP, CRM, finance, deploy…', value: options.query || '', style: {maxWidth: '420px'}});
  const filter = h('select', {class: 'field', style: {width: '200px'}}, h('option', {value: ''}, 'All categories'));
  const onlyReady = h('input', {type: 'checkbox'});
  const grid = h('div', {class: 'grid cols-3'});
  main.append(h('div', {class: 'page'},
    h('div', {class: 'page-head'}, h('div', {}, h('h1', {}, 'Agents'), h('p', {}, 'Aadhi business and engineering agents. Run them from your workspace with plan review and approval.')),
      h('div', {class: 'actions'}, h('button', {class: 'btn', onclick: () => api('workspace:open-web', '/agents')}, '↗ Agent Studio'))),
    accessNotice(),
    h('div', {class: 'row wrap', style: {marginBottom: '16px'}}, search, filter, h('label', {class: 'row small muted'}, onlyReady, 'Executable now')),
    grid));
  let data;
  try {
    data = await api('workspace:agents');
  } catch (error) {
    grid.replaceWith(h('div', {class: 'card empty'}, h('div', {class: 'big'}, '◇'), h('p', {}, 'The agent catalogue needs a reachable Aadhi workspace.'), h('p', {class: 'faint small'}, error.message.replace(/^.*?Error: /, '')),
      h('button', {class: 'btn primary', onclick: () => go('settings', {tab: 'workspace'})}, 'Workspace settings')));
    return;
  }
  const supported = new Set(data.supported.map(String));
  state.supportedAgents = supported;
  const agents = (Array.isArray(data.agents) ? data.agents : data.agents.agents || []);
  [...new Set(agents.map(a => a.category).filter(Boolean))].sort().forEach(c => filter.append(h('option', {value: c}, c)));
  const render = () => {
    const q = search.value.trim().toLowerCase();
    const list = agents.filter(a => (!q || JSON.stringify(a).toLowerCase().includes(q)) && (!filter.value || a.category === filter.value) && (!onlyReady.checked || supported.has(String(a.id))));
    grid.replaceChildren(...list.slice(0, 120).map(a => h('div', {class: 'card agent-card'},
      h('div', {class: 'row'}, h('span', {style: {fontSize: '22px'}}, iconFor(a.category + ' ' + a.name)), h('div', {style: {minWidth: 0}}, h('h3', {}, a.name), h('div', {class: 'faint small'}, a.category || 'Agent')),
        h('span', {class: 'spacer'}), supported.has(String(a.id)) ? h('span', {class: 'pill ok'}, 'Executable') : h('span', {class: 'pill'}, a.status || 'Planned')),
      a.description ? h('p', {class: 'muted small', style: {margin: 0}}, a.description) : null,
      h('div', {class: 'row', style: {marginTop: 'auto'}},
        supported.has(String(a.id)) ? h('button', {class: 'btn sm primary', onclick: () => runAgent(a)}, '▷ Run task') : h('button', {class: 'btn sm primary', onclick: () => runAgent(a)}, '✦ Run with AI'),
        h('button', {class: 'btn sm', onclick: () => go('chat', {newChat: true, prompt: `Use the Aadhi agent "${a.name}" (id ${a.id}) to `})}, '✦ Ask in chat')))));
    if (!list.length) grid.append(h('div', {class: 'empty'}, 'No agents match.'));
  };
  search.addEventListener('input', render); filter.addEventListener('change', render); onlyReady.addEventListener('change', render);
  render();
}

// What each executable agent does, the input it needs, and a client-side
// check so a bad input never creates an orphan draft or a 422.
const isRecords = (v, keys) => Array.isArray(v) && v.length > 0 && v.every(r => r && typeof r === 'object' && keys.every(k => k in r));
const AGENT_GUIDE = {
  26: {what: 'Summarises a CRM pipeline: how many opportunities sit in each stage.', hint: 'Opportunity records with id and stage.', columns: ['id', 'stage'],
    sample: '[{"id":"OP-1","stage":"proposal"},{"id":"OP-2","stage":"negotiation"},{"id":"OP-3","stage":"proposal"},{"id":"OP-4","stage":"won"}]',
    check: v => isRecords(v, ['id', 'stage']) && v.every(r => Object.keys(r).length === 2) || 'Give a JSON array (or CSV) where every row has exactly the columns id and stage.'},
  27: {what: 'Reviews purchase orders and counts them by status (approved, pending, overdue…). It reads the records you supply; it does not write into an ERP. To add products to your own ERP, use "Run with Aadhi AI" with an ERP connector.', hint: 'Purchase-order records with id and status.', columns: ['id', 'status'],
    sample: '[{"id":"PO-1001","status":"approved"},{"id":"PO-1002","status":"pending"},{"id":"PO-1003","status":"received"},{"id":"PO-1004","status":"pending"},{"id":"PO-1005","status":"overdue"}]',
    check: v => isRecords(v, ['id', 'status']) && v.every(r => Object.keys(r).length === 2) || 'Give a JSON array (or CSV) where every row has exactly the columns id and status.'},
  29: {what: 'Three-way match: compares ordered, received and invoiced quantities and prices, and flags lines to hold.', hint: 'Cumulative invoice, receipt and purchase-order quantities; unit prices in minor currency units.',
    columns: ['order', 'line', 'ordered', 'received', 'invoiced', 'po_unit_minor', 'invoice_unit_minor', 'po_currency', 'invoice_currency'],
    sample: '[{"order":"FIN-100","line":"10","ordered":12,"received":9,"invoiced":9,"po_unit_minor":250,"invoice_unit_minor":250,"po_currency":"EUR","invoice_currency":"EUR"},{"order":"FIN-100","line":"20","ordered":12,"received":9,"invoiced":10,"po_unit_minor":250,"invoice_unit_minor":275,"po_currency":"EUR","invoice_currency":"EUR"}]',
    check: v => isRecords(v, ['order', 'line', 'ordered', 'received', 'invoiced']) || 'Each row needs order, line, ordered, received, invoiced, po_unit_minor, invoice_unit_minor, po_currency and invoice_currency.'},
  30: {what: 'Stock count reconciliation: finds shortages and surpluses per SKU.', hint: 'Records with sku, expected and counted quantities.', columns: ['sku', 'expected', 'counted'],
    sample: '[{"sku":"SKU-001","expected":12,"counted":9},{"sku":"SKU-002","expected":4,"counted":4}]',
    check: v => isRecords(v, ['sku', 'expected', 'counted']) || 'Each row needs sku, expected and counted.'},
  31: {what: 'Goods receipt check: compares ordered and received quantities per purchase-order line.', hint: 'Purchase-order lines with order, line, ordered and cumulative received quantities.', columns: ['order', 'line', 'ordered', 'received'],
    sample: '[{"order":"PO-100","line":"10","ordered":12,"received":9},{"order":"PO-100","line":"20","ordered":4,"received":5}]',
    check: v => isRecords(v, ['order', 'line', 'ordered', 'received']) || 'Each row needs order, line, ordered and received.'},
  55: {what: 'Keeps only the columns you choose from a set of records (clean exports before sharing).', hint: 'An object with records and the columns to keep.',
    sample: '{"records":[{"name":"Asha","email":"asha@example.com","city":"Pune","phone":"9000000000"},{"name":"Ravi","email":"ravi@example.com","city":"Chennai","phone":"9000000001"}],"columns":["name","city"]}',
    check: v => v && !Array.isArray(v) && Array.isArray(v.records) && Array.isArray(v.columns) || 'Give {"records": [...], "columns": ["col1", ...]}.'},
  56: {what: 'Descriptive statistics: count, min, max, sum, mean and median.', hint: 'An array of numbers.', sample: '[12,15,9,22,18,30]',
    check: v => Array.isArray(v) && v.length && v.every(n => typeof n === 'number') || 'Give a JSON array of numbers, for example [12, 15, 9].'},
  57: {what: 'Baseline forecast from a linear trend of your history.', hint: 'Numeric history (3 or more values) and a forecast horizon (1 to 30).', sample: '{"history":[4,6,8,9,11],"periods":3}',
    check: v => v && Array.isArray(v.history) && v.history.length >= 3 && Number.isInteger(v.periods) || 'Give {"history": [numbers…], "periods": 3}.'},
};
const ADVISORY = {2: 'Requirements analysis', 3: 'Business analysis', 4: 'Solution architecture', 5: 'Task breakdown', 18: 'UI/UX design', 20: 'Code review', 22: 'Refactoring advice', 23: 'API design', 24: 'Database design', 98: 'QA planning', 99: 'Test design'};

function csvToRecords(text) {
  const rows = text.trim().split(/\r?\n/).map(line => {
    const out = []; let cur = ''; let q = false;
    for (let i = 0; i < line.length; i++) {
      const c = line[i];
      if (q) { if (c === '"' && line[i + 1] === '"') { cur += '"'; i++; } else if (c === '"') q = false; else cur += c; }
      else if (c === '"') q = true; else if (c === ',') { out.push(cur); cur = ''; } else cur += c;
    }
    out.push(cur);
    return out.map(x => x.trim());
  });
  const [head, ...body] = rows;
  return body.filter(r => r.some(Boolean)).map(r => Object.fromEntries(head.map((k, i) => [k, r[i] !== '' && !isNaN(Number(r[i])) && !/^(id|line|order|sku)$/i.test(k) ? Number(r[i]) : (r[i] ?? '')])));
}

function parseAgentInput(agentId, raw) {
  const guide = AGENT_GUIDE[agentId];
  if (!guide) return {text: raw.trim()};
  let value;
  try { value = JSON.parse(raw); } catch {
    if (/,/.test(raw.split('\n')[0] || '') && raw.trim().split('\n').length > 1) value = csvToRecords(raw);
    else return {error: 'This agent needs structured data. ' + guide.hint + ' Paste JSON or CSV with a header row, or use the sample.'};
  }
  const ok = guide.check(value);
  if (ok !== true) return {error: ok};
  return {text: JSON.stringify(value)};
}

async function runAgent(agent) {
  if (!state.info.workspace.signedIn) { toast(`Create a free account or sign in to run agents. The first ${TRIAL_DAYS} days are free.`); return openAccount('register'); }
  const id = String(agent.id);
  if (!state.supportedAgents) { try { state.supportedAgents = new Set((await api('workspace:agents')).supported.map(String)); } catch { state.supportedAgents = new Set(); } }
  const executable = state.supportedAgents.has(id);
  if (!executable) {
    const m = overlay(h('div', {class: 'stack'}, h('h2', {}, agent.name),
      h('p', {class: 'muted'}, agent.description || ''),
      h('p', {}, 'This agent is not executable on the workspace server yet, so it cannot run as a reviewed task. Aadhi AI can still do this work for you on this computer, using your connectors, the AI browser and your shared folders. Every action that changes something asks for your approval first.'),
      h('div', {class: 'row'},
        h('button', {class: 'btn primary', onclick: () => { m.close(); go('chat', {newChat: true, prompt: `Act as the Aadhi "${agent.name}" agent (${agent.category || 'business'}): ${agent.description || ''}\n\nMy task: `}); }}, '✦ Run with Aadhi AI'),
        h('button', {class: 'btn', onclick: () => { m.close(); go('connectors'); }}, 'Connect a system first'),
        h('button', {class: 'btn ghost', onclick: () => m.close()}, 'Cancel'))));
    return;
  }
  if (needsPlan()) return;
  const guide = AGENT_GUIDE[id];
  const input = h('textarea', {class: 'field mono', rows: guide ? 9 : 6, placeholder: guide ? guide.hint : `Describe what you need, for example: "${ADVISORY[id] === 'UI/UX design' ? 'Design a simple dashboard page for purchase approvals' : 'Plan a customer onboarding portal'}"`}, guide ? guide.sample : '');
  const error = h('div', {class: 'pill bad', hidden: true, style: {whiteSpace: 'normal'}});
  const file = h('input', {type: 'file', accept: '.csv,.json,.txt', hidden: true, onchange: async e => { const f = e.target.files[0]; if (f) input.value = await f.text(); }});
  const submit = h('button', {class: 'btn primary'}, 'Create plan');
  const m = overlay(h('div', {class: 'stack'}, h('h2', {}, `Run ${agent.name}`),
    h('p', {class: 'muted', style: {margin: 0}}, guide ? guide.what : `${ADVISORY[id] || 'Advisory'} agent: writes a recommendation for you to review. It does not change any system.`),
    guide ? h('p', {class: 'faint small', style: {margin: 0}}, `Input: ${guide.hint} Paste JSON or CSV (header row: ${(guide.columns || []).join(', ') || 'see sample'}), or load a file. The sample is filled in.`) : null,
    input, error,
    h('div', {class: 'row'}, guide ? h('button', {class: 'btn sm', onclick: () => file.click()}, '⤒ Load CSV or JSON') : null, guide ? h('button', {class: 'btn sm ghost', onclick: () => { input.value = guide.sample; }}, 'Use sample') : null, file,
      h('span', {class: 'spacer'}), h('button', {class: 'btn ghost', onclick: () => m.close()}, 'Cancel'), submit),
    h('p', {class: 'faint small', style: {margin: 0}}, 'Next: the plan appears in Tasks & Approvals. An admin approves it, then you run it and see the result here.')));
  submit.addEventListener('click', async () => {
    const parsed = parseAgentInput(id, input.value);
    if (parsed.error || !parsed.text) { error.hidden = false; error.textContent = parsed.error || 'Enter the task first.'; return; }
    submit.disabled = true; submit.textContent = 'Creating…';
    try {
      const result = await api('workspace:create-task', {description: parsed.text, agentId: id});
      m.close();
      toast('Plan created. Approve and run it here.', 'ok');
      go('tasks', {highlight: result.plan?.id});
    } catch (e) {
      error.hidden = false; error.textContent = String(e.message || e).replace(/^.*?Error: /, '');
      submit.disabled = false; submit.textContent = 'Create plan';
    }
  });
}

// Turns a run's JSON results into something a person can read and act on.
const humanize = k => String(k).replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()).replace(/\b(Erp|Crm|Po|Sku|Ui|Ux|Api|Qa)\b/g, w => w.toUpperCase());
function resultView(results, run) {
  const steps = Array.isArray(results) ? results : [results];
  const box = h('div', {class: 'stack result-view'});
  steps.forEach((r, i) => {
    const section = h('div', {class: 'card stack'});
    if (steps.length > 1) section.append(h('div', {class: 'faint small'}, `Step ${i + 1}`));
    if (r && typeof r === 'object' && !Array.isArray(r)) {
      const text = r.output || r.analysis || r.answer;
      if (r.scope) section.append(h('h3', {style: {margin: 0}}, humanize(r.scope)), r.source ? h('div', {class: 'faint small'}, 'Source: ' + humanize(r.source)) : null);
      const scalars = Object.entries(r).filter(([k, v]) => !['scope', 'source'].includes(k) && (typeof v === 'number' || (typeof v === 'string' && v.length < 40 && k !== 'output')));
      if (scalars.length) section.append(h('div', {class: 'kpis'}, scalars.map(([k, v]) => h('div', {class: 'kpi'}, h('div', {class: 'kpi-v'}, typeof v === 'number' ? (Number.isInteger(v) ? v.toLocaleString() : v.toFixed(2)) : v), h('div', {class: 'kpi-k'}, humanize(k))))));
      if (r.counts && typeof r.counts === 'object') {
        const max = Math.max(1, ...Object.values(r.counts));
        section.append(h('div', {class: 'bars'}, Object.entries(r.counts).sort((a, b) => b[1] - a[1]).map(([k, v]) => h('div', {class: 'bar-row'}, h('span', {class: 'bar-k'}, humanize(k)), h('span', {class: 'meter'}, h('span', {style: {width: (v / max * 100) + '%'}})), h('b', {}, v)))));
      }
      if (Array.isArray(r.forecast)) section.append(h('div', {class: 'kpis'}, r.forecast.map((v, j) => h('div', {class: 'kpi'}, h('div', {class: 'kpi-v'}, Number(v).toFixed(1)), h('div', {class: 'kpi-k'}, `Period +${j + 1}`)))));
      const rows = Array.isArray(r.records) ? r.records : Array.isArray(r.lines) ? r.lines : Array.isArray(r.exceptions) ? r.exceptions : null;
      if (rows?.length) section.append(recordsTable(rows));
      if (typeof text === 'string') {
        section.append(h('div', {class: 'md-wrap'}, md(text)));
        const html = text.match(/```html\s*([\s\S]*?)```/i)?.[1] || (/<html[\s>]/i.test(text) ? text : null);
        if (html) section.append(h('div', {class: 'row'}, h('button', {class: 'btn sm primary', onclick: () => api('result:preview-html', html).catch(fail)}, '▶ Preview the page'),
          h('button', {class: 'btn sm', onclick: () => api('result:save', {name: 'aadhi-ui.html', content: html}).then(p => p && toast('Saved ' + p, 'ok')).catch(fail)}, '⤓ Save HTML')));
      }
    } else section.append(h('div', {class: 'codeblock'}, JSON.stringify(r, null, 2)));
    box.append(section);
  });
  const json = JSON.stringify(results, null, 2);
  const allRows = steps.flatMap(r => Array.isArray(r?.records) ? r.records : []);
  box.append(h('div', {class: 'card stack'}, h('b', {}, 'Next steps'),
    h('div', {class: 'row wrap'},
      h('button', {class: 'btn sm primary', onclick: () => go('chat', {newChat: true, send: true, prompt: `Here is the result of an Aadhi agent run${run?.id ? ' (' + run.id.slice(0, 8) + ')' : ''}. Explain what it means for the business, what needs attention, and the next actions:\n\n${json.slice(0, 12000)}`})}, '✦ Explain and suggest next actions'),
      allRows.length ? h('button', {class: 'btn sm', onclick: () => api('result:save', {name: 'aadhi-result.csv', content: toCsv(allRows)}).then(p => p && toast('Saved ' + p, 'ok')).catch(fail)}, '⤓ Export CSV') : null,
      h('button', {class: 'btn sm', onclick: () => api('result:save', {name: 'aadhi-result.json', content: json}).then(p => p && toast('Saved ' + p, 'ok')).catch(fail)}, '⤓ Save JSON'),
      h('button', {class: 'btn sm', onclick: () => { navigator.clipboard.writeText(json); toast('Copied', 'ok'); }}, 'Copy')),
    h('details', {}, h('summary', {class: 'small faint'}, 'Raw data'), h('div', {class: 'codeblock'}, json))));
  return box;
}
function recordsTable(rows) {
  const cols = [...new Set(rows.slice(0, 200).flatMap(r => Object.keys(r || {})))].slice(0, 12);
  const pill = v => /^(shortage|over|overdue|hold|mismatch|failed|exception|under)/i.test(String(v)) ? h('span', {class: 'pill bad'}, v) : /^(ok|matched|match|complete|received|approved|won)$/i.test(String(v)) ? h('span', {class: 'pill ok'}, v) : String(v ?? '');
  return h('div', {style: {overflow: 'auto', maxHeight: '320px'}}, h('table', {class: 'table'}, h('thead', {}, h('tr', {}, cols.map(c => h('th', {}, humanize(c))))),
    h('tbody', {}, rows.slice(0, 200).map(r => h('tr', {}, cols.map(c => h('td', {}, typeof r[c] === 'object' && r[c] !== null ? JSON.stringify(r[c]) : pill(r[c]))))))));
}
const toCsv = rows => { const cols = [...new Set(rows.flatMap(r => Object.keys(r)))]; const esc = v => /[",\n]/.test(String(v ?? '')) ? `"${String(v).replace(/"/g, '""')}"` : String(v ?? ''); return [cols.join(','), ...rows.map(r => cols.map(c => esc(r[c])).join(','))].join('\n'); };
function showResult(run) {
  let data = run.results;
  if (typeof data === 'string') { try { data = JSON.parse(data); } catch {} }
  overlay(h('div', {}, h('div', {class: 'row'}, h('h2', {style: {margin: 0}}, 'Run result'), h('span', {class: 'spacer'}), statusPill(run.status)), h('div', {style: {marginTop: '12px'}}, resultView(data, run))), {className: 'modal wide'});
}

// ---------- Tasks & approvals ----------
async function viewTasks(main, options) {
  const body = h('div');
  main.append(h('div', {class: 'page'},
    h('div', {class: 'page-head'}, h('div', {}, h('h1', {}, 'Tasks & Approvals'), h('p', {}, 'Plans waiting for review, queued runs and results from your Aadhi workspace.')),
      h('div', {class: 'actions'}, h('button', {class: 'btn', onclick: () => go('tasks')}, '↻ Refresh'), h('button', {class: 'btn primary', onclick: newTask}, '＋ New task'))),
    body));
  if (!state.info.workspace.signedIn) {
    body.append(h('div', {class: 'card empty'}, h('div', {class: 'big'}, '☑'), h('p', {}, 'Your tasks, approvals and results show here.'), accessNotice()));
    return;
  }
  const notice = accessNotice();
  if (notice) body.append(notice);
  const [jobs, runs, catalogue] = await Promise.all([api('workspace:jobs').catch(e => { fail(e); return []; }), api('workspace:runs').catch(() => []), api('workspace:agents').catch(() => ({agents: []}))]);
  const agentName = id => (Array.isArray(catalogue.agents) ? catalogue.agents : []).find(a => String(a.id) === String(id))?.name || `Agent ${id}`;
  const planRows = h('tbody');
  const plansCard = h('div', {class: 'card', style: {marginBottom: '16px'}}, h('h3', {style: {marginTop: 0}}, 'Plans'),
    h('table', {class: 'table'}, h('thead', {}, h('tr', {}, h('th', {}, 'Task'), h('th', {}, 'Plan'), h('th', {}, 'Status'), h('th', {}, ''))), planRows));
  const runRows = h('tbody');
  body.append(plansCard, h('div', {class: 'card'}, h('h3', {style: {marginTop: 0}}, 'Execution runs'),
    h('table', {class: 'table'}, h('thead', {}, h('tr', {}, h('th', {}, 'Run'), h('th', {}, 'Status'), h('th', {}, 'Step'), h('th', {}, 'Result'), h('th', {}, ''))), runRows)));
  if (!jobs.length) planRows.append(h('tr', {}, h('td', {colspan: 4, class: 'muted'}, 'No tasks yet. Create one or run an agent.')));
  for (const job of jobs.slice(0, 25)) {
    let plans = [];
    try { plans = await api('workspace:plans', job.id); } catch {}
    if (!Array.isArray(plans)) plans = plans?.plans || [];
    const plan = plans[0];
    const status = plan?.status || job.status;
    planRows.append(h('tr', {style: plan && plan.id === options.highlight ? {background: 'rgba(124,108,255,.12)'} : {}},
      h('td', {style: {maxWidth: '520px'}}, h('div', {style: {overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}, job.description.slice(0, 160)), h('div', {class: 'faint small'}, ago(Date.parse(job.created_at) || Date.now()))),
      h('td', {class: 'small'}, plan ? (plan.steps || []).map(s => s.agent_name || (s.agent_id ? agentName(s.agent_id) : s.title)).filter(Boolean).slice(0, 3).join(' → ') || plan.id.slice(0, 8) : h('span', {class: 'faint'}, 'No plan')),
      h('td', {}, statusPill(status)),
      h('td', {}, h('div', {class: 'row'},
        plan && status === 'requires_review' ? [h('button', {class: 'btn sm primary', onclick: () => review(plan.id, 'approved')}, 'Approve'), h('button', {class: 'btn sm', onclick: () => review(plan.id, 'rejected')}, 'Reject')] : null,
        plan && status === 'approved' ? h('button', {class: 'btn sm primary', onclick: () => needsPlan() || api('workspace:execute', plan.id).then(() => { toast('Queued for execution', 'ok'); go('tasks'); }).catch(fail)}, '▷ Run') : null,
        !plan ? h('button', {class: 'btn sm', onclick: () => needsPlan() || api('workspace:create-task', {description: job.description}).then(() => go('tasks')).catch(fail)}, 'Plan') : null))));
  }
  if (!runs.length) runRows.append(h('tr', {}, h('td', {colspan: 5, class: 'muted'}, 'No runs yet.')));
  runs.slice(0, 50).forEach(run => runRows.append(h('tr', {},
    h('td', {class: 'mono'}, String(run.id).slice(0, 8)), h('td', {}, statusPill(run.status)), h('td', {}, run.step ?? '—'),
    h('td', {class: 'small'}, run.error ? h('span', {class: 'pill bad'}, run.error) : run.results && (Array.isArray(run.results) ? run.results.length : true) ? h('button', {class: 'btn sm primary', onclick: () => showResult(run)}, 'View result') : '—'),
    h('td', {}, ['queued', 'running'].includes(run.status) ? h('button', {class: 'btn sm', onclick: () => api('workspace:cancel-run', run.id).then(() => go('tasks')).catch(fail)}, 'Cancel') : null))));
  if (runs.some?.(r => ['queued', 'running'].includes(r.status))) {
    const timer = setTimeout(() => { if (state.view === 'tasks') go('tasks', {highlight: options.highlight}); }, 4000);
    cleanupView = () => clearTimeout(timer);
  }
  async function review(id, decision) {
    if (needsPlan()) return;
    try { await api('workspace:review', {planId: id, decision}); toast(decision === 'approved' ? 'Plan approved' : 'Plan rejected', 'ok'); go('tasks'); } catch (e) { fail(e); }
  }
  async function newTask() {
    if (!state.info.workspace.signedIn) return openAccount('register');
    if (needsPlan()) return;
    const r = await prompt({title: 'New task', body: 'Describe what Aadhi should do. A plan is generated for review.', fields: [{name: 'description', label: 'Task', type: 'textarea', rows: 6}], submit: 'Create'});
    if (r?.description) api('workspace:create-task', {description: r.description}).then(() => go('tasks')).catch(fail);
  }
}
const statusPill = s => h('span', {class: 'pill ' + ({succeeded: 'ok', approved: 'ok', completed: 'ok', failed: 'bad', rejected: 'bad', cancelled: 'bad', requires_review: 'warn', queued: 'brand', running: 'brand'}[s] || '')}, String(s || 'unknown').replace(/_/g, ' '));

// ---------- Files ----------
async function viewFiles(main) {
  const folders = state.info.folders;
  const listHost = h('div');
  main.append(h('div', {class: 'page'},
    h('div', {class: 'page-head'}, h('div', {}, h('h1', {}, 'Projects & Files'), h('p', {}, 'Folders you share with Aadhi. The AI, terminal and connectors can only reach these folders.')),
      h('div', {class: 'actions'}, tourButton(folders.length ? 'files' : 'files-empty'), h('button', {class: 'btn primary', 'data-tour': 'files-share', onclick: addFolder}, '＋ Share a folder'))),
    listHost));
  if (!folders.length) {
    listHost.append(h('div', {class: 'card empty'}, h('div', {class: 'big'}, '▤'), h('p', {}, 'No folders shared yet.'), h('p', {class: 'faint small'}, 'Share a project folder so Aadhi can read, search and edit files there with your approval.'),
      h('button', {class: 'btn primary', onclick: addFolder}, 'Share a folder')));
    maybeTour('files-empty');
    return;
  }
  const dir = state.files.dir && folders.some(f => state.files.dir.startsWith(f)) ? state.files.dir : folders[0];
  state.files.dir = dir;
  const root = folders.find(f => dir.startsWith(f));
  const rel = dir.slice(root.length).split(/[\\/]/).filter(Boolean);
  const sep = dir.includes('\\') ? '\\' : '/';
  const search = h('input', {class: 'field', 'data-tour': 'files-search', placeholder: 'Search files and contents…', style: {maxWidth: '320px'}});
  const table = h('tbody');
  listHost.append(
    h('div', {class: 'row wrap', style: {marginBottom: '12px'}},
      h('div', {class: 'tabs-inline', 'data-tour': 'files-folders', style: {margin: 0}}, folders.map(f => h('button', {class: f === root ? 'active' : '', title: f, onclick: () => { state.files.dir = f; go('files'); }}, f.split(/[\\/]/).filter(Boolean).pop() || f))),
      h('span', {class: 'spacer'}), search),
    h('div', {class: 'card', style: {padding: '8px 12px'}},
      h('div', {class: 'row', style: {padding: '6px 0 10px'}},
        h('div', {class: 'crumbs'}, h('button', {onclick: () => { state.files.dir = root; go('files'); }}, root.split(/[\\/]/).filter(Boolean).pop()),
          rel.map((part, i) => ['/', h('button', {onclick: () => { state.files.dir = root + sep + rel.slice(0, i + 1).join(sep); go('files'); }}, part)])),
        h('span', {class: 'spacer'}),
        h('div', {class: 'row', 'data-tour': 'files-actions'},
        h('button', {class: 'btn sm', onclick: () => newEntry(false)}, '＋ File'), h('button', {class: 'btn sm', onclick: () => newEntry(true)}, '＋ Folder'),
        h('button', {class: 'btn sm', onclick: () => go('terminal', {cwd: dir})}, '›_ Terminal here'),
        h('button', {class: 'btn sm', onclick: () => go('chat', {newChat: true, prompt: `Look at the project in ${dir} and explain its structure and how to run it.`})}, '✦ Ask AI')),
        h('button', {class: 'btn sm danger', onclick: async () => { if (window.confirm('Stop sharing this folder with Aadhi? Files are not deleted.')) { await api('files:remove-folder', root); state.files.dir = null; await refreshInfo(); go('files'); } }}, 'Unshare')),
      h('table', {class: 'file-table', 'data-tour': 'files-table'}, h('thead', {}, h('tr', {}, h('th', {}, 'Name'), h('th', {}, 'Size'), h('th', {}, 'Modified'))), table)));
  const render = entries => table.replaceChildren(
    ...(rel.length ? [h('tr', {onclick: () => { state.files.dir = dir.slice(0, dir.lastIndexOf(sep)); go('files'); }}, h('td', {}, '↰ ..'), h('td'), h('td'))] : []),
    ...entries.map(e => h('tr', {ondblclick: () => e.dir ? (state.files.dir = e.path, go('files')) : openFile(e.path), onclick: () => e.dir ? (state.files.dir = e.path, go('files')) : openFile(e.path)},
      h('td', {}, (e.dir ? '📁 ' : fileIcon(e.name) + ' ') + e.name), h('td', {class: 'faint'}, e.dir ? '' : fmtBytes(e.size)), h('td', {class: 'faint'}, e.mtime ? new Date(e.mtime).toLocaleString() : ''))));
  try { render(await api('files:list', dir)); } catch (e) { fail(e); }
  maybeTour('files');
  let timer;
  search.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const q = search.value.trim();
      if (!q) return render(await api('files:list', dir));
      const results = await api('files:search', {query: q, root: dir}).catch(() => []);
      table.replaceChildren(...results.map(r => h('tr', {onclick: () => openFile(r.path)}, h('td', {}, fileIcon(r.path) + ' ' + r.path.slice(dir.length + 1)), h('td', {class: 'faint small', colspan: 2}, r.preview ? `${r.line}: ${r.preview}` : 'name match'))));
      if (!results.length) table.append(h('tr', {}, h('td', {class: 'muted', colspan: 3}, 'No matches')));
    }, 250);
  });
  async function newEntry(folder) {
    const r = await prompt({title: folder ? 'New folder' : 'New file', fields: [{name: 'name', label: 'Name'}], submit: 'Create'});
    if (!r?.name) return;
    try { const p = await api('files:new', {dir, name: r.name, folder}); folder ? go('files') : openFile(p); } catch (e) { fail(e); }
  }
}
const fileIcon = name => /\.(js|ts|tsx|jsx|py|java|cs|go|rs|rb|php|c|cpp|swift|kt)$/i.test(name) ? '📄' : /\.(md|txt)$/i.test(name) ? '📝' : /\.(json|ya?ml|toml|xml)$/i.test(name) ? '⚙️' : /\.(png|jpe?g|gif|svg|webp)$/i.test(name) ? '🖼️' : /\.(csv|xlsx?)$/i.test(name) ? '📊' : /\.pdf$/i.test(name) ? '📕' : '📄';
async function addFolder() {
  try { await api('files:add-folder'); await refreshInfo(); go(state.view === 'code' ? 'code' : 'files'); } catch (e) { fail(e); }
}
function openFile(path) {
  if (/\.(png|jpe?g|gif|webp|pdf|xlsx?|docx?|pptx?|zip|exe|mp4|mp3)$/i.test(path)) return api('files:open', path).catch(fail);
  state.editor.file = path;
  go('code');
}

// ---------- Usage tours ----------
const TOURS = {
  files: {title: 'Projects & Files', steps: [
    {sel: '[data-tour="files-share"]', title: 'Share a project folder', text: 'Aadhi can only see folders you share here. Add your repo or documents folder; you can unshare it any time and nothing is deleted.'},
    {sel: '[data-tour="files-folders"]', title: 'Switch between projects', text: 'Each shared folder gets a tab. Click a tab to browse it, and use the breadcrumb to move between sub-folders.'},
    {sel: '[data-tour="files-search"]', title: 'Search names and contents', text: 'Type to search file names and the text inside files in the current folder. Click a result to open it in the Code Editor.'},
    {sel: '[data-tour="files-table"]', title: 'Open files', text: 'Click a code or text file to edit it. Images, PDFs and Office files open in your default app.'},
    {sel: '[data-tour="files-actions"]', title: 'Work with the folder', text: 'Create files or folders, open the Terminal here, or Ask AI to explain the project and how to run it.'},
  ]},
  'files-empty': {key: 'files', title: 'Projects & Files', steps: [
    {sel: '[data-tour="files-share"]', title: 'Start by sharing a folder', text: 'Projects & Files is where you choose which folders Aadhi may read and edit. Share a project folder to unlock the Code Editor, Terminal and file tools in chat.'},
  ]},
  code: {title: 'Code Editor', steps: [
    {sel: '[data-tour="code-tree"]', title: 'Explorer', text: 'All shared folders appear here. Click a folder to expand it and a file to open it. Use ＋ to share another folder.'},
    {sel: '[data-tour="code-ai"]', title: 'AI on the open file', text: 'Explain the file, Review & fix bugs, or generate Tests. Aadhi opens a chat and asks before it writes any change.'},
    {sel: '[data-tour="code-save"]', title: 'Save your edits', text: 'Edits show an “unsaved” badge. Press Save or Ctrl+S (⌘S on Mac) to write the file.'},
  ]},
  terminal: {title: 'Terminal', steps: [
    {sel: '[data-tour="term-cwd"]', title: 'Pick where to run', text: 'Commands run inside one of your shared folders. Choose the folder here, or use “Terminal here” from Projects & Files.'},
    {sel: '[data-tour="term-input"]', title: 'Run a command', text: 'Type a command such as npm test or git status and press Enter. Use ↑ and ↓ for history. Pipes, redirects and chaining are blocked for safety.'},
    {sel: '[data-tour="term-allow"]', title: 'Allowed programs', text: 'Only allow-listed programs run. Add or remove programs (npm, python, git…) in Settings › Terminal.'},
  ]},
};
let tourCleanup = null;
function tourButton(name) {
  return h('button', {class: 'btn icon-only', title: 'Show me around', 'aria-label': 'Show me around', 'data-tour-help': name, onclick: () => startTour(name, true)}, '?');
}
function maybeTour(name) {
  const key = TOURS[name].key || name;
  if (localStorage.getItem('aadhi-tour-' + key)) return;
  setTimeout(() => startTour(name), 350);
}
function startTour(name, manual) {
  const tour = TOURS[name];
  if (!tour) return;
  tourCleanup?.();
  const steps = tour.steps.filter(s => document.querySelector(s.sel));
  if (!steps.length) return;
  const key = tour.key || name;
  const layer = h('div', {class: 'tour-layer'});
  const ring = h('div', {class: 'tour-ring'});
  const bubble = h('div', {class: 'tour-bubble', role: 'dialog', 'aria-live': 'polite'});
  layer.append(ring, bubble);
  document.body.append(layer);
  let index = 0;
  const finish = () => { localStorage.setItem('aadhi-tour-' + key, '1'); close(); };
  const close = () => { layer.remove(); window.removeEventListener('resize', place); document.removeEventListener('keydown', onKey, true); tourCleanup = null; };
  const onKey = e => {
    if (e.key === 'Escape') { e.stopPropagation(); finish(); }
    else if (e.key === 'ArrowRight' || e.key === 'Enter') { e.preventDefault(); next(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); show(index - 1); }
  };
  const next = () => index >= steps.length - 1 ? finish() : show(index + 1);
  function place() {
    const step = steps[index];
    const el = document.querySelector(step.sel);
    if (!el) return close();
    el.scrollIntoView({block: 'nearest'});
    const r = el.getBoundingClientRect();
    const pad = 6;
    Object.assign(ring.style, {left: r.left - pad + 'px', top: r.top - pad + 'px', width: r.width + pad * 2 + 'px', height: r.height + pad * 2 + 'px'});
    const bw = Math.min(340, innerWidth - 24);
    const bh = bubble.offsetHeight || 170;
    let top = r.bottom + 14;
    if (top + bh > innerHeight - 12) top = Math.max(12, r.top - bh - 14);
    if (top + bh > innerHeight - 12) top = Math.max(12, innerHeight - bh - 12);
    const left = Math.min(Math.max(12, r.left + r.width / 2 - bw / 2), innerWidth - bw - 12);
    Object.assign(bubble.style, {left: left + 'px', top: top + 'px', width: bw + 'px'});
  }
  function show(i) {
    index = Math.max(0, Math.min(steps.length - 1, i));
    const step = steps[index];
    bubble.replaceChildren(
      h('div', {class: 'tour-kicker'}, `${tour.title} · ${index + 1} of ${steps.length}`),
      h('h3', {}, step.title),
      h('p', {}, step.text),
      h('div', {class: 'tour-foot'},
        h('div', {class: 'tour-dots'}, steps.map((_, d) => h('span', {class: d === index ? 'on' : ''}))),
        h('span', {class: 'spacer'}),
        h('button', {class: 'btn sm ghost', onclick: finish}, manual ? 'Close' : 'Skip tour'),
        index ? h('button', {class: 'btn sm', onclick: () => show(index - 1)}, 'Back') : null,
        h('button', {class: 'btn sm primary', onclick: next}, index === steps.length - 1 ? 'Got it' : 'Next')));
    place();
    requestAnimationFrame(place);
  }
  window.addEventListener('resize', place);
  document.addEventListener('keydown', onKey, true);
  tourCleanup = close;
  show(0);
}

// ---------- Code editor ----------
async function viewCode(main) {
  const folders = state.info.folders;
  if (!folders.length) {
    main.append(h('div', {class: 'page'}, h('div', {class: 'card empty'}, h('div', {class: 'big'}, '⟨⟩'), h('p', {}, 'Share a project folder to start coding.'), h('button', {class: 'btn primary', onclick: addFolder}, 'Share a folder'))));
    return;
  }
  const tree = h('div', {class: 'tree', 'data-tour': 'code-tree'});
  const title = h('div', {class: 'row', style: {minWidth: 0, flex: 1}}, h('span', {class: 'muted'}, 'Select a file'));
  const host = h('div', {class: 'editor-host'});
  const saveBtn = h('button', {class: 'btn sm primary', 'data-tour': 'code-save', disabled: true, onclick: () => save()}, 'Save');
  const aiButtons = h('div', {class: 'row', 'data-tour': 'code-ai'},
    h('button', {class: 'btn sm', onclick: () => aiOnFile('Explain what this file does, its key parts and any risks.')}, '✦ Explain'),
    h('button', {class: 'btn sm', onclick: () => aiOnFile('Review this file for bugs, security issues and improvements. Then propose a corrected version and, if I approve, write it with files_write.')}, '✦ Review & fix'),
    h('button', {class: 'btn sm', onclick: () => aiOnFile('Write unit tests for this file and save them next to it with files_write.')}, '✦ Tests'));
  main.append(h('div', {class: 'split'}, tree, h('div', {class: 'editor-wrap'}, h('div', {class: 'editor-tabs'}, title, aiButtons, saveBtn, tourButton('code')), host)));

  const expanded = new Set(folders);
  async function renderTree() {
    tree.replaceChildren(h('div', {class: 'row', style: {padding: '4px 6px 8px'}}, h('b', {class: 'small'}, 'EXPLORER'), h('span', {class: 'spacer'}), h('button', {class: 'icon-btn', title: 'Share folder', onclick: addFolder}, '＋')));
    for (const folder of folders) await branch(folder, 0, true);
  }
  async function branch(dir, depth, isRoot) {
    const open = expanded.has(dir);
    tree.append(h('div', {class: 'node' + (isRoot ? ' root' : ''), style: {paddingLeft: 8 + depth * 14 + 'px'}, onclick: () => { open ? expanded.delete(dir) : expanded.add(dir); renderTree(); }},
      h('span', {}, open ? '▾' : '▸'), dir.split(/[\\/]/).filter(Boolean).pop()));
    if (!open) return;
    let entries = [];
    try { entries = await api('files:list', dir); } catch {}
    for (const e of entries) {
      if (e.dir) await branch(e.path, depth + 1, false);
      else tree.append(h('div', {class: 'node' + (e.path === state.editor.file ? ' active' : ''), style: {paddingLeft: 22 + depth * 14 + 'px'}, title: e.path, onclick: () => load(e.path)}, fileIcon(e.name), ' ', e.name));
    }
  }
  async function load(path) {
    if (state.editor.dirty && path !== state.editor.file && !confirmLeave()) return;
    try {
      const file = await api('files:read', path);
      state.editor.instance?.destroy();
      host.replaceChildren();
      if (file.binary) { host.append(h('div', {class: 'empty'}, 'This file is binary and cannot be edited here.')); return; }
      state.editor.file = path;
      state.editor.dirty = false;
      state.editor.instance = createEditor(host, file.content, path, {dark: document.documentElement.dataset.theme !== 'light', onChange: () => { state.editor.dirty = true; saveBtn.disabled = false; title.querySelector('.dirty')?.removeAttribute('hidden'); }, onSave: save});
      title.replaceChildren(h('span', {}, fileIcon(path)), h('b', {style: {overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}, path.split(/[\\/]/).pop()), h('span', {class: 'dirty pill warn', hidden: true}, 'unsaved'),
        file.truncated ? h('span', {class: 'pill bad'}, 'truncated') : null, h('span', {class: 'faint small', style: {overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}, path));
      saveBtn.disabled = true;
      tree.querySelectorAll('.node').forEach(n => n.classList.toggle('active', n.title === path));
    } catch (e) { fail(e); }
  }
  async function save() {
    if (!state.editor.instance || !state.editor.file) return;
    try {
      await api('files:write', {path: state.editor.file, content: state.editor.instance.getValue()});
      state.editor.dirty = false;
      saveBtn.disabled = true;
      title.querySelector('.dirty')?.setAttribute('hidden', '');
      toast('Saved', 'ok');
    } catch (e) { fail(e); }
  }
  function aiOnFile(instruction) {
    if (!state.editor.file) return toast('Open a file first');
    go('chat', {newChat: true, send: true, prompt: `${instruction}\n\nFile: ${state.editor.file} (read it with files_read).`});
  }
  cleanupView = () => { state.editor.instance?.destroy(); state.editor.instance = null; };
  await renderTree();
  if (state.editor.file) load(state.editor.file);
  maybeTour('code');
}

// ---------- Terminal ----------
async function viewTerminal(main, options) {
  const folders = state.info.folders;
  const out = h('div', {class: 'term', tabindex: 0});
  const cwd = h('select', {class: 'field', 'data-tour': 'term-cwd', style: {width: '260px'}}, folders.map(f => h('option', {value: f, selected: f === options.cwd}, f)));
  if (options.cwd && !folders.includes(options.cwd)) cwd.prepend(h('option', {value: options.cwd, selected: true}, options.cwd));
  const input = h('input', {class: 'field mono', 'data-tour': 'term-input', placeholder: folders.length ? 'npm test, git status, python app.py …' : 'Share a folder first', disabled: !folders.length});
  const stop = h('button', {class: 'btn', hidden: true}, '■ Stop');
  main.append(h('div', {class: 'page', style: {display: 'flex', flexDirection: 'column', height: '100%', maxWidth: 'none'}},
    h('div', {class: 'page-head'}, h('div', {}, h('h1', {}, 'Terminal'), h('p', {}, 'A sandboxed command runner inside your shared folders. Only allow-listed programs; no pipes, redirects or chaining.')),
      h('div', {class: 'actions'}, tourButton('terminal'), h('button', {class: 'btn', onclick: () => out.replaceChildren()}, 'Clear'), h('button', {class: 'btn', 'data-tour': 'term-allow', onclick: () => go('settings', {tab: 'terminal'})}, 'Allowlist'))),
    out, h('div', {class: 'term-input'}, cwd, input, stop)));
  const line = (text, cls) => { out.append(h('span', {class: cls}, text)); out.scrollTop = out.scrollHeight; };
  line(`Aadhi terminal · ${folders.length ? 'ready' : 'share a folder in Projects & Files to start'}\n`, 'sys');
  let running = null;
  let historyIndex = state.termHistory.length;
  const off = window.aadhi.on('terminal:data', ({id, data}) => { if (id === running) line(data); });
  input.addEventListener('keydown', async e => {
    if (e.key === 'ArrowUp') { historyIndex = Math.max(0, historyIndex - 1); input.value = state.termHistory[historyIndex] || ''; e.preventDefault(); }
    if (e.key === 'ArrowDown') { historyIndex = Math.min(state.termHistory.length, historyIndex + 1); input.value = state.termHistory[historyIndex] || ''; e.preventDefault(); }
    if (e.key !== 'Enter' || running) return;
    const command = input.value.trim();
    if (!command) return;
    state.termHistory.push(command); historyIndex = state.termHistory.length;
    input.value = '';
    line(`\n${cwd.value.split(/[\\/]/).pop()} › ${command}\n`, 'cmd');
    running = crypto.randomUUID();
    stop.hidden = false;
    try {
      const result = await api('terminal:run', {command, cwd: cwd.value, id: running});
      line(`\n[exit ${result.exitCode}]\n`, result.exitCode === 0 ? 'sys' : 'err');
      stop.onclick = null;
    } catch (error) {
      line(String(error.message).replace(/^.*?Error: /, '') + '\n', 'err');
    }
    running = null;
    stop.hidden = true;
    input.focus();
  });
  stop.addEventListener('click', () => toast('Stopping…'));
  cleanupView = off;
  input.focus();
  if (folders.length) maybeTour('terminal');
}

// ---------- Connectors & MCP ----------
async function viewConnectors(main, options) {
  const tab = options.tab || 'connected';
  const body = h('div');
  main.append(h('div', {class: 'page'},
    h('div', {class: 'page-head'}, h('div', {}, h('h1', {}, 'Connectors & MCP'), h('p', {}, 'Connect Aadhi to your tools with the Model Context Protocol, and use Aadhi from Claude, ChatGPT, Cursor and VS Code.'))),
    h('div', {class: 'tabs-inline'}, [['connected', 'Connected'], ['catalogue', 'Add connectors'], ['server', 'Use Aadhi in other AI apps'], ['tools', 'All tools']].map(([id, label]) =>
      h('button', {class: tab === id ? 'active' : '', onclick: () => go('connectors', {tab: id})}, label))),
    body));
  if (tab === 'connected') renderConnected(body);
  if (tab === 'catalogue') renderCatalogue(body);
  if (tab === 'server') renderServer(body);
  if (tab === 'tools') renderTools(body);
}

function renderConnected(body) {
  const grid = h('div', {class: 'grid cols-2'});
  body.append(grid);
  const render = list => {
    state.connectors = list;
    renderNav();
    grid.replaceChildren(...list.map(c => h('div', {class: 'card connector'},
      h('div', {class: 'row'}, h('div', {class: 'icon'}, c.icon), h('div', {style: {minWidth: 0, flex: 1}}, h('h3', {}, c.name), h('div', {class: 'faint small mono', style: {overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap'}}, c.type === 'stdio' ? `${c.command} ${c.args.join(' ')}` : c.url)),
        h('span', {class: 'pill ' + ({connected: 'ok', error: 'bad', connecting: 'brand'}[c.status] || '')}, c.status === 'connecting' ? h('span', {class: 'spinner'}) : null, c.status)),
      c.error ? h('div', {class: 'pill bad', style: {whiteSpace: 'normal'}}, c.error) : null,
      c.tools.length ? h('details', {}, h('summary', {class: 'small muted', style: {cursor: 'pointer'}}, `${c.tools.length} tools`), h('div', {class: 'stack small', style: {marginTop: '8px'}}, c.tools.map(t => h('div', {}, h('b', {class: 'mono'}, t.name.split('__').pop()), ' ', h('span', {class: 'pill ' + (t.risk === 'read' ? 'ok' : 'warn')}, t.risk), h('div', {class: 'faint'}, (t.description || '').replace(/^\[.*?\]\s*/, '').slice(0, 160)))))) : null,
      h('div', {class: 'row wrap'},
        h('label', {class: 'switch', title: 'Enabled'}, h('input', {type: 'checkbox', checked: c.enabled, onchange: e => api('connectors:update', {id: c.id, changes: {enabled: e.target.checked}}).then(render).catch(fail)}), h('span')),
        h('button', {class: 'btn sm', onclick: () => api('connectors:reconnect', c.id).then(render).catch(fail)}, '↻ Reconnect'),
        c.envKeys.length ? h('button', {class: 'btn sm', onclick: () => editSecrets(c).then(r => r && render(r))}, '🔑 Credentials') : null,
        h('span', {class: 'spacer'}),
        h('button', {class: 'btn sm danger', onclick: async () => { if (window.confirm(`Remove ${c.name}?`)) render(await api('connectors:remove', c.id)); }}, 'Remove')))));
    if (!list.length) grid.append(h('div', {class: 'card empty', style: {gridColumn: '1/-1'}}, h('div', {class: 'big'}, '⚡'), h('p', {}, 'No connectors yet.'), h('button', {class: 'btn primary', onclick: () => go('connectors', {tab: 'catalogue'})}, 'Browse connectors')));
  };
  api('connectors:state').then(render);
  const off = window.aadhi.on('connectors:state', render);
  cleanupView = off;
}

async function editSecrets(c) {
  const r = await prompt({title: `${c.name} credentials`, body: 'Stored encrypted with your Windows account. Leave a field empty to keep the saved value.',
    fields: c.envKeys.map(k => ({name: k, label: k === 'token' ? 'Access token' : k, type: 'password', placeholder: c.secrets[k] ? '•••••• saved' : ''}))});
  if (!r) return null;
  const secrets = Object.fromEntries(Object.entries(r).filter(([, v]) => v));
  return api('connectors:update', {id: c.id, changes: {secrets, ...(secrets.token ? {token: secrets.token} : {})}}).catch(fail);
}

async function renderCatalogue(body) {
  const presets = await api('connectors:presets');
  const cats = [...new Set(presets.map(p => p.category))];
  body.append(h('p', {class: 'muted small'}, 'Local connectors start with npx, so install Node.js LTS from nodejs.org once. OAuth connectors open your browser to sign in.'));
  for (const cat of cats) {
    body.append(h('h3', {style: {margin: '18px 0 10px'}}, cat), h('div', {class: 'grid cols-3'}, presets.filter(p => p.category === cat).map(p => h('div', {class: 'card connector'},
      h('div', {class: 'row'}, h('div', {class: 'icon'}, p.icon), h('div', {}, h('h3', {}, p.name), h('div', {class: 'faint small'}, p.type === 'stdio' ? 'Local · MCP' : 'Remote · MCP'))),
      h('p', {class: 'muted small', style: {margin: 0, flex: 1}}, p.description),
      h('div', {}, h('button', {class: 'btn sm primary', onclick: () => addPreset(p)}, '＋ Connect'))))));
  }
}

async function addPreset(p) {
  const fields = [];
  if (p.custom) {
    fields.push({name: 'name', label: 'Name', value: ''});
    if (p.type === 'stdio') fields.push({name: 'command', label: 'Command', placeholder: 'npx, node, python, uvx, docker…'}, {name: 'args', label: 'Arguments', placeholder: '-y @scope/server --flag', hint: 'Separated by spaces.'});
    else fields.push({name: 'url', label: 'Server URL', placeholder: 'https://example.com/mcp'}, {name: 'type', label: 'Transport', type: 'select', value: 'http', options: [{value: 'http', label: 'Streamable HTTP'}, {value: 'sse', label: 'SSE (legacy)'}]});
  }
  if (p.id === 'filesystem' && !state.info.folders.length) { toast('Share a folder first; the Filesystem connector uses your first shared folder.', 'bad'); return go('files'); }
  for (const key of p.envKeys || []) if (!(p.custom && key === 'token' && false)) fields.push({name: 'secret:' + key, label: key === 'token' ? (p.tokenLabel || 'Access token') : key, type: 'password'});
  let values = {};
  if (fields.length) {
    values = await prompt({title: `Connect ${p.name}`, body: p.description, fields, submit: 'Connect'});
    if (!values) return;
  }
  const secrets = {};
  for (const [k, v] of Object.entries(values)) if (k.startsWith('secret:') && v) secrets[k.slice(7)] = v;
  const input = {preset: p.id, secrets, token: secrets.token};
  if (p.custom) Object.assign(input, {name: values.name || p.name, type: values.type || p.type, command: values.command, args: values.args ? values.args.match(/(?:[^\s"]+|"[^"]*")+/g).map(a => a.replace(/^"|"$/g, '')) : [], url: values.url});
  toast(`Connecting ${p.name}… the first start can take a minute while npx downloads it.`);
  try {
    const list = await api('connectors:add', input);
    const added = list[list.length - 1];
    added.status === 'connected' ? toast(`${p.name} connected with ${added.tools.length} tools`, 'ok') : toast(`${p.name} added. ${added.error || ''}`, added.error ? 'bad' : '');
    go('connectors', {tab: 'connected'});
  } catch (e) { fail(e); }
}

async function renderServer(body) {
  const [status, configs] = await Promise.all([api('mcp:status'), api('mcp:configs')]);
  const settings = state.settings.mcpServer;
  const copy = text => h('button', {class: 'btn sm', onclick: () => { api('clipboard:write', text); toast('Copied', 'ok'); }}, 'Copy');
  const block = (title, sub, text, extra) => h('div', {class: 'card stack'}, h('div', {class: 'row'}, h('div', {}, h('b', {}, title), h('div', {class: 'faint small'}, sub)), h('span', {class: 'spacer'}), extra, copy(text)), h('div', {class: 'codeblock'}, text));
  const port = h('input', {class: 'field', type: 'number', value: settings.port, style: {width: '110px'}});
  body.append(
    h('div', {class: 'card', style: {marginBottom: '16px'}},
      h('div', {class: 'row wrap'}, h('span', {style: {fontSize: '28px'}}, '🔗'), h('div', {}, h('h3', {style: {margin: 0}}, 'Aadhi MCP server'), h('div', {class: 'muted small'}, 'Other AI apps can use Aadhi\'s agents, AI browser, files, terminal and every connector here. Risky actions still ask you first in this window.')),
        h('span', {class: 'spacer'}), h('span', {class: 'pill ' + (status.running ? 'ok' : 'bad')}, status.running ? 'Running' : 'Stopped')),
      status.error ? h('div', {class: 'pill bad', style: {marginTop: '10px'}}, status.error) : null,
      h('div', {class: 'row wrap', style: {marginTop: '14px'}},
        h('label', {class: 'row small'}, h('label', {class: 'switch'}, h('input', {type: 'checkbox', checked: settings.enabled, onchange: async e => { await api('mcp:settings', {enabled: e.target.checked}); await refreshInfo(); go('connectors', {tab: 'server'}); }}), h('span')), 'Enabled'),
        h('label', {class: 'row small'}, h('label', {class: 'switch'}, h('input', {type: 'checkbox', checked: settings.exposeConnectors, onchange: async e => { await api('mcp:settings', {exposeConnectors: e.target.checked}); await refreshInfo(); }}), h('span')), 'Share connector tools'),
        h('span', {class: 'row small'}, 'Port', port, h('button', {class: 'btn sm', onclick: async () => { await api('mcp:settings', {port: Number(port.value)}); await refreshInfo(); go('connectors', {tab: 'server'}); }}, 'Apply')),
        h('button', {class: 'btn sm', onclick: async () => { if (window.confirm('Rotate the token? Apps using the old token must be updated.')) { await api('mcp:rotate-token'); go('connectors', {tab: 'server'}); } }}, '⟳ Rotate token')),
      status.clients.length ? h('div', {class: 'small muted', style: {marginTop: '12px'}}, 'Connected apps: ', status.clients.map(c => h('span', {class: 'pill brand', style: {marginRight: '6px'}}, `${c.name}${c.version ? " " + c.version : ""}`))) : null),
    h('div', {class: 'grid cols-2'},
      block('Claude Desktop', 'One click adds Aadhi to claude_desktop_config.json. Restart Claude Desktop afterwards.', configs.claudeDesktop,
        h('button', {class: 'btn sm primary', onclick: async () => { try { const r = await api('mcp:write-claude-config'); toast('Added to ' + r.file, 'ok'); } catch (e) { fail(e); } }}, 'Add to Claude Desktop')),
      block('Claude Code', 'Run in a terminal.', configs.claudeCode),
      block('Cursor / Windsurf', 'Add to ~/.cursor/mcp.json (or your editor\'s MCP settings).', configs.cursor),
      block('VS Code (Copilot agent mode)', 'Add to .vscode/mcp.json or your user settings.', configs.vscode),
      h('div', {class: 'card stack'}, h('b', {}, 'ChatGPT'), h('p', {class: 'muted small', style: {margin: 0}}, configs.chatgpt),
        h('div', {class: 'row'}, h('span', {class: 'faint small'}, 'Endpoint'), h('span', {class: 'mono small'}, configs.url), copy(configs.url))),
      h('div', {class: 'card stack'}, h('b', {}, 'Access token'), h('p', {class: 'muted small', style: {margin: 0}}, 'Send as "Authorization: Bearer <token>". Keep it private.'),
        h('div', {class: 'row'}, h('span', {class: 'mono small'}, configs.token.slice(0, 6) + '••••••••••'), copy(configs.token)))));
}

async function renderTools(body) {
  const tools = await api('tools:list');
  const groups = {};
  tools.forEach(t => (groups[t.source === 'aadhi' ? t.name.split('_')[0] : 'connectors'] ||= []).push(t));
  const label = {files: 'Files', terminal: 'Terminal', web: 'Web', browser: 'AI Browser', aadhi: 'Aadhi workspace', connectors: 'Connector tools'};
  for (const [group, list] of Object.entries(groups)) {
    body.append(h('h3', {}, label[group] || group), h('div', {class: 'card', style: {padding: 0, marginBottom: '14px'}}, h('table', {class: 'table'}, h('tbody', {}, list.map(t => h('tr', {},
      h('td', {class: 'mono', style: {width: '260px'}}, t.name), h('td', {class: 'small'}, t.description), h('td', {}, h('span', {class: 'pill ' + (t.risk === 'read' ? 'ok' : t.risk === 'external' ? 'bad' : 'warn')}, t.risk))))))));
  }
}

// ---------- Settings ----------
async function viewSettings(main, options) {
  const tab = options.tab || 'models';
  const body = h('div', {style: {maxWidth: '760px'}});
  main.append(h('div', {class: 'page'},
    h('div', {class: 'page-head'}, h('div', {}, h('h1', {}, 'Settings'), h('p', {}, `Aadhi Desktop ${state.info.version}`))),
    h('div', {class: 'tabs-inline'}, [['models', 'AI models'], ['workspace', 'Workspace'], ['security', 'Privacy & security'], ['terminal', 'Terminal'], ['appearance', 'Appearance'], ['about', 'About']].map(([id, label]) =>
      h('button', {class: tab === id ? 'active' : '', onclick: () => go('settings', {tab: id})}, label))),
    body));
  const s = state.settings;
  const save = async (values, msg = 'Saved') => { state.settings = await api('settings:patch', values); await refreshInfo(); toast(msg, 'ok'); };

  if (tab === 'models') {
    const m = s.model;
    const provider = h('select', {class: 'field'}, [['auto', 'Automatic: use the best model I have for each question'], ['aadhi', 'Aadhi Cloud (free, included with your workspace)'], ['anthropic', 'Anthropic Claude'], ['openai', 'OpenAI'], ['deepseek', 'DeepSeek'], ['compatible', 'OpenAI-compatible (OpenRouter, Groq, Azure, LM Studio…)'], ['ollama', 'Ollama (local, private, free)']].map(([v, l]) => h('option', {value: v, selected: m.provider === v}, l)));
    const routing = h('select', {class: 'field'}, [['smart', 'Smart: fast model for quick questions, strongest for code and analysis'], ['fast', 'Fastest answers'], ['quality', 'Highest quality every time']].map(([v, l]) => h('option', {value: v, selected: (m.routing || 'smart') === v}, l)));
    const f = (name, value, placeholder) => h('input', {class: 'field', name, value: value || '', placeholder});
    const keyField = (secret, saved) => h('input', {class: 'field', type: 'password', 'data-secret': secret, placeholder: saved ? '•••••••• saved (enter to replace)' : 'Paste API key'});
    const fields = {anthropicModel: f('anthropicModel', m.anthropicModel, 'claude-opus-5-5'), anthropicFastModel: f('anthropicFastModel', m.anthropicFastModel, 'claude-haiku-5-5'),
      openaiModel: f('openaiModel', m.openaiModel, 'gpt-6.3-astra'), openaiFastModel: f('openaiFastModel', m.openaiFastModel, 'gpt-6-luna'), openaiBaseUrl: f('openaiBaseUrl', m.openaiBaseUrl),
      deepseekModel: f('deepseekModel', m.deepseekModel, 'deepseek-v4-pro'), deepseekFastModel: f('deepseekFastModel', m.deepseekFastModel, 'deepseek-flash'), deepseekBaseUrl: f('deepseekBaseUrl', m.deepseekBaseUrl, 'https://api.deepseek.com'),
      compatibleBaseUrl: f('compatibleBaseUrl', m.compatibleBaseUrl, 'https://openrouter.ai/api/v1'), compatibleModel: f('compatibleModel', m.compatibleModel), ollamaUrl: f('ollamaUrl', m.ollamaUrl), ollamaModel: f('ollamaModel', m.ollamaModel)};
    const keys = [keyField('anthropic.key', s.secrets.anthropic), keyField('openai.key', s.secrets.openai), keyField('deepseek.key', s.secrets.deepseek), keyField('compatible.key', s.secrets.compatible)];
    const result = h('span', {class: 'small'});
    const ollamaList = h('div', {class: 'faint small'});
    api('model:ollama-models').then(list => { ollamaList.textContent = list ? `Ollama is running. Models: ${list.join(', ') || 'none pulled yet (run: ollama pull llama3.1)'}` : 'Ollama is not running on this computer.'; });
    const pair = (a, b) => h('div', {class: 'grid cols-2', style: {gap: '10px'}}, h('div', {}, a[0], a[1]), h('div', {}, b[0], b[1]));
    const lbl = t => h('label', {class: 'lbl'}, t);
    const card = (title, note, ...children) => h('div', {class: 'card', style: {marginTop: '14px'}}, h('div', {class: 'row'}, h('h3', {style: {margin: 0}}, title), h('span', {class: 'spacer'}), note), ...children);
    const savedPill = on => h('span', {class: 'pill ' + (on ? 'ok' : '')}, on ? 'Key saved' : 'Not set up');
    body.append(
      h('div', {class: 'card'}, h('h3', {style: {marginTop: 0}}, 'Which model answers'), provider, lbl('Speed or quality'), routing,
        h('p', {class: 'faint small'}, 'Aadhi Cloud is free with your workspace. Add your own Claude, OpenAI or DeepSeek key for faster, stronger answers and for tools (files, browser, agents, connectors). In Automatic mode each answer shows which model was used and why.')),
      card('Anthropic Claude', savedPill(s.secrets.anthropic), lbl('API key (console.anthropic.com)'), keys[0], pair([lbl('Strongest model'), fields.anthropicModel], [lbl('Fast model'), fields.anthropicFastModel]),
        h('p', {class: 'faint small'}, 'claude-opus-5-5 for code and deep analysis, claude-sonnet-5-5 for writing, claude-haiku-5-5 for quick answers.')),
      card('OpenAI', savedPill(s.secrets.openai), lbl('API key (platform.openai.com)'), keys[1], pair([lbl('Strongest model'), fields.openaiModel], [lbl('Fast model'), fields.openaiFastModel]), lbl('Base URL'), fields.openaiBaseUrl),
      card('DeepSeek', savedPill(s.secrets.deepseek), lbl('API key (platform.deepseek.com)'), keys[2], pair([lbl('Strongest model'), fields.deepseekModel], [lbl('Fast model'), fields.deepseekFastModel]), lbl('Base URL'), fields.deepseekBaseUrl),
      card('OpenAI-compatible endpoint', savedPill(s.secrets.compatible), lbl('Base URL'), fields.compatibleBaseUrl, lbl('Model'), fields.compatibleModel, lbl('API key'), keys[3]),
      card('Ollama (local)', null, lbl('Address'), fields.ollamaUrl, lbl('Model'), fields.ollamaModel, ollamaList),
      h('div', {class: 'row', style: {marginTop: '16px'}},
        h('button', {class: 'btn primary', onclick: async () => {
          for (const k of keys) if (k.value.trim()) await api('secret:set', k.dataset.secret, k.value.trim());
          await save({model: {provider: provider.value, routing: routing.value, ...Object.fromEntries(Object.entries(fields).map(([k, el]) => [k, el.value.trim()]))}});
          go('settings', {tab: 'models'});
        }}, 'Save'),
        h('button', {class: 'btn', onclick: async () => {
          result.textContent = 'Testing…';
          try { const r = await api('model:test'); result.replaceChildren(h('span', {class: 'pill ok'}, `✓ ${state.info.model.label} replied in ${r.ms} ms`)); } catch (e) { result.replaceChildren(h('span', {class: 'pill bad', style: {whiteSpace: 'normal'}}, String(e.message).replace(/^.*?Error: /, ''))); }
        }}, 'Test current model'), result,
        h('span', {class: 'spacer'}),
        h('button', {class: 'btn sm danger', onclick: async () => { if (!window.confirm('Remove all saved model API keys?')) return; for (const k of keys) await api('secret:set', k.dataset.secret, ''); await refreshInfo(); go('settings', {tab: 'models'}); }}, 'Remove keys')));
  }

  if (tab === 'workspace') {
    const st = await api('workspace:status');
    const url = h('input', {class: 'field', value: st.url || 'https://aadhi.online'});
    const card = h('div', {class: 'card'});
    body.append(card);
    add(card, h('div', {class: 'row'}, h('h3', {style: {margin: 0}}, 'Aadhi workspace'), h('span', {class: 'spacer'}),
      h('span', {class: 'pill ' + (st.health.ok ? 'ok' : 'bad')}, st.health.ok ? `Reachable · ${st.health.latency} ms` : 'Unreachable')),
    h('p', {class: 'muted small'}, 'Connect Aadhi Desktop to your Aadhi server to run ERP, CRM, app factory and deployment agents with plan review.'),
    h('label', {class: 'lbl'}, 'Server address'), url,
    !st.health.ok ? h('p', {class: 'faint small'}, st.health.error || '', ' For a local preview server use http://127.0.0.1:18080.') : null);
    if (st.signedIn) {
      const notice = accessNotice();
      if (notice) body.prepend(notice);
      add(card, h('div', {class: 'row', style: {marginTop: '14px'}}, h('span', {class: 'dot ok'}), h('b', {}, st.email)),
        st.emailVerified === false ? h('div', {class: 'card', style: {marginTop: '12px', borderColor: 'var(--warn, #f59e0b)'}},
          h('b', {}, 'Verify your email'), h('p', {class: 'muted small', style: {margin: '4px 0 10px'}}, (st.confirmEmailBy ? `You can start now. Open the link we sent you by ${dayOf(st.confirmEmailBy)} to keep access.` : 'Open the link we sent you to keep access to chat, uploads and agent tasks.')),
          h('div', {class: 'row'}, h('button', {class: 'btn sm', onclick: async () => { try { await api('workspace:resend-verification'); toast('Verification email sent', 'ok'); } catch (e) { fail(e); } }}, 'Resend email'),
            h('button', {class: 'btn sm ghost', onclick: async () => { await refreshInfo(); go('settings', {tab: 'workspace'}); }}, 'I have verified'))) : null,
        st.tenants.length ? [h('label', {class: 'lbl'}, 'Organization'), h('select', {class: 'field', onchange: async e => { await api('workspace:set-tenant', e.target.value); await refreshInfo(); toast('Organization switched', 'ok'); }},
          st.tenants.map(t => h('option', {value: t.id, selected: t.id === st.tenantId}, `${t.name} (${t.role})`)))] : null,
        h('div', {class: 'row', style: {marginTop: '14px'}}, h('button', {class: 'btn', onclick: () => api('workspace:open-web', '/app')}, '↗ Open web workspace'),
          h('button', {class: 'btn danger', onclick: async () => { await api('workspace:logout'); await refreshInfo(); go('settings', {tab: 'workspace'}); }}, 'Sign out')));
    } else {
      const register = options.mode ? options.mode === 'register' : !st.email;
      const email = h('input', {class: 'field', type: 'email', placeholder: 'you@company.com', value: st.email || ''});
      const password = h('input', {class: 'field', type: 'password'});
      const org = h('input', {class: 'field', placeholder: 'Optional'});
      const remember = h('input', {type: 'checkbox', checked: state.info.encryption});
      const terms = h('input', {type: 'checkbox', name: 'terms'});
      const termsLink = (path, label) => h('a', {href: 'https://aadhi.io' + path, onclick: e => { e.preventDefault(); e.stopPropagation(); api('workspace:open-web', path).catch(fail); }}, label);
      const submit = async () => {
        if (register && !terms.checked) return toast('Accept the terms and privacy policy to create an account.', 'bad');
        try {
          await api(register ? 'workspace:register' : 'workspace:login', {email: email.value.trim(), password: password.value, tenantName: org.value.trim() || 'My organization', url: url.value.trim().replace(/\/+$/, ''), remember: remember.checked, acceptTerms: register || undefined});
          await refreshInfo(); toast(register ? 'Account created' : 'Signed in', 'ok'); go('settings', {tab: 'workspace'});
        } catch (e) { fail(e); }
      };
      add(card, h('div', {class: 'tabs-inline', style: {margin: '16px 0 0'}},
        h('button', {class: register ? 'active' : '', onclick: () => openAccount('register')}, 'Create free account'), h('button', {class: register ? '' : 'active', onclick: () => openAccount('login')}, 'Sign in')),
      register ? h('p', {class: 'muted small'}, `Free for ${TRIAL_DAYS} days, no card needed. Agents, tasks and approvals are included. After that they need a plan; browsing stays free.`) : '',
      h('label', {class: 'lbl'}, 'Email'), email, h('label', {class: 'lbl'}, register ? 'Choose a password (at least 12 characters)' : 'Password'), password,
      ...(register ? [h('label', {class: 'lbl'}, 'Organization name'), org,
        h('label', {class: 'row small muted', style: {marginTop: '10px', gap: '8px'}}, terms, h('span', {}, 'I agree to the ', termsLink('/terms', 'terms'), ', ', termsLink('/privacy', 'privacy policy'), ' and ', termsLink('/data-policy', 'data policy'), ', including the trial and reset rules.'))] : []),
      state.info.encryption ? h('label', {class: 'row small muted', style: {marginTop: '10px', gap: '8px'}}, remember, 'Stay signed in (kept encrypted by your operating system)') : '',
      h('div', {class: 'row', style: {marginTop: '14px'}}, h('button', {class: 'btn primary', onclick: submit}, register ? 'Create account' : 'Sign in')));
      password.addEventListener('keydown', e => { if (e.key === 'Enter') submit(); });
    }
  }

  if (tab === 'security') {
    const bs = await api('browser:state');
    const safeOn = bs.safe?.safeMode !== false;
    const switchMode = async () => {
      if (!safeOn) { await api('browser:safe-mode', {explicit: false}); toast('Safe Browsing is on', 'ok'); return go('settings', {tab: 'security'}); }
      const dob = h('input', {class: 'field', type: 'date', max: new Date().toISOString().slice(0, 10)});
      const ok = h('input', {type: 'checkbox'});
      const err = h('div', {class: 'pill bad', hidden: true, style: {whiteSpace: 'normal'}});
      const m = overlay(h('div', {class: 'stack'}, h('h2', {}, 'Switch to Explicit mode?'),
        h('p', {class: 'muted', style: {margin: 0}}, 'Explicit mode turns off adult-content filtering and safe search in the Aadhi Browser. It is only for adults aged 18 or older.'),
        h('label', {class: 'lbl'}, 'Your date of birth'), dob,
        h('label', {class: 'row small', style: {gap: '8px'}}, ok, 'I confirm I am 18 or older and I am responsible for what I view.'), err,
        h('div', {class: 'row'}, h('span', {class: 'spacer'}), h('button', {class: 'btn ghost', onclick: () => m.close()}, 'Keep Safe Browsing'),
          h('button', {class: 'btn primary', onclick: async () => {
            try { await api('browser:safe-mode', {explicit: true, birthDate: dob.value, confirm: ok.checked}); m.close(); toast('Explicit mode is on', 'ok'); go('settings', {tab: 'security'}); }
            catch (e) { err.hidden = false; err.textContent = String(e.message || e).replace(/^.*?Error: /, ''); }
          }}, 'Switch to Explicit mode'))));
    };
    body.append(h('div', {class: 'card stack', style: {marginBottom: '14px'}},
      h('div', {class: 'row'}, h('span', {style: {fontSize: '26px'}}, safeOn ? '🛡️' : '🔞'), h('div', {}, h('h3', {style: {margin: 0}}, safeOn ? 'Safe Browsing is on' : 'Explicit mode is on'),
        h('div', {class: 'faint small'}, safeOn ? `Adult sites are blocked and search engines use strict safe search${bs.safe?.dnsFilter ? ', with DNS filtering by CleanBrowsing' : ''}.` : `Adult content is allowed. Confirmed 18+ on ${new Date(bs.safe?.explicitConfirmedAt || Date.now()).toLocaleDateString()}.`)),
        h('span', {class: 'spacer'}), h('button', {class: 'btn' + (safeOn ? '' : ' primary'), onclick: switchMode}, safeOn ? 'Switch to Explicit mode (18+)' : 'Turn Safe Browsing back on'))));
    body.append(h('div', {class: 'card stack'},
      h('label', {class: 'row'}, h('label', {class: 'switch'}, h('input', {type: 'checkbox', checked: s.autoApproveReadOnly, onchange: e => save({autoApproveReadOnly: e.target.checked})}), h('span')),
        h('div', {}, h('b', {}, 'Run read-only tools without asking'), h('div', {class: 'faint small'}, 'Reading files, web search and reading pages run automatically. Anything that writes, runs commands or acts externally always asks.'))),
      h('label', {class: 'row'}, h('label', {class: 'switch'}, h('input', {type: 'checkbox', checked: s.browser.blockTrackers, onchange: e => save({browser: {blockTrackers: e.target.checked}})}), h('span')),
        h('div', {}, h('b', {}, 'Block trackers and ads in the AI browser'))),
      h('div', {}, h('label', {class: 'lbl'}, 'Search engine'), h('select', {class: 'field', style: {maxWidth: '420px'}, onchange: e => save({browser: {searchEngine: e.target.value}})},
        [['aadhi', 'Aadhi Search (AI answer with sources)'], ['https://duckduckgo.com/?q=', 'DuckDuckGo'], ['https://www.google.com/search?q=', 'Google'], ['https://www.bing.com/search?q=', 'Bing']].map(([v, l]) => h('option', {value: v, selected: (s.browser.searchEngine || 'aadhi') === v}, l)))),
      h('div', {class: 'faint small'}, state.info.encryption ? '🔐 API keys and tokens are encrypted with your operating system account.' : '⚠️ OS encryption is unavailable; secrets are stored obfuscated in your profile.'),
      h('div', {class: 'row wrap'}, h('button', {class: 'btn', onclick: async () => { const f = await api('app:export-logs'); if (f) toast('Diagnostics saved: ' + f, 'ok'); }}, 'Export diagnostics'),
        h('button', {class: 'btn', onclick: async () => { if (window.confirm('Delete all chat history?')) { await api('app:clear-history'); toast('Chat history cleared', 'ok'); } }}, 'Clear chat history'),
        h('button', {class: 'btn', onclick: async () => { await api('browser:command', {name: 'clear-data'}); toast('Browsing data cleared', 'ok'); }}, 'Clear browsing data'))));
  }

  if (tab === 'terminal') {
    const allow = h('textarea', {class: 'field mono', rows: 6}, s.terminal.allow.join(', '));
    body.append(h('div', {class: 'card'}, h('h3', {style: {marginTop: 0}}, 'Allowed programs'), h('p', {class: 'muted small'}, 'The terminal and the AI can only start these programs, inside shared folders, one command at a time.'), allow,
      h('div', {style: {marginTop: '12px'}}, h('button', {class: 'btn primary', onclick: () => save({terminal: {allow: allow.value.split(/[\s,]+/).map(x => x.trim()).filter(Boolean)}})}, 'Save'))));
  }

  if (tab === 'appearance') {
    body.append(h('div', {class: 'card'}, h('h3', {style: {marginTop: 0}}, 'Theme'), h('div', {class: 'tabs-inline'}, ['dark', 'light', 'system'].map(t => h('button', {class: s.theme === t ? 'active' : '', onclick: async () => { await save({theme: t}, 'Theme updated'); go('settings', {tab: 'appearance'}); }}, t[0].toUpperCase() + t.slice(1))))));
  }

  if (tab === 'about') {
    body.append(h('div', {class: 'card stack'}, h('img', {src: 'assets/aadhi-wordmark.png', alt: 'Aadhi', style: {height: '48px', alignSelf: 'flex-start'}}),
      h('div', {}, `Aadhi Desktop ${state.info.version} · Electron ${state.info.electron} · ${state.info.platform}`),
      h('div', {class: 'faint small'}, 'Profile: ' + state.info.userData),
      h('div', {class: 'faint small'}, 'Deep links: aadhi://chat?q=…, aadhi://open?url=…, aadhi://browser, aadhi://agents'),
      h('div', {class: 'faint small'}, 'Shortcuts: Ctrl+K command palette, Ctrl+N new chat, Ctrl+T new browser tab, Ctrl+1…9 switch sections.')));
  }
}

// ---------- command palette ----------
function openPalette() {
  const input = h('input', {placeholder: 'Type a command, page or question…'});
  const results = h('div', {class: 'results'});
  let selected = 0;
  const commands = [
    ...NAV.filter(n => n.id).map(n => ({icon: n.icon, label: 'Go to ' + n.label, run: () => go(n.id)})),
    {icon: '✦', label: 'New chat', run: () => go('chat', {newChat: true})},
    {icon: '◎', label: 'New browser tab', run: () => { go('browser'); api('browser:command', {name: 'new'}); }},
    {icon: '▤', label: 'Share a folder', run: addFolder},
    {icon: '⚡', label: 'Add a connector', run: () => go('connectors', {tab: 'catalogue'})},
    {icon: '🔗', label: 'Use Aadhi in Claude / ChatGPT / Cursor', run: () => go('connectors', {tab: 'server'})},
    {icon: '🔑', label: 'Set up AI models', run: () => go('settings', {tab: 'models'})},
    {icon: '☁', label: 'Sign in to Aadhi workspace', run: () => go('settings', {tab: 'workspace'})},
    {icon: '◐', label: 'Toggle light / dark theme', run: async () => { await api('settings:patch', {theme: state.settings.theme === 'light' ? 'dark' : 'light'}); await refreshInfo(); }},
  ];
  const render = () => {
    const q = input.value.trim().toLowerCase();
    const list = commands.filter(c => !q || c.label.toLowerCase().includes(q));
    if (q) {
      list.push({icon: '✦', label: `Ask Aadhi: "${input.value.trim()}"`, run: () => go('chat', {newChat: true, prompt: input.value.trim(), send: true})});
      list.push({icon: '◎', label: `Search the web: "${input.value.trim()}"`, run: () => { go('browser'); api('browser:open', {url: input.value.trim(), newTab: true}); }});
    }
    selected = Math.min(selected, list.length - 1);
    results.replaceChildren(...list.map((c, i) => h('div', {class: 'res' + (i === selected ? ' sel' : ''), onclick: () => { modal.close(); c.run(); }}, h('span', {style: {width: '20px', textAlign: 'center'}}, c.icon), c.label)));
    return list;
  };
  input.addEventListener('input', () => { selected = 0; render(); });
  input.addEventListener('keydown', e => {
    const list = render();
    if (e.key === 'ArrowDown') { selected = Math.min(list.length - 1, selected + 1); render(); e.preventDefault(); }
    if (e.key === 'ArrowUp') { selected = Math.max(0, selected - 1); render(); e.preventDefault(); }
    if (e.key === 'Enter' && list[selected]) { modal.close(); list[selected].run(); }
  });
  const modal = overlay(h('div', {}, input, results), {className: 'modal palette'});
  render();
  setTimeout(() => input.focus(), 20);
}

function openLink(url) {
  if (/^https?:/.test(url)) { go('browser'); api('browser:open', {url, newTab: true}).catch(fail); }
}

const VIEWS = {home: viewHome, chat: viewChat, browser: viewBrowser, agents: viewAgents, tasks: viewTasks, files: viewFiles, code: viewCode, terminal: viewTerminal, connectors: viewConnectors, settings: viewSettings};

// ---------- boot ----------
async function boot() {
  await refreshInfo();
  state.connectors = await api('connectors:state');
  renderNav();
  $('#palette-open').addEventListener('click', openPalette);
  document.addEventListener('keydown', e => {
    if (!(e.ctrlKey || e.metaKey)) return;
    if (e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); }
    if (e.key.toLowerCase() === 'n') { e.preventDefault(); go('chat', {newChat: true}); }
    if (e.key.toLowerCase() === 't' && state.view === 'browser') { e.preventDefault(); api('browser:command', {name: 'new'}); }
    const n = Number(e.key);
    if (n >= 1 && n <= 9) { const items = NAV.filter(x => x.id); if (items[n - 1]) { e.preventDefault(); go(items[n - 1].id); } }
  });
  window.aadhi.on('app:event', event => {
    if (event.type === 'toast') toast(event.text, 'ok');
    if (event.type === 'settings') go('settings');
    if (event.type === 'account') refreshInfo().catch(() => {});
    if (event.type === 'navigate') {
      if (event.view === 'browser' && state.view === 'browser') return;
      go(event.view, {newChat: event.newChat, prompt: event.prompt});
    }
  });
  window.aadhi.on('chat:event', e => { if (e.type === 'done' || e.type === 'error') state.streaming.delete(e.conversationId); });
  window.aadhi.on('connectors:state', list => { state.connectors = list; renderNav(); });
  setInterval(() => refreshInfo().catch(() => {}), 30000);
  go('browser');
}
boot();
