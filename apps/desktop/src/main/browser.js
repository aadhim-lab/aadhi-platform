'use strict';
// Aadhi AI Browser: real Chromium tabs embedded in the desktop window, with
// page reading and safe page actions for the AI assistant. Web pages run in a
// separate sandboxed session with no access to the app's IPC bridge.
const {WebContentsView, session, shell, Menu, clipboard} = require('electron');

const TRACKERS = ['doubleclick.net', 'googlesyndication.com', 'google-analytics.com', 'googletagmanager.com', 'facebook.net/tr', 'connect.facebook.net',
  'scorecardresearch.com', 'adservice.google.com', 'ads.yahoo.com', 'taboola.com', 'outbrain.com', 'criteo.com', 'hotjar.com', 'adnxs.com', 'amazon-adsystem.com'];

class AiBrowser {
  constructor({window, store, publish, onDownload, safe}) {
    this.safe = safe;
    this.window = window;
    this.store = store;
    this.publishState = publish;
    this.onDownload = onDownload || (() => {});
    this.tabs = new Map();
    this.order = [];
    this.groups = new Map();
    this.nextGroup = 0;
    this.selected = null;
    this.nextId = 0;
    this.bounds = null;
    this.visible = false;
    this.blocked = 0;
    this.session = session.fromPartition('persist:aadhi-web');
    this.session.setPermissionRequestHandler((_wc, permission, respond) => respond(['fullscreen', 'clipboard-sanitized-write'].includes(permission)));
    this.session.setPermissionCheckHandler((_wc, permission) => ['fullscreen', 'clipboard-sanitized-write'].includes(permission));
    this.session.webRequest.onBeforeSendHeaders({urls: ['*://*.youtube.com/*', '*://youtube.com/*', '*://*.youtube-nocookie.com/*', '*://youtubei.googleapis.com/*']}, (details, respond) => {
      const extra = this.safe?.headers(details);
      respond({requestHeaders: extra ? {...details.requestHeaders, ...extra} : details.requestHeaders});
    });
    this.session.webRequest.onBeforeRequest({urls: ['*://*/*']}, (details, respond) => {
      const verdict = this.safe?.check(details);
      if (verdict?.redirectURL) return respond({redirectURL: verdict.redirectURL});
      if (verdict?.cancel) {
        if (details.resourceType === 'mainFrame') {
          const tab = [...this.tabs.values()].find(t => t.view.webContents.id === details.webContentsId);
          if (tab) { tab.error = `blocked:${verdict.blocked}`; tab.loading = false; setImmediate(() => this.publish()); }
        }
        return respond({cancel: true});
      }
      const block = this.store.get('browser').blockTrackers && details.resourceType !== 'mainFrame' && TRACKERS.some(t => details.url.includes(t));
      if (block) this.blocked++;
      respond({cancel: Boolean(block)});
    });
    this.session.on('will-download', (_event, item) => this.onDownload(item));
  }

  normalize(input) {
    const value = String(input || '').trim();
    if (!value) throw new Error('Enter an address or search.');
    if (/^aadhi:/.test(value)) return value;
    const looksLikeUrl = /^[a-z]+:\/\//i.test(value) || (/^[^\s]+\.[^\s]{2,}(\/.*)?$/.test(value) && !/\s/.test(value)) || /^localhost(:\d+)?/.test(value);
    if (value.startsWith('aadhi-search://')) return value;
    if (looksLikeUrl) {
      const url = new URL(/^[a-z]+:\/\//i.test(value) ? value : 'https://' + value);
      if (!['http:', 'https:'].includes(url.protocol)) throw new Error('Only web addresses (http/https) can be opened.');
      return url.href;
    }
    const engine = this.store.get('browser').searchEngine || 'aadhi';
    if (engine === 'aadhi') return 'aadhi-search://search/?q=' + encodeURIComponent(value);
    return engine + encodeURIComponent(value);
  }

  create(url) {
    const id = ++this.nextId;
    const view = new WebContentsView({webPreferences: {session: this.session, sandbox: true, contextIsolation: true, nodeIntegration: false, spellcheck: true}});
    view.setBackgroundColor('#ffffff');
    const wc = view.webContents;
    const tab = {id, view, title: 'New tab', url: '', favicon: '', loading: false};
    this.tabs.set(id, tab);
    this.order.push(id);
    wc.setWindowOpenHandler(({url: target}) => {
      try { if (['http:', 'https:', 'aadhi-search:'].includes(new URL(target).protocol)) this.open(target, {newTab: true}); } catch {}
      return {action: 'deny'};
    });
    wc.on('will-navigate', (event, target) => {
      try {
        const protocol = new URL(target).protocol;
        if (['mailto:', 'tel:'].includes(protocol)) { event.preventDefault(); shell.openExternal(target); }
        else if (!['http:', 'https:', 'aadhi-search:'].includes(protocol)) event.preventDefault();
      } catch { event.preventDefault(); }
    });
    const update = () => {
      tab.title = wc.getTitle() || tab.title;
      tab.url = wc.getURL();
      this.publish();
    };
    wc.on('page-title-updated', update);
    wc.on('did-navigate', update);
    wc.on('did-navigate-in-page', update);
    wc.on('page-favicon-updated', (_e, icons) => { tab.favicon = icons?.[0] || ''; this.publish(); });
    wc.on('did-start-loading', () => { tab.loading = true; this.publish(); });
    wc.on('did-stop-loading', () => { tab.loading = false; update(); });
    wc.on('did-fail-load', (_e, code, description, failedUrl, isMainFrame) => {
      if (!isMainFrame || code === -3) return;
      if (tab.error?.startsWith('blocked:')) return;
      tab.error = code === -105 && this.safe?.enabled && this.safe.dohWorks ? `blocked:${(() => { try { return new URL(failedUrl).hostname; } catch { return failedUrl; } })()}` : `${description} (${failedUrl})`;
      this.publish();
    });
    wc.on('did-start-navigation', details => { if (details.isMainFrame && !details.isSameDocument && tab.error) { tab.error = ''; this.publish(); } });
    wc.on('found-in-page', (_e, result) => { if (result.finalUpdate) { tab.find = {active: result.activeMatchOrdinal, matches: result.matches}; this.publish(); } });
    wc.on('context-menu', (_e, params) => this.pageMenu(tab, params));
    wc.on('before-input-event', (event, input) => {
      if (input.type !== 'keyDown' || !(input.control || input.meta)) return;
      const key = input.key.toLowerCase();
      if (key === 't') { event.preventDefault(); this.open('aadhi:start', {newTab: true}); }
      if (key === 'w') { event.preventDefault(); this.close(id); }
      if (key === 'r') { event.preventDefault(); wc.reload(); }
      if (key === 'd') { event.preventDefault(); this.toggleBookmark(); }
      if (key === 'f') { event.preventDefault(); this.window.webContents.send('app:event', {type: 'find'}); this.window.webContents.focus(); }
      if (key === 'l') { event.preventDefault(); this.window.webContents.send('app:event', {type: 'focus-address'}); this.window.webContents.focus(); }
    });
    if (url && url !== 'aadhi:start') wc.loadURL(url).catch(() => {});
    else tab.url = 'aadhi:start';
    this.select(id);
    return tab;
  }

  current() { return this.tabs.get(this.selected); }

  select(id) {
    if (!this.tabs.has(id)) return;
    const previous = this.current();
    if (previous && previous.id !== id) this.window.contentView.removeChildView(previous.view);
    this.selected = id;
    const tab = this.current();
    this.window.contentView.addChildView(tab.view);
    this.layout();
    this.publish();
  }

  close(id = this.selected) {
    const tab = this.tabs.get(id);
    if (!tab) return;
    if (id === this.selected) this.window.contentView.removeChildView(tab.view);
    tab.view.webContents.close();
    this.tabs.delete(id);
    const index = this.order.indexOf(id);
    this.order.splice(index, 1);
    this.pruneGroups();
    if (id === this.selected) {
      this.selected = null;
      const next = this.order[Math.min(index, this.order.length - 1)];
      if (next) this.select(next); else this.create('aadhi:start');
    }
    this.publish();
  }

  async open(input, {newTab = false, focus = false} = {}) {
    const url = this.normalize(input);
    if (newTab || !this.current()) this.create(url);
    else {
      const tab = this.current();
      tab.error = '';
      if (url === 'aadhi:start') { tab.url = url; tab.title = 'New tab'; this.layout(); }
      else { tab.url = url; this.layout(); await tab.view.webContents.loadURL(url).catch(() => {}); }
    }
    if (focus) this.window.webContents.send('app:event', {type: 'navigate', view: 'browser'});
    this.publish();
    const tab = this.current();
    return {tab: tab.id, url: tab.view.webContents.getURL() || url, title: tab.view.webContents.getTitle()};
  }

  command(name, input) {
    const tab = this.current();
    const wc = tab?.view.webContents;
    const history = wc?.navigationHistory;
    switch (name) {
      case 'back': if (history?.canGoBack()) history.goBack(); break;
      case 'forward': if (history?.canGoForward()) history.goForward(); break;
      case 'reload': wc?.reload(); break;
      case 'stop': wc?.stop(); break;
      case 'zoom-in': wc?.setZoomLevel(wc.getZoomLevel() + 0.5); break;
      case 'zoom-out': wc?.setZoomLevel(wc.getZoomLevel() - 0.5); break;
      case 'zoom-reset': wc?.setZoomLevel(0); break;
      case 'devtools': wc?.toggleDevTools(); break;
      case 'external': if (/^https?:/.test(wc?.getURL() || '')) shell.openExternal(wc.getURL()); break;
      case 'find': {
        const q = typeof input === 'object' && input ? input : {text: input};
        if (q.text) wc?.findInPage(String(q.text), {forward: q.forward !== false, findNext: Boolean(q.next)});
        else { wc?.stopFindInPage('clearSelection'); if (tab) tab.find = null; this.publish(); }
        break;
      }
      case 'new': this.create('aadhi:start'); break;
      case 'close': this.close(input); break;
      case 'select': this.select(input); break;
      case 'home': return this.open(this.store.get('browser').homepage || 'aadhi:start').then(() => this.tabsState());
      case 'bookmark': this.toggleBookmark(); break;
      case 'bookmarks-bar': this.store.patch({browser: {bookmarksBar: !this.store.get('browser').bookmarksBar}}); this.publish(); break;
      case 'duplicate': { const t = this.tabs.get(input || this.selected); if (t && t.url !== 'aadhi:start') this.create(t.view.webContents.getURL()); break; }
      case 'close-others': for (const id of [...this.order]) if (id !== (input || this.selected)) this.close(id); break;
      case 'reload-tab': this.tabs.get(input)?.view.webContents.reload(); break;
      case 'print': wc?.print(); break;
      case 'move': {
        const {id, index} = input || {};
        const from = this.order.indexOf(id);
        if (from < 0) break;
        this.order.splice(from, 1);
        this.order.splice(Math.max(0, Math.min(this.order.length, index)), 0, id);
        if (input.group !== undefined) { const t = this.tabs.get(id); if (t) t.group = input.group && this.groups.has(input.group) ? input.group : null; }
        this.pruneGroups();
        this.publish();
        break;
      }
      case 'group-new': {
        const t = this.tabs.get(input || this.selected);
        if (!t) break;
        const colors = ['#8ab4f8', '#f28b82', '#fdd663', '#81c995', '#ff8bcb', '#c58af9', '#78d9ec', '#fcad70'];
        const gid = 'g' + (++this.nextGroup);
        this.groups.set(gid, {id: gid, name: '', color: colors[(this.nextGroup - 1) % colors.length], collapsed: false});
        t.group = gid;
        this.pruneGroups();
        this.publish();
        this.window.webContents.send('app:event', {type: 'group-edit', id: gid});
        break;
      }
      case 'group-add': { const t = this.tabs.get(input?.tab); if (t && this.groups.has(input.group)) { t.group = input.group; this.pruneGroups(); this.publish(); } break; }
      case 'group-remove': { const t = this.tabs.get(input || this.selected); if (t) { t.group = null; this.pruneGroups(); this.publish(); } break; }
      case 'group-update': {
        const g = this.groups.get(input?.id);
        if (g) { if (typeof input.name === 'string') g.name = input.name.slice(0, 40); if (/^#[0-9a-f]{6}$/i.test(input.color || '')) g.color = input.color; if (typeof input.collapsed === 'boolean') g.collapsed = input.collapsed; this.publish(); }
        break;
      }
      case 'group-close': for (const [id, t] of [...this.tabs]) if (t.group === input) this.close(id); break;
      case 'group-ungroup': for (const t of this.tabs.values()) if (t.group === input) t.group = null; this.pruneGroups(); this.publish(); break;
      case 'clear-data': return this.session.clearStorageData().then(() => this.session.clearCache()).then(() => ({cleared: true}));
      default: throw new Error('Unknown browser command');
    }
    return this.tabsState();
  }

  setBounds(bounds, visible) {
    this.bounds = bounds;
    this.visible = visible;
    this.layout();
  }

  layout() {
    const tab = this.current();
    if (!tab) return;
    const show = this.visible && this.bounds && tab.url !== 'aadhi:start' && !tab.error;
    tab.view.setVisible(Boolean(show));
    if (show) tab.view.setBounds({x: Math.round(this.bounds.x), y: Math.round(this.bounds.y), width: Math.max(0, Math.round(this.bounds.width)), height: Math.max(0, Math.round(this.bounds.height))});
  }

  hideAll() { this.visible = false; this.layout(); }

  pruneGroups() {
    const used = new Set([...this.tabs.values()].map(t => t.group).filter(Boolean));
    for (const id of this.groups.keys()) if (!used.has(id)) this.groups.delete(id);
    // Keep each group's tabs next to each other, in first-seen order.
    const seen = [];
    for (const id of this.order) { const g = this.tabs.get(id)?.group; if (g && !seen.includes(g)) seen.push(g); }
    const out = [];
    for (const id of this.order) {
      const g = this.tabs.get(id)?.group;
      if (!g) out.push(id);
      else if (!out.some(x => this.tabs.get(x)?.group === g)) out.push(...this.order.filter(x => this.tabs.get(x)?.group === g));
    }
    this.order = out;
  }

  bookmarks() { return Array.isArray(this.store.get('browser').bookmarks) ? this.store.get('browser').bookmarks : []; }

  toggleBookmark() {
    const tab = this.current();
    const url = tab?.view.webContents.getURL();
    if (!url || !/^https?:/.test(url)) return false;
    const list = this.bookmarks();
    const next = list.some(b => b.url === url) ? list.filter(b => b.url !== url) : [...list, {title: (tab.title || url).slice(0, 80), url}];
    this.store.patch({browser: {bookmarks: next}});
    this.publish();
    return next.some(b => b.url === url);
  }

  pageMenu(tab, params) {
    const wc = tab.view.webContents;
    const send = event => this.window.webContents.send('app:event', event);
    const items = [];
    if (params.linkURL && /^https?:/.test(params.linkURL)) items.push(
      {label: 'Open link in new tab', click: () => this.open(params.linkURL, {newTab: true})},
      {label: 'Copy link address', click: () => clipboard.writeText(params.linkURL)},
      {label: 'Ask Aadhi about this link', click: () => send({type: 'ask-ai', text: `Open and summarise this link: ${params.linkURL}`})}, {type: 'separator'});
    if (params.selectionText) items.push(
      {label: 'Copy', role: 'copy'},
      {label: `Ask Aadhi about "${params.selectionText.trim().slice(0, 24)}${params.selectionText.trim().length > 24 ? '…' : ''}"`, click: () => send({type: 'ask-ai', text: `Explain this from the page:\n\n"${params.selectionText.slice(0, 3000)}"`})},
      {label: `Search the web for "${params.selectionText.trim().slice(0, 24)}"`, click: () => this.open(params.selectionText.slice(0, 200), {newTab: true})}, {type: 'separator'});
    if (params.isEditable) items.push({role: 'undo'}, {role: 'redo'}, {type: 'separator'}, {role: 'cut'}, {role: 'copy'}, {role: 'paste'}, {role: 'selectAll'}, {type: 'separator'});
    if (params.mediaType === 'image' && params.srcURL) items.push({label: 'Open image in new tab', click: () => this.open(params.srcURL, {newTab: true})}, {label: 'Copy image address', click: () => clipboard.writeText(params.srcURL)}, {type: 'separator'});
    if (!params.linkURL && !params.selectionText && !params.isEditable) items.push(
      {label: 'Back', enabled: wc.navigationHistory.canGoBack(), click: () => wc.navigationHistory.goBack()},
      {label: 'Forward', enabled: wc.navigationHistory.canGoForward(), click: () => wc.navigationHistory.goForward()},
      {label: 'Reload', click: () => wc.reload()}, {type: 'separator'},
      {label: 'Summarise this page with Aadhi', click: () => send({type: 'ask-ai', text: 'Summarise this page in a few bullet points, then give the key takeaway.'})},
      {label: 'Print…', click: () => wc.print()}, {type: 'separator'});
    items.push({label: 'Inspect', click: () => wc.inspectElement(params.x, params.y)});
    Menu.buildFromTemplate(items).popup({window: this.window});
  }

  tabsState() {
    const settings = this.store.get('browser');
    const bookmarks = this.bookmarks();
    return {selected: this.selected, blocked: this.blocked, bookmarks, groups: [...this.groups.values()], safe: this.safe?.status() || null, bookmarksBar: settings.bookmarksBar !== false, tabs: this.order.map(id => {
      const tab = this.tabs.get(id);
      const wc = tab.view.webContents;
      return {id, title: tab.url === 'aadhi:start' ? 'New tab' : (tab.title || tab.url), url: tab.url === 'aadhi:start' ? '' : (wc.getURL() || tab.url),
        favicon: tab.favicon, loading: tab.loading, error: tab.error || '', back: wc.navigationHistory.canGoBack(), forward: wc.navigationHistory.canGoForward(),
        secure: /^(https|aadhi-search):/.test(wc.getURL() || ''), bookmarked: bookmarks.some(b => b.url === wc.getURL()), zoom: Math.round(100 * Math.pow(1.2, wc.getZoomLevel())), find: tab.find || null, group: tab.group || null};
    })};
  }

  publish() {
    this.layout();
    this.publishState(this.tabsState());
  }

  async run(script) {
    const tab = this.current();
    if (!tab || tab.url === 'aadhi:start') throw new Error('No web page is open in the Aadhi Browser. Use browser_open first.');
    return tab.view.webContents.executeJavaScriptInIsolatedWorld(999, [{code: script}], true);
  }

  async readPage() {
    const result = await this.run(`(() => {
      const clone = document.body ? document.body.cloneNode(true) : null;
      if (clone) clone.querySelectorAll('script,style,noscript,svg,iframe,nav[aria-hidden="true"]').forEach(n => n.remove());
      const main = document.querySelector('main, article, [role=main]');
      const text = ((main && main.innerText && main.innerText.length > 400) ? main.innerText : (document.body ? document.body.innerText : '')).replace(/\\n{3,}/g, '\\n\\n');
      const links = [...document.querySelectorAll('a[href]')].slice(0, 80).map(a => ({text: a.innerText.trim().slice(0, 80), href: a.href})).filter(l => l.text);
      const fields = [...document.querySelectorAll('input:not([type=hidden]),textarea,select')].slice(0, 40).map(f => ({tag: f.tagName.toLowerCase(), type: f.type, name: f.name, label: (f.labels && f.labels[0] ? f.labels[0].innerText : '') || f.placeholder || f.getAttribute('aria-label') || ''}));
      const buttons = [...document.querySelectorAll('button, [role=button], input[type=submit]')].slice(0, 40).map(b => (b.innerText || b.value || b.getAttribute('aria-label') || '').trim()).filter(Boolean);
      return {title: document.title, url: location.href, description: (document.querySelector('meta[name=description]') || {}).content || '', text: text.slice(0, 60000), links, fields, buttons, selection: String(getSelection() || '').slice(0, 4000)};
    })()`);
    return result;
  }

  async click(target) {
    return this.run(`(() => {
      const t = ${JSON.stringify(String(target))};
      let el = null;
      try { el = document.querySelector(t); } catch {}
      if (!el) {
        const lower = t.toLowerCase();
        const candidates = [...document.querySelectorAll('a, button, [role=button], input[type=submit], input[type=button], summary, label')];
        el = candidates.find(c => (c.innerText || c.value || c.getAttribute('aria-label') || '').trim().toLowerCase() === lower)
          || candidates.find(c => (c.innerText || c.value || c.getAttribute('aria-label') || '').toLowerCase().includes(lower));
      }
      if (!el) return {clicked: false, error: 'No matching element found'};
      el.scrollIntoView({block: 'center'});
      el.click();
      return {clicked: true, element: el.tagName.toLowerCase(), text: (el.innerText || el.value || '').trim().slice(0, 80)};
    })()`);
  }

  async type(target, text) {
    return this.run(`(() => {
      const t = ${JSON.stringify(String(target))};
      const value = ${JSON.stringify(String(text))};
      let el = null;
      try { el = document.querySelector(t); } catch {}
      if (!el) {
        const lower = t.toLowerCase();
        const fields = [...document.querySelectorAll('input:not([type=hidden]), textarea, [contenteditable=true]')];
        el = fields.find(f => [f.name, f.id, f.placeholder, f.getAttribute('aria-label'), f.labels && f.labels[0] && f.labels[0].innerText].filter(Boolean).some(v => v.toLowerCase().includes(lower)));
      }
      if (!el) return {typed: false, error: 'No matching field found'};
      if (/password/i.test(el.type)) return {typed: false, error: 'Aadhi does not type into password fields. Ask the person to enter it.'};
      el.focus();
      if (el.isContentEditable) el.innerText = value;
      else {
        const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value');
        setter && setter.set ? setter.set.call(el, value) : (el.value = value);
      }
      el.dispatchEvent(new Event('input', {bubbles: true}));
      el.dispatchEvent(new Event('change', {bubbles: true}));
      return {typed: true, field: el.name || el.id || el.placeholder || el.tagName.toLowerCase()};
    })()`);
  }

  async screenshot() {
    const tab = this.current();
    if (!tab) throw new Error('No page open.');
    const image = await tab.view.webContents.capturePage();
    return image.toDataURL();
  }
}

module.exports = {AiBrowser};
