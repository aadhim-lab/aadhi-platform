'use strict';
// Default connector catalogue. Local connectors run with npx (Node.js) and
// remote ones connect over Streamable HTTP. "mcp-remote" bridges hosted MCP
// servers that sign in with OAuth (it opens the browser for consent).
const PRESETS = [
  {id: 'everything', name: 'MCP Test Server', icon: '🧪', category: 'Developer', type: 'stdio', command: 'npx', args: ['-y', '@modelcontextprotocol/server-everything'],
    description: 'Reference server with sample tools, prompts and resources. Use it to verify MCP is working.'},
  {id: 'filesystem', name: 'Filesystem', icon: '📁', category: 'Productivity', type: 'stdio', command: 'npx', args: ['-y', '@modelcontextprotocol/server-filesystem', '${FOLDER}'],
    description: 'Read and edit files in your first shared folder through the official MCP filesystem server.'},
  {id: 'memory', name: 'Knowledge Memory', icon: '🧠', category: 'Productivity', type: 'stdio', command: 'npx', args: ['-y', '@modelcontextprotocol/server-memory'],
    description: 'Persistent knowledge graph so Aadhi remembers entities and facts across chats.'},
  {id: 'thinking', name: 'Sequential Thinking', icon: '🧩', category: 'Productivity', type: 'stdio', command: 'npx', args: ['-y', '@modelcontextprotocol/server-sequential-thinking'],
    description: 'Structured step-by-step reasoning tool for complex problems.'},
  {id: 'playwright', name: 'Playwright Browser', icon: '🎭', category: 'Automation', type: 'stdio', command: 'npx', args: ['-y', '@playwright/mcp@latest'],
    description: 'Full browser automation (navigate, click, fill forms, screenshots) by Microsoft Playwright.'},
  {id: 'github', name: 'GitHub', icon: '🐙', category: 'Developer', type: 'http', url: 'https://api.githubcopilot.com/mcp/', envKeys: ['token'], tokenLabel: 'GitHub personal access token',
    description: 'Repositories, issues, pull requests and Actions through GitHub\'s hosted MCP server.'},
  {id: 'context7', name: 'Context7 Docs', icon: '📚', category: 'Developer', type: 'stdio', command: 'npx', args: ['-y', '@upstash/context7-mcp'],
    description: 'Up-to-date library and framework documentation for coding tasks.'},
  {id: 'supabase', name: 'Supabase', icon: '⚡', category: 'Data', type: 'stdio', command: 'npx', args: ['-y', '@supabase/mcp-server-supabase@latest', '--read-only'], envKeys: ['SUPABASE_ACCESS_TOKEN'],
    description: 'Query and manage Supabase projects and Postgres databases (read-only by default).'},
  {id: 'postgres', name: 'PostgreSQL', icon: '🐘', category: 'Data', type: 'stdio', command: 'npx', args: ['-y', '@modelcontextprotocol/server-postgres', '${DATABASE_URL}'], envKeys: ['DATABASE_URL'],
    description: 'Read-only SQL access to a PostgreSQL database (connection string stored encrypted).'},
  {id: 'notion', name: 'Notion', icon: '📝', category: 'Productivity', type: 'stdio', command: 'npx', args: ['-y', '@notionhq/notion-mcp-server'], envKeys: ['NOTION_TOKEN'],
    description: 'Search, read and update Notion pages and databases with an integration token.'},
  {id: 'slack', name: 'Slack', icon: '💬', category: 'Communication', type: 'stdio', command: 'npx', args: ['-y', '@modelcontextprotocol/server-slack'], envKeys: ['SLACK_BOT_TOKEN', 'SLACK_TEAM_ID'],
    description: 'Read channels and post messages with a Slack bot token.'},
  {id: 'brave', name: 'Brave Search', icon: '🦁', category: 'Research', type: 'stdio', command: 'npx', args: ['-y', '@brave/brave-search-mcp-server'], envKeys: ['BRAVE_API_KEY'],
    description: 'Web, news and local search through the Brave Search API.'},
  {id: 'stripe', name: 'Stripe', icon: '💳', category: 'Finance', type: 'stdio', command: 'npx', args: ['-y', '@stripe/mcp', '--tools=all', '--api-key=${STRIPE_SECRET_KEY}'], envKeys: ['STRIPE_SECRET_KEY'],
    description: 'Customers, invoices, payments and products in Stripe (use a restricted or test key).'},
  {id: 'hostinger', name: 'Hostinger', icon: '🌐', category: 'Deploy', type: 'stdio', command: 'npx', args: ['-y', 'hostinger-api-mcp'], envKeys: ['API_TOKEN'],
    description: 'Manage Hostinger hosting, domains, DNS and VPS from Aadhi (deployment agent).'},
  {id: 'linear', name: 'Linear (OAuth)', icon: '📐', category: 'Productivity', type: 'stdio', command: 'npx', args: ['-y', 'mcp-remote', 'https://mcp.linear.app/mcp'],
    description: 'Issues and projects in Linear. Opens your browser to sign in.'},
  {id: 'atlassian', name: 'Jira & Confluence (OAuth)', icon: '🔷', category: 'Productivity', type: 'stdio', command: 'npx', args: ['-y', 'mcp-remote', 'https://mcp.atlassian.com/v1/sse'],
    description: 'Jira issues and Confluence pages through Atlassian\'s hosted MCP server. Opens your browser to sign in.'},
  {id: 'custom-http', name: 'Custom remote MCP', icon: '🌍', category: 'Custom', type: 'http', custom: true, envKeys: ['token'], tokenLabel: 'Bearer token (optional)',
    description: 'Any Streamable HTTP MCP endpoint, such as your own agents or a partner service.'},
  {id: 'custom-stdio', name: 'Custom local MCP', icon: '⚙️', category: 'Custom', type: 'stdio', custom: true,
    description: 'Any MCP server program on this computer (node, python, uvx, docker...).'},
];

module.exports = {PRESETS};
