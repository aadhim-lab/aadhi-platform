const address = document.querySelector('#address');
const status = document.querySelector('#status');
const tabs = document.querySelector('#tabs');
const history = document.querySelector("#history");
let previousTab;
let previousUrl;

function render(state) {
  const current = state.tabs.find(tab => tab.id === state.selected);
  if (current?.id !== previousTab || current?.url !== previousUrl) address.value = current?.url || '';
  previousTab = current?.id;
  previousUrl = current?.url;
  document.querySelector('[data-command="back"]').disabled = !current?.back;
  document.querySelector('[data-command="forward"]').disabled = !current?.forward;
  history.replaceChildren(new Option('History', ''), ...state.visited.map(entry =>
    new Option(entry.title.slice(0, 45), entry.url)));
  document.querySelector('[data-command="clear-history"]').disabled = !state.visited.length;
  tabs.replaceChildren(...state.tabs.map(tab => {
    const button = document.createElement('button');
    button.textContent = tab.title.slice(0, 28);
    button.setAttribute('aria-current', String(tab.id === state.selected));
    button.onclick = () => command('select', tab.id);
    return button;
  }));
}

async function command(name, input) {
  status.textContent = '';
  try {
    render(await window.browser.command(name, input));
  } catch {
    status.textContent = 'Browser action failed. Check the address or try again.';
  }
}
document.querySelector('#address-bar').onsubmit = event => {
  event.preventDefault();
  void command('navigate', address.value);
};
for (const button of document.querySelectorAll('[data-command]')) {
  button.onclick = () => {
    if (button.dataset.command === 'clear-history' && !window.confirm('Clear saved browsing history?')) return;
    void command(button.dataset.command);
  };
}
history.onchange = () => {
  if (history.value) void command('navigate', history.value);
};
window.browser.onState(render);
void command('state');
