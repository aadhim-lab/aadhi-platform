'use strict';
// Aadhi AI chat and Aadhi Search. Plain DOM, no innerHTML for model or web content.
(() => {
const $ = id => document.getElementById(id);
const el = (tag, attrs = {}, ...kids) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'class') node.className = v; else if (k === 'text') node.textContent = v;
    else if (k.startsWith('on')) node.addEventListener(k.slice(2), v); else node.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined) node.append(kid);
  return node;
};
const SEARCH = location.pathname === '/search';
const root = document.documentElement;
const THEME_KEY = 'aadhi-workspace-theme';
const STORE_KEY = 'aadhi-chat-conversations';
const PREFS_KEY = 'aadhi-chat-prefs';
const state = {token: null, tenant: null, conversations: [], current: null, attachments: [], controller: null, status: null};

// ------------------------------------------------------------------ theme --
function applyTheme(v) { root.dataset.theme = v; }
let savedTheme = null; try { savedTheme = localStorage.getItem(THEME_KEY); } catch {}
applyTheme(savedTheme === 'dark' || savedTheme === 'light' ? savedTheme : (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
$('theme').addEventListener('click', () => { const v = root.dataset.theme === 'dark' ? 'light' : 'dark'; applyTheme(v); try { localStorage.setItem(THEME_KEY, v); } catch {} });
$('open-side').addEventListener('click', () => $('app').classList.add('side-open'));
$('close-side').addEventListener('click', () => $('app').classList.remove('side-open'));

const prefs = (() => { try { return JSON.parse(localStorage.getItem(PREFS_KEY) || '{}'); } catch { return {}; } })();
const savePrefs = () => { try { localStorage.setItem(PREFS_KEY, JSON.stringify(prefs)); } catch {} };

// -------------------------------------------------------------------- api --
async function api(path, {method = 'GET', body, signal} = {}) {
  const headers = {Accept: 'application/json'};
  if (state.token) headers.Authorization = 'Bearer ' + state.token;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const r = await fetch('/api/' + path, {method, headers, body: body === undefined ? undefined : JSON.stringify(body), signal, cache: 'no-store'});
  if (r.status === 401 && state.token) { signOut(true); throw new Error('Your session ended. Sign in again to continue — your chat is kept.'); }
  if (!r.ok) {
    const data = await r.json().catch(() => null);
    const detail = typeof data?.detail === 'string' ? data.detail : `Request failed (${r.status})`;
    const error = new Error(detail); error.status = r.status; throw error;
  }
  return r;
}
const tpath = suffix => 'tenants/' + encodeURIComponent(state.tenant) + suffix;

// ------------------------------------------------------------------- auth --
function signOut(expired) {
  state.token = null;
  try { sessionStorage.removeItem('aadhi-chat-token'); } catch {}
  $('signin').hidden = false; $('thread').hidden = true; $('composer').hidden = true; $('sign-out').hidden = true;
  if (expired) $('signin-error').textContent = 'Your session ended. Sign in again to continue — your chats are kept on this device.';
}
$('sign-out').addEventListener('click', async () => { try { await api('logout', {method: 'POST'}); } catch {} signOut(false); });
$('signin-form').addEventListener('submit', async e => {
  e.preventDefault(); $('signin-error').textContent = '';
  try {
    const r = await api('login', {method: 'POST', body: {email: $('email').value, password: $('password').value}});
    const data = await r.json();
    state.token = data.access_token;
    try { sessionStorage.setItem('aadhi-chat-token', state.token); } catch {}
    $('password').value = '';
    await start();
  } catch (err) { $('signin-error').textContent = err.status === 401 ? 'Email or password is incorrect.' : err.message; }
});

async function start() {
  const me = await (await api('me')).json();
  const tenants = me.tenants || [];
  if (!tenants.length) throw new Error('Your account has no organization yet. Create one in the workspace.');
  const select = $('tenant'); select.replaceChildren(...tenants.map(t => el('option', {value: t.id, text: t.name})));
  select.hidden = tenants.length < 2;
  state.tenant = tenants.some(t => t.id === prefs.tenant) ? prefs.tenant : tenants[0].id; select.value = state.tenant;
  select.onchange = () => { state.tenant = select.value; prefs.tenant = state.tenant; savePrefs(); loadStatus(); };
  $('signin').hidden = true; $('thread').hidden = false; $('composer').hidden = false; $('sign-out').hidden = false;
  await loadStatus();
  const q = new URLSearchParams(location.search).get('q');
  if (q) { $('prompt').value = q; send(); }
}

async function loadStatus() {
  const model = $('model'); model.replaceChildren(el('option', {text: 'Loading…'}));
  try {
    const s = state.status = await (await api(tpath('/assistant'))).json();
    if (!s.enabled) { model.replaceChildren(el('option', {text: 'AI disabled'})); $('model-hint').textContent = 'The administrator has turned the AI assistant off.'; return; }
    const modes = s.modes || [{id: 'auto', label: 'Auto'}];
    model.replaceChildren(...modes.map(m => el('option', {value: m.id, text: m.label, title: m.description})));
    model.value = modes.some(m => m.id === prefs.model) ? prefs.model : (modes.some(m => m.id === s.default_model) ? s.default_model : 'auto');
    hint();
  } catch (err) { model.replaceChildren(el('option', {text: 'Unavailable'})); $('model-hint').textContent = err.message; }
}
function hint() {
  const m = (state.status?.modes || []).find(x => x.id === $('model').value);
  $('model-hint').textContent = m?.description || '';
  $('deep').closest('label').hidden = $('model').value !== 'aadhi';
}
$('model').addEventListener('change', () => { prefs.model = $('model').value; savePrefs(); hint(); });
$('web').value = prefs.web || 'auto';
$('web').addEventListener('change', () => { prefs.web = $('web').value; savePrefs(); });

// ---------------------------------------------------------- conversations --
function loadConversations() { try { state.conversations = JSON.parse(localStorage.getItem(STORE_KEY) || '[]'); } catch { state.conversations = []; } }
function saveConversations() {
  state.conversations.sort((a, b) => b.updated - a.updated);
  state.conversations = state.conversations.slice(0, 100);
  try { localStorage.setItem(STORE_KEY, JSON.stringify(state.conversations)); }
  catch { state.conversations = state.conversations.slice(0, 30); try { localStorage.setItem(STORE_KEY, JSON.stringify(state.conversations)); } catch {} }
  renderHistory();
}
function renderHistory() {
  const filter = $('filter').value.trim().toLowerCase();
  const now = Date.now(), day = 86400000, groups = {Today: [], 'Previous 7 days': [], Older: []};
  for (const c of state.conversations) {
    if (filter && !c.title.toLowerCase().includes(filter)) continue;
    (now - c.updated < day ? groups.Today : now - c.updated < 7 * day ? groups['Previous 7 days'] : groups.Older).push(c);
  }
  const nodes = [];
  for (const [name, list] of Object.entries(groups)) {
    if (!list.length) continue;
    nodes.push(el('div', {class: 'group', text: name}));
    for (const c of list) {
      const del = el('button', {class: 'del', type: 'button', 'aria-label': 'Delete chat', text: '✕', onclick: e => {
        e.stopPropagation(); state.conversations = state.conversations.filter(x => x.id !== c.id);
        if (state.current?.id === c.id) newChat(); saveConversations(); }});
      nodes.push(el('button', {class: 'item', type: 'button', 'aria-current': String(state.current?.id === c.id), onclick: () => openChat(c.id)}, el('span', {text: c.title}), del));
    }
  }
  $('history').replaceChildren(...nodes);
}
$('filter').addEventListener('input', renderHistory);
function newChat() {
  if (state.controller) state.controller.abort();
  state.current = null; $('results').replaceChildren(); $('results').hidden = true; $('welcome').hidden = false;
  [...$('thread').querySelectorAll('.msg')].forEach(n => n.remove());
  renderHistory(); $('prompt').focus(); $('app').classList.remove('side-open');
}
$('new-chat').addEventListener('click', newChat);
function openChat(id) {
  const c = state.conversations.find(x => x.id === id); if (!c) return;
  newChat(); state.current = c; $('welcome').hidden = true;
  for (const m of c.messages) $('thread').append(m.role === 'user' ? userBubble(m.content, m.files) : aiBubble(m).node);
  renderHistory(); scrollDown(true);
}

// -------------------------------------------------------------- markdown --
const safeUrl = u => /^https?:\/\//i.test(u) ? u : null;
function inline(text, sources) {
  const out = [];
  const re = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\n]+\*)|(\[([^\]\n]+)\]\(([^)\s]+)\))|(\[(\d{1,2})\])|(https?:\/\/[^\s<>)\]]+)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1]) out.push(el('code', {text: m[1].slice(1, -1)}));
    else if (m[2]) out.push(el('strong', {}, ...inline(m[2].slice(2, -2), sources)));
    else if (m[3]) out.push(el('em', {}, ...inline(m[3].slice(1, -1), sources)));
    else if (m[4]) { const u = safeUrl(m[6]); out.push(u ? el('a', {href: u, target: '_blank', rel: 'noopener noreferrer', text: m[5]}) : m[5]); }
    else if (m[7]) {
      const s = (sources || []).find(x => String(x.n) === m[8]);
      out.push(s?.url ? el('a', {class: 'cite', href: s.url, target: '_blank', rel: 'noopener noreferrer', title: s.title, text: m[8]}) : el('a', {class: 'cite', title: s?.title, text: m[8]}));
    } else if (m[9]) { const u = m[9].replace(/[.,;:!?]+$/, ''); out.push(el('a', {href: u, target: '_blank', rel: 'noopener noreferrer', text: u})); re.lastIndex = m.index + u.length; }
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}
function markdown(src, sources) {
  const frag = document.createDocumentFragment();
  const lines = src.replace(/\r/g, '').split('\n');
  let i = 0;
  const para = [];
  const flush = () => { if (para.length) { frag.append(el('p', {}, ...inline(para.join(' '), sources))); para.length = 0; } };
  while (i < lines.length) {
    const line = lines[i];
    const fence = line.match(/^\s*```\s*([\w+#.-]*)/);
    if (fence) {
      flush(); const code = []; i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i++]);
      i++;
      const text = code.join('\n');
      const copy = el('button', {class: 'copy', type: 'button', text: 'Copy', onclick: () => { navigator.clipboard?.writeText(text); copy.textContent = 'Copied'; setTimeout(() => copy.textContent = 'Copy', 1200); }});
      frag.append(el('pre', {'data-lang': fence[1] || undefined}, copy, el('code', {text})));
      continue;
    }
    const h = line.match(/^(#{1,4})\s+(.*)/);
    if (h) { flush(); frag.append(el('h' + Math.min(h[1].length, 3), {}, ...inline(h[2], sources))); i++; continue; }
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      flush(); const cells = l => l.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
      const head = cells(line); i += 2; const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
      frag.append(el('table', {}, el('thead', {}, el('tr', {}, ...head.map(c => el('th', {}, ...inline(c, sources))))),
        el('tbody', {}, ...rows.map(r => el('tr', {}, ...r.map(c => el('td', {}, ...inline(c, sources))))))));
      continue;
    }
    const li = line.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)/);
    if (li) {
      flush(); const ordered = /\d/.test(li[2]); const list = el(ordered ? 'ol' : 'ul');
      while (i < lines.length) {
        const m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)/);
        if (!m) { if (lines[i].trim() && /^\s{2,}/.test(lines[i]) && list.lastChild) { list.lastChild.append(' ', ...inline(lines[i].trim(), sources)); i++; continue; } break; }
        list.append(el('li', {}, ...inline(m[3], sources))); i++;
      }
      frag.append(list); continue;
    }
    if (/^\s*>/.test(line)) { flush(); frag.append(el('blockquote', {}, ...inline(line.replace(/^\s*>\s?/, ''), sources))); i++; continue; }
    if (/^\s*(---|\*\*\*)\s*$/.test(line)) { flush(); frag.append(el('hr')); i++; continue; }
    if (!line.trim()) { flush(); i++; continue; }
    para.push(line.trim()); i++;
  }
  flush();
  return frag;
}

// ---------------------------------------------------------------- bubbles --
function userBubble(text, files) {
  return el('div', {class: 'msg user'},
    files?.length ? el('div', {class: 'files'}, ...files.map(f => el('span', {class: 'attachment', text: '📎 ' + f}))) : null,
    el('div', {class: 'body', text}));
}
const PROVIDER = {claude: 'Claude', openai: 'OpenAI', deepseek: 'DeepSeek', ollama_cloud: 'Open models', local: 'Aadhi Local', aadhi: 'Aadhi Universe'};
function aiBubble(m) {
  const badge = el('div', {class: 'badge'});
  const sourcesRow = el('div', {class: 'sources'});
  const body = el('div', {class: 'body'});
  const notes = el('div', {class: 'note'});
  const actions = el('div', {class: 'actions'});
  const node = el('div', {class: 'msg ai'}, badge, sourcesRow, body, notes, actions);
  const view = {node, m,
    setRoute() {
      const r = m.route || {}; badge.replaceChildren();
      if (!r.model && !r.task_label) return;
      badge.append(el('span', {class: 'dot'}), el('span', {text: r.blend?.length > 1 ? `Aadhi Universe · blended ${r.blend.join(' + ')}` : `${PROVIDER[r.provider] || r.provider || ''} · ${r.model || ''}`}));
      if (r.task_label) badge.append(el('span', {class: 'pill', text: r.task_label}));
      if (r.ms) badge.append(el('span', {text: (r.ms / 1000).toFixed(1) + 's'}));
      if (r.fallbacks) badge.append(el('span', {class: 'pill', title: 'Another model failed or was slow, so Aadhi switched automatically', text: 'auto-recovered'}));
    },
    setSources() {
      sourcesRow.replaceChildren(...(m.sources || []).map(s => s.url
        ? el('a', {class: 'source', href: s.url, target: '_blank', rel: 'noopener noreferrer', title: s.url}, el('b', {text: s.n}), el('span', {text: s.title}))
        : el('span', {class: 'source', title: s.title}, el('b', {text: s.n}), el('span', {text: '📎 ' + s.title}))));
      notes.textContent = (m.notes || []).join(' ');
    },
    render(final) {
      if (m.error) { body.replaceChildren(el('div', {class: 'error-box', text: m.error})); }
      else if (!m.content) body.replaceChildren(el('span', {class: 'typing', 'aria-label': 'Thinking'}, el('i'), el('i'), el('i')));
      else body.replaceChildren(markdown(m.content, m.sources));
      if (final) {
        actions.replaceChildren(
          el('button', {type: 'button', text: 'Copy', onclick: e => { navigator.clipboard?.writeText(m.content || ''); e.target.textContent = 'Copied'; }}),
          SEARCH ? null : el('button', {type: 'button', text: 'Regenerate', onclick: regenerate}));
      }
    }};
  view.setRoute(); view.setSources(); view.render(Boolean(m.content || m.error));
  return view;
}
let stickToBottom = true;
$('thread').addEventListener('scroll', () => { const t = $('thread'); stickToBottom = t.scrollHeight - t.scrollTop - t.clientHeight < 80; });
function scrollDown(force) { const t = $('thread'); if (force || stickToBottom) t.scrollTop = t.scrollHeight; }

// ------------------------------------------------------------ attachments --
function renderAttachments() {
  $('attachments').replaceChildren(...state.attachments.map(a => el('span', {class: 'attachment' + (a.status === 'uploading' ? ' busy' : a.status === 'error' ? ' bad' : ''), title: a.error || a.name},
    el('span', {text: (a.kind === 'image' ? '🖼 ' : '📄 ') + a.name + (a.status === 'uploading' ? ' · uploading…' : a.status === 'error' ? ' · ' + a.error : '')}),
    el('button', {type: 'button', 'aria-label': 'Remove ' + a.name, text: '✕', onclick: () => { state.attachments = state.attachments.filter(x => x !== a); renderAttachments(); }}))));
}
function readBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1] || '');
    reader.onerror = () => reject(new Error('Could not read the file'));
    reader.readAsDataURL(file);
  });
}
async function addFiles(files) {
  for (const file of files) {
    if (state.attachments.length >= 10) break;
    const a = {name: file.name || 'pasted-image.png', status: 'uploading', kind: /^image\//.test(file.type) ? 'image' : 'document'};
    state.attachments.push(a); renderAttachments();
    try {
      if (file.size > 15e6) throw new Error('over 15 MB');
      const data = await readBase64(file);
      const r = await (await api(tpath('/assistant/files'), {method: 'POST', body: {name: a.name, data_base64: data}})).json();
      Object.assign(a, {id: r.id, status: 'ready', kind: r.kind});
    } catch (err) { Object.assign(a, {status: 'error', error: err.message}); }
    renderAttachments();
  }
}
$('attach').addEventListener('click', () => $('file').click());
$('file').addEventListener('change', e => { addFiles([...e.target.files]); e.target.value = ''; });
const dz = $('dropzone');
dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('drag'); });
dz.addEventListener('dragleave', () => dz.classList.remove('drag'));
dz.addEventListener('drop', e => { e.preventDefault(); dz.classList.remove('drag'); addFiles([...e.dataTransfer.files]); });
$('prompt').addEventListener('paste', e => { const files = [...(e.clipboardData?.files || [])]; if (files.length) { e.preventDefault(); addFiles(files); } });

// ------------------------------------------------------------------- send --
const prompt = $('prompt');
prompt.addEventListener('input', () => { prompt.style.height = 'auto'; prompt.style.height = Math.min(prompt.scrollHeight, 220) + 'px'; });
prompt.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); $('composer').requestSubmit(); } });
$('composer').addEventListener('submit', e => { e.preventDefault(); if (state.controller) { state.controller.abort(); return; } send(); });

function setBusy(busy) { const b = $('send'); b.dataset.stop = busy ? '1' : ''; b.textContent = busy ? '■' : '↑'; b.setAttribute('aria-label', busy ? 'Stop' : 'Send'); }

async function streamAnswer(view, payload) {
  const m = view.m;
  state.controller = new AbortController(); setBusy(true);
  let frame = 0;
  const paint = () => { frame = 0; view.render(false); scrollDown(); };
  try {
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const r = await api(tpath('/assistant/stream'), {method: 'POST', body: payload, signal: state.controller.signal});
        const reader = r.body.getReader(); const decoder = new TextDecoder(); let buffer = '';
        for (;;) {
          const {value, done} = await reader.read(); if (done) break;
          buffer += decoder.decode(value, {stream: true});
          let idx;
          while ((idx = buffer.indexOf('\n\n')) >= 0) {
            const chunk = buffer.slice(0, idx); buffer = buffer.slice(idx + 2);
            const line = chunk.split('\n').find(l => l.startsWith('data:')); if (!line) continue;
            let ev; try { ev = JSON.parse(line.slice(5)); } catch { continue; }
            if (ev.type === 'sources') { m.sources = ev.sources; m.notes = ev.notes; m.route = {task_label: ev.task_label}; view.setSources(); view.setRoute(); }
            else if (ev.type === 'route') { m.route = {...m.route, ...ev}; view.setRoute(); }
            else if (ev.type === 'text') { m.content = (m.content || '') + ev.text; if (!frame) frame = requestAnimationFrame(paint); }
            else if (ev.type === 'done') { m.route = {...m.route, ...ev}; view.setRoute(); }
            else if (ev.type === 'error') throw Object.assign(new Error(ev.message), {status: ev.status});
          }
        }
        break;
      } catch (err) {
        if (err.name === 'AbortError') throw err;
        if (attempt === 0 && (err.status === 503 || err.status === 502 || err instanceof TypeError) && !m.content) { await new Promise(r => setTimeout(r, 2500)); continue; }
        throw err;
      }
    }
  } catch (err) {
    if (err.name === 'AbortError') { m.content = (m.content || '') + (m.content ? '\n\n_Stopped._' : '_Stopped._'); }
    else m.error = err.message;
  } finally {
    if (frame) cancelAnimationFrame(frame);
    state.controller = null; setBusy(false); view.render(true); scrollDown();
  }
}

function historyFor(conv, uptoIndex) {
  return conv.messages.slice(0, uptoIndex).filter(x => !x.error && x.content).map(x => ({role: x.role, content: x.content}));
}

async function send() {
  const text = prompt.value.trim();
  if (!text || state.controller || !state.tenant) return;
  if (state.attachments.some(a => a.status === 'uploading')) { $('model-hint').textContent = 'Wait for uploads to finish…'; return; }
  if (SEARCH) return search(text);
  const ready = state.attachments.filter(a => a.status === 'ready');
  prompt.value = ''; prompt.style.height = 'auto'; state.attachments = []; renderAttachments();
  $('welcome').hidden = true;
  if (!state.current) {
    state.current = {id: 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), title: text.slice(0, 60), updated: Date.now(), messages: []};
    state.conversations.unshift(state.current);
  }
  const conv = state.current;
  const user = {role: 'user', content: text, files: ready.map(a => a.name)};
  conv.messages.push(user);
  $('thread').append(userBubble(text, user.files));
  const ai = {role: 'assistant', content: ''};
  conv.messages.push(ai);
  const view = aiBubble(ai); $('thread').append(view.node); view.render(false); scrollDown(true);
  await streamAnswer(view, {prompt: text, model: $('model').value, messages: historyFor(conv, conv.messages.length - 2),
    file_ids: ready.map(a => a.id), web: $('web').value, deep: $('deep').checked});
  conv.updated = Date.now(); saveConversations();
}

async function regenerate() {
  const conv = state.current; if (!conv || state.controller) return;
  const lastUser = conv.messages.map(x => x.role).lastIndexOf('user'); if (lastUser < 0) return;
  conv.messages = conv.messages.slice(0, lastUser + 1);
  const nodes = $('thread').querySelectorAll('.msg'); nodes[nodes.length - 1]?.classList.contains('ai') && nodes[nodes.length - 1].remove();
  const ai = {role: 'assistant', content: ''}; conv.messages.push(ai);
  const view = aiBubble(ai); $('thread').append(view.node); view.render(false);
  await streamAnswer(view, {prompt: conv.messages[lastUser].content, model: $('model').value, messages: historyFor(conv, lastUser), web: $('web').value, deep: $('deep').checked});
  conv.updated = Date.now(); saveConversations();
}

// ----------------------------------------------------------------- search --
async function search(q) {
  history.replaceState(null, '', '/search?q=' + encodeURIComponent(q));
  $('welcome').hidden = true; const results = $('results'); results.hidden = false;
  const answer = {role: 'assistant', content: ''};
  const view = aiBubble(answer);
  const list = el('div', {class: 'result-list'}, el('p', {class: 'muted', text: 'Searching…'}));
  results.replaceChildren(el('div', {class: 'answer-card'}, view.node), list);
  view.render(false);
  api(tpath('/search?q=' + encodeURIComponent(q) + '&limit=10')).then(r => r.json()).then(data => {
    list.replaceChildren(...(data.results.length ? data.results.map(r => el('div', {class: 'result'},
      el('a', {class: 'title', href: r.url, target: '_blank', rel: 'noopener noreferrer', text: r.title}),
      el('div', {class: 'url', text: r.url}), r.snippet ? el('p', {text: r.snippet}) : null)) : [el('p', {class: 'muted', text: 'No results.'})]));
  }).catch(err => list.replaceChildren(el('div', {class: 'error-box', text: err.message})));
  await streamAnswer(view, {prompt: q, model: $('model').value, web: 'on'});
}

// ------------------------------------------------------------------- boot --
const SUGGESTIONS = SEARCH ? [] : [
  ['Format a document', 'Turn rough notes into a clean, structured report'],
  ['Analyse a web page', 'Paste a link and ask for the key facts'],
  ['Review my code', 'Find bugs and suggest fixes'],
  ['Plan a project', 'Break a goal into steps with risks and timeline'],
];
$('suggestions').replaceChildren(...SUGGESTIONS.map(([t, d]) => el('button', {type: 'button', onclick: () => { prompt.value = d + ': '; prompt.focus(); }}, el('b', {text: t}), el('span', {text: d}))));
if (SEARCH) {
  document.title = 'Aadhi Search';
  $('welcome-title').textContent = 'Aadhi Search';
  $('welcome-sub').textContent = 'Private web search with an AI answer and sources. Safe search is on.';
  prompt.placeholder = 'Search the web';
  $('search-link').textContent = '💬 Aadhi Chat'; $('search-link').href = '/chat';
  $('attach').hidden = true; $('web').closest('label').hidden = true;
}
if (!SEARCH && matchMedia('(max-width: 600px)').matches) prompt.placeholder = 'Message Aadhi AI';
loadConversations(); renderHistory();
// Reuse the workspace sign-in when there is one, so people sign in once for the whole app.
try { state.token = sessionStorage.getItem('aadhi-chat-token') || localStorage.getItem('aadhi-session-token') || sessionStorage.getItem('aadhi-session-token'); } catch {}
// Sessions slide on every request; keep an open but quiet tab signed in too.
let lastRenewal = Date.now();
async function renewSession() {
  if (!state.token || document.visibilityState === 'hidden' || Date.now() - lastRenewal < 5 * 60 * 1000) return;
  lastRenewal = Date.now();
  try { await api('session/refresh', {method: 'POST'}); } catch { /* a 401 signs out through api() */ }
}
setInterval(renewSession, 10 * 60 * 1000);
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') void renewSession(); });
if (state.token) start().catch(err => { signOut(false); $('signin-error').textContent = err.message; }); else signOut(false);
})();
