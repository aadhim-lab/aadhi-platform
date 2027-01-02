# Integrations and MCP

AADHI works in both directions of the Model Context Protocol (MCP).

## AADHI uses your systems (connectors)

Open **Integrations & MCP** in the workspace. Owners and admins add connectors from the directory:

| Kind | Examples |
|---|---|
| Built-in | AADHI Sample ERP (sandbox purchase orders, inventory, suppliers, three-way match, requisitions) |
| Remote MCP servers | Custom MCP server, GitHub, Microsoft Learn, AWS Knowledge, Cloudflare Docs, DeepWiki, Context7, Hugging Face, Stripe, Linear, Notion, Sentry |
| REST / OData | SAP S/4HANA OData, Dynamics 365, Oracle Fusion, Salesforce, ServiceNow, Microsoft Graph, HubSpot, Jira, Slack, outgoing webhook, custom REST, custom OData |

Governance:

- Read tools are enabled by default. Write tools stay disabled until an owner or admin enables them, and only owners and admins can call them.
- Credentials are encrypted at rest with Fernet (`AADHI_CONNECTOR_KEY`, or a key file generated next to the database) and are never returned by the API.
- Outbound calls require HTTPS on port 443, resolve once, refuse private, loopback, link-local and metadata addresses, never follow redirects, and cap response size and time. Set `AADHI_CONNECTOR_PROXY` to route egress through an operator proxy. `AADHI_CONNECTOR_ALLOW_PRIVATE=1` is for local development and tests only.
- Each connector has a per-minute rate limit. Read calls retry on network errors, 429 and 5xx.
- Every configuration change and tool call is recorded in the Activity tab (argument names only, never values).
- Connection tests verify credentials. For MCP servers they also discover tools, mapping `readOnlyHint` to read access.

The MCP client speaks the Streamable HTTP transport (JSON and SSE responses, session ids, protocol versions 2025-03-26 to 2025-11-25).

## AI clients use AADHI (AADHI as an MCP server)

Endpoint: `POST /mcp` (Streamable HTTP, stateless JSON). Create an access token in **Integrations & MCP → AI clients**. Tokens are per user and organization, scoped `read` or `write`, expire after 1 to 365 days, are stored hashed, and can be revoked.

Tools: `search_agents`, `workspace_summary`, `list_tasks`, `get_task_plans`, `list_runs`, `list_applications`, `list_connector_tools`, `call_connector_tool`, and (write scope) `create_task`. Resources: `aadhi://agents/catalogue`, `aadhi://workspace/summary`. Prompts: `erp_exception_review`, `automate_business_task`.

Plans created by AI clients still wait for approval in the workspace. Set `AADHI_PUBLIC_URL` so the UI shows the public endpoint, and `AADHI_MCP_ALLOWED_ORIGINS` for browser-based clients.

```sh
claude mcp add --transport http aadhi https://YOUR_HOST/mcp --header "Authorization: Bearer aadhi_mcp_..."
```

Claude Desktop (via `mcp-remote`), Cursor, VS Code, the OpenAI Responses API and the Claude API MCP connector are shown with ready-to-copy configuration in the UI.

Not yet available: OAuth sign-in for claude.ai and ChatGPT web connectors, OAuth flows for connectors that only accept OAuth (enter an access token instead), stdio MCP servers, and the customer-side private gateway.
