const mode = document.querySelector('#browser-mode');
const pinSettings = document.querySelector('#parent-pin-settings');
const pinDialog = document.querySelector('#parent-pin-dialog');
const pinForm = document.querySelector('#parent-pin-form');
const pinInput = document.querySelector('#parent-pin-input');
const pinConfirm = document.querySelector('#parent-pin-confirm');
const pinFeedback = document.querySelector('#parent-pin-feedback');
let parentPinSet = false;
let settingPin = false;
const address = document.querySelector('#address');
const status = document.querySelector('#status');
const tabs = document.querySelector('#tabs');
const history = document.querySelector("#history");
const bookmarks = document.querySelector('#bookmarks');
const bookmarkButton = document.querySelector('[data-command="toggle-bookmark"]');
const downloads = document.querySelector('#downloads');
const downloadList = document.querySelector('#download-list');
const downloadRows = new Map();
const start = document.querySelector('#start');
const startQuery = document.querySelector('#start-query');
const theme = document.querySelector('#theme');

theme.value = localStorage.getItem('theme') || 'dark';
document.documentElement.dataset.theme = theme.value;
theme.onchange = () => {
  localStorage.setItem('theme', theme.value);
  document.documentElement.dataset.theme = theme.value;
};
let previousTab;
let previousUrl;

function renderDownloads(state) {
  downloads.hidden = !state.downloadsOpen;
  const toggle = document.querySelector('[data-command="toggle-downloads"]');
  toggle.setAttribute('aria-expanded', String(state.downloadsOpen));
  toggle.textContent = state.downloadCount ? `Downloads (${state.downloadCount})` : 'Downloads';
  if (!state.downloadsOpen) return;

  document.querySelector('#downloads-empty').hidden = Boolean(state.downloads.length);
  const visibleIds = new Set(state.downloads.map(entry => entry.id));
  for (const [id, row] of downloadRows) {
    if (visibleIds.has(id)) continue;
    row.element.remove();
    downloadRows.delete(id);
  }
  for (const [index, entry] of state.downloads.entries()) {
    let row = downloadRows.get(entry.id);
    if (!row) {
      const element = document.createElement('li');
      const name = document.createElement('span');
      name.className = 'download-name';
      name.textContent = entry.name;
      const progress = document.createElement('span');
      const action = document.createElement('button');
      element.append(name, progress, action);
      downloadList.insertBefore(element, downloadList.children[index] ?? null);
      row = {element, progress, action};
      downloadRows.set(entry.id, row);
    }
    row.progress.textContent = entry.percent === null ? entry.status : `${entry.status} · ${entry.percent}%`;
    row.action.hidden = !entry.canReveal && !entry.canCancel;
    row.action.textContent = entry.canReveal ? 'Show in folder' : 'Cancel';
    row.action.onclick = () => command(entry.canReveal ? 'reveal-download' : 'cancel-download', entry.id);
  }
}

function render(state) {
  parentPinSet = state.parentPinSet;
  pinSettings.hidden = !state.childMode || parentPinSet;
  document.body.classList.toggle('assistant-open', state.assistantOpen);
  document.querySelector('#assistant-panel').hidden = !state.assistantOpen;
  for (const toggle of document.querySelectorAll('[data-command="toggle-assistant"][aria-pressed]')) {
    toggle.setAttribute('aria-pressed', String(state.assistantOpen));
  }
  mode.textContent = state.childMode ? 'Child Mode' : 'Adult Mode';
  document.querySelector('#mode-description').textContent = state.childMode
    ? 'Only aadhi.online is allowed'
    : 'General browsing is enabled';
  mode.setAttribute('aria-pressed', String(state.childMode));
  document.querySelector('#mode-switch').textContent = state.childMode
    ? 'Switch to Adult Mode'
    : 'Switch to Child Mode';
  renderDownloads(state);
  const current = state.tabs.find(tab => tab.id === state.selected);
  start.hidden = Boolean(current?.url) || state.downloadsOpen;
  if (current?.id !== previousTab || current?.url !== previousUrl) {
    address.value = current?.url || '';
    startQuery.value = '';
  }
  const bookmarked = state.bookmarks.some(entry => entry.url === current?.url);
  const bookmarkLabel = bookmarked ? 'Remove bookmark' : 'Bookmark this page';
  bookmarkButton.disabled = !current?.url;
  bookmarkButton.textContent = bookmarked ? '★' : '☆';
  bookmarkButton.title = bookmarkLabel;
  bookmarkButton.setAttribute('aria-label', bookmarkLabel);
  bookmarkButton.setAttribute('aria-pressed', String(bookmarked));
  bookmarks.replaceChildren(new Option('Bookmarks', ''), ...state.bookmarks.map(entry =>
    new Option(entry.title.slice(0, 45), entry.url)));
  previousTab = current?.id;
  previousUrl = current?.url;
  document.querySelector('[data-command="back"]').disabled = !current?.back;
  document.querySelector('[data-command="forward"]').disabled = !current?.forward;
  history.replaceChildren(new Option('History', ''), ...state.visited.map(entry =>
    new Option(entry.title.slice(0, 45), entry.url)));
  document.querySelector('[data-command="clear-history"]').disabled = !state.visited.length;
  const focusedTab = tabs.contains(document.activeElement) ? document.activeElement : null;
  const focusedId = focusedTab?.closest('.browser-tab')?.dataset.tabId;
  const focusedAction = focusedTab?.className;
  tabs.replaceChildren(...state.tabs.map(tab => {
    const item = document.createElement('div');
    item.className = 'browser-tab';
    item.dataset.tabId = tab.id;
    item.classList.toggle('active', tab.id === state.selected);
    const button = document.createElement('button');
    button.className = 'browser-tab-title';
    button.textContent = tab.title;
    button.title = tab.title;
    button.setAttribute('aria-current', String(tab.id === state.selected));
    button.onclick = () => command('select', tab.id);
    const close = document.createElement('button');
    close.className = 'browser-tab-close';
    close.textContent = '×';
    close.setAttribute('aria-label', 'Close tab: ' + tab.title);
    close.onclick = () => command('close', tab.id);
    item.append(button, close);
    return item;
  }));
  if (focusedId) {
    const item = [...tabs.children].find(tab => tab.dataset.tabId === focusedId);
    const target = item?.querySelector('.' + focusedAction) ?? tabs.querySelector('[aria-current="true"]');
    target?.focus({preventScroll: true});
  }
}

async function command(name, input) {
  status.textContent = '';
  try {
    render(await window.browser.command(name, input));
  } catch (error) {
    if (error.message.includes('Site is unavailable in Child Mode.')) {
      status.textContent = 'Child Mode allows aadhi.online only.';
      return;
    }
    status.textContent = name === 'reveal-download'
      ? 'The downloaded file is no longer available.'
      : 'Browser action failed. Check the address or try again.';
  }
}
async function openPinDialog(setup) {
  if (pinDialog.open) return;
  await window.browser.command('parent-pin-dialog', true);
  settingPin = setup;
  pinForm.reset();
  pinFeedback.textContent = '';
  document.querySelector('#parent-pin-title').textContent = setup ? 'Set parent PIN' : 'Unlock Adult Mode';
  document.querySelector('#parent-pin-confirm-label').hidden = !setup;
  pinConfirm.required = setup;
  pinDialog.showModal();
}
pinSettings.onclick = () => openPinDialog(true);
document.querySelector('#parent-pin-cancel').onclick = () => pinDialog.close();
pinDialog.addEventListener('close', () => {
  pinForm.reset();
  void command('parent-pin-dialog', false);
});
pinForm.onsubmit = async event => {
  event.preventDefault();
  if (settingPin && pinInput.value !== pinConfirm.value) {
    pinFeedback.textContent = 'PINs do not match.';
    return;
  }
  const button = pinForm.querySelector('.primary');
  button.disabled = true;
  try {
    render(await window.browser.command(settingPin ? 'set-parent-pin' : 'toggle-child-mode', pinInput.value));
    pinDialog.close();
  } catch (error) {
    pinFeedback.textContent = error.message.replace(/^.*Error: /, '');
    pinInput.select();
  } finally {
    button.disabled = false;
  }
};
document.querySelector('#address-bar').onsubmit = event => {
  event.preventDefault();
  void command('navigate', address.value);
};
document.querySelector('#start-search').onsubmit = event => {
  event.preventDefault();
  void command('navigate', startQuery.value);
};
for (const button of document.querySelectorAll('[data-command]')) {
  button.onclick = () => {
    if (button.dataset.command === 'clear-history' && !window.confirm('Clear saved browsing history?')) return;
    const switchingMode = button.dataset.command === 'toggle-child-mode';
    if (switchingMode && mode.getAttribute('aria-pressed') === 'true' && parentPinSet) {
      openPinDialog(false);
      return;
    }
    if (switchingMode && !window.confirm(
      mode.getAttribute('aria-pressed') === 'true'
        ? 'Switch to Adult Mode and close all tabs? General web browsing will be enabled.'
        : 'Switch to Child Mode and close all tabs? Only aadhi.online will be available.')) return;
    void command(button.dataset.command);
  };
}
history.onchange = () => {
  if (history.value) void command('navigate', history.value);
};
bookmarks.onchange = () => {
  if (bookmarks.value) void command('navigate', bookmarks.value);
};
window.browser.onState(render);
void command('state');
