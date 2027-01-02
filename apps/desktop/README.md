# Aadhi Desktop

Aadhi Desktop is the Windows (and Linux/macOS development) client for Aadhi: an
AI workspace, an AI-first browser, business agents, code tools and an MCP hub in
one app. It is built with Electron.

## What it does

| Area | Capability |
|---|---|
| Chat | Streaming conversations with tool use. Models: Anthropic Claude (official SDK), OpenAI, any OpenAI-compatible endpoint (OpenRouter, Groq, Azure, LM Studio), local Ollama, or the Aadhi workspace assistant. |
| AI Browser | Chromium tabs with tracker blocking, downloads, find, zoom. The Aadhi AI side panel summarises, extracts facts, explains, translates, finds action items and drafts replies for the open page. The agent can open, read, click and type on pages (clicks and typing need approval; password fields are never typed). |
| Agents | Searchable Aadhi agent catalogue (ERP, CRM, finance, inventory, analytics, app factory…). Run a task with sample data, then review, approve and execute it. |
| Tasks & Approvals | Plans waiting for review, approve/reject, queue execution, run results and cancellation from the Aadhi workspace API. |
| Projects & Files | Explicit folder sharing. Browse, search names and contents, create files and folders. Nothing outside shared folders is reachable. |
| Code Editor | CodeMirror 6 with syntax highlighting, Ctrl+S, and AI Explain / Review & fix / Write tests. |
| Terminal | Sandboxed runner inside shared folders: allow-listed programs only, no pipes, redirects or chaining, time limit, stop button. |
| Connectors & MCP | MCP client for local (stdio) and remote (Streamable HTTP / SSE) servers, with 18 ready-made connectors: MCP test server, Filesystem, Memory, Sequential Thinking, Playwright, GitHub, Context7, Supabase, PostgreSQL, Notion, Slack, Brave Search, Stripe, Hostinger, Linear (OAuth), Jira & Confluence (OAuth) and custom local or remote servers. Credentials are encrypted with the OS account. |
| Aadhi as an MCP server | Aadhi exposes its tools (agents, AI browser, files, terminal, web, and every connected connector) at `http://127.0.0.1:7821/mcp` with a bearer token. One click adds Aadhi to Claude Desktop (through a bundled stdio bridge); copy-ready config for Claude Code, Cursor/Windsurf and VS Code; ChatGPT developer-mode connectors through an HTTPS tunnel. Every risky call from any app asks for approval in the Aadhi window. |
| Desktop shell | Tray icon, single instance, notifications, `aadhi://` deep links (`aadhi://chat?q=…`, `aadhi://open?url=…`), Ctrl+K command palette, light/dark/system theme, diagnostics export. |

## First page, free trial and plans

The app opens on the AI Browser; Home is next in the sidebar. Browsing is free and needs no account.
Agents, tasks and approvals need an account. A new account gets a free trial (7 days), and after that
the organization needs a plan, which people ask for with **Request for quote**.

The server decides: it answers changes with `402 subscription_expired` once a trial or plan has ended.
The app reads the state from `/api/me` and shows it on the new-tab page, Agents, Tasks & Approvals, the
sidebar and Settings → Workspace. Servers that report no plan show nothing.

## Run from source

```sh
cd apps/desktop
npm ci
npm start
```

Settings → Workspace connects to an Aadhi server (default `https://aadhi.online`;
for the local preview use `http://127.0.0.1:18080`). Settings → AI models takes
API keys or an Ollama address.

## Test

```sh
npm test                      # unit tests (sandbox, approvals, secrets)
# end-to-end: needs the Aadhi API on 127.0.0.1:18080 and a display
xvfb-run -a node test/e2e.js /tmp/aadhi-screens
```

The end-to-end test signs up, runs the ERP agent through review and execution,
chats with tool use, summarises a page in the AI browser, edits and saves a
file, runs and blocks terminal commands, connects the MCP reference server,
calls Aadhi's MCP server over HTTP (including an approval) and through the
Claude Desktop stdio bridge.

## Windows installer

```sh
npm run package:win           # needs makensis, zip, unzip
```

Produces `build/Aadhi-Setup-<version>.exe` (per-user install, no admin rights,
Start Menu and desktop shortcuts, `aadhi://` protocol, Installed apps entry) and
a portable zip. The installer is unsigned until an Authenticode certificate is
configured, so Windows SmartScreen shows "More info → Run anyway". CI
(`.github/workflows/aadhi-desktop-app.yml`) builds it, runs the end-to-end test,
installs it silently on Windows, launches a smoke check and uninstalls it.

Local MCP connectors start with `npx`, so install Node.js LTS once on the PC.
