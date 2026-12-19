'use strict';
// Tool registry shared by the Aadhi chat agent and by the Aadhi MCP server.
// Every tool declares a risk level. Read-only tools can run without a prompt
// (configurable); anything that writes, executes or acts externally asks the
// person in the desktop UI first, whoever called it (Aadhi chat, Claude,
// ChatGPT, Cursor...).
const fs = require('node:fs');
const fsp = require('node:fs/promises');
const path = require('node:path');
const {spawn} = require('node:child_process');

const MAX_READ = 400_000;
const TEXT_EXT = /\.(txt|md|markdown|json|js|mjs|cjs|ts|tsx|jsx|py|html?|css|scss|xml|ya?ml|toml|ini|cfg|csv|tsv|sql|sh|ps1|bat|cmd|java|kt|cs|go|rs|rb|php|c|h|cpp|hpp|swift|vue|svelte|env\.example|gitignore|dockerfile|log)$/i;

// Resolves symlinks for a path that may not exist yet (a new file) by resolving
// its nearest existing parent. On macOS /tmp and /var are links into /private.
function realPathOf(target) {
  let existing = target;
  const rest = [];
  while (true) {
    try { return path.join(fs.realpathSync(existing), ...rest); } catch {}
    const parent = path.dirname(existing);
    if (parent === existing) return target;
    rest.unshift(path.basename(existing));
    existing = parent;
  }
}

class ToolRegistry {
  constructor({store, workspace, browser, hub, approve, notify}) {
    this.store = store;
    this.workspace = workspace;
    this.browser = browser;
    this.hub = hub;
    this.approve = approve; // async ({tool, args, origin, risk}) => boolean
    this.notify = notify || (() => {});
    this.builtin = new Map();
    this.processes = new Map();
    this.registerBuiltins();
  }

  define(tool) { this.builtin.set(tool.name, {source: 'aadhi', ...tool}); }

  list({includeConnectors = true} = {}) {
    const tools = [...this.builtin.values()];
    if (includeConnectors && this.hub) tools.push(...this.hub.tools());
    return tools.map(({name, title, description, input_schema, risk, source}) => ({name, title, description, input_schema, risk, source}));
  }

  find(name) {
    return this.builtin.get(name) || this.hub?.tools().find(tool => tool.name === name);
  }

  async call(name, args = {}, {origin = 'Aadhi chat', signal} = {}) {
    const tool = this.find(name);
    if (!tool) throw new Error(`Unknown tool: ${name}`);
    const needsApproval = tool.risk !== 'read' || !this.store.get('autoApproveReadOnly');
    if (needsApproval) {
      const allowed = await this.approve({tool: tool.title || tool.name, name: tool.name, args, origin, risk: tool.risk, source: tool.source});
      if (!allowed) throw new Error('The person declined this action.');
    }
    const started = Date.now();
    try {
      const result = await tool.run(args || {}, {origin, signal});
      this.notify({type: 'tool', name, origin, ok: true, ms: Date.now() - started});
      return result;
    } catch (error) {
      this.notify({type: 'tool', name, origin, ok: false, ms: Date.now() - started, error: error.message});
      throw error;
    }
  }

  // ---------- folder access ----------
  folders() { return this.store.get('folders') || []; }

  resolveInside(target) {
    if (typeof target !== 'string' || !target) throw new Error('A path is required.');
    const folders = this.folders();
    if (!folders.length) throw new Error('No folders are shared with Aadhi yet. Add one in Files → Add folder.');
    const candidates = path.isAbsolute(target) ? [path.resolve(target)] : folders.map(root => path.resolve(root, target));
    for (const candidate of candidates) {
      for (const root of folders) {
        const rel = path.relative(path.resolve(root), candidate);
        if (rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel))) {
          const real = realPathOf(candidate);
          const realRel = path.relative(fs.realpathSync(root), real);
          if (realRel === '' || (!realRel.startsWith('..') && !path.isAbsolute(realRel))) return candidate;
        }
      }
    }
    throw new Error('That path is outside the folders shared with Aadhi.');
  }

  async listDir(target) {
    const dir = this.resolveInside(target);
    const entries = await fsp.readdir(dir, {withFileTypes: true});
    const items = await Promise.all(entries.filter(e => !['node_modules', '.git'].includes(e.name)).slice(0, 500).map(async entry => {
      const full = path.join(dir, entry.name);
      let size = 0; let mtime = 0;
      try { const st = await fsp.stat(full); size = st.size; mtime = st.mtimeMs; } catch {}
      return {name: entry.name, path: full, dir: entry.isDirectory(), size, mtime};
    }));
    return items.sort((a, b) => (b.dir - a.dir) || a.name.localeCompare(b.name));
  }

  async readFile(target) {
    const file = this.resolveInside(target);
    const st = await fsp.stat(file);
    if (st.isDirectory()) throw new Error('That path is a folder.');
    const buffer = await fsp.readFile(file);
    const slice = buffer.subarray(0, MAX_READ);
    if (slice.includes(0) && !TEXT_EXT.test(file)) return {path: file, binary: true, size: st.size};
    return {path: file, size: st.size, truncated: st.size > MAX_READ, content: slice.toString('utf8')};
  }

  async writeFile(target, content) {
    const file = this.resolveInside(target);
    await fsp.mkdir(path.dirname(file), {recursive: true});
    await fsp.writeFile(file, String(content ?? ''), 'utf8');
    return {path: file, bytes: Buffer.byteLength(String(content ?? ''))};
  }

  async search(query, root, limit = 50) {
    const base = root ? this.resolveInside(root) : null;
    const roots = base ? [base] : this.folders();
    const results = [];
    const needle = String(query || '').toLowerCase();
    if (!needle) throw new Error('A search term is required.');
    const walk = async (dir, depth) => {
      if (results.length >= limit || depth > 8) return;
      let entries = [];
      try { entries = await fsp.readdir(dir, {withFileTypes: true}); } catch { return; }
      for (const entry of entries) {
        if (results.length >= limit) return;
        if (['node_modules', '.git', 'dist', 'build', '__pycache__', '.venv'].includes(entry.name)) continue;
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) { await walk(full, depth + 1); continue; }
        if (entry.name.toLowerCase().includes(needle)) { results.push({path: full, match: 'name'}); continue; }
        if (!TEXT_EXT.test(entry.name)) continue;
        try {
          const st = await fsp.stat(full);
          if (st.size > 1_000_000) continue;
          const lines = (await fsp.readFile(full, 'utf8')).split(/\r?\n/);
          const index = lines.findIndex(line => line.toLowerCase().includes(needle));
          if (index >= 0) results.push({path: full, line: index + 1, preview: lines[index].trim().slice(0, 200)});
        } catch {}
      }
    };
    for (const r of roots) await walk(r, 0);
    return results;
  }

  // ---------- sandboxed command runner ----------
  checkCommand(command) {
    const text = String(command || '').trim();
    if (!text) throw new Error('Enter a command.');
    if (text.length > 2000) throw new Error('Command is too long.');
    if (/[`]|\$\(|[;&|<>]|\r|\n/.test(text)) {
      throw new Error('Chaining, pipes, redirects and subshells are disabled in the Aadhi terminal. Run one command at a time.');
    }
    const program = text.split(/\s+/)[0].replace(/\.(exe|cmd|bat)$/i, '').toLowerCase();
    const allow = (this.store.get('terminal')?.allow || []).map(x => x.toLowerCase());
    if (!allow.includes(program)) throw new Error(`"${program}" is not on the terminal allowlist. Add it in Settings → Terminal.`);
    return text;
  }

  runCommand(command, cwd, {onData, timeout = 180000} = {}) {
    const text = this.checkCommand(command);
    const dir = this.resolveInside(cwd || this.folders()[0]);
    return new Promise((resolve, reject) => {
      const child = spawn(text, {cwd: dir, shell: true, windowsHide: true,
        env: {...process.env, ELECTRON_RUN_AS_NODE: undefined, FORCE_COLOR: '0'}});
      const id = child.pid;
      this.processes.set(id, child);
      let output = '';
      const push = chunk => {
        const s = chunk.toString();
        if (output.length < 200_000) output += s;
        onData?.(s, id);
      };
      child.stdout.on('data', push);
      child.stderr.on('data', push);
      const timer = setTimeout(() => { child.kill(); push('\n[Aadhi] Command stopped after the time limit.\n'); }, timeout);
      child.on('error', error => { clearTimeout(timer); this.processes.delete(id); reject(error); });
      child.on('close', code => {
        clearTimeout(timer);
        this.processes.delete(id);
        resolve({command: text, cwd: dir, exitCode: code, output: output.slice(-60_000)});
      });
    });
  }

  stopProcess(id) { this.processes.get(id)?.kill(); }

  // ---------- web ----------
  async webFetch(url) {
    const target = new URL(url);
    if (!['http:', 'https:'].includes(target.protocol)) throw new Error('Only HTTP and HTTPS addresses are supported.');
    if (isPrivateHost(target.hostname)) throw new Error('Private and local network addresses are blocked for web fetch.');
    const response = await fetch(target, {headers: {'User-Agent': 'AadhiDesktop/1.0', 'Accept': 'text/html,application/json,text/plain;q=0.9,*/*;q=0.5'},
      signal: AbortSignal.timeout(20000), redirect: 'follow'});
    const type = response.headers.get('content-type') || '';
    const raw = (await response.text()).slice(0, 2_000_000);
    const text = type.includes('html') ? htmlToText(raw) : raw;
    return {url: response.url, status: response.status, contentType: type, title: (raw.match(/<title[^>]*>([^<]*)/i) || [])[1]?.trim() || '', text: text.slice(0, 40_000)};
  }

  async webSearch(query, {safe = this.store.get('browser')?.safeMode !== false} = {}) {
    const response = await fetch('https://html.duckduckgo.com/html/?' + new URLSearchParams({q: query, kp: safe ? '1' : '-2'}), {
      headers: {'User-Agent': 'Mozilla/5.0 AadhiDesktop/1.0'}, signal: AbortSignal.timeout(15000)});
    const html = await response.text();
    const results = [];
    const re = /<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>([\s\S]*?)<\/a>[\s\S]*?<a[^>]+class="result__snippet"[^>]*>([\s\S]*?)<\/a>/g;
    let m;
    while ((m = re.exec(html)) && results.length < 8) {
      let href = decodeEntities(m[1]);
      const uddg = href.match(/[?&]uddg=([^&]+)/);
      if (uddg) href = decodeURIComponent(uddg[1]);
      results.push({title: htmlToText(m[2]), url: href, snippet: htmlToText(m[3])});
    }
    return {query, results};
  }

  registerBuiltins() {
    const obj = (properties, required = []) => ({type: 'object', properties, required});
    const str = description => ({type: 'string', description});

    // Files
    this.define({name: 'files_list_folders', title: 'List shared folders', risk: 'read', description: 'List the folders the person has shared with Aadhi.',
      input_schema: obj({}), run: async () => ({folders: this.folders()})});
    this.define({name: 'files_list', title: 'List folder', risk: 'read', description: 'List files and subfolders of a folder inside the shared folders.',
      input_schema: obj({path: str('Absolute path, or a path relative to a shared folder')}, ['path']),
      run: async ({path: p}) => ({entries: (await this.listDir(p)).map(({name, dir, size}) => ({name, dir, size}))})});
    this.define({name: 'files_read', title: 'Read file', risk: 'read', description: 'Read a text file inside the shared folders.',
      input_schema: obj({path: str('File path')}, ['path']), run: ({path: p}) => this.readFile(p)});
    this.define({name: 'files_search', title: 'Search files', risk: 'read', description: 'Search file names and text contents in the shared folders.',
      input_schema: obj({query: str('Text to find'), path: str('Optional folder to limit the search')}, ['query']),
      run: ({query, path: p}) => this.search(query, p).then(results => ({results}))});
    this.define({name: 'files_write', title: 'Write file', risk: 'write', description: 'Create or overwrite a text file inside the shared folders.',
      input_schema: obj({path: str('File path'), content: str('Full file content')}, ['path', 'content']),
      run: ({path: p, content}) => this.writeFile(p, content)});

    // Terminal
    this.define({name: 'terminal_run', title: 'Run command', risk: 'exec',
      description: 'Run one allow-listed command (for example npm test, git status, python script.py) inside a shared project folder and return its output. Pipes, redirects and chaining are blocked.',
      input_schema: obj({command: str('The command line'), cwd: str('Working folder inside the shared folders')}, ['command']),
      run: ({command, cwd}) => this.runCommand(command, cwd)});

    // Web
    this.define({name: 'web_search', title: 'Search the web', risk: 'read', description: 'Search the public web and return titles, links and snippets.',
      input_schema: obj({query: str('Search terms')}, ['query']), run: ({query}) => this.webSearch(query)});
    this.define({name: 'web_fetch', title: 'Fetch web page', risk: 'read', description: 'Download a public web page and return its readable text.',
      input_schema: obj({url: str('https:// address')}, ['url']), run: ({url}) => this.webFetch(url)});

    // AI browser
    if (this.browser) {
      this.define({name: 'browser_open', title: 'Open in Aadhi Browser', risk: 'read', description: 'Open an address in the Aadhi AI Browser so the person can see it.',
        input_schema: obj({url: str('Address or search terms'), new_tab: {type: 'boolean'}}, ['url']),
        run: ({url, new_tab}) => this.browser.open(url, {newTab: new_tab, focus: true})});
      this.define({name: 'browser_read_page', title: 'Read current page', risk: 'read', description: 'Return the title, address, readable text and links of the page open in the Aadhi AI Browser.',
        input_schema: obj({}), run: () => this.browser.readPage()});
      this.define({name: 'browser_click', title: 'Click on page', risk: 'write', description: 'Click a link or button on the current browser page by its visible text or CSS selector.',
        input_schema: obj({target: str('Visible text or CSS selector')}, ['target']), run: ({target}) => this.browser.click(target)});
      this.define({name: 'browser_type', title: 'Type on page', risk: 'write', description: 'Type text into a field on the current browser page, found by label, placeholder, name or CSS selector. Does not submit.',
        input_schema: obj({target: str('Field label, placeholder, name or CSS selector'), text: str('Text to enter')}, ['target', 'text']),
        run: ({target, text}) => this.browser.type(target, text)});
      this.define({name: 'browser_tabs', title: 'List browser tabs', risk: 'read', description: 'List the open tabs in the Aadhi AI Browser.',
        input_schema: obj({}), run: () => ({tabs: this.browser.tabsState().tabs})});
    }

    // Aadhi workspace (ERP, CRM, app factory agents...)
    const ws = this.workspace;
    this.define({name: 'aadhi_status', title: 'Workspace status', risk: 'read', description: 'Show whether Aadhi Desktop is signed in to an Aadhi workspace and which organization is active.',
      input_schema: obj({}), run: async () => ({...ws.status(), health: await ws.health()})});
    this.define({name: 'aadhi_list_agents', title: 'Find Aadhi agents', risk: 'read', description: 'Search the Aadhi agent catalogue (ERP, CRM, finance, HR, app development, deployment and more). Returns ids for aadhi_create_task.',
      input_schema: obj({query: str('Optional filter, e.g. "ERP" or "deploy"')}),
      run: async ({query}) => {
        const [catalogue, caps] = await Promise.all([ws.agents(), ws.capabilities().catch(() => ({supported: []}))]);
        const q = String(query || '').toLowerCase();
        const supported = new Set(caps.supported || []);
        const list = (Array.isArray(catalogue) ? catalogue : catalogue.agents || [])
          .filter(a => !q || JSON.stringify(a).toLowerCase().includes(q))
          .slice(0, 40).map(a => ({id: a.id, name: a.name || a.title, category: a.category || a.department, summary: (a.description || a.summary || '').slice(0, 160), executable: supported.has(String(a.id))}));
        return {count: list.length, agents: list};
      }});
    this.define({name: 'aadhi_list_tasks', title: 'List Aadhi tasks', risk: 'read', description: 'List recent tasks in the Aadhi workspace.',
      input_schema: obj({}), run: async () => ({tasks: await ws.jobs()})});
    this.define({name: 'aadhi_list_runs', title: 'List Aadhi runs', risk: 'read', description: 'List recent execution runs and their results in the Aadhi workspace.',
      input_schema: obj({status: {type: 'string', enum: ['queued', 'running', 'succeeded', 'failed', 'cancelled']}}),
      run: async ({status}) => ({runs: await ws.runs(status)})});
    this.define({name: 'aadhi_create_task', title: 'Create Aadhi task', risk: 'write',
      description: 'Create a task in the Aadhi workspace and generate a plan for it, optionally with a specific agent id from aadhi_list_agents. The plan then needs approval. Executable business agents take JSON as the description: CRM (26) [{"id":"OP-1","stage":"proposal"}], ERP purchase orders (27) [{"id":"PO-1","status":"pending"}], inventory (30) [{"sku":"S1","expected":12,"counted":9}], PO receipts (31) [{"order":"PO-1","line":"10","ordered":12,"received":9}], statistics (56) [1,2,3], forecast (57) {"history":[4,6,8],"periods":2}.',
      input_schema: obj({description: str('What the task should do, including any data'), agent_id: str('Optional agent id')}, ['description']),
      run: async ({description, agent_id}) => {
        const job = await ws.createJob(description);
        const plan = await ws.createPlan(job.id, agent_id);
        return {task: job, plan};
      }});
    this.define({name: 'aadhi_approve_and_run', title: 'Approve and run plan', risk: 'external',
      description: 'Approve a pending Aadhi plan and queue it for execution. Requires an owner or admin account.',
      input_schema: obj({plan_id: str('Plan id')}, ['plan_id']),
      run: async ({plan_id}) => {
        try { await ws.review(plan_id, 'approved'); } catch (error) { if (!/404/.test(error.message)) throw error; }
        return ws.execute(plan_id);
      }});
    this.define({name: 'aadhi_ask', title: 'Ask Aadhi workspace assistant', risk: 'read', description: 'Ask the Aadhi workspace assistant (server-side model) a question.',
      input_schema: obj({prompt: str('Question')}, ['prompt']), run: ({prompt}) => ws.ask(prompt)});
  }
}

function isPrivateHost(host) {
  const h = host.replace(/^\[|\]$/g, '').toLowerCase();
  if (h === 'localhost' || h.endsWith('.localhost') || h.endsWith('.local') || h.endsWith('.internal')) return true;
  if (/^(127\.|10\.|0\.|169\.254\.|192\.168\.)/.test(h)) return true;
  if (/^172\.(1[6-9]|2\d|3[01])\./.test(h)) return true;
  if (h === '::1' || h.startsWith('fc') || h.startsWith('fd') || h.startsWith('fe80')) return true;
  return false;
}

function decodeEntities(s) {
  return s.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#x27;|&#39;/g, "'").replace(/&nbsp;/g, ' ')
    .replace(/&#(\d+);/g, (_, n) => String.fromCharCode(Number(n)));
}

function htmlToText(html) {
  return decodeEntities(String(html)
    .replace(/<(script|style|noscript|svg|head)[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<br\s*\/?>|<\/(p|div|li|h[1-6]|tr|section|article)>/gi, '\n')
    .replace(/<[^>]+>/g, ' '))
    .replace(/[ \t]+/g, ' ').replace(/\n\s*\n+/g, '\n\n').trim();
}

module.exports = {ToolRegistry, htmlToText, isPrivateHost};
