# Outside agents on Aadhi: n8n, Hermes Agent and others

Outside agent tools reach Aadhi in two ways, both with the same Aadhi
access token:

| Need | Endpoint | Protocol |
|---|---|---|
| A model | `https://aadhi.online/api/openai/v1` (model `aadhi-universe`, `auto`, a provider mode or `provider:model`) | OpenAI Chat Completions, with streaming and tool calling |
| Aadhi's tools (ERP/CRM connectors, tasks, built agents) | `https://aadhi.online/mcp` | MCP Streamable HTTP |

A request runs as the token's user in the token's organization, with that
organization's model policy, plan, daily quota and rate limit. Plans that
agents create still wait for approval in the workspace.

## The other direction: Aadhi hands work to them

In **Integrations**, an organization connects its own n8n workflow (`rest_n8n`, the
Production URL of a POST Webhook node), all n8n workflows made available over MCP
(`mcp_n8n`), a Hermes gateway (`rest_hermes`) or an OpenClaw gateway
(`rest_openclaw`). The coordinator in **Orchestration** can then give them a step.
Their tools are write tools: off until an admin allows them, and each task waits
for approval unless allowed from now on. The address must be public HTTPS. A
Hermes or OpenClaw key gives full control of that agent's machine, so use one that
is set apart for this work.

Organizations without their own can turn on one that Aadhi runs: see
[ready-made helpers](ready-helpers.md).

## Tokens

Create one in **Integrations → AI clients** (or with
`mcp_server.create_token(...)` in the API container). A token is per user and
organization, `read` or `write`, lasts 1 to 365 days, is stored hashed, and can
be revoked at any time. Write tools need a `write` token and an owner or admin.

MCP tools: `search_agents`, `workspace_summary`, `list_tasks`, `get_task_plans`,
`list_runs`, `list_applications`, `list_connector_tools`, `call_connector_tool`,
`list_custom_agents`, `get_custom_agent_run`, and with write scope
`create_task` and `run_custom_agent`.

## What runs today (vps2, `72.62.44.219`)

The "Aadhi Universe" organization holds the agents' token. It is connected to
the company's real ERP (the same connector the agents read 52 products from)
with read and write tools enabled. The token is `write` scope for 90 days from
20 Dec 2026. See [rotation](operations-runbook.md#rotate-the-agents-token).

### n8n: `https://n8n.aadhi.io`

- Docker container `n8nio/n8n`, bound to `127.0.0.1:5678` on vps2, behind nginx with a Let's Encrypt certificate. Timezone `Asia/Kolkata`. Diagnostics and personalization are off. Its encryption key is in a root-only env file on vps2.
- Credentials, ready to use in workflows:
  - **Aadhi Universe** (OpenAI type): base URL `https://aadhi.online/api/openai/v1` and the token as the API key. Use it in the AI Agent and OpenAI nodes with model `aadhi-universe`.
  - **Aadhi MCP**: `https://aadhi.online/mcp` with `Authorization: Bearer <token>`. Use it in the MCP Client Tool node.
- The test workflow "Aadhi Universe test" (inactive) posts one chat completion and should reply `READY`. Run it after a deploy or a token change.

### Hermes Agent

- Installed for the non-root user `aadhi-agent` on vps2. It runs as an always-on systemd service with `Restart=always` and no messaging accounts connected.
- Model: custom provider, base URL `https://aadhi.online/api/openai/v1`, model `aadhi-universe`, API key from `AADHI_TOKEN` in `/etc/aadhi/agents.env`.
- MCP server `aadhi`: Streamable HTTP at `https://aadhi.online/mcp` with the Bearer token. Hermes sees Aadhi's 12 tools.
- `~aadhi-agent/.hermes/config.yaml` is mode 600.
- Known limit: on the local CPU model alone, Hermes can't finish a multi-step ERP task well. Each step is slow and the small model misuses tools. A DeepSeek or Claude key fixes this, because Aadhi Universe then routes agent turns to a cloud model.

## Connecting another tool

| Tool | Setting |
|---|---|
| Any OpenAI-compatible client (Goose, OpenCode, Open WebUI, marimo, Onyx) | Base URL `https://aadhi.online/api/openai/v1`, API key = Aadhi token, model `aadhi-universe` |
| Claude Code | `claude mcp add --transport http aadhi https://aadhi.online/mcp --header "Authorization: Bearer <token>"` |
| Claude Desktop, Cursor, VS Code | Copy the ready config from **Integrations → AI clients** |

Long agent turns on the local model can stay silent for minutes. The API sends
SSE keep-alive comments so connections stay open. If a client still times out,
raise its own read timeout.

Not run as a shared service: OpenClaw. It's a personal assistant with broad
access to the machine it runs on, which is unsafe on a server that several
organizations share.
