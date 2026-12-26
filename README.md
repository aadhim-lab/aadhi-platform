# AADHI

AADHI is a multi-tenant AI workforce platform for approved agent execution,
workflow automation, and application development. The current release is a
private web preview. The native desktop AI Browser and Agent Cloud Platform
share the [product scope](docs/product-requirements.md), with native distribution
and production hosting still tracked for delivery.

## What works in the private preview

- Account registration, sign-in, organization roles, one-time invitations, and owner-visible team access history.
- Task drafts, plan review, a persistent execution queue, recurring schedules, and per-step results for supported capabilities.
- A searchable catalogue of 159 roles, with functional execution coverage for a subset of the catalogue.
- Application source bundle generation and inspection, with recorded static validation evidence.
- Tenant-scoped offline browser session reservations and a configurable AI assistant. Live remote navigation remains gated.

## Documentation

Start here:

| I want to… | Read |
|---|---|
| Understand how the system fits together | [Architecture](docs/architecture.md) |
| Deploy, verify, roll back, add a key or a model server | [Operations runbook](docs/operations-runbook.md) |
| Look up a setting in `/etc/aadhi/platform.env` | [Configuration reference](docs/configuration.md) |
| See what changed recently | [Changelog](docs/changelog.md) |

By topic:

- [Platform overview](docs/platform-overview.md): surfaces, workspace map, governance, flagship agents, APIs
- [How agents and App Builder do the work](docs/agents-and-app-builder.md): live data, email, connected systems, the build engine
- [AI routing and Aadhi Universe](docs/ai-routing.md): modes, providers, the OpenAI-compatible API
- [Social Media Agent](docs/social-media-agent.md): posts for Facebook, Instagram and YouTube, setup at Meta and Google
- [Video Maker](docs/video-maker.md): videos from a concept, how they are made and extended
- [Outside agents: n8n, Hermes Agent and others](docs/external-agents.md)
- [Ready-made helpers: Hermes, OpenClaw and n8n run by Aadhi](docs/ready-helpers.md)
- [Integrations and MCP](docs/integrations-and-mcp.md)
- [Accounts, trials, billing and environments](docs/accounts-and-billing.md)
- [Deploying on VPS1](docs/deploy-vps1.md): containers, nginx, certificates, rollback
- [Client demo script](docs/demo-script.md): a 25-minute walkthrough of the ERP Agent and App Builder

## Start the preview

From the repository root, with Docker and Docker Compose available:

```sh
docker compose up --build -d --wait
curl -fsS http://127.0.0.1:18080/api/ready
```

Open [localhost:18080](http://127.0.0.1:18080), create an account, and sign in.
Compose starts one workspace API and one worker from the same image. Both use
the local SQLite preview volume. The workspace listens on host loopback.
See the [preview guide](docs/foundation-preview.md) for logs, shutdown, and
model configuration.

## Develop and test

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt httpx==0.28.1
python -m unittest discover -s tests -v
node --check apps/workspace/app.js
node --check apps/workspace/account.js
npm --prefix apps/workspace ci
npm --prefix apps/workspace run build
```

The [hosted workflow](.github/workflows/preview-tests.yml) runs Chromium acceptance
and isolated browser tests. The [VPS 5 workflow](.github/workflows/aadhi-integration-tests.yml)
runs PostgreSQL migration and recovery, private Compose startup, and sandbox
validation.

| Path | Purpose |
|---|---|
| `apps/workspace/` | Web interface and account flows |
| `apps/desktop/` | Aadhi Desktop for Windows: AI chat, AI-first browser, agents, code tools, MCP hub and MCP server |
| `services/core/` | FastAPI, identity, planning, execution, models, storage |
| `agents/catalogue.json` | Agent role catalogue |
| `infra/` | Browser, database, and sandbox infrastructure |
| `scripts/` | Operational probes, data migration, artifact tools |
| `tests/`, `browser_tests/`, `integration_tests/` | Regression, acceptance, and database tests |

## Project reference

- [Architecture and runtime boundaries](docs/architecture.md)
- [Operations runbook](docs/operations-runbook.md)
- [Configuration reference](docs/configuration.md)
- [VPS1–VPS5 setup and production acceptance runbook](docs/vps1-5-production-setup.md)
- [Identity and role permissions](docs/identity-foundation.md)
- [AI Browser implementation and design](docs/ai-browser-architecture.md)
- [Staging and production gates](docs/deployment.md)
- [Integrations and MCP](docs/integrations-and-mcp.md)
- [Requirements and implementation status](docs/requirements-traceability.md)
- [Release acceptance criteria](docs/release-acceptance.md)

VPS 5 validates the private preview in CI. Local Ollama inference passed on
VPS 2. AADHI gateway inference over the private network, VPS 4 isolation,
and distributed load and recovery tests remain open before production cutover.

### Test business agents

In Agent Studio, choose **Try in workspace** on CRM Agent or ERP Agent.
The task editor opens with synthetic records. Save the draft, generate the
selected-agent plan, approve it as an owner or admin, and queue execution.
Open **Execution Monitoring → Refresh runs → View step results** for counts
by opportunity stage or purchase-order status. You can replace the sample
JSON with a sanitized export using the same fields. The preview processes
only those records and makes no CRM or ERP connection.

In **Tasks & schedules**, use **View plans** on the relevant draft. From an
approved plan, **Generate application source** opens the saved bundle in
**Application Factory**. The bundle contains inspectable source files and
any recorded static checks.
