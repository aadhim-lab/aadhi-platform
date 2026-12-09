const {app, BrowserWindow, WebContentsView, ipcMain, session, shell} = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const {randomBytes, scryptSync, timingSafeEqual} = require('node:crypto');

const workspace = 'https://aadhi.online/';
const headerHeight = 133;
const assistantHeaderHeight = 50;
const preferences = {sandbox: true, contextIsolation: true, nodeIntegration: false};

function website(value) {
  try {
    const url = new URL(value);
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

if (!app.requestSingleInstanceLock()) app.quit();

app.whenReady().then(() => {
  if (!app.hasSingleInstanceLock()) return;
  const browsing = session.fromPartition('persist:aadhi-browser');
  const childBrowsing = session.fromPartition('persist:aadhi-browser-child');
  const childOrigin = new URL(workspace).origin;
  const childAllows = value => {
    const url = website(value);
    return Boolean(url && new URL(url).origin === childOrigin);
  };
  let childMode = true;
  const pinPath = path.join(app.getPath('userData'), 'parent-pin.json');
  const validPin = pin => typeof pin === 'string' && /^[0-9]{6,12}$/.test(pin);
  let parentPin;
  let pinUnavailable = false;
  let retryAfter = 0;
  let pinDialogOpen = false;
  try {
    const saved = JSON.parse(fs.readFileSync(pinPath, 'utf8'));
    if (!/^[0-9a-f]{32}$/.test(saved.salt) || !/^[0-9a-f]{64}$/.test(saved.hash))
      throw new Error('Invalid parent PIN configuration');
    parentPin = saved;
  } catch (error) {
    pinUnavailable = error.code !== 'ENOENT';
  }
  for (const profile of [browsing, childBrowsing]) {
    profile.setPermissionCheckHandler(() => false);
    profile.setPermissionRequestHandler((_contents, _permission, respond) => respond(false));
  }
  childBrowsing.webRequest.onBeforeRequest((details, respond) => {
    respond({cancel: !childAllows(details.url)});
  });
  childBrowsing.on('will-download', event => event.preventDefault());

  const window = new BrowserWindow({
    width: 1180, height: 780, minWidth: 620, minHeight: 360, autoHideMenuBar: true,
    webPreferences: {...preferences, preload: path.join(__dirname, 'preload.js')},
  });
  const tabs = new Map();
  const downloads = new Map();
  let downloadsOpen = false;
  let assistantView;
  let nextDownloadId = 0;

  function trackDownload(_event, item) {
    const id = ++nextDownloadId;
    const entry = {id, name: item.getFilename(), status: 'Starting', percent: null, item};
    downloads.set(id, entry);

    item.on('updated', (_event, state) => {
      const total = item.getTotalBytes();
      const percent = total > 0 ? Math.min(100, Math.floor(item.getReceivedBytes() * 100 / total)) : null;
      const status = state === 'interrupted' ? 'Interrupted' : 'Downloading';
      if (entry.status === status && entry.percent === percent) return;
      entry.status = status;
      entry.percent = percent;
      if (downloadsOpen) publish();
    });
    item.once('done', (_event, state) => {
      entry.status = {completed: 'Completed', cancelled: 'Canceled', interrupted: 'Failed'}[state] ?? 'Failed';
      entry.savePath = state === 'completed' ? item.getSavePath() : '';
      entry.percent = null;
      entry.item = null;
      for (const [key, download] of downloads) {
        if (downloads.size <= 100) break;
        if (!download.item) downloads.delete(key);
      }
      publish();
    });
    publish();
  }

  browsing.on('will-download', trackDownload);
  const historyPath = path.join(app.getPath('userData'), 'browsing-history.json');
  const bookmarksPath = path.join(app.getPath('userData'), 'bookmarks.json');
  const visited = loadPages(historyPath, 100);
  let bookmarks = loadPages(bookmarksPath);

  function loadPages(file, limit = Infinity) {
    const pages = new Map();
    try {
      const entries = JSON.parse(fs.readFileSync(file, 'utf8'));
      if (Array.isArray(entries)) {
        for (const entry of entries.slice(-limit)) {
          const url = typeof entry?.url === 'string' && website(entry.url);
          if (url && typeof entry.title === 'string') pages.set(url, {url, title: entry.title});
        }
      }
    } catch (error) {
      if (error.code !== 'ENOENT') console.warn('Could not read browser profile data:', error.code || error.name);
    }

    return pages;
  }

  function savePages(file, entries) {
    // Write the complete replacement before moving it over the previous history.
    fs.writeFileSync(file + '.tmp', JSON.stringify([...entries.values()]), {mode: 0o600});
    fs.renameSync(file + '.tmp', file);
  }
  let selected;
  let nextId = 0;

  function layout() {
    const [width, height] = window.getContentSize();
    const view = tabs.get(selected);
    const sideWidth = assistantView ? Math.min(420, Math.floor(width * 0.48)) : 0;
    const bodyHeight = Math.max(0, height - headerHeight);
    view?.setBounds({x: 0, y: headerHeight, width: width - sideWidth, height: bodyHeight});
    assistantView?.setBounds({
      x: width - sideWidth + 1,
      y: headerHeight + assistantHeaderHeight,
      width: sideWidth - 1,
      height: Math.max(0, bodyHeight - assistantHeaderHeight),
    });
    assistantView?.setVisible(!pinDialogOpen);
    view?.setVisible(!pinDialogOpen && !downloadsOpen && Boolean(website(view.webContents.getURL())));
  }

  function state() {
    return {selected, childMode, parentPinSet: Boolean(parentPin) || pinUnavailable, assistantOpen: Boolean(assistantView), downloadsOpen, downloadCount: childMode ? 0 : downloads.size,
      downloads: !childMode && downloadsOpen ? [...downloads.values()].reverse().map(entry => ({
        id: entry.id, name: entry.name, status: entry.status, percent: entry.percent,
        canCancel: Boolean(entry.item), canReveal: Boolean(entry.savePath),
      })) : [],
      bookmarks: [...bookmarks.values()].filter(entry => !childMode || childAllows(entry.url)),
      visited: [...visited.values()].filter(entry => !childMode || childAllows(entry.url)).reverse(), tabs: [...tabs].map(([id, view]) => ({
      id, title: view.webContents.getTitle() || 'New tab', url: website(view.webContents.getURL()) || '',
      back: view.webContents.navigationHistory.canGoBack(),
      forward: view.webContents.navigationHistory.canGoForward(),
    }))};
  }
  function publish() {
    if (window.isDestroyed()) return;
    layout();
    window.webContents.send('browser:state', state());
  }

  function closeAssistant() {
    if (!assistantView) return;
    window.contentView.removeChildView(assistantView);
    assistantView.webContents.close();
    assistantView = undefined;
  }

  function toggleAssistant() {
    if (assistantView) {
      closeAssistant();
      return;
    }
    const view = new WebContentsView({webPreferences: {
      ...preferences, session: childMode ? childBrowsing : browsing,
    }});
    assistantView = view;
    const contents = view.webContents;
    contents.setWindowOpenHandler(() => ({action: 'deny'}));
    for (const name of ['will-navigate', 'will-redirect', 'will-frame-navigate']) {
      contents.on(name, (event, url) => {
        if (!childAllows(typeof url === 'string' ? url : event.url)) event.preventDefault();
      });
    }
    window.contentView.addChildView(view);
    const target = new URL('/app', workspace);
    target.searchParams.set('open-assistant', '1');
    void contents.loadURL(target.href).catch(() => {});
  }

  function select(id) {
    if (!tabs.has(id)) return;
    if (tabs.has(selected)) window.contentView.removeChildView(tabs.get(selected));
    selected = id;
    downloadsOpen = false;
    window.contentView.addChildView(tabs.get(id));
    layout();
  }

  function add(target) {
    const id = ++nextId;
    const limited = childMode;
    const view = new WebContentsView({webPreferences: {
      ...preferences, session: limited ? childBrowsing : browsing,
    }});
    tabs.set(id, view);
    const contents = view.webContents;
    contents.setWindowOpenHandler(() => ({action: 'deny'}));
    for (const event of ['will-navigate', 'will-redirect', 'will-frame-navigate']) {
      contents.on(event, (navigation, url) => {
        const targetURL = typeof url === 'string' ? url : navigation.url;
        if (limited ? !childAllows(targetURL) : !website(targetURL)) navigation.preventDefault();
      });
    }
    contents.on('did-finish-load', () => {
      const url = website(contents.getURL());
      if (!url) return;
      visited.delete(url);
      visited.set(url, {url, title: contents.getTitle() || new URL(url).hostname});
      if (visited.size > 100) visited.delete(visited.keys().next().value);
      try {
        savePages(historyPath, visited);
      } catch (error) {
        console.warn('Could not save browsing history:', error.code || error.name);
      }
      publish();
    });
    for (const event of ['did-navigate', 'did-navigate-in-page', 'page-title-updated']) contents.on(event, publish);
    select(id);
    if (target) void contents.loadURL(target).catch(() => publish());
  }

  function closeTab(id = selected) {
    const view = tabs.get(id);
    if (!view) return;
    const order = [...tabs.keys()];
    const index = order.indexOf(id);
    if (id === selected) window.contentView.removeChildView(view);
    tabs.delete(id);
    view.webContents.close();
    if (id !== selected) return;
    if (tabs.size) select(order[index + 1] ?? order[index - 1]);
    else add();
  }

  window.webContents.on('will-navigate', event => event.preventDefault());
  window.webContents.setWindowOpenHandler(() => ({action: 'deny'}));
  window.on('resize', layout);
  app.on('second-instance', () => {
    if (window.isDestroyed()) return;
    if (window.isMinimized()) window.restore();
    window.focus();
  });
  window.once('closed', () => {
    ipcMain.removeHandler('browser:command');
    browsing.removeListener('will-download', trackDownload);
    assistantView?.webContents.close();
    for (const view of tabs.values()) view.webContents.close();
  });

  ipcMain.handle('browser:command', async (event, command, input) => {
    if (event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame) {
      throw new Error('Untrusted browser command');
    }
    const current = tabs.get(selected)?.webContents;
    const history = current?.navigationHistory;
    switch (command) {
      case 'toggle-assistant':
        toggleAssistant();
        publish();
        break;
      case 'parent-pin-dialog':
        pinDialogOpen = input === true;
        layout();
        break;
      case 'set-parent-pin': {
        if (!childMode || parentPin || pinUnavailable) throw new Error('Parent PIN is already configured or unavailable.');
        if (!validPin(input)) throw new Error('Parent PIN must have 6 to 12 digits.');
        const salt = randomBytes(16).toString('hex');
        const saved = {salt, hash: scryptSync(input, Buffer.from(salt, 'hex'), 32).toString('hex')};
        fs.writeFileSync(pinPath + '.tmp', JSON.stringify(saved), {mode: 0o600});
        fs.renameSync(pinPath + '.tmp', pinPath);
        parentPin = saved;
        break;
      }
      case 'toggle-child-mode':
        if (childMode && pinUnavailable) throw new Error('Parent PIN configuration is unavailable.');
        if (childMode && parentPin) {
          if (Date.now() < retryAfter) throw new Error('Wait briefly before retrying the parent PIN.');
          if (!validPin(input)) throw new Error('Enter the parent PIN to switch modes.');
          const candidate = scryptSync(input, Buffer.from(parentPin.salt, 'hex'), 32);
          if (!timingSafeEqual(candidate, Buffer.from(parentPin.hash, 'hex'))) {
            retryAfter = Date.now() + 2000;
            throw new Error('Parent PIN is incorrect.');
          }
        }
        closeAssistant();
        childMode = !childMode;
        if (childMode) for (const download of downloads.values()) download.item?.cancel();
        for (const view of tabs.values()) {
          if (view === tabs.get(selected)) window.contentView.removeChildView(view);
          view.webContents.close();
        }
        tabs.clear();
        add();
        publish();
        break;
      case 'new': add(); break;
      case 'workspace': add(workspace); break;
      case 'workspace-agents': add(new URL('/agents', workspace).href); break;
      case 'workspace-factory': add(new URL('/factory', workspace).href); break;
      case 'workspace-automation': add(new URL('/automation', workspace).href); break;
      case 'select': select(input); break;
      case 'close': closeTab(input); break;
      case 'back': if (history?.canGoBack()) history.goBack(); break;
      case 'forward': if (history?.canGoForward()) history.goForward(); break;
      case 'reload': if (current && website(current.getURL())) current.reload(); break;
      case 'navigate': {
        if (typeof input !== 'string' || input.length > 8192) throw new Error('Enter a valid website address.');
        const value = input.trim();
        if (!value) throw new Error('Enter an address or search terms.');
        const looksLikeAddress = value.includes('://') || /^[^\s]+[:./]/.test(value) || /^localhost$/i.test(value);
        const url = looksLikeAddress
          ? !/\s/.test(value) && (website(value) || (!value.includes('://') && website('https://' + value)))
          : 'https://duckduckgo.com/?' + new URLSearchParams({q: value});
        if (!url || !current) throw new Error('Enter a valid HTTP or HTTPS address.');
        if (childMode && !childAllows(url)) throw new Error('Site is unavailable in Child Mode.');
        downloadsOpen = false;
        layout();
        await current.loadURL(url);
        break;
      }
      case 'toggle-downloads':
        downloadsOpen = !downloadsOpen;
        layout();
        break;
      case 'cancel-download':
        if (!childMode) downloads.get(input)?.item?.cancel();
        break;
      case 'reveal-download': {
        const file = !childMode && downloads.get(input)?.savePath;
        if (!file || !fs.existsSync(file)) throw new Error('File is no longer available.');
        shell.showItemInFolder(file);
        break;
      }
      case 'toggle-bookmark': {
        const url = current && website(current.getURL());
        if (!url) throw new Error('Open a website first.');
        const updated = new Map(bookmarks);
        if (updated.has(url)) updated.delete(url);
        else updated.set(url, {url, title: current.getTitle() || new URL(url).hostname});
        savePages(bookmarksPath, updated);
        bookmarks = updated;
        break;
      }
      case 'clear-history':
        savePages(historyPath, new Map());
        visited.clear();
        break;
      case 'state': break;
      default: throw new Error('Unknown browser command');
    }
    return state();
  });

  add();
  void window.loadFile(path.join(__dirname, 'index.html'));
});

app.on('window-all-closed', () => app.quit());
