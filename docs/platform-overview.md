# Aadhi platform overview

Aadhi is one agentic platform served from one codebase and one deployment:

| Surface | Where | What it is |
|---|---|---|
| Main website | `https://aadhi.io/` (also `https://aadhi.online/`) | Product story, AI Browser downloads (Windows, Android, iPhone soon), pricing, FAQ and demo requests |
| Marketplace | `https://aadhi.shop/` | Curated catalogue of Aadhi agents, tools and solution packs |
| Workspace | `https://aadhi.online/workspace` and the pages below | Sign-in, organizations, every agent and tool |
| MCP server | `https://aadhi.online/mcp` | Aadhi tools for external AI clients (token-scoped) |
| Published apps | `https://<name>.aadhi.online/` (fallback `https://aadhi.online/sites/<name>/`) | Apps built and published by the App Builder. Custom domains: contact us |

Host routing lives in `services/core/main.py`: requests for `AADHI_SHOP_HOSTS`
(default `aadhi.shop,www.aadhi.shop`) get the marketplace at `/`, every other
host gets the public website. All hosts share the same API, so forms and the
catalogue call `/api/...` on their own origin.

## Workspace map

The left menu shows what people use every day. Everything else is under **More**, which stays closed until it is needed.

| Group | Page | Path | Purpose |
|---|---|---|---|
| | Home | `/app` | One box for what you want done, the first steps, then approvals, counts and recent activity |
| Work | Give an agent work | `/actions` | Connect your system, say what you need, check it, see the result. Also from Excel, CSV or a shared Google link |
| Work | Orchestration | `/orchestration` | Give a goal, or draw the plan yourself; see and change what every agent does now and next |
| Work | Approvals | `/control-tower` | Approvals from every agent, organization-wide runs and schedules (Control Tower), and work allowed from now on |
| Work | Activity | `/runs` | Every run from every agent: steps or technical log, filters, stop all agents and turn them back on |
| Build | Agent Builder | `/agent-builder` | Start from a ready-made use case for your business, or describe your own agent |
| Build | My agents | `/my-agents` | Agents the organization built: last result, run now, pause, open, remove |
| Build | App Builder | `/builder` | Describe, build, preview, refine and publish business apps |
| Build | My apps | `/factory` | Apps you have built, templates, and source bundles for developers |
| Set up | Connect your systems | `/integrations` | API connectors (SAP, Dynamics, Salesforce, REST, MCP) and links for AI apps (MCP) |
| More | Demo agents | `/demo-agents` | Try agents on real public data, without any setup |
| More | Tasks & schedules | `/tasks` | Describe a job, approve the plan, run now or on a schedule |
| More | ERP Agent | `/erp` | Work in your own ERP, or review ERP data (read-only) |
| More | Agent library | `/agents` | The agent catalogue and what each can run today |
| More | Marketplace | `/marketplace` | Install packages for the organization |
| More | Agent Tower | `/agent-tower` | Agents in use: status, approvals, runs and errors |
| More | Team | `/settings` | Members, roles and invitations |
| More | Plan & billing | `/billing` | Trial, plans, payments and invoices |
| More | AI models | `/ai-hub` | Which AI models your package includes, usage today |
| More | Workspace settings | `/security` | Environment label, roles and permissions, policies |

The environment label (Sandbox, Development, Test, Production) is shown to the team. It does not restrict which connected systems agents can reach.

The bell in the header shows notifications (approval needed, run finished, records posted, plan requests).
The AI Browser is not part of the web workspace; it ships as the desktop and Android apps (downloads on aadhi.io).

## Agents in your own systems (`services/core/agent_actions.py`, `webapp_connector.py`)

Generic for any customer system; nothing is specific to one ERP.

1. **Connect once.** The *Your web application (no API needed)* connector (`webapp_forms`) takes the address,
   a sign-in user and password (encrypted). Aadhi signs in like a browser, follows menu links that look like
   add/create/new forms and turns every data-entry form into a tool (`submit_<form>`), plus `read_page`.
   Systems with an API use the REST/MCP/SAP/Dynamics/Salesforce connectors instead.
2. **Enable writes.** Write tools are off until an owner/admin enables each one.
3. **Describe the work.** "Create 5 new customers from this week's trade-show contacts in Chennai". The agent
   prepares records against the form's real fields with the organization's model (rules-based fallback).
4. **Approve.** Records are editable; approval happens on the page, in Control Tower or on the dashboard.
5. **Post and notify.** The worker posts each record with fresh CSRF values, reads the system's answer
   (JSON status or on-page alert) and marks each record succeeded/failed; the batch is
   succeeded, partial or failed. A notification is sent and the run appears in Execution Monitoring.

Tested against a local fake ERP (`tests/test_agent_actions.py`) and the bdtask Sales ERP demo
(`saleserplatest.bdtask-demo.com`): sign-in, 17 forms discovered (customers, suppliers, products, employees,
quotations...). That demo refuses all writes ("This is a demo project. Data modification is not allowed."),
which Aadhi reports per record.

**Read and email actions.** Besides form posting, discovery turns list pages ("Manage Customers") into read tools
(`list_<page>`). Asking "List our customers in Chennai" reads the list and answers with a table and CSV download;
"Email each of these customers about the new price list" reads the list, drafts one email per recipient and waits for
approval. Approved emails go out through the organization's email connection (SMTP mailbox such as Hostinger, or
Resend, Brevo, SendGrid) or, when none is connected, to the sandbox outbox. The Records box is gone: the agent decides
how many records the instruction needs, and changing the agent picks a matching action.

## Tasks & schedules (`services/core/task_center.py`, `orchestrator.py`, `scheduling.py`)

- **Any agent can take a task.** All catalogue agents run: structured data agents (forecast, statistics, CRM/ERP
  summaries) and expert agents that answer in formatted Markdown. Plain language is accepted everywhere.
- **Let AI choose.** The planner picks the agents with the organization's model and falls back to a keyword router,
  so a plan is always produced.
- **Tasks are selectable.** Each task opens with its plan, every run's result (charts, tables, Markdown, CSV
  download), run again, schedules and archive. `/tasks?task=<id>` links straight to it.
- **Schedules.** Every hour, day, weekday, week (day and time), month or a custom interval, in IST, with run now,
  pause and remove. Each run notifies the organization with a link to the result.
- **Control Tower.** Approving a task's plan in Control Tower also starts it ("Approve and run").

## App Builder and Application Factory (`artifacts.py`, `application_factory.py`, `builder_apps.py`)

- **Builds survive leaving the page.** With `AADHI_BUILDS_IN_WORKER=1` (set for VPS1) builds are queued and run in
  the worker with a heartbeat. A build interrupted by a restart resumes from its checkpoint, up to
  `AADHI_BUILD_MAX_ATTEMPTS` (8) times. See [agents and App Builder](agents-and-app-builder.md#app-builder-engine). The page resumes a running build and a
  notification links back to the app when it is ready.
- **App types.** Business app (App Kit), website, online store (WooCommerce-style), camera scan to Excel/PDF,
  flowchart/architecture diagrams, trading dashboard (paper trading), currency exchange, and source projects:
  3-tier web app, microservices, Web3/Solidity dApp, Flutter (Dart) and Android (Kotlin). Source projects include a
  README, `aadhi-project.json` and an overview page used as the preview.
- **Your apps.** Every app is listed with its versions, build state and live address. Open one to edit and
  republish; `/builder?app=<plan>` links straight to it.
- **Get the code.** Download any version as a zip, or push it to the customer's GitHub (connect GitHub in
  Integrations with a token): Aadhi creates the repository if needed and commits every file in one commit.
- **Application Factory** lists the same apps with open and edit, reuse as a new app, download and remove.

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
Plan approval, then the model writes an **App Kit spec** (`services/core/app_kit/`): entities, fields,
realistic sample records and dashboard metrics/charts as JSON. A hand-built runtime (`kit.js`, `kit.css`)
renders it as a complete app: sidebar navigation, dashboard with KPI cards and bar/donut/line charts,
sortable/searchable/paginated tables, kanban board, calendar, add/edit forms with validation, detail drawer
with related records, CSV import/export, JSON backup, dark mode and a phone layout. Small local models write
reliable JSON, so quality no longer depends on a large model. Change requests edit the spec (sample records are
kept). `AADHI_FACTORY_MODE=code` restores free-form HTML/CSS/JS generation. Static checks, signed previews,
versions and publishing to `https://<name>.aadhi.online/` are unchanged.

## Agent addresses (`services/core/agent_hosts.py`)

Every agent in a workspace has its own address: `<workspace>-<agent>.aadhi.online`, for example
`acme-erp.aadhi.online`, `acme-apps.aadhi.online` or `acme-collections-agent.aadhi.online` for an agent made in
Agent Builder. The address opens the workspace scoped to that agent: after sign-in it selects the organization
and goes straight to the agent, with a banner naming the agent and workspace. Teams can bookmark, share,
monitor and support each agent separately.

- **Why one label (`acme-erp`) and not two (`erp.acme`)**: the existing `*.aadhi.online` DNS record and wildcard
  certificate cover it, so a new agent or workspace needs no DNS or certificate work. A two-level name would
  need a wildcard certificate per workspace.
- **Workspace name**: made from the organization name and unique across Aadhi. Owners and admins can rename it in
  Agent Tower → Agent addresses; every agent address moves with it.
- **No clashes**: agent addresses and published app addresses share one namespace and are checked against each other.
- **Privacy**: the public lookup (`GET /api/agent-host`) returns the agent and workspace names only; the
  organization id is returned only to signed-in members.
- **Routing**: nginx sends `*.aadhi.online` to the platform first; the platform serves agent addresses and published
  apps, and anything else falls back to the existing customer sites.

## Autonomous agents and autopilot (`services/core/agent_builder.py`, `agent_templates_more.py`)

Agents built in Agent Builder run on their own schedule end to end: read their sources, check, plan, then stop only
for approval before acting, and report back with a notification. **Autopilot** (optional, per agent) lets the agent
act on routine, non-urgent items up to a limit by itself; urgent or held items and anything above the limit still
wait for an owner or admin. Set it in plain language ("automatically send reminders under ₹1 lakh") or on the agent.
Every autopilot action is recorded as approved by `policy:autopilot` in the audit log.

Ready-made agents: Bill Payment, Collections, Reorder, Spend Audit, **GST & Compliance** (statutory calendar,
GSTR-2B reconciliation), **Cash Flow** (13-week forecast with shortfall warning), **Sales Follow-up**,
**Customer Support** (triage, response-time tracking, reply drafts) and **Payroll Check**. They run on the Aadhi
sandbox data until the organization's systems are connected.

**Live agents.** *Website Monitor* checks the organization's sites over HTTPS (status, response time, required text,
page changes since the last run) and *Currency Watch* reads ECB reference rates (Frankfurter, `api.frankfurter.dev`; AED and SAR from their US dollar pegs) and flags moves
above a threshold. Both work on real data from the first run and raise alerts to the organization after approval.
Schedules can be every N minutes or hours, daily, on weekdays, weekly or monthly.

**Connect your systems.** Every agent lists the systems it needs (for example, Bill Payment needs where the bills are
and a RazorpayX payout account, with email for remittance advice optional), shows which are connected and links
straight to the connector setup (`/integrations?connect=<template>`). A responsibility note explains that the
organization is responsible for actions on accounts it connects, that agents act only on approved items, and that
everything is audited.

**Own data for finance agents** (`services/core/agent_sources.py`). Bill Payment and Collections can read the
organization's own list (any connected read tool: a web app list page, Google Sheet, REST/OData endpoint, MCP tool).
Rows are matched by column names (payee/vendor, amount, due date, bill or invoice number, email, `fund_account_id`).
Approved bills are paid through the connected RazorpayX account (IMPS up to ₹5 lakh, NEFT above) when the row has a
fund account; otherwise they are approved for manual payment. Approved reminders are emailed through the chosen email
connection. Autopilot is off for agents on their own data, so every payment and message waits for a person. The other
finance agents (GST, cash flow, payroll, reorder, spend audit) still use sample data.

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

## Models and plans (`services/core/ai_gateway.py`, `ai_plans.py`)
`ai_gateway.py` routes to local Ollama (default `qwen3:8b`, hosted by Aadhi on VPS2), OpenAI-compatible
endpoints or Claude through the official Anthropic SDK (streaming, server-side refusal fallback). Routes are
configured with `AADHI_AI_ROUTES`.

Every organization starts on **Aadhi Free** (the Aadhi-hosted open model). **Aadhi Pro** and **Enterprise**
are requested from *AI models & plan* (`POST /api/tenants/{t}/ai-plan/requests`, owner/admin; notifies the
organization) and switched on by the operator (`ai_plans.set_plan`). For paid organizations, App Builder,
Application Factory and agents preparing records use `AADHI_PREMIUM_MODEL` (a route alias, e.g. Claude) when
that route and its key are configured; otherwise they stay on the default model. Claude and ChatGPT have no
free API tier, which is why premium models come with a paid package.

## AI models and Integrations pages

- **How Aadhi picks models** (AI models & plan): one organization-wide choice that matches the AI router modes in
  [ai-routing.md](ai-routing.md): Auto, Aadhi LLM, Claude, OpenAI, DeepSeek and Local. Auto, Aadhi LLM and Local are
  included in Aadhi Free; Claude, OpenAI and DeepSeek come with Pro. Each choice shows whether the operator has set
  up that provider. `ai_plans.mode_of(tenant)` gives the router the effective mode.
- **Allow cloud model providers**: turning it off keeps every request (assistant, agents, App Builder) on the
  Aadhi-hosted model; `model_for` then never returns a premium cloud route. Owners and admins only.
- **Integrations & MCP**: the directory shows which connectors are already connected and what each needs
  (token, API key, user name and password); the Connected tab lists connections that need attention and has a
  "Test all connections" health check. `/integrations?connect=<template>` opens a connector's setup directly.

## Key API endpoints

- `GET /api/agent-host` · `GET /api/tenants/{t}/agent-hosts` · `PUT /api/tenants/{t}/agent-hosts/workspace` (agent addresses)


| Area | Endpoints |
|---|---|
| Marketplace | `GET /api/marketplace/packages`, `GET/POST/DELETE /api/tenants/{t}/marketplace/installs/{package}` |
| Requests | `POST /api/access-requests`, `GET /api/tenants/{t}/access-requests` |
| Agent Tower | `GET /api/tenants/{t}/agent-tower` |
| ERP | `/api/tenants/{t}/erp/datasets[/sample|/{id}]`, `/erp/requisitions`, `/erp/runs/{run}/requisitions` |
| Sites | `/api/tenants/{t}/sites`, `/artifacts/{a}/preview-token`, `/sites/{slug}/` |
| Agents in your systems | `GET /api/agent-actions/agents`, `/api/tenants/{t}/agent-actions[/targets|/{id}|/{id}/records]` |
| Tasks | `GET /api/tenants/{t}/tasks`, `GET /tasks/{job}`, `POST /tasks/{job}/runs`, `POST /tasks/{job}/archive`, `POST /schedules/{id}/run` |
| App Builder | `GET /api/tenants/{t}/builder/apps`, `DELETE /builder/apps/{plan}`, `GET /github/connections`, `POST /artifacts/{a}/github`, `GET /artifacts/{a}/archive` |
| Agent addresses sign-in | `POST /api/session/handoff`, `POST /api/session/handoff/redeem`, `GET /api/tenants/{t}/agent-hosts/{label}/summary` |
| Approvals, activity, notifications | `GET /api/tenants/{t}/approvals`, `POST /approvals/{kind}/{id}`, `GET /activity`, `GET /notifications`, `POST /notifications/read` |
| AI plan | `GET /api/tenants/{t}/ai-plan`, `POST /ai-plan/requests`, `PUT /ai-plan/settings` (`mode`, `allow_cloud`) |
| Connectors & MCP | see [integrations-and-mcp.md](integrations-and-mcp.md) |
