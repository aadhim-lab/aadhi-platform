'use strict';
// MCP client hub: Aadhi connects to any Model Context Protocol server
// (local stdio programs or remote Streamable HTTP / SSE endpoints), lists their
// tools and makes them available to the Aadhi agent and to apps that connect
// to Aadhi's own MCP server.
const {Client} = require('@modelcontextprotocol/sdk/client/index.js');
const {StdioClientTransport, getDefaultEnvironment} = require('@modelcontextprotocol/sdk/client/stdio.js');
const {StreamableHTTPClientTransport} = require('@modelcontextprotocol/sdk/client/streamableHttp.js');
const {SSEClientTransport} = require('@modelcontextprotocol/sdk/client/sse.js');
const {randomUUID} = require('node:crypto');
const {PRESETS} = require('./presets');

function slugify(value) {
  return String(value || 'connector').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 24) || 'connector';
}

class McpHub {
  constructor(store, {onChange, appVersion = '1.0.0'} = {}) {
    this.store = store;
    this.onChange = onChange || (() => {});
    this.appVersion = appVersion;
    this.live = new Map(); // id -> {client, transport, tools, status, error, info}
  }

  configs() { return this.store.get('connectors') || []; }

  saveConfigs(list) { this.store.set('connectors', list); }

  state() {
    return this.configs().map(config => {
      const live = this.live.get(config.id) || {};
      const preset = PRESETS.find(p => p.id === config.preset);
      return {
        id: config.id, name: config.name, type: config.type, preset: config.preset || null, enabled: config.enabled !== false,
        command: config.command, args: config.args || [], url: config.url, envKeys: config.envKeys || [], icon: preset?.icon || '🔌',
        description: config.description || preset?.description || '', status: live.status || (config.enabled === false ? 'disabled' : 'idle'),
        error: live.error || '', server: live.info || null, tools: (live.tools || []).map(t => ({name: t.name, title: t.title, description: t.description, risk: t.risk})),
        secrets: Object.fromEntries((config.envKeys || []).map(key => [key, this.store.hasSecret(`connector.${config.id}.${key}`)])),
      };
    });
  }

  presets() { return PRESETS; }

  async add(input) {
    const preset = input.preset ? PRESETS.find(p => p.id === input.preset) : null;
    const config = {
      id: randomUUID(),
      name: String(input.name || preset?.name || 'Connector').slice(0, 60),
      type: input.type || preset?.type || 'stdio',
      preset: preset?.id || null,
      description: input.description || preset?.description || '',
      command: input.command ?? preset?.command,
      args: input.args ?? preset?.args ?? [],
      url: (input.url ?? preset?.url)?.replace('${WORKSPACE}', String(this.store.get('workspaceUrl') || 'https://aadhi.online').replace(/\/+$/, '')),
      envKeys: input.envKeys ?? preset?.envKeys ?? [],
      headerKey: input.headerKey ?? preset?.headerKey ?? (input.type === 'http' || input.type === 'sse' ? 'Authorization' : undefined),
      enabled: true,
    };
    if (config.type === 'stdio' && !config.command) throw new Error('A command is required for a local (stdio) connector.');
    if (config.type !== 'stdio') {
      const url = new URL(config.url);
      if (!['http:', 'https:'].includes(url.protocol)) throw new Error('Remote connectors need an http(s) address.');
    }
    if (config.args) config.args = config.args.map(arg => arg === '${FOLDER}' ? (this.store.get('folders')[0] || '.') : arg);
    this.saveConfigs([...this.configs(), config]);
    for (const [key, value] of Object.entries(input.secrets || {})) if (value) this.store.setSecret(`connector.${config.id}.${key}`, value);
    if (input.token) this.store.setSecret(`connector.${config.id}.token`, input.token);
    await this.connect(config.id).catch(() => {});
    return this.state();
  }

  async update(id, changes) {
    const list = this.configs().map(c => c.id === id ? {...c, ...pick(changes, ['name', 'enabled', 'command', 'args', 'url'])} : c);
    this.saveConfigs(list);
    for (const [key, value] of Object.entries(changes.secrets || {})) this.store.setSecret(`connector.${id}.${key}`, value);
    if (changes.token !== undefined) this.store.setSecret(`connector.${id}.token`, changes.token);
    await this.disconnect(id);
    const config = list.find(c => c.id === id);
    if (config?.enabled !== false) await this.connect(id).catch(() => {});
    return this.state();
  }

  async remove(id) {
    await this.disconnect(id);
    const config = this.configs().find(c => c.id === id);
    for (const key of [...(config?.envKeys || []), 'token']) this.store.setSecret(`connector.${id}.${key}`, '');
    this.saveConfigs(this.configs().filter(c => c.id !== id));
    this.onChange();
    return this.state();
  }

  async connectAll() {
    await Promise.allSettled(this.configs().filter(c => c.enabled !== false).map(c => this.connect(c.id)));
  }

  setStatus(id, patch) {
    this.live.set(id, {...(this.live.get(id) || {}), ...patch});
    this.onChange();
  }

  async connect(id) {
    const config = this.configs().find(c => c.id === id);
    if (!config) throw new Error('Connector not found.');
    await this.disconnect(id, false);
    this.setStatus(id, {status: 'connecting', error: '', tools: []});
    let transport;
    try {
      if (config.type === 'stdio') {
        const env = {...getDefaultEnvironment(), ...process.env};
        delete env.ELECTRON_RUN_AS_NODE;
        delete env.NODE_OPTIONS;
        for (const key of config.envKeys || []) {
          const value = this.store.getSecret(`connector.${id}.${key}`);
          if (value) env[key] = value;
        }
        const args = (config.args || []).map(arg => String(arg).replace(/\$\{([A-Z0-9_]+)\}/g, (_, key) => this.store.getSecret(`connector.${id}.${key}`) || env[key] || ''));
        transport = new StdioClientTransport({command: config.command, args, env, stderr: 'pipe'});
      } else {
        const headers = {};
        const token = this.store.getSecret(`connector.${id}.token`);
        if (token) headers[config.headerKey || 'Authorization'] = (config.headerKey || 'Authorization') === 'Authorization' && !/^(Bearer|Basic) /i.test(token) ? 'Bearer ' + token : token;
        const Transport = config.type === 'sse' ? SSEClientTransport : StreamableHTTPClientTransport;
        transport = new Transport(new URL(config.url), {requestInit: {headers}});
      }
      const client = new Client({name: 'aadhi-desktop', version: this.appVersion}, {capabilities: {}});
      client.onclose = () => { if (this.live.get(id)?.client === client) this.setStatus(id, {status: 'disconnected', client: null}); };
      await withTimeout(client.connect(transport), 150000, 'The connector did not respond within 150 seconds. The first start downloads it, so check your internet connection and try Reconnect.');
      const tools = await this.loadTools(config, client);
      this.setStatus(id, {status: 'connected', client, transport, tools, info: client.getServerVersion() || null, error: ''});
      return this.state();
    } catch (error) {
      try { await transport?.close(); } catch {}
      this.setStatus(id, {status: 'error', error: friendly(error, config), client: null, tools: []});
      throw error;
    }
  }

  async loadTools(config, client) {
    const prefix = slugify(config.name);
    const tools = [];
    let cursor;
    do {
      const page = await client.listTools(cursor ? {cursor} : undefined);
      for (const tool of page.tools || []) {
        const readOnly = tool.annotations?.readOnlyHint === true;
        tools.push({
          name: `${prefix}__${tool.name}`.replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 64),
          remoteName: tool.name,
          title: `${config.name}: ${tool.title || tool.annotations?.title || tool.name}`,
          description: `[${config.name}] ${(tool.description || '').slice(0, 900)}`,
          input_schema: tool.inputSchema || {type: 'object', properties: {}},
          risk: readOnly ? 'read' : (tool.annotations?.destructiveHint ? 'external' : 'write'),
          source: 'connector:' + config.id,
          run: async args => normalizeResult(await client.callTool({name: tool.name, arguments: args || {}}, undefined, {timeout: 120000})),
        });
      }
      cursor = page.nextCursor;
    } while (cursor && tools.length < 500);
    return tools;
  }

  async disconnect(id, notify = true) {
    const live = this.live.get(id);
    if (live?.client) { try { await live.client.close(); } catch {} }
    this.live.delete(id);
    if (notify) this.onChange();
  }

  async closeAll() { await Promise.allSettled([...this.live.keys()].map(id => this.disconnect(id, false))); }

  tools() {
    const result = [];
    for (const live of this.live.values()) if (live.status === 'connected') result.push(...(live.tools || []));
    return result;
  }
}

function normalizeResult(result) {
  if (!result) return {};
  const text = (result.content || []).map(part => part.type === 'text' ? part.text
    : part.type === 'resource' ? (part.resource?.text || `[resource ${part.resource?.uri}]`)
    : part.type === 'image' ? '[image result]' : `[${part.type}]`).join('\n');
  if (result.isError) throw new Error(text || 'The connector reported an error.');
  return result.structuredContent ? {text, data: result.structuredContent} : {text};
}

function friendly(error, config) {
  const message = String(error?.message || error);
  if (/ENOENT|not recognized|spawn .* ENOENT/i.test(message) && config.type === 'stdio') {
    return `Could not start "${config.command}". Install Node.js (for npx) or Python uv (for uvx) and try again.`;
  }
  if (/401|unauthor/i.test(message)) return 'The connector rejected the credentials. Check the token.';
  return message.slice(0, 300);
}

function pick(object, keys) { return Object.fromEntries(keys.filter(k => object?.[k] !== undefined).map(k => [k, object[k]])); }

function withTimeout(promise, ms, message) {
  let timer;
  return Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(message)), ms); })]).finally(() => clearTimeout(timer));
}

module.exports = {McpHub, normalizeResult, slugify};
