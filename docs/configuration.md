# Configuration reference

The API and worker read every setting from environment variables. On vps1 they
come from `/etc/aadhi/platform.env` (`root:docker`, mode 640), which
`deploy/vps1/docker-compose.yml` loads into both containers. The template is
[`deploy/vps1/platform.env.example`](../deploy/vps1/platform.env.example).
To change a value, follow the [runbook](operations-runbook.md#2-change-a-setting-or-add-an-api-key).

**Never commit real values.** This page lists names and defaults only. Rows
marked 🔒 are secrets.

## Models and AI routing

| Variable | Default | Purpose |
|---|---|---|
| `AADHI_AI_PROVIDER` | `ollama` | Provider for the local route. Anything else disables the local pool. |
| `AADHI_AI_BASE_URL` | `http://127.0.0.1:11434` | First Aadhi-hosted Ollama server. On vps1 this is the SSH tunnel `http://127.0.0.1:11435` to vps2. |
| `AADHI_AI_EXTRA_BASE_URLS` | empty | More Ollama servers with the same models, comma-separated (8 at most in total). Requests go to the least busy one and fail over. |
| `AADHI_AI_MODEL` | `qwen3:8b` | Local model. It is also the default for every local tier. |
| `AADHI_LOCAL_FAST_MODEL`, `AADHI_LOCAL_BALANCED_MODEL`, `AADHI_LOCAL_DEEP_MODEL` | `AADHI_AI_MODEL` | Separate local models per tier. Each must be pulled on every Ollama server. |
| `AADHI_LOCAL_MODEL_DISABLED` | unset | `1` removes the local model from routing. |
| `AADHI_AI_API_KEY` 🔒 | empty | Key for a non-Ollama default gateway provider, and the default `key_env` for routes in `AADHI_AI_ROUTES`. |
| `AADHI_AI_ROUTES` | `{}` | JSON map of route aliases for the gateway, e.g. a `claude` route with `provider`, `model` and `key_env`. |
| `AADHI_AI_ALLOWED_MODELS` | empty | Extra models or route aliases that the gateway (`ai_gateway.py`, used by tasks and App Builder) accepts. |
| `AADHI_AI_DEFAULT_MODE` | `auto` | Mode for agents and planning when the organization has none. |
| `AADHI_ANTHROPIC_API_KEY` 🔒 (or `ANTHROPIC_API_KEY`) | unset | Enables Claude. |
| `AADHI_OPENAI_API_KEY` 🔒 | unset | Enables OpenAI. |
| `AADHI_DEEPSEEK_API_KEY` 🔒 | unset | Enables DeepSeek. |
| `AADHI_OLLAMA_API_KEY` 🔒 | unset | Enables open models on Ollama Cloud. |
| `AADHI_ANTHROPIC_BASE_URL`, `AADHI_OPENAI_BASE_URL`, `AADHI_DEEPSEEK_BASE_URL`, `AADHI_OLLAMA_CLOUD_BASE_URL` | provider defaults | Override an endpoint, e.g. for a proxy. Cloud endpoints must be HTTPS. |
| `AADHI_<ANTHROPIC\|OPENAI\|DEEPSEEK\|OLLAMA_CLOUD>_<FAST\|BALANCED\|DEEP>_MODEL` | see [AI routing](ai-routing.md#configuration) | Model per provider and tier. |
| `AADHI_<PROVIDER>_EXTRA_MODELS` | empty | Extra model ids users may choose with `provider:model`. |
| `AADHI_ANTHROPIC_EFFORT` | `medium` | Effort level for Claude requests. |
| `AADHI_PREMIUM_MODEL` | empty | Route alias used for builds and agents on paid plans. |
| `AADHI_OLLAMA_NUM_CTX` | unset (vps1: `16384`) | Context size sent with every local request. Use one value for everything, because a change makes Ollama reload the model. |
| `AADHI_OLLAMA_KEEP_ALIVE` | `-1` | Keep local models loaded. |
| `AADHI_OLLAMA_WARM_SECONDS` | `240` | How often the worker reloads local models if Ollama dropped them. `0` turns it off. |
| `AADHI_OLLAMA_THINK` | `false` | `true` lets local reasoning models think before answering. That is slower on the CPU model. |
| `AADHI_CLOUD_TIMEOUT_SECONDS` | `60` | Timeout per cloud request |
| `AADHI_LOCAL_TIMEOUT_SECONDS` | `180` | Timeout per local request |
| `AADHI_AGENT_LOCAL_TIMEOUT_SECONDS` | `900` | Minimum timeout for OpenAI-compatible (agent) calls |
| `AADHI_AGENT_TIMEOUT` | `240` | Timeout for an expert task step |

## Assistant and search

| Variable | Default | Purpose |
|---|---|---|
| `AADHI_ASSISTANT_ENABLED` | off | `1` turns on the assistant (on in production). |
| `AADHI_ASSISTANT_CONCURRENCY` | `32` | Parallel AI requests per API process |
| `AADHI_ASSISTANT_DAILY_LIMIT` | `100` | AI requests per organization per day; the steps of Aadhi's own helpers do not count |
| `AADHI_ASSISTANT_MAX_TOKENS` | `8000` | Answer length cap |
| `AADHI_SEARCH_URL` | unset | SearXNG for Aadhi Search (`infra/search`). DuckDuckGo results are used when unset. |
| `AADHI_BRAVE_API_KEY` 🔒 | unset | Brave Search API, if SearXNG isn't used |

## App Builder

| Variable | Default | Purpose |
|---|---|---|
| `AADHI_BUILDS_IN_WORKER` | unset (vps1: `1`, set in Compose) | Run builds in the worker, so they survive leaving the page |
| `AADHI_PARALLEL_BUILDS` | `2` | Builds the worker runs at once |
| `AADHI_BUILD_MAX_ATTEMPTS` | `8` | Times a build resumes after a restart or failure |
| `AADHI_FACTORY_MODEL` | unset | Route alias for every build (e.g. `claude`) |
| `AADHI_FACTORY_MODE` | `kit` | `kit` (complete apps from a JSON spec) or `code` (free-form) |
| `AADHI_FACTORY_TIMEOUT` | vps1: `1200` | No longer read by the code. The streamed engine uses the step and idle limits below. It is safe to leave it in place. |
| `AADHI_FACTORY_IDLE_TIMEOUT` | `600` local, `180` cloud | Allowed silence between streamed tokens |
| `AADHI_FACTORY_STEP_SECONDS` | `2400` | Time bound per build step |
| `AADHI_FACTORY_STEP_TOKENS` | `32000` | Output per step on cloud models |
| `AADHI_FACTORY_LOCAL_STEP_TOKENS` | `8192` | Output per step on the local model |
| `AADHI_FACTORY_CONTINUATIONS` | `4` | Continuations when a step's output is cut off |
| `AADHI_FACTORY_BUILD_STALE` | `900` | Seconds without a heartbeat before a build counts as stale |
| `AADHI_FACTORY_REVISION_LIMIT` | `24000` (`200000` with a large model) | Source size sent in a revision |

## Agents and email

| Variable | Default | Purpose |
|---|---|---|
| `AADHI_AGENT_MAIL_DAILY` | `200` | Agent emails per organization per day through Aadhi mail |
| `AADHI_EMAIL_MODEL_TIMEOUT` | `150` | Time limit for model-written email content |
| `AADHI_AGENT_SUBDOMAINS` | `0` | `1` brings back per-agent subdomains. Agents otherwise use workspace links. |
| `AADHI_SMTP_HOST`, `AADHI_SMTP_PORT` (`465`), `AADHI_SMTP_USER`, `AADHI_SMTP_PASSWORD` 🔒, `AADHI_SMTP_TIMEOUT` (`20`) | empty | Platform mail (Hostinger: `smtp.hostinger.com:465`) |
| `AADHI_MAIL_FROM`, `AADHI_MAIL_FROM_NAME` (`Aadhi`), `AADHI_MAIL_REPLY_TO` | `admin@aadhi.io` | Sender details |

## Domains, sessions and accounts

| Variable | Default | Purpose |
|---|---|---|
| `AADHI_PUBLIC_URL` | `https://aadhi.online` | Public base URL shown in links and the MCP page |
| `AADHI_APP_HOSTS` | `aadhi.online,www.aadhi.online` | Hosts whose `/` opens the workspace |
| `AADHI_SHOP_HOSTS` | `aadhi.shop,www.aadhi.shop` | Hosts that serve the marketplace |
| `AADHI_SITES_DOMAIN` | empty | Domain for published apps (`<name>.<domain>`). Empty uses `/sites/<name>/`. |
| `AADHI_MCP_ALLOWED_ORIGINS` | empty | Browser origins allowed to call `/mcp` |
| `AADHI_SESSION_IDLE_HOURS` | `12` | Sign-in ends after this much inactivity |
| `AADHI_SESSION_MAX_DAYS` | `30` | Maximum sign-in age |
| `AADHI_EMAIL_VERIFICATION` | `auto` | `auto` (enforced once SMTP is set), `required` or `off` |
| `AADHI_CONFIRM_EMAIL_HOURS` | `72` | How long a new workspace may work before its owner confirms the email address |
| `AADHI_INVITATION_DAYS` | `7` | Invitation lifetime |
| `AADHI_TRIAL_DAYS`, `AADHI_TRIAL_REMINDER_DAYS`, `AADHI_TRIAL_RESET_GRACE_DAYS` | `7`, `2`, `3` | Trial lifecycle |
| `AADHI_PLATFORM_ADMINS` | empty | Staff emails with `/admin` access (each must confirm their mailbox) |

## Billing

| Variable | Default | Purpose |
|---|---|---|
| `AADHI_PRICE_PRO_MONTHLY`, `AADHI_PRICE_PRO_YEARLY`, `AADHI_PRICE_BUSINESS_MONTHLY`, `AADHI_PRICE_BUSINESS_YEARLY` | `2499`, `24990`, `7999`, `79990` | Prices in rupees before GST |
| `AADHI_BILLING_GST_PERCENT` | `18` | GST rate |
| `AADHI_BILLING_LEGAL_NAME`, `AADHI_BILLING_CONTACT`, `AADHI_BILLING_ADDRESS`, `AADHI_BILLING_GSTIN` | `Aadhi Universe`, `admin@aadhi.io`, empty, empty | Invoice details |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` 🔒, `RAZORPAY_WEBHOOK_SECRET` 🔒 | unset | Razorpay payment links. Use `rzp_test_` keys first. |
| `AADHI_UPI_VPA`, `AADHI_UPI_NAME` | empty, `Aadhi` | Direct UPI QR on the billing page |

## Storage and connectors

| Variable | Default | Purpose |
|---|---|---|
| `AADHI_DB_PATH` | `data/aadhi.db` | SQLite file (inside the `platform_data` volume on vps1) |
| `AADHI_DATABASE_URL` 🔒 | unset | PostgreSQL URI. When set, it replaces SQLite. |
| `AADHI_CONNECTOR_KEY` 🔒 | empty | Fernet key for connector credentials |
| `AADHI_CONNECTOR_KEY_FILE` | `connector.key` next to the database | Key file used when `AADHI_CONNECTOR_KEY` is empty. **Back it up with the database**, because without it the stored credentials can't be decrypted. |
| `AADHI_CONNECTOR_PROXY` | empty | Route connector egress through a proxy |
| `AADHI_CONNECTOR_CA_BUNDLE` | unset | Extra CA bundle for connector TLS |
| `AADHI_CONNECTOR_ALLOW_PRIVATE` | unset | `1` allows private addresses and plain HTTP. Use it only for development and tests. |

## Social media

Setup and reviews: [Social Media Agent](social-media-agent.md#turning-it-on). The redirect address is `AADHI_PUBLIC_URL` + `/social`.

| Variable | Default | Purpose |
|---|---|---|
| `AADHI_META_APP_ID`, `AADHI_META_APP_SECRET` 🔒 | unset | Meta app. Both are needed to connect Facebook and Instagram. |
| `AADHI_META_CONFIG_ID` | unset | Configuration of Facebook Login for Business, if the app uses it |
| `AADHI_META_API_VERSION` | see `meta_api.py` | Graph API version |
| `AADHI_GOOGLE_CLIENT_ID`, `AADHI_GOOGLE_CLIENT_SECRET` 🔒 | unset | Google OAuth client. Both are needed to connect YouTube. |
| `AADHI_META_GRAPH_URL`, `AADHI_GOOGLE_API_URL` | unset | Only for tests |

## Outside agents (vps2)

`/etc/aadhi/agents.env` (`root:aadhi-agent`, mode 640) holds `AADHI_TOKEN` 🔒,
the MCP and OpenAI-compatible token that n8n and Hermes Agent use. The n8n
container's own secrets (such as `N8N_ENCRYPTION_KEY`) are in a root-only env
file on vps2. See [external agents](external-agents.md).

## Copies in GitHub Actions secrets

The real values also live as **GitHub Actions repository secrets** in
`aadhim-lab/aadhi-platform` (Settings → Secrets and variables → Actions).
GitHub keeps them encrypted, and nobody can read them back through the web page
or the API. Workflows that name a secret can use it. Pull requests from forks
don't get secrets.

Saved on 20 Dec 2026:

| Secret | Copied from |
|---|---|
| `AADHI_SMTP_USER`, `AADHI_SMTP_PASSWORD` | `/etc/aadhi/platform.env` on vps1 |
| `AADHI_CONNECTOR_KEY_FILE` | `connector.key` in the `platform_data` volume on vps1. It decrypts stored connector credentials. |
| `AADHI_PLATFORM_ENV` | The whole `/etc/aadhi/platform.env` from vps1, for disaster recovery |
| `AADHI_AGENTS_TOKEN` | `AADHI_TOKEN` in `/etc/aadhi/agents.env` on vps2 |
| `N8N_ENCRYPTION_KEY` | The n8n container on vps2 |
| `LEGACY_AUTH_SECRET`, `LEGACY_BOOTSTRAP_SECRET`, `LEGACY_DB_PASSWORD` | `AADHI_AUTH_SECRET`, `AADHI_BOOTSTRAP_SECRET` and `POSTGRES_PASSWORD` in `/opt/aadhi/.env` on vps1 (the older Next.js backend at `legacy.aadhi.online`) |
| `LEGACY_DEPLOY_TOKEN` | `AADHI_DEPLOYMENT_TOKEN` in `/etc/aadhi-deployer.env` on vps1 |

Add these with the same names once they exist. None of them were set on the servers on 20 Dec 2026:

| Secret | What |
|---|---|
| `AADHI_DEEPSEEK_API_KEY`, `AADHI_ANTHROPIC_API_KEY`, `AADHI_OPENAI_API_KEY`, `AADHI_OLLAMA_API_KEY`, `AADHI_BRAVE_API_KEY` | Cloud model and search keys |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `AADHI_UPI_VPA` | Payments |
| `AADHI_DATABASE_URL` | PostgreSQL, if it replaces SQLite |
| `AADHI_QA_EMAIL`, `AADHI_QA_PASSWORD` | The test-only desktop QA account (live smoke test) |
| `AADHI_SIGNING_PFX_BASE64`, `AADHI_SIGNING_PFX_PASSWORD` | Windows code-signing certificate |

Keep them in sync:

- **When you change a key on a server**, update its secret as well, e.g. `gh secret set AADHI_DEEPSEEK_API_KEY --repo aadhim-lab/aadhi-platform` and paste the value at the prompt. Also refresh `AADHI_PLATFORM_ENV`.
- **To restore a server's env file**, a workflow has to write the secret out, because GitHub never shows secret values again. Until such a workflow exists, the server files and their backups in `/var/backups/aadhi/` remain the copies you can actually read.
- The vps5 self-hosted runner runs this repository's workflows. Only reference these secrets from workflows that run on pushes by maintainers, never from `pull_request_target`.
