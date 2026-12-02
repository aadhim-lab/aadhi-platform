const {app, BrowserWindow, WebContentsView, ipcMain, session} = require('electron');
const path = require('node:path');
const fs = require('node:fs');

const workspace = 'https://aadhi.online/';
const headerHeight = 104;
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
  browsing.setPermissionCheckHandler(() => false);
  browsing.setPermissionRequestHandler((_contents, _permission, respond) => respond(false));

  const window = new BrowserWindow({
    width: 1180, height: 780, minWidth: 620, minHeight: 360, autoHideMenuBar: true,
    webPreferences: {...preferences, preload: path.join(__dirname, 'preload.js')},
  });
  const tabs = new Map();
  const historyPath = path.join(app.getPath('userData'), 'browsing-history.json');
  const visited = new Map();
  try {
    const entries = JSON.parse(fs.readFileSync(historyPath, 'utf8'));
    if (Array.isArray(entries)) {
      for (const entry of entries.slice(-100)) {
        const url = typeof entry?.url === 'string' && website(entry.url);
        if (url && typeof entry.title === 'string') visited.set(url, {url, title: entry.title});
      }
    }
  } catch (error) {
    if (error.code !== 'ENOENT') console.warn('Could not read browsing history:', error.code || error.name);
  }

  function saveHistory(entries) {
    // Write the complete replacement before moving it over the previous history.
    fs.writeFileSync(historyPath + '.tmp', JSON.stringify([...entries.values()]), {mode: 0o600});
    fs.renameSync(historyPath + '.tmp', historyPath);
  }
  let selected;
  let nextId = 0;

  function layout() {
    const [width, height] = window.getContentSize();
    tabs.get(selected)?.setBounds({x: 0, y: headerHeight, width, height: Math.max(0, height - headerHeight)});
  }

  function state() {
    return {selected, visited: [...visited.values()].reverse(), tabs: [...tabs].map(([id, view]) => ({
      id, title: view.webContents.getTitle() || 'New tab', url: website(view.webContents.getURL()) || '',
      back: view.webContents.navigationHistory.canGoBack(),
      forward: view.webContents.navigationHistory.canGoForward(),
    }))};
  }
  function publish() {
    if (!window.isDestroyed()) window.webContents.send('browser:state', state());
  }

  function select(id) {
    if (!tabs.has(id)) return;
    if (tabs.has(selected)) window.contentView.removeChildView(tabs.get(selected));
    selected = id;
    window.contentView.addChildView(tabs.get(id));
    layout();
  }

  function add(target) {
    const id = ++nextId;
    const view = new WebContentsView({webPreferences: {...preferences, session: browsing}});
    tabs.set(id, view);
    const contents = view.webContents;
    contents.setWindowOpenHandler(() => ({action: 'deny'}));
    for (const event of ['will-navigate', 'will-redirect', 'will-frame-navigate']) {
      contents.on(event, (navigation, url) => {
        if (!website(typeof url === 'string' ? url : navigation.url)) navigation.preventDefault();
      });
    }
    contents.on('did-finish-load', () => {
      const url = website(contents.getURL());
      if (!url) return;
      visited.delete(url);
      visited.set(url, {url, title: contents.getTitle() || new URL(url).hostname});
      if (visited.size > 100) visited.delete(visited.keys().next().value);
      try {
        saveHistory(visited);
      } catch (error) {
        console.warn('Could not save browsing history:', error.code || error.name);
      }
      publish();
    });
    for (const event of ['did-navigate', 'did-navigate-in-page', 'page-title-updated']) contents.on(event, publish);
    select(id);
    if (target) void contents.loadURL(target).catch(() => publish());
  }

  function closeTab() {
    const view = tabs.get(selected);
    if (!view) return;
    window.contentView.removeChildView(view);
    tabs.delete(selected);
    view.webContents.close();
    if (tabs.size) select([...tabs.keys()].at(-1));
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
    for (const view of tabs.values()) view.webContents.close();
  });

  ipcMain.handle('browser:command', async (event, command, input) => {
    if (event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame) {
      throw new Error('Untrusted browser command');
    }
    const current = tabs.get(selected)?.webContents;
    const history = current?.navigationHistory;
    switch (command) {
      case 'new': add(); break;
      case 'workspace': add(workspace); break;
      case 'select': select(input); break;
      case 'close': closeTab(); break;
      case 'back': if (history?.canGoBack()) history.goBack(); break;
      case 'forward': if (history?.canGoForward()) history.goForward(); break;
      case 'reload': if (current && website(current.getURL())) current.reload(); break;
      case 'navigate': {
        if (typeof input !== 'string' || input.length > 8192) throw new Error('Enter a valid website address.');
        const value = input.trim();
        const url = website(value) || (value && !value.includes('://') && website('https://' + value));
        if (!url || !current) throw new Error('Enter a valid HTTP or HTTPS address.');
        await current.loadURL(url);
        break;
      }
      case 'clear-history':
        saveHistory(new Map());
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
