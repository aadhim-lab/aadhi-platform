#!/usr/bin/env node
'use strict';
// stdio <-> HTTP bridge so MCP clients that only launch local programs (for
// example Claude Desktop) can use the Aadhi MCP server running in Aadhi
// Desktop. Started as: Aadhi.exe mcp-bridge.js with ELECTRON_RUN_AS_NODE=1.
const {Server} = require('@modelcontextprotocol/sdk/server/index.js');
const {StdioServerTransport} = require('@modelcontextprotocol/sdk/server/stdio.js');
const {Client} = require('@modelcontextprotocol/sdk/client/index.js');
const {StreamableHTTPClientTransport} = require('@modelcontextprotocol/sdk/client/streamableHttp.js');
const {ListToolsRequestSchema, CallToolRequestSchema, ListPromptsRequestSchema, GetPromptRequestSchema} = require('@modelcontextprotocol/sdk/types.js');

const url = process.env.AADHI_MCP_URL || 'http://127.0.0.1:7821/mcp';
const token = process.env.AADHI_MCP_TOKEN || '';

async function upstream() {
  const client = new Client({name: 'aadhi-bridge', version: '1.0.0'});
  await client.connect(new StreamableHTTPClientTransport(new URL(url), {requestInit: {headers: {Authorization: 'Bearer ' + token}}}));
  return client;
}

async function main() {
  const server = new Server({name: 'aadhi', title: 'Aadhi', version: '1.0.0'}, {capabilities: {tools: {}, prompts: {}}});
  let client;
  const remote = async () => {
    if (!client) {
      try { client = await upstream(); } catch (error) {
        throw new Error('Aadhi Desktop is not running or its MCP server is off. Open Aadhi and try again. (' + error.message + ')');
      }
    }
    return client;
  };
  const retry = async fn => {
    try { return await fn(await remote()); } catch (error) {
      client = null;
      return fn(await remote());
    }
  };
  server.setRequestHandler(ListToolsRequestSchema, req => retry(c => c.listTools(req.params)));
  // Tool calls are never retried, so an action cannot run twice.
  server.setRequestHandler(CallToolRequestSchema, async req => {
    const c = await remote();
    try { return await c.callTool(req.params, undefined, {timeout: 600000}); } catch (error) { client = null; throw error; }
  });
  server.setRequestHandler(ListPromptsRequestSchema, req => retry(c => c.listPrompts(req.params)));
  server.setRequestHandler(GetPromptRequestSchema, req => retry(c => c.getPrompt(req.params)));
  await server.connect(new StdioServerTransport());
}

main().catch(error => {
  process.stderr.write(String(error?.stack || error) + '\n');
  process.exit(1);
});
