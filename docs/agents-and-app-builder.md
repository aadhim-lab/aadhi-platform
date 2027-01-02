# How agents and App Builder do the work

This page explains the rules that agents and App Builder follow at run time.
For the product tour, see the [platform overview](platform-overview.md).

## Agents do the real work

Every agent path ends in a real result: Agent Builder agents, custom agents,
Tasks with "Let AI choose", and agents in customers' systems. The result is
live data, a sent email, or the model's finished deliverable. An agent never
returns a plan or a how-to instead.

### Live data (`services/core/live_sources.py`)

One layer supplies every live figure. Email agents, custom agents, Tasks and
fetch-and-email all use it.

| Kind | Source | Notes |
|---|---|---|
| Weather | Open-Meteo | Old city names map to current ones (Bangalore → Bengaluru). The geocoder prefers the capital or largest place. |
| Exchange rates | ECB reference rates via Frankfurter (`api.frankfurter.dev/v1`) | Follows up to 3 HTTPS redirects if the service moves. AED (3.6725) and SAR (3.75) are worked out from their US dollar pegs, and the email says so. Any currency with no rate is named, never silently dropped. |
| Website status | Live HTTPS check | Status, response time, required text, changes |
| News | Google News RSS | |
| Records | The organization's connected ERP/CRM/web app | Reads the list the request names ("products", "customers"). See below. |

If a live source fails, the run fails with a clear message. The model is never
asked to fill in figures.

### Demo agents (`services/core/agent_samples.py`)

`/demo-agents` shows Aadhi's own agents on public data. An example is never a
new kind of agent: it names an existing one and the source that agent reads.

| Agent | Source | Reuse |
|---|---|---|
| Customer Support Agent | Mozilla Bugzilla (`bugzilla.mozilla.org`) | Public bug tracker. Names of people are not read. |
| Currency Watch Agent | ECB rates via Frankfurter (`api.frankfurter.dev`) | Free, also for commercial use |
| Website Monitor Agent | github.com, pypi.org, nodejs.org | Opened like a visitor |
| Predictive Analytics Agent, Business Intelligence Agent | World Bank (`api.worldbank.org`) | CC BY 4.0, credited on the result |
| Compliance Monitoring Agent | openFDA food and drug recalls (`api.fda.gov`) | CC0. 1,000 requests a day per address. |
| Data Analytics Agent | U.S. Geological Survey (`earthquake.usgs.gov`) | Public domain |

- Choices (country, product, period) come from fixed lists, because they become part of the address that is read.
- Answers are shared between customers for 10 minutes (World Bank: a day). The World Bank can take over 30 seconds the first time.
- A source that does not answer gives a failed run that says so. Records are never made up.
- With an agent deployed from an example, the Business Intelligence and Compliance agents add a short comment written by the model from the records. The records stand without it.

To add an example, add an entry to `SAMPLES` and a reader to `READERS`.

### Email (`services/core/email_delivery.py`)

- **Recipients** come only from addresses typed in the request. "Email me" sends to the person asking.
- **Sending path:** the organization's connected mailbox, then Aadhi mail (platform SMTP, capped by `AADHI_AGENT_MAIL_DAILY` per organization per day). If neither exists, the run shows **Not sent**. It is never marked as sent by mistake.
- **Each send has an idempotency key**, so a retry doesn't send twice. Every message is recorded in `email_outbox`.
- **Content:** live data where the request asks for it. Otherwise the router's quick route writes it (thinking off, `AADHI_EMAIL_MODEL_TIMEOUT`), with rule-based content as the fallback. Subjects and cells are stripped of tags and HTML entities.
- **Conditional alerts** ("email ops@ if the site is down") send only when something is wrong. Quiet runs show "Nothing to report".
- **Run now** returns at once with a "Sending…" run that the page polls. Scheduled runs finish in the worker.

### Agents in customers' systems (`agent_actions.py`, `webapp_connector.py`)

- A read request switches to the matching list page. Connections made before list discovery are re-discovered once.
- Lists that load by AJAX (DataTables) are read through their data request.
- The records table is the one with business column names. Widget tables, such as a header calculator's button grid, are skipped.
- Control columns (image, button, photo) and columns that are empty on every row are dropped.
- **Fetch and email** ("fetch products and send to a@b.com") builds the email straight from the records, with no model call. The subject reads like "Products: 52 records from <system>, 20 Dec 2026", followed by a one-line summary and up to 100 rows. Owners and admins send at once. Other roles wait for approval.

### Classification

Requests are matched to an agent kind by rules first, so common requests don't
wait for a model. The domain in an email address isn't treated as a website to
monitor, and "collect the top news" isn't treated as a collections agent.

## App Builder engine

`services/core/factory_engine.py` writes apps so that heavy builds finish on
the CPU model and survive restarts.

1. **Streaming with an idle timeout.** Every model call streams. A call fails only after `AADHI_FACTORY_IDLE_TIMEOUT` seconds of silence, not after a fixed total time.
2. **Continuations.** Output cut off by the token limit, or by a dropped stream, continues from where it stopped (up to `AADHI_FACTORY_CONTINUATIONS`).
3. **Model fallback.** The order is the factory route (`AADHI_FACTORY_MODEL`), the premium route on paid plans, the router's code candidates (including Ollama Cloud), then the local model.
4. **Step-wise generation.** Web apps are written one file at a time: `index.html`, then `styles.css` and `app.js` from a compact outline. Source projects are planned as a file list and then written in batches. A failed batch is retried. Revisions rewrite only the files that must change.
5. **Checkpoints.** The blueprint, finished files and the text streamed so far for the current step are saved on the build row every 15 s. After a worker restart or a user retry, the build continues from that text. A build resumes up to `AADHI_BUILD_MAX_ATTEMPTS` (8) times. It counts as stale only when its heartbeat stops.
6. **Kits instead of free code where possible.** Business apps render from an App Kit JSON spec (`app_kit/`). Online stores render from a Store Kit spec (`store_kit/`), so the model writes only the catalogue (12 to 16 products on the CPU model). Each kit is a hand-written runtime with a catalogue, cart, coupons, GST, checkout, orders, invoices and an admin view.
7. **Android and Flutter** projects include `.github/workflows/android-apk.yml`. Pushing them to GitHub builds an installable APK.

Published apps get `https://<name>.aadhi.online/`, a separate origin for
untrusted generated code. Agents no longer get their own subdomains
(`AADHI_AGENT_SUBDOMAINS=0`). Old agent addresses redirect to the agent's
workspace page.

## Tests

`python -m unittest discover -s tests` covers these rules, for example
`tests/test_email_delivery.py`, `tests/test_agent_actions.py`,
`tests/test_factory_reliability.py` and `tests/test_erp_agent.py`.
