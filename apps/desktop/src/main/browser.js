'use strict';
// Aadhi AI Browser: real Chromium tabs embedded in the desktop window, with
// page reading and safe page actions for the AI assistant. Web pages run in a
// separate sandboxed session with no access to the app's IPC bridge.
const {WebContentsView, session, shell} = require('electron');

const TRACKERS = ['doubleclick.net', 'googlesyndication.com', 'google-analytics.com', 'googletagmanager.com', 'facebook.net/tr', 'connect.facebook.net',
  'scorecardresearch.com', 'adservice.google.com', 'ads.yahoo.com', 'taboola.com', 'outbrain.com', 'criteo.com', 'hotjar.com', 'adnxs.com', 'amazon-adsystem.com'];

class AiBrowser {
  constructor({window, store, publish, onDownload}) {
    this.window = window;
    this.store = store;
    this.publishState = publish;
    this.onDownload = onDownload || (() => {});
    this.tabs = new Map();
    this.order = [];
    this.selected = null;
    this.nextId = 0;
    this.bounds = null;
    this.visible = false;
    this.blocked = 0;
    this.session = session.fromPartition('persist:aadhi-web');
    this.session.setPermissionRequestHandler((_wc, permission, respond) => respond(['fullscreen', 'clipboard-sanitized-write'].includes(permission)));
    this.session.setPermissionCheckHandler((_wc, permission) => ['fullscreen', 'clipboard-sanitized-write'].includes(permission));
    this.session.webRequest.onBeforeRequest({urls: ['*://*/*']}, (details, respond) => {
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
    if (looksLikeUrl) {
      const url = new URL(/^[a-z]+:\/\//i.test(value) ? value : 'https://' + value);
      if (!['http:', 'https:'].includes(url.protocol)) throw new Error('Only web addresses (http/https) can be opened.');
      return url.href;
    }
    return (this.store.get('browser').searchEngine || 'https://duckduckgo.com/?q=') + encodeURIComponent(value);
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
      try { if (['http:', 'https:'].includes(new URL(target).protocol)) this.open(target, {newTab: true}); } catch {}
      return {action: 'deny'};
    });
    wc.on('will-navigate', (event, target) => {
      try {
        const protocol = new URL(target).protocol;
        if (['mailto:', 'tel:'].includes(protocol)) { event.preventDefault(); shell.openExternal(target); }
        else if (!['http:', 'https:'].includes(protocol)) event.preventDefault();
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
      tab.error = `${description} (${failedUrl})`;
      this.publish();
    });
    wc.on('before-input-event', (event, input) => {
      if (input.type !== 'keyDown' || !(input.control || input.meta)) return;
      const key = input.key.toLowerCase();
      if (key === 't') { event.preventDefault(); this.open('aadhi:start', {newTab: true}); }
      if (key === 'w') { event.preventDefault(); this.close(id); }
      if (key === 'r') { event.preventDefault(); wc.reload(); }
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
      case 'find': if (input) wc?.findInPage(String(input)); else wc?.stopFindInPage('clearSelection'); break;
      case 'new': this.create('aadhi:start'); break;
      case 'close': this.close(input); break;
      case 'select': this.select(input); break;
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

  tabsState() {
    return {selected: this.selected, blocked: this.blocked, tabs: this.order.map(id => {
      const tab = this.tabs.get(id);
      const wc = tab.view.webContents;
      return {id, title: tab.url === 'aadhi:start' ? 'New tab' : (tab.title || tab.url), url: tab.url === 'aadhi:start' ? '' : (wc.getURL() || tab.url),
        favicon: tab.favicon, loading: tab.loading, error: tab.error || '', back: wc.navigationHistory.canGoBack(), forward: wc.navigationHistory.canGoForward(),
        secure: /^https:/.test(wc.getURL() || '')};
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
