# Aadhi platform overview

Aadhi is one agentic platform served from one codebase and one deployment:

| Surface | Where | What it is |
|---|---|---|
| Public website | `https://aadhi.online/` | Product story, solutions, pricing, FAQ and demo requests |
| Marketplace | `https://aadhi.shop/` | Curated catalogue of Aadhi agents, tools and solution packs |
| Workspace | `https://aadhi.online/workspace` and the pages below | Sign-in, organizations, every agent and tool |
| MCP server | `https://aadhi.online/mcp` | Aadhi tools for external AI clients (token-scoped) |
| Published apps | `https://aadhi.online/sites/<name>/` | Apps built and published by the App Builder |

Host routing lives in `services/core/main.py`: requests for `AADHI_SHOP_HOSTS`
(default `aadhi.shop,www.aadhi.shop`) get the marketplace at `/`, every other
host gets the public website. All hosts share the same API, so forms and the
catalogue call `/api/...` on their own origin.

## Workspace map

| Page | Path | Purpose |
|---|---|---|
| Overview | `/overview` | Entry point to every product |
| Workspace dashboard | `/app` | Runs, approvals, schedules and AI usage at a glance |
| ERP Agent | `/erp` | Purchasing, payables and inventory review (see below) |
| App Builder | `/builder` | Describe, build, preview, refine and publish web apps |
| Marketplace | `/marketplace` | Install and manage packages for the organization |
| Agent Studio | `/agents` | The 159-role agent catalogue and what each can run today |
| Tasks & schedules | `/automation` | Task drafts, plans and recurring runs |
| Application Factory | `/factory` | Source bundles and static checks |
| Integrations & MCP | `/integrations` | Connectors (ERP/CRM/MCP) and MCP access tokens |
| Control Tower | `/control-tower` | Organization-wide runs, approvals and schedules |
| Agent Tower | `/agent-tower` | Per-agent readiness, approvals, runs and errors |
| Execution Monitoring | `/runs` | Run history, step results, stop and resume |
| Team | `/settings` | Members, roles and invitations |

## Governance model

- **Plans before actions.** Every agent run starts as a plan. Owners and admins
  approve; members can draft and ask. Nothing executes before approval.
- **Tenant isolation.** Every API call checks organization membership; data,
  runs, files, installs and published apps are scoped to the organization.
- **Audit.** Plans, approvals, runs, step results, dataset fingerprints and
  requisition approvals are stored and visible in the Control Tower, Agent Tower
  and Execution Monitoring.
- **Sandboxed apps.** Published apps are served with a CSP sandbox (no access to
  the workspace origin, no network calls) and an in-memory storage shim.

## Flagship agents

### ERP Operations Agent (`services/core/erp_agent.py`)
Read-only review over a tenant dataset (sample company or CSV import):
three-way invoice match (2% price tolerance, duplicate detection), overdue
purchase-order lines, reorder suggestions net of incoming supply (rounded to
reorder multiples), vendor on-time scorecard, stock-count variance, spend by
category and an AI summary that falls back to a rules-based summary if the
model is unavailable. Owners/admins can approve suggested requisitions from a
finished run.

### App Builder & Deploy Agent (`services/core/application_factory.py`, `sites.py`)
Plan approval, whole-app generation (`index.html`, `styles.css`, `app.js`),
static checks (missing files, remote resources, unloaded scripts), signed
one-hour previews, versioned change requests and publishing to a live URL.

## Marketplace (`services/core/marketplace.py`)
Aadhi-managed packages only. `available` packages install to the organization
(owner/admin, idempotent) and open the matching workspace page. `preview`
packages collect early-access requests (validated, honeypot-protected, rate
limited to 5 per client per 10 minutes). Owners can read requests at
`GET /api/tenants/{tenant}/access-requests`.

## Agent Tower (`services/core/agent_tower.py`)
Combines the catalogue, the runtime registry, tenant plans, the execution queue
and marketplace installs into one row per agent: health (needs attention,
awaiting approval, running, ready, planned), approvals waiting, runs by status,
success rate, last activity and last error. No figures are estimated.

## Models
`services/core/ai_gateway.py` routes to local Ollama (default `qwen3:8b`),
OpenAI-compatible endpoints or Claude through the official Anthropic SDK
(`claude-opus-5-5`, streaming, server-side refusal fallback enabled). Routes are
configured with `AADHI_AI_ROUTES`; the App Builder uses `AADHI_FACTORY_MODEL`
when set. See `deploy/vps1/platform.env.example`.

## Key API endpoints

| Area | Endpoints |
|---|---|
| Marketplace | `GET /api/marketplace/packages`, `GET/POST/DELETE /api/tenants/{t}/marketplace/installs/{package}` |
| Requests | `POST /api/access-requests`, `GET /api/tenants/{t}/access-requests` |
| Agent Tower | `GET /api/tenants/{t}/agent-tower` |
| ERP | `/api/tenants/{t}/erp/datasets[/sample|/{id}]`, `/erp/requisitions`, `/erp/runs/{run}/requisitions` |
| Sites | `/api/tenants/{t}/sites`, `/artifacts/{a}/preview-token`, `/sites/{slug}/` |
| Connectors & MCP | see [integrations-and-mcp.md](integrations-and-mcp.md) |
