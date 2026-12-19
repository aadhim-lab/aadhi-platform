'use strict';
// Settings and secret storage for Aadhi Desktop.
// Settings live in a JSON file in the user profile. Secrets (API keys, tokens)
// are encrypted with the OS keychain through Electron safeStorage when it is
// available, and are never sent to the renderer in clear text.
const fs = require('node:fs');
const path = require('node:path');

const DEFAULTS = {
  theme: 'dark',
  workspaceUrl: 'https://aadhi.online',
  workspaceEmail: '',
  tenantId: '',
  model: {provider: 'auto', routing: 'smart', ollamaUrl: 'http://127.0.0.1:11434', ollamaModel: 'llama3.1',
    anthropicModel: 'claude-opus-5-5', anthropicFastModel: 'claude-haiku-5-5',
    openaiModel: 'gpt-6.3-astra', openaiFastModel: 'gpt-6-luna', openaiBaseUrl: 'https://api.openai.com/v1',
    deepseekModel: 'deepseek-v4-pro', deepseekFastModel: 'deepseek-flash', deepseekBaseUrl: 'https://api.deepseek.com',
    compatibleBaseUrl: '', compatibleModel: ''},
  autoApproveReadOnly: true,
  folders: [],
  connectors: [],
  mcpServer: {enabled: true, port: 7821, exposeConnectors: true},
  browser: {homepage: 'aadhi:start', searchEngine: 'https://duckduckgo.com/?q=', blockTrackers: true, bookmarksBar: true,
    bookmarks: [{title: 'Aadhi', url: 'https://aadhi.online/'}, {title: 'Aadhi.io', url: 'https://aadhi.io/'}, {title: 'GitHub', url: 'https://github.com/'}, {title: 'Wikipedia', url: 'https://en.wikipedia.org/'}]},
  terminal: {allow: ['node', 'npm', 'npx', 'python', 'python3', 'pip', 'git', 'dir', 'ls', 'cat', 'type', 'echo', 'pytest', 'dotnet', 'go', 'cargo', 'java', 'mvn', 'gradle', 'docker', 'where', 'which', 'pwd', 'cd']},
  conversations: [],
};

class Store {
  constructor(dir, crypto) {
    this.dir = dir;
    this.crypto = crypto; // {available(), encrypt(str)->Buffer, decrypt(Buffer)->str}
    this.file = path.join(dir, 'settings.json');
    this.secretsFile = path.join(dir, 'secrets.json');
    this.historyFile = path.join(dir, 'conversations.json');
    fs.mkdirSync(dir, {recursive: true});
    this.data = merge(structuredClone(DEFAULTS), readJson(this.file, {}));
    delete this.data.conversations;
    this.secrets = readJson(this.secretsFile, {});
    this.conversations = readJson(this.historyFile, []);
    if (!this.data.mcpServer.token) {
      this.data.mcpServer.token = require('node:crypto').randomBytes(24).toString('base64url');
      this.save();
    }
  }

  get(key) { return key ? this.data[key] : this.data; }

  set(key, value) {
    this.data[key] = value;
    this.save();
    return this.data[key];
  }

  patch(values) {
    for (const [key, value] of Object.entries(values || {})) {
      if (!(key in DEFAULTS) || key === 'conversations') continue;
      this.data[key] = isObject(DEFAULTS[key]) && !Array.isArray(DEFAULTS[key]) ? {...this.data[key], ...value} : value;
    }
    this.save();
    return this.data;
  }

  save() { writeJson(this.file, this.data); }

  setSecret(name, value) {
    if (!value) delete this.secrets[name];
    else if (this.crypto?.available()) this.secrets[name] = {enc: this.crypto.encrypt(value).toString('base64')};
    else this.secrets[name] = {plain: Buffer.from(value, 'utf8').toString('base64')};
    writeJson(this.secretsFile, this.secrets);
  }

  getSecret(name) {
    const entry = this.secrets[name];
    if (!entry) return '';
    try {
      if (entry.enc) return this.crypto.decrypt(Buffer.from(entry.enc, 'base64'));
      if (entry.plain) return Buffer.from(entry.plain, 'base64').toString('utf8');
    } catch {
      return '';
    }
    return '';
  }

  hasSecret(name) { return Boolean(this.secrets[name]); }

  saveConversations(list) {
    this.conversations = list.slice(-200);
    writeJson(this.historyFile, this.conversations);
  }
}

function isObject(value) { return value && typeof value === 'object'; }

function merge(base, extra) {
  for (const [key, value] of Object.entries(extra || {})) {
    if (isObject(base[key]) && !Array.isArray(base[key]) && isObject(value) && !Array.isArray(value)) merge(base[key], value);
    else base[key] = value;
  }
  return base;
}

function readJson(file, fallback) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return fallback;
  }
}

function writeJson(file, value) {
  fs.writeFileSync(file + '.tmp', JSON.stringify(value, null, 2), {mode: 0o600});
  fs.renameSync(file + '.tmp', file);
}

module.exports = {Store, DEFAULTS};
