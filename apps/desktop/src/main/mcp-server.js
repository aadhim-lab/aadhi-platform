'use strict';
// Aadhi as an MCP server. Claude Desktop, ChatGPT (developer mode, through a
// tunnel), Cursor, VS Code, Windsurf and any MCP client can use Aadhi's tools:
// files in shared folders, the sandboxed terminal, the AI browser, web search,
// the Aadhi workspace agents (ERP, CRM, app factory...) and every connector
// connected in Aadhi. Calls that change anything still need approval in the
// Aadhi window.
const http = require('node:http');
const {timingSafeEqual} = require('node:crypto');
const {Server} = require('@modelcontextprotocol/sdk/server/index.js');
const {StreamableHTTPServerTransport} = require('@modelcontextprotocol/sdk/server/streamableHttp.js');
const {ListToolsRequestSchema, CallToolRequestSchema, ListPromptsRequestSchema, GetPromptRequestSchema} = require('@modelcontextprotocol/sdk/types.js');

const PROMPTS = [
  {name: 'erp_purchase_review', description: 'Review purchase orders with the Aadhi ERP agent',
    arguments: [{name: 'data', description: 'Purchase order JSON or CSV', required: false}],
    text: a => `Use aadhi_list_agents to find the ERP agent, then aadhi_create_task to review these purchase orders and summarise counts by status, overdue items and risks:\n${a.data || '(use sample data)'}`},
  {name: 'build_and_deploy_app', description: 'Plan, build and deploy an application with Aadhi',
    arguments: [{name: 'idea', description: 'What the app should do', required: true}],
    text: a => `Use the Aadhi application factory and deployment agents (aadhi_list_agents with "application" and "deploy") to plan, build and prepare deployment for: ${a.idea}`},
  {name: 'research_page', description: 'Research a topic with the Aadhi browser',
    arguments: [{name: 'topic', description: 'Topic', required: true}],
    text: a => `Search the web for "${a.topic}", open the best result in the Aadhi browser with browser_open, read it with browser_read_page and write a concise briefing with sources.`},
];

class AadhiMcpServer {
  constructor({store, registry, version = '1.0.0', log = () => {}}) {
    this.store = store;
    this.registry = registry;
    this.version = version;
    this.log = log;
    this.http = null;
    this.clients = new Map(); // name -> {name, version, lastSeen, calls}
  }

  config() { return this.store.get('mcpServer'); }

  url() { return `http://127.0.0.1:${this.config().port}/mcp`; }

  status() {
    return {running: Boolean(this.http?.listening), url: this.url(), port: this.config().port, enabled: this.config().enabled,
      exposeConnectors: this.config().exposeConnectors, clients: [...this.clients.values()], error: this.error || ''};
  }

  build(clientInfo) {
    const server = new Server({name: 'aadhi', title: 'Aadhi', version: this.version},
      {capabilities: {tools: {listChanged: true}, prompts: {}},
        instructions: 'Aadhi is an AI workforce platform. Use aadhi_* tools for business agents (ERP, CRM, finance, app development and deployment), files_* for the person\'s shared folders, browser_* for the Aadhi AI Browser, and connector tools for connected services.'});
    server.setRequestHandler(ListToolsRequestSchema, async () => ({
      tools: this.registry.list({includeConnectors: this.config().exposeConnectors}).map(tool => ({
        name: tool.name, title: tool.title, description: tool.description, inputSchema: tool.input_schema,
        annotations: {title: tool.title, readOnlyHint: tool.risk === 'read', destructiveHint: tool.risk === 'external', openWorldHint: true},
      })),
    }));
    server.setRequestHandler(CallToolRequestSchema, async request => {
      const {name, arguments: args} = request.params;
      const tool = this.registry.find(name);
      if (!tool || (!this.config().exposeConnectors && tool.source !== 'aadhi')) return {isError: true, content: [{type: 'text', text: `Unknown tool ${name}`}]};
      const who = server.getClientVersion()?.name || clientInfo || 'MCP client';
      const entry = this.clients.get(who);
      if (entry) entry.calls += 1;
      try {
        const result = await this.registry.call(name, args || {}, {origin: who});
        const text = typeof result === 'string' ? result : (result?.text && Object.keys(result).length <= 2 ? result.text : JSON.stringify(result, null, 2));
        return {content: [{type: 'text', text: String(text).slice(0, 200_000)}]};
      } catch (error) {
        return {isError: true, content: [{type: 'text', text: error.message}]};
      }
    });
    server.setRequestHandler(ListPromptsRequestSchema, async () => ({prompts: PROMPTS.map(({text, ...p}) => p)}));
    server.setRequestHandler(GetPromptRequestSchema, async request => {
      const prompt = PROMPTS.find(p => p.name === request.params.name);
      if (!prompt) throw new Error('Unknown prompt');
      return {description: prompt.description, messages: [{role: 'user', content: {type: 'text', text: prompt.text(request.params.arguments || {})}}]};
    });
    server.oninitialized = () => {
      const info = server.getClientVersion();
      if (info?.name) this.clients.set(info.name, {name: info.name, version: info.version, lastSeen: Date.now(), calls: this.clients.get(info.name)?.calls || 0});
    };
    return server;
  }

  authorized(req) {
    const expected = Buffer.from('Bearer ' + this.config().token);
    const given = Buffer.from(String(req.headers.authorization || ''));
    return given.length === expected.length && timingSafeEqual(given, expected);
  }

  async start() {
    await this.stop();
    if (!this.config().enabled) return this.status();
    this.error = '';
    this.http = http.createServer(async (req, res) => {
      try {
        const url = new URL(req.url, 'http://127.0.0.1');
        // Browsers must not drive the local MCP server (DNS rebinding / CSRF).
        if (req.headers.origin && !/^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(req.headers.origin)) {
          res.writeHead(403).end('Forbidden origin');
          return;
        }
        if (!['127.0.0.1:' + this.config().port, 'localhost:' + this.config().port].includes(req.headers.host)) {
          res.writeHead(403).end('Forbidden host');
          return;
        }
        if (url.pathname === '/health') {
          res.writeHead(200, {'Content-Type': 'application/json'}).end(JSON.stringify({ok: true, name: 'aadhi'}));
          return;
        }
        if (url.pathname !== '/mcp') { res.writeHead(404).end('Not found'); return; }
        if (!this.authorized(req)) {
          res.writeHead(401, {'WWW-Authenticate': 'Bearer', 'Content-Type': 'application/json'}).end(JSON.stringify({error: 'Aadhi MCP token required'}));
          return;
        }
        if (req.method !== 'POST') {
          res.writeHead(405, {Allow: 'POST'}).end();
          return;
        }
        const body = await readBody(req);
        const server = this.build(body?.params?.clientInfo?.name);
        const transport = new StreamableHTTPServerTransport({sessionIdGenerator: undefined, enableJsonResponse: true});
        res.on('close', () => { transport.close(); server.close(); });
        await server.connect(transport);
        await transport.handleRequest(req, res, body);
        const name = body?.params?.clientInfo?.name;
        if (name) this.clients.set(name, {name, version: body.params.clientInfo.version, lastSeen: Date.now(), calls: this.clients.get(name)?.calls || 0});
        else for (const c of this.clients.values()) if (Date.now() - c.lastSeen < 3600_000) c.lastSeen = Date.now();
      } catch (error) {
        this.log('MCP server error: ' + error.message);
        if (!res.headersSent) res.writeHead(500, {'Content-Type': 'application/json'}).end(JSON.stringify({jsonrpc: '2.0', error: {code: -32603, message: 'Internal error'}, id: null}));
      }
    });
    await new Promise(resolve => {
      this.http.once('error', error => { this.error = error.code === 'EADDRINUSE' ? `Port ${this.config().port} is in use. Choose another port in Settings.` : error.message; resolve(); });
      this.http.listen(this.config().port, '127.0.0.1', resolve);
    });
    return this.status();
  }

  async stop() {
    if (!this.http) return;
    await new Promise(resolve => this.http.close(() => resolve()));
    this.http = null;
  }

  // Ready-to-paste configuration for popular MCP clients.
  clientConfigs({exePath, bridgePath}) {
    const token = this.config().token;
    const url = this.url();
    const bridge = {command: exePath, args: [bridgePath], env: {ELECTRON_RUN_AS_NODE: '1', AADHI_MCP_URL: url, AADHI_MCP_TOKEN: token}};
    return {
      url, token,
      claudeDesktop: JSON.stringify({mcpServers: {aadhi: bridge}}, null, 2),
      cursor: JSON.stringify({mcpServers: {aadhi: {url, headers: {Authorization: 'Bearer ' + token}}}}, null, 2),
      vscode: JSON.stringify({servers: {aadhi: {type: 'http', url, headers: {Authorization: 'Bearer ' + token}}}}, null, 2),
      claudeCode: `claude mcp add --transport http aadhi ${url} --header "Authorization: Bearer ${token}"`,
      chatgpt: 'ChatGPT connectors run in the cloud and need a public HTTPS address. Expose the local endpoint with a tunnel (for example: cloudflared tunnel --url http://127.0.0.1:' + this.config().port + '), then in ChatGPT go to Settings → Apps & Connectors → Advanced → Developer mode → Create, and use https://<your-tunnel>/mcp with the Aadhi token.',
    };
  }
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', chunk => {
      size += chunk.length;
      if (size > 5_000_000) { reject(new Error('Request too large')); req.destroy(); return; }
      chunks.push(chunk);
    });
    req.on('end', () => {
      if (!chunks.length) return resolve(undefined);
      try { resolve(JSON.parse(Buffer.concat(chunks).toString('utf8'))); } catch (error) { reject(error); }
    });
    req.on('error', reject);
  });
}

module.exports = {AadhiMcpServer};
