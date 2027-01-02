# Aadhi architecture

This page describes the system that runs today on aadhi.online, aadhi.io and
aadhi.shop. It also covers the five-VPS target it is moving towards. For
step-by-step operations, see the [operations runbook](operations-runbook.md).

Aadhi is one Python codebase (`services/core`) behind one web front end
(`apps/workspace`). The same image runs as the **API** and as the **worker**.
Everything else connects to those two through HTTPS: the desktop and mobile
apps, n8n, Hermes Agent and other outside agents.

## Live system (December 2026)

```mermaid
flowchart LR
    subgraph Clients
        Web["Browser: aadhi.online / aadhi.io / aadhi.shop"]
        Desk["Aadhi Desktop (Windows)"]
        Mob["Android / iPhone browsers"]
        Ext["n8n, Hermes Agent, Goose, OpenCode, Claude Code..."]
    end
    subgraph VPS1["vps1: gateway + platform"]
        NGX["nginx :443 (TLS)"]
        API["api container (uvicorn, 2 workers) :18100"]
        WRK["worker container"]
        VOL[("platform_data volume: SQLite + connector key")]
        TUN["SSH tunnel 127.0.0.1:11435"]
    end
    subgraph VPS2["vps2: local AI + agent host"]
        OL2["Ollama :11434 (qwen3:8b)"]
        N8N["n8n (Docker) behind nginx: n8n.aadhi.io"]
        HER["Hermes Agent (systemd, user aadhi-agent)"]
    end
    subgraph VPS3["vps3: second model server"]
        OL3["Ollama :11434 (same models)"]
    end
    Cloud["Cloud models: Claude, OpenAI, DeepSeek, Ollama Cloud"]

    Web --> NGX
    Desk --> NGX
    Mob --> NGX
    Ext -->|"/api/openai/v1 and /mcp, Bearer token"| NGX
    N8N --> NGX
    HER --> NGX
    NGX --> API
    API <--> VOL
    WRK <--> VOL
    API --> TUN --> OL2
    WRK --> TUN
    API -->|AADHI_AI_EXTRA_BASE_URLS| OL3
    WRK --> OL3
    API --> Cloud
    WRK --> Cloud
```

| Host | What runs there | Notes |
|---|---|---|
| vps1 | nginx (TLS for every public domain), `api` and `worker` containers from `deploy/vps1/docker-compose.yml`, the SQLite data volume, the old Next.js app at `legacy.aadhi.online` and Traefik for older customer sites | The only public entry point for the platform. The API binds to `127.0.0.1:18100`. Deploys and backups happen here. See [Deploying on VPS1](deploy-vps1.md). |
| vps2 | Ollama (the "local" model, `qwen3:8b`), n8n at `https://n8n.aadhi.io`, Hermes Agent as an always-on service | The firewall allows SSH, 80/443 for n8n, and the Ollama port only from vps1. vps1 reaches Ollama through an SSH tunnel on `127.0.0.1:11435`. |
| vps3 | A second Ollama server with the same models | Added on 20 Dec 2026. The firewall allows the Ollama port only from vps1. The platform uses it once `AADHI_AI_EXTRA_BASE_URLS` names it (see the [runbook](operations-runbook.md#3-add-a-local-model-server)). |
| vps4 | Idle | Reserved for isolated browser and build runtimes. |
| vps5 | Self-hosted GitHub Actions runner | Runs the [integration workflow](../.github/workflows/aadhi-integration-tests.yml) (PostgreSQL migration and restore, Compose startup, sandbox checks). |

### Host inventory

All hosts are Hostinger VPSs running Ubuntu. Passwords, keys and tokens are never
written here. They stay on the hosts and in the operators' private notes.

| Host | Public IP | Hostinger VM | CPU / RAM | Access | Open inbound ports |
|---|---|---|---|---|---|
| vps1 | `69.62.81.165` | | | SSH (operators' keys) | 22, 80, 443 |
| vps2 | `72.62.44.219` | | 8 cores / 31 GB | SSH | 22, 80, 443 (n8n). 11434 only from vps1. |
| vps3 | `179.197.253.154` | 2115473 | 8 cores / 31 GB | SSH as root (key) or `claudeuser` | 22. 11434 only from vps1. |
| vps4 | `72.60.83.77` | 2115474 | 8 cores / 31 GB | SSH as root (key) or `claudeuser` | No firewall yet. Nothing runs there. |
| vps5 | `72.61.64.66` | 1148803 | 8 cores / 32 GB | SSH as root (key) or `claudeuser` | No firewall yet. Docker and Traefik template, CI runner. |
| spare | `72.61.202.23` | | 4 cores / 16 GB | | Not part of the platform |

DNS for `aadhi.io` is managed in Hostinger.
`aadhi.io`, `aadhi.online`, `aadhi.shop` and `*.aadhi.online` point to vps1, and
`n8n.aadhi.io` points to vps2.

### Domains and routing

nginx on vps1 sends these hosts to the platform API. `services/core/main.py`
then picks the page by host:

| Host | Served as |
|---|---|
| `aadhi.io`, `www.aadhi.io` | Company website, downloads, pricing |
| `aadhi.online`, `www.aadhi.online` (`AADHI_APP_HOSTS`) | The workspace app (`/` opens the workspace), the API, `/mcp` and `/api/openai/v1` |
| `aadhi.shop`, `www.aadhi.shop` (`AADHI_SHOP_HOSTS`) | Marketplace |
| `<name>.aadhi.online` | Published App Builder apps. A 404 falls back to Traefik for older customer sites. |
| `n8n.aadhi.io` | n8n on vps2 (its own nginx and certificate, not the platform) |

## Components inside the platform

| Area | Main modules | What it does |
|---|---|---|
| Web app | `apps/workspace/*.jsx`, `app.js`, `account.js` | Workspace pages, the assistant panel, App Builder, Agent Builder, Tasks, Control Tower and Integrations. Built with `npm --prefix apps/workspace run build`. |
| HTTP API | `main.py` | FastAPI routes, host routing, session checks, `/mcp`, `/api/openai/v1`, published sites. |
| Accounts | `identity.py`, `accounts.py`, `billing.py`, `security.py` | Sign-in with sliding sessions, roles, invitations, email verification, trials, Razorpay and UPI. See [accounts and billing](accounts-and-billing.md). |
| AI layer | `ai_router.py`, `ai_providers.py`, `ai_gateway.py`, `ai_compat.py`, `ai_plans.py`, `assistant.py`, `ai_sources.py`, `ai_search.py` | **Aadhi Universe** routing over cloud and local models, fallback, streaming, tool calling, the OpenAI-compatible API, per-organization plan and model policy. See [AI routing](ai-routing.md). |
| Agents | `agent_builder.py`, `agent_templates_more.py`, `agent_actions.py`, `webapp_connector.py`, `live_sources.py`, `email_delivery.py`, `erp_agent.py` | Built agents, agents that act in customers' systems, live data, and email that is really sent. See [agents and App Builder](agents-and-app-builder.md). |
| Tasks | `task_center.py`, `orchestrator.py`, `plans.py`, `runtime.py`, `scheduling.py` | Draft, plan, approve, run, with per-step results and schedules. |
| App Builder | `artifacts.py`, `factory_engine.py`, `application_factory.py`, `builder_apps.py`, `app_kit/`, `store_kit/`, `sites.py` | Streamed, step-wise app generation that resumes after restarts. Publishing at `<name>.aadhi.online`. |
| Integrations | `connectors.py`, `connector_catalogue.py`, `connector_http.py`, `mcp_server.py` | Connectors to outside systems (encrypted credentials, safe egress), plus Aadhi as an MCP server. See [Integrations and MCP](integrations-and-mcp.md). |
| Storage | `storage.py`, `postgres_storage.py` | SQLite at `AADHI_DB_PATH` (default `data/aadhi.db`) in production today. PostgreSQL via `AADHI_DATABASE_URL` is tested in CI. |
| Worker | `worker.py` | One loop: trial sweeps every 5 minutes, schedules, queued App Builder builds, due built agents, agent actions and task runs. A side thread keeps the local models loaded. |

### What the worker does

The worker shares the data volume with the API, so either can restart on its
own. Each loop iteration:

1. Every 5 minutes, `accounts.sweep()` sends trial reminders and applies read-only or reset at trial end.
2. `scheduling.tick()` queues scheduled tasks.
3. `artifacts.run_queued_builds()` runs App Builder builds when `AADHI_BUILDS_IN_WORKER=1`, as it is on vps1.
4. `agent_builder.run_due()` runs built agents that are due, such as email, website monitor or currency watch.
5. `agent_actions.run_due()` runs approved actions in connected systems.
6. `runtime.run_once()` claims the next task run step.

A `model-warmup` thread reloads every local tier model on every Ollama server
each `AADHI_OLLAMA_WARM_SECONDS` (default 240 s), so the first chat after a quiet
period doesn't wait for a cold load.

## How an AI request flows

```mermaid
sequenceDiagram
    participant C as Client (web, desktop, n8n, Hermes)
    participant A as API
    participant R as ai_router
    participant P as ai_providers
    participant M as Model (cloud or local pool)
    C->>A: chat / assistant / OpenAI-compatible request
    A->>A: authenticate, apply organization plan, quota and mode
    A->>R: classify the question (instant, no model call)
    R->>P: ordered candidates (expert first, local last)
    P->>M: stream; on error, timeout or cool-down, try the next candidate
    M-->>A: text deltas or tool calls
    A-->>C: SSE stream (keep-alive comments during long silences)
```

- **Modes:** `auto`, `aadhi` (Aadhi Universe, API id `aadhi-universe`), one provider, or `provider:model`.
- **Local pool:** `AADHI_AI_BASE_URL` plus `AADHI_AI_EXTRA_BASE_URLS`. Each request goes to the server with the fewest requests in flight and fails over if one is unreachable.
- **One context size:** every local request sends `AADHI_OLLAMA_NUM_CTX` and `keep_alive`, so chat, agents and App Builder never make Ollama reload the model.
- **Long agent streams:** the OpenAI-compatible endpoint sends SSE keep-alive comments, so agents on the CPU model aren't cut off by proxies. Agent calls on the local model get `AADHI_AGENT_LOCAL_TIMEOUT_SECONDS` (900 s).
- **Tool calling:** requests with `tools` go to each provider's own OpenAI-compatible endpoint, so tool calls pass through unchanged.

## Core task lifecycle

```mermaid
sequenceDiagram
    participant User as Workspace user
    participant API as Workspace API
    participant DB as Tenant database
    participant Worker as Agent worker
    User->>API: Submit draft
    API->>DB: Save plan for review
    User->>API: Approve and queue plan
    API->>DB: Store approved run
    loop Registered steps
        Worker->>DB: Claim run and read checkpoints
        Worker->>DB: Save step outcome
    end
    User->>API: Open execution results
    API->>DB: Read tenant-scoped run
```

- Plan proposals don't call tools. Model output is untrusted and must pass shape and input checks. Only an owner or admin can approve and queue a plan.
- The queue persists step checkpoints and lease tokens. Retries keep earlier checkpoints. Cancellation and tenant stop keep the run from advancing.
- Live figures (weather, exchange rates, website status, news, records from connected systems) always come from `live_sources.py`. A failed source fails the run clearly, and the model never invents the figures.

## Security boundaries

- nginx is the only public entry on vps1 (ufw: 22, 80, 443). The API and Ollama ports aren't public.
- All secrets live in `/etc/aadhi/platform.env` on vps1 (`root:docker`, mode 640) and, for the outside agents, `/etc/aadhi/agents.env` on vps2 (`root:aadhi-agent`, mode 640). Neither is ever committed. See the [configuration reference](configuration.md).
- Connector credentials are encrypted at rest (Fernet key in `AADHI_CONNECTOR_KEY` or a key file next to the database). Outbound connector calls refuse private addresses.
- MCP and OpenAI-compatible access uses per-user, per-organization tokens, stored hashed, with `read` or `write` scope and an expiry. They can be revoked in Integrations.
- Generated apps are untrusted code, so each is published on its own subdomain origin.

## Client apps

| App | Code | Status |
|---|---|---|
| Web workspace | `apps/workspace` | Live on aadhi.online |
| Aadhi Desktop (Windows, Electron): chat, AI browser, agents, files, code editor, terminal, MCP hub, Aadhi as a local MCP server | `apps/desktop` on the `claude/project-thread-gg4vjj` branch ([PR 49](https://github.com/aadhim-lab/aadhi-platform/pull/49)) | Installer built (unsigned until a code-signing certificate is configured). Not yet merged. |
| AADHI Browser previews (Electron, WebView2) | `apps/browser-desktop`, `apps/desktop-browser` | Development previews built by CI |
| Android and iPhone browsers | `apps/browser-mobile` | Debug APK and simulator builds from CI. Ask AI is in PR 49. |

## Five-VPS target deployment

The live system above keeps the API and worker together on vps1 with SQLite.
The target splits them:

| Host | Target role | Acceptance before cutover |
|---|---|---|
| VPS1 | Gateway, TLS, public web and API | Routing, same-origin API and sign-in. Backup gateway configuration. |
| VPS2 | Private inference (and today the agent host) | Measured shared capacity before more production traffic |
| VPS3 | Scheduler, worker and App Builder orchestration (today a second model server) | Work continues after sign-out, survives worker restart, respects cancellation |
| VPS4 | Isolated remote browser and build runtime | Sandbox, resource limits, constrained egress, tenant separation |
| VPS5 | PostgreSQL, backup and operations | Production credentials kept away from the CI runner. Restore tested on an isolated target. |

`infra/production/compose.yml` already has separate API and worker profiles on a
shared PostgreSQL URI. See the [five-host runbook](vps1-5-production-setup.md)
and the [release acceptance criteria](release-acceptance.md). Keep the current
single-host deployment until the distributed target is accepted.
