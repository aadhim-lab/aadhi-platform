# Changelog: live branch

Changes merged into `claude/monday-demo-erp-appfactory`, the branch deployed on
vps1. Newest first. Each entry links its pull request.

## 23 December 2026

**Agents that work in your own application**
- Agent Builder has a dropdown of the organization's connected applications: web apps with no API, API connections and MCP servers (`app_agent.py`).
- A run reports job by job what was read, what was found (overdue and still-active records are worked out from the records) and what needs a person. An interrupted run is flagged, and each result can be emailed.
- A request that names your application ("Application: Library. Each run: list overdue books") designs an agent for that application instead of a ready-made finance agent, and the application is preselected by its full name.
- **My agents** under Build: run, pause, open or remove the agents the organization built.

**Ease of use, in every area**
- Navigation regrouped with plain names (Give an agent work, Approvals, Activity, My apps, Connect your systems).
- New users can try agents on a sample company in one click. Lists from the sample company, and from any API that names its list after the contents, are now read (they came back empty). Number fields are sent as numbers.
- Workspace settings opens again (it was blank). Agent Builder runs show the right date.
- Errors appear next to the button that caused them, in plain words. "Stop all agents" asks first.

## 20 December 2026

**AI layer (Aadhi Universe)**
- [#72](https://github.com/aadhim-lab/aadhi-platform/pull/72): Long agent streams stay alive (SSE keep-alive comments, 900 s minimum for agent calls on the local model). There's a **local model pool**: `AADHI_AI_EXTRA_BASE_URLS` spreads local requests across several Ollama servers with failover. vps3 is the second server.
- [#66](https://github.com/aadhim-lab/aadhi-platform/pull/66): No more 98 s first answer. Every local request uses one context size (`AADHI_OLLAMA_NUM_CTX`), tool calls are native, and the worker reloads the model every `AADHI_OLLAMA_WARM_SECONDS`.
- [#60](https://github.com/aadhim-lab/aadhi-platform/pull/60): Tool calling on the OpenAI-compatible API, for Hermes Agent, n8n, Goose and OpenCode.
- [#57](https://github.com/aadhim-lab/aadhi-platform/pull/57): **Aadhi Universe**, one routed model over Claude, OpenAI, DeepSeek, Ollama Cloud and the Aadhi-hosted model. Adds local per-tier models and the OpenAI-compatible API at `/api/openai/v1`.

**Agents**
- [#73](https://github.com/aadhim-lab/aadhi-platform/pull/73) (open): The rates email names currencies worked out from a dollar peg.
- [#71](https://github.com/aadhim-lab/aadhi-platform/pull/71): AED and SAR from their US dollar pegs. Missing currencies are named.
- [#70](https://github.com/aadhim-lab/aadhi-platform/pull/70): Exchange rates follow Frankfurter's move to `api.frankfurter.dev`. Weather picks the real city.
- [#69](https://github.com/aadhim-lab/aadhi-platform/pull/69): One live-data layer (`live_sources.py`). Adds "email me", alert-only sends, and custom agents that return results, not plans.
- [#65](https://github.com/aadhim-lab/aadhi-platform/pull/65): The fetch-and-email message is built at once from the records, with a clear subject.
- [#64](https://github.com/aadhim-lab/aadhi-platform/pull/64), [#63](https://github.com/aadhim-lab/aadhi-platform/pull/63): Connected web apps read the real records table and drop empty and control columns.
- [#62](https://github.com/aadhim-lab/aadhi-platform/pull/62), [#61](https://github.com/aadhim-lab/aadhi-platform/pull/61): Faster email content (thinking off, quick route), clean subjects, and background sending.
- [#58](https://github.com/aadhim-lab/aadhi-platform/pull/58): Agents really send email (`email_delivery.py`), fetch from connected systems and run tasks on schedule. "Not sent" is shown honestly.

**App Builder**
- [#68](https://github.com/aadhim-lab/aadhi-platform/pull/68): Builds survive deploys. The step in progress is checkpointed every 15 s, and a build resumes up to 8 times.
- [#59](https://github.com/aadhim-lab/aadhi-platform/pull/59): Streamed, step-wise builds with continuations and model fallback. Adds Store Kit for online stores, an APK workflow for Android and Flutter, and workspace links for agents instead of agent subdomains.

**Brand**
- [#56](https://github.com/aadhim-lab/aadhi-platform/pull/56): The aadhi.io tree mark everywhere on the web, including the favicon.

**Infrastructure (no code change)**
- n8n at `https://n8n.aadhi.io` and Hermes Agent as an always-on service, both on vps2 and wired to Aadhi Universe and Aadhi MCP. See [external agents](external-agents.md).
- An "Aadhi Universe" organization connected to the company ERP, with a 90-day write token for the agents.
- vps3 is set up as a second Ollama server, reachable only from vps1.

## 19 December 2026

- [#55](https://github.com/aadhim-lab/aadhi-platform/pull/55): Web agents and automation. Every agent takes tasks, schedules, agents in customers' systems, App Builder in the worker, live Agent Builder agents, and the AI models & plan page.
- [#54](https://github.com/aadhim-lab/aadhi-platform/pull/54): Accounts. Sliding sessions, email verification, roles, the 7-day trial, Razorpay and UPI payments, environments and the unified brand.
- [#53](https://github.com/aadhim-lab/aadhi-platform/pull/53): Multi-model AI routing, file and URL sources, and Aadhi Search.

## Not yet on the live branch

- [#49](https://github.com/aadhim-lab/aadhi-platform/pull/49): Aadhi Desktop (Windows) and Ask AI in the mobile browsers
- [#52](https://github.com/aadhim-lab/aadhi-platform/pull/52): Crypto and stock trading agent with paper trading
