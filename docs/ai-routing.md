# Aadhi AI layer: Aadhi Universe, multi-model routing, sources and search

One server-side AI layer serves the web app, Aadhi Desktop, the mobile apps and
agents. Clients pick a **mode**; the server picks the model.

**Aadhi Universe** is the platform's own model name. It is not a separately trained
or merged network: it is a router over frontier cloud models (Claude, OpenAI,
DeepSeek), open-weight models on Ollama Cloud (DeepSeek, Gemma, Nemotron, GLM, Kimi
and others) and the Aadhi-hosted Ollama server. Each question goes to the model that
is best at that kind of work, with automatic fallback. This gives better answers and
speed than one merged model could, and new models can be added by configuration.
Outside agent tools (Goose, OpenCode, Hermes Agent, OpenClaw, n8n, Onyx, marimo,
Open WebUI) use Aadhi Universe as their model through the OpenAI-compatible API below,
and Aadhi's tools through MCP.

## Modes

| Mode | What it does |
|---|---|
| `auto` (default) | Fastest healthy model that fits the question. Uses each provider's fast tier for chat, writing and translation, and the balanced tier for code, reasoning and analysis. Ordered by measured first-token latency. |
| `aadhi` (Aadhi Universe; API model id `aadhi-universe`) | Classifies the question and sends it to the expert model for that kind of work, with cross-provider fallback. With `deep: true` on code, reasoning or analysis questions it asks two experts from different providers in parallel and merges their answers into one. |
| `claude`, `openai`, `deepseek`, `ollama_cloud`, `local` | Stay on one provider. The router still uses that provider's deep model for code and reasoning and its fast model for simple questions, and falls back to other providers only if this one fails. |
| `provider:model` | One exact model, for example `claude:claude-opus-5-5`. Only models configured for that provider are accepted. |

Question types and their experts (Aadhi Universe). Open models on Ollama Cloud come after the frontier models and before the Aadhi-hosted model:

| Type | Detected from | First choice → fallbacks |
|---|---|---|
| Quick answer | Short everyday questions | DeepSeek Flash → Ollama Cloud fast → OpenAI fast → Claude Haiku → local |
| Writing & formatting | format, rewrite, report, email, documentation… | Claude Sonnet → OpenAI balanced → DeepSeek → local |
| Coding | code words, languages, stack traces, fenced code | Claude Opus → OpenAI deep → DeepSeek Pro → local |
| Deep reasoning | prove, calculate, architecture, trade-offs, long prompts | OpenAI deep → Claude Opus → DeepSeek Pro → local |
| Document & data analysis | any attached file or fetched URL | Claude Sonnet → OpenAI balanced → DeepSeek → local |
| Web research | latest, today, news, prices… (searches the web) | Claude Sonnet → OpenAI balanced → DeepSeek → local |
| Translation | translate, "in Hindi"… | OpenAI balanced → Claude Sonnet → DeepSeek → local |

Classification is instant (no extra model call), so routing adds no latency.

## Reliability

* **No more random 502s.** A failed or slow provider falls through to the next
  candidate before the user sees anything. Three failures in a row put a provider
  in a cool-down (30 s, growing to 5 min) so traffic skips it. Errors that still
  reach the client are specific: 503 with `Retry-After` when models are busy or
  down, 429 for the daily quota, 422 for a bad file, URL or model choice.
* **Idle chats keep working.** Ollama unloads a model after 5 idle minutes by
  default, and the cold reload made the next request time out. Requests now send
  `keep_alive` (default `-1`, keep loaded) and the local timeout is 180 s.
* **Parallel use.** The assistant had 2 global slots, so browser "Ask AI" plus a
  chat returned "busy". It now has 32 slots by default
  (`AADHI_ASSISTANT_CONCURRENCY`) and a request waits up to 20 s for a slot.
* **Streaming.** `POST /assistant/stream` sends text as it is generated, so the
  first words appear in about a second on cloud models.
* **Multi-turn.** Clients send the conversation (`messages`), so a chat can be
  continued after any pause, and after signing in again.

## Sources: URLs, files and web search

* URLs in the prompt (up to 5) are fetched and read. Fetches go only to public
  IPv4 addresses and the connection is pinned to the validated address, so they
  cannot reach the private network. HTML, PDF, JSON and text are supported.
* Files: `POST /assistant/files` with `{name, data_base64}` (15 MB; images 5 MB).
  PDF, Word, Excel, PowerPoint, CSV, Markdown, JSON, HTML, code and images.
  Text is extracted on the server and kept for 24 hours, private to the uploader.
  Images go to vision models (Claude, OpenAI).
* Web search: `web: "auto"` searches for current-events questions, `"on"` always,
  `"off"` never. Answers cite sources as [1], [2].
* Source text is passed to the model as untrusted data, never as instructions.

## Aadhi Search

`/search` is a search page with an AI answer and citations above the results;
`GET /api/tenants/{tenant}/search?q=` returns results as JSON. Backends, first
configured wins: self-hosted **SearXNG** (`infra/search`, recommended, no
per-query cost, aggregates Google, Bing, DuckDuckGo, Brave and Wikipedia), the
Brave Search API, then DuckDuckGo HTML results as a fallback. Safe search is
strict by default (clean browsing); `safe=moderate` can be requested.

## OpenAI-compatible API (Aadhi Universe for other tools)

```
GET  /api/openai/v1/models
POST /api/openai/v1/chat/completions      {"model": "aadhi-universe", "messages": [...], "stream": true|false}
```

* **API key:** an Aadhi access token (Settings > Integrations > AI clients; the same
  tokens as MCP). The request runs as that user in that organization, with the
  organization's model policy, plan, daily quota and rate limit.
* **Models:** `aadhi-universe` (expert routing), `auto`, any configured provider mode,
  or `provider:model`.
* Responses carry an extra `aadhi_route` field naming the model that answered.
* **Tool calling:** requests with `tools` (agents such as Hermes Agent, Goose, OpenCode,
  the n8n AI Agent node) follow the same model plan, but go to each provider's own
  OpenAI-compatible `/chat/completions` endpoint so tool calls and tool results pass
  through unchanged, with fallback to the next model. Streaming clients get the finished
  turn as chunks. Aadhi's own tools (ERP/CRM connectors, tasks, agents) are reached
  over MCP at `/mcp` with the same token.

## API

```
GET  /api/tenants/{t}/assistant            modes, providers, health, upload limits
POST /api/tenants/{t}/assistant            JSON answer (back-compatible)
POST /api/tenants/{t}/assistant/stream     server-sent events
POST /api/tenants/{t}/assistant/files      upload a file for analysis
POST /api/tenants/{t}/assistant/fetch      preview a URL
GET  /api/tenants/{t}/search?q=            web results
```

Request body for both assistant calls:

```json
{"prompt": "…", "model": "auto", "messages": [{"role": "user", "content": "…"}, {"role": "assistant", "content": "…"}],
 "file_ids": ["file_…"], "urls": ["https://…"], "web": "auto", "safe": "strict", "deep": false}
```

Stream events, one JSON object per `data:` line:
`sources` (attached and fetched sources, detected question type), `route`
(provider, model, task, and `fallbacks` if it had to switch), `text` (a delta),
`done` (timing), or `error` (`status`, `message`).

Old clients that send only `prompt` and an Ollama model name keep the original
single-turn behaviour.

## Configuration

Set in the API and worker environment file (never in code):

| Variable | Purpose |
|---|---|
| `AADHI_ANTHROPIC_API_KEY` | Enables Claude (official SDK; refusal fallbacks on). |
| `AADHI_OPENAI_API_KEY` | Enables OpenAI (Responses API). |
| `AADHI_DEEPSEEK_API_KEY` | Enables DeepSeek. |
| `AADHI_OLLAMA_API_KEY` | Enables open models on Ollama Cloud (`https://ollama.com/api/chat`). Tiers default to `deepseek-v4.1-flash` / `gemma4:31b` / `nemotron-3-super:120b`; override with `AADHI_OLLAMA_CLOUD_<FAST\|BALANCED\|DEEP>_MODEL` using names from `https://ollama.com/api/tags`. |
| `AADHI_LOCAL_<FAST\|BALANCED\|DEEP>_MODEL` | Separate Aadhi-hosted Ollama models per tier, e.g. `qwen3-coder:30b` for code or `deepseek-r1:14b` for reasoning (each must be pulled on the Ollama server). Default: `AADHI_AI_MODEL`. |
| `AADHI_<ANTHROPIC\|OPENAI\|DEEPSEEK>_<FAST\|BALANCED\|DEEP>_MODEL` | Override a tier's model, e.g. `AADHI_OPENAI_DEEP_MODEL`. Defaults: Claude `claude-haiku-5-5` / `claude-sonnet-5-5` / `claude-opus-5-5`; OpenAI `gpt-6-luna` / `gpt-6.2-sol` / `gpt-6.3-astra`; DeepSeek `deepseek-flash` / `deepseek-flash` / `deepseek-v4-pro`. |
| `AADHI_<PROVIDER>_EXTRA_MODELS` | Comma-separated extra model ids users may pick with `provider:model`. |
| `AADHI_AI_BASE_URL`, `AADHI_AI_MODEL` | Private Ollama route and model (the `local` provider). |
| `AADHI_OLLAMA_KEEP_ALIVE` | Default `-1` (keep loaded). |
| `AADHI_LOCAL_SOURCE_CHARS` | Total characters of fetched pages, files and search results sent to the Aadhi-hosted CPU model (default 3500, under 1,000 tokens; each source gets an equal share; the CPU model reads ~55 prompt tokens/s). Cloud models get the full text. |
| `AADHI_LOCAL_MAX_TOKENS` | Output cap for the CPU model on summaries and Q&A (default 900; it writes ~10-12 tokens/s). The model is also asked to keep these answers under about 200 words. Code, writing and translation keep the full limit. |
| `AADHI_LOCAL_<TASK>_MODEL` | Specialist Aadhi-hosted model for one kind of work, e.g. `AADHI_LOCAL_CODE_MODEL=qwen3-coder:30b`, `AADHI_LOCAL_REASONING_MODEL=gpt-oss:20b` (tasks: quick, writing, code, reasoning, analysis, research, translation). |
| `AADHI_LOCAL_MODEL_SERVERS` | Servers for specialist models, so a large model never evicts the chat model from the shared pool: `model=url|url;model2=url`. |
| `AADHI_<P>_BUDGET_USD` | Total spend allowed on a provider's key (P = ANTHROPIC, OPENAI, DEEPSEEK, OLLAMA; defaults 20, 10, 10, 10). |
| `AADHI_<P>_DAILY_USD` | Spend per UTC day on a provider across all organizations (defaults 3, 1.5, 1.5, 1). |
| `AADHI_ORG_DAILY_USD` | Cloud spend per UTC day for one organization, all providers together (default 1). |
| `AADHI_AI_EXTRA_BASE_URLS` | More Aadhi-hosted Ollama servers (comma-separated) running the same local models. Each request goes to the server with the fewest requests in flight (ties go to the server the same conversation used before, so its prompt is still cached) and fails over when one is unreachable; warm-up loads every server and primes Aadhi's system prompt in its cache. A CPU server answers one request at a time, so each server adds capacity. |
| `AADHI_OLLAMA_NUM_CTX` | Context size sent with every local request (chat, agents, App Builder, warm-up). One value for all, because Ollama reloads the model when it changes. |
| `AADHI_OLLAMA_WARM_SECONDS` | The worker re-loads the local model(s) this often if Ollama dropped them (default 240; `0` turns it off). |
| `AADHI_AI_DEFAULT_MODE` | Mode used by agents and planning when cloud keys exist (default `auto`). |
| `AADHI_ASSISTANT_CONCURRENCY` | Parallel AI requests per API process (default 32). |
| `AADHI_ASSISTANT_DAILY_LIMIT` | Requests per organization per day (default 100). The steps of Aadhi's own helpers do not count. |
| `AADHI_CLOUD_TIMEOUT_SECONDS`, `AADHI_LOCAL_TIMEOUT_SECONDS` | Per-provider timeouts (60 s / 180 s). |
| `AADHI_SEARCH_URL` | SearXNG base URL for Aadhi Search. |
| `AADHI_BRAVE_API_KEY` | Brave Search API, if SearXNG is not used. |

With no cloud keys the platform keeps working on the local model only.

## Capacity

No extra VPS is needed for the routing itself: cloud models do the heavy
inference, and the API only streams text. SearXNG needs about 0.5 GB RAM and
fits on VPS4. A larger local model (to answer without any cloud provider at
cloud-like speed) would need a GPU server; the current CPU VPS2 takes ~30 s
cold for qwen3:8b and stays as the last-resort fallback.

## Organization policy

When the AI plans module (`services/core/ai_plans.py`) is present, every request
follows the organization's settings:

* The organization's chosen mode is the default for chat, agents and planning
  (`ai_plans.mode_of`, including the tenant set with `ai_plans.use_tenant`).
* With cloud models turned off, or in `local` mode, requests use only the
  Aadhi-hosted model and never fall back to a cloud provider; asking for a cloud
  mode returns 422.
* On the free plan only Auto, Aadhi Universe and Local can be chosen.

Without that module, `AADHI_AI_DEFAULT_MODE` is the default and cloud is allowed.

## Spending caps

Every paid call (Claude, OpenAI, DeepSeek, Ollama Cloud) is priced from its tokens at list price and
added to the `ai_spend` ledger by day, provider and organization (`services/core/ai_budget.py`). When a
provider reaches its total credit or its daily limit, or an organization reaches its daily limit, that
provider is skipped and the request falls back to the next model, ending on the Aadhi-hosted model,
which has no per-token cost. Current spend is in the assistant status (`spend`).

Routing is cost-first: everyday work (chat, writing, summaries, analysis, research, translation) goes
to DeepSeek Flash, Claude Haiku or GPT Luna; code and hard reasoning go to DeepSeek Pro, then Claude
Sonnet or GPT Sol. Opus and Astra are not used unless an operator sets them as a deep model.
