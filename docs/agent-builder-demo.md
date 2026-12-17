# Agent Builder: build your own agent (Monday demo)

A user describes the agent they need in plain language. Aadhi designs it, shows exactly what
it will do, deploys it, and runs it. The agent prepares the work; a person approves it.

Open **Agent Builder** in the workspace sidebar (`/agent-builder`).

## What is real and what is simulated

- Real: understanding the request, the blueprint, deployment, schedules, runs, the checks
  each agent applies, approvals, roles, the organization-wide stop, the Agent Tower and the
  audit log, the REST API and the MCP tools.
- Simulated: the data sources are sandbox data (fictional billers, receivables, card spend,
  and the sample ERP company). Approved actions complete in the Aadhi sandbox with an
  `SBX-` confirmation. **No real money moves and no message leaves the platform.**
- Requests that match none of the four agent types become a **Preview** custom agent. It
  drafts a plan and output with the configured model (or a checklist when no model is
  reachable) and takes no action.

## Where a deployed agent runs

Every agent is deployed to all of these at once:

| Channel | How |
|---|---|
| Aadhi workspace | Agent Builder page: run, review, approve |
| Aadhi Desktop (Windows, macOS) | Same workspace inside the desktop app |
| Phone and tablet | Mobile workspace in any browser |
| REST API | `POST /api/tenants/{tenant}/custom-agents/{agent}/runs` |
| AI assistants (Claude, ChatGPT and other MCP clients) | MCP tools `list_custom_agents`, `run_custom_agent`, `get_custom_agent_run` on `/mcp` |
| Schedule | Daily, weekly or monthly in IST, from the request |

Approval always happens in the Aadhi workspace by an owner or admin. MCP and API callers
can start runs and read results, but cannot approve.

## Governance (Agent Tower)

- **Agent Tower** (`/agent-tower`): built agents appear next to the catalogue agents, with
  status (ready, awaiting approval, paused), runs and last activity, linking back to the agent.
- "Your agents" on the Agent Builder page: schedule, next run, value actioned in the sandbox,
  pause, resume, retire and the audit log.
- Control Tower shows a **Built agents** card with the same counts and a link.
- The Control Tower's organization stop blocks every agent from running or acting.
- Members can run agents and see results. Only owners and admins deploy, change and approve.

## Demo use cases (pick from the chips, or type your own)

### 1. Pay every bill on time (the headline)

> Pay all our bills across the company before they are due: electricity, water, internet,
> rent, software and vendor invoices. Look 10 days ahead, hold anything over ₹3 lakh for me,
> and run every morning at 9 am.

Show: the blueprint picked up "all bill types", 10 days, ₹3,00,000 limit and "every day at
9:00 AM IST". Deploy, then **Run now**. The run gathers 17 bills from four sources (utility
billers, the lease schedule, software subscriptions and ERP vendor invoices) and holds:

- a duplicate electricity bill,
- a water bill 71% above last cycle,
- a software payee whose bank details changed two days ago,
- ERP invoices that failed the three-way match (billed more than received, duplicate line),
- bills above ₹3 lakh, marked **Needs your call**. Tick one to approve it deliberately
  over the limit; the audit log records the override.

Approve the batch. Each bill shows **Paid (sandbox)** with an `SBX-` confirmation. Open the
Agent Tower to show the new agent listed alongside every other agent.

Then show it is device-independent: from Claude Desktop connected to Aadhi over MCP (with a write-scoped token from Integrations & MCP), ask
"run my bill payment agent". The run appears in Aadhi awaiting approval.

### 2. Chase overdue customers

> Every Monday, find customer invoices that are overdue, draft a polite reminder for each
> one, escalate anything over 60 days to finance, and let me approve before anything is sent.

Show: tone changes with age (friendly, firm, final notice), the disputed invoice is held,
expand **Draft** to read a reminder, approve: reminders go to the sandbox outbox.

### 3. Never run out of stock

> Watch our raw material stock every day and raise purchase requisitions when items will
> run short before the supplier can deliver. Hold anything above ₹5 lakh for me.

Show: it reuses the ERP Agent's stock analysis of the sample company and proposes
requisitions with vendor, quantity and value.

### 4. Cut wasted spend

> Every month on the 1st, audit card expenses and software subscriptions for duplicate
> charges, unused seats and out-of-policy spend, and propose what to cancel or recover.

Show: duplicate card charge, 18 unused seats, a hotel over policy, an unused subscription,
and possible personal spend held for the cardholder's explanation.

### Bonus: anything else

Type a request outside these four, for example "Summarise customer feedback from our support
inbox every Friday". It deploys as a **Preview** agent that drafts and advises only.

## API summary

| Method | Path | Who |
|---|---|---|
| GET | `/api/agent-builder/examples` | anyone |
| POST | `/api/agent-builder/design` | signed in |
| GET, POST | `/api/tenants/{t}/custom-agents` | members list; owners and admins create |
| GET, PATCH, DELETE | `/api/tenants/{t}/custom-agents/{id}` | PATCH and DELETE: owners and admins |
| POST | `/api/tenants/{t}/custom-agents/{id}/runs` | members |
| GET | `/api/tenants/{t}/custom-agents/runs`, `/runs/{run}` | members |
| POST | `/api/tenants/{t}/custom-agents/runs/{run}/decision` | owners and admins |
| GET | `/api/tenants/{t}/custom-agents/tower` | members |

Scheduled runs are started by the worker (`services/core/worker.py`) and wait for approval.
