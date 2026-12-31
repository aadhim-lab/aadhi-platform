# Ready-made helpers: Hermes, OpenClaw and n8n run by Aadhi

They are members of every team in **Orchestration** from the start. The first step that needs one
turns it on: the n8n workflows at once, because they only read public information, and Hermes and
OpenClaw when an owner or admin approves the step. **Integrations → Add a system** turns one on by
hand. One that was removed there stays away until somebody turns it on again. There is nothing to
install and nothing to enter. Customers with their
own keep connecting it; see [external agents](external-agents.md).

| Helper | What the customer gets | Where it runs |
|---|---|---|
| Hermes | A private agent that reads the web, keeps notes and remembers | One container for each organization on the helper server |
| OpenClaw | A private agent that reads the web and works on documents in its own workspace | The same |
| n8n workflows | Read a news feed, check a website, get exchange rates | One hidden n8n on vps1 |

Without the settings below nothing is offered and nothing changes.

## How it is kept safe

- **Aadhi has no Docker access.** It talks to a small service (`services/helpers/broker.py`) that can only set up, start, stop, remove and hand a task to the helper of a customer id it checks first.
- **Each container** has its own network, no capabilities, a read-only system, no root, and limits on memory, CPU and processes. Its settings are mounted read-only. Only its own data folder can be written.
- **Tools**: web and files. Terminal, code, messaging, automation and device tools are off.
- **Network**: `deploy/helpers/firewall.sh` lets the containers reach the public internet only, not this server, private addresses or mail ports. The service does not start without these rules.
- **Reading pages**: Hermes' free search cannot open pages, and its page readers are other companies' services. `hermes_pages.py` reads them inside the customer's container instead, so no other company sees what is read.
- **Model key**: a helper thinks with Aadhi Universe. Its key is derived, not stored. It opens the chat API and nothing else, uses the organization's own allowance, and stops working when the helper is turned off or removed.
- **Cost**: a helper sends its whole conversation again with every step, so it always uses the low-cost models (DeepSeek Flash first), whatever the task says. After 25 steps or 40 lookups, or when its conversation fills two thirds of its room, it has to answer with what it has. When the day's AI limits are used up, its tasks wait until midnight UTC and go on by themselves; Aadhi's own small model is not used for them.
- **Checked answers**: before a person sees what Hermes or OpenClaw found, or what an expert wrote from it, Aadhi opens up to 10 of the named pages again and compares prices, phone numbers and key claims with them (`fact_check.py`). Mistakes are corrected in the text. A note below it names what was corrected, with the page, and what no page confirms. A correction counts only with words that are on the page. Without cloud models, or when the day's AI limit is used up, there is no check, and the note says so.
- **Approval**: every task from Orchestration waits for approval unless the customer allows it from now on. The n8n workflows only read public information, so they run without asking.
- **n8n** has no screen, no published port and blocks private addresses (`N8N_SSRF_PROTECTION_ENABLED`). Customers do not build workflows in it: its free licence does not allow that.
- **Removing** a helper deletes its container and everything it kept.

Helpers sleep after 30 minutes without work, so `AADHI_HELPERS_MAX_RUNNING` limits helpers at
work, not customers. When all are at work, a task waits for its turn.

## Measured on a test machine (24 December 2026)

| | Memory | Start |
|---|---|---|
| Hermes | about 450 MB (limit 1 GB) | about 20 seconds |
| OpenClaw | about 1 GB (limit 2 GB) | 25 to 30 seconds with 2 CPUs, over 100 with 1 |
| n8n 3.7.6 | about 600 MB (limit 1.5 GB) | under 1 minute the first time |

## Set up the helper server

1. Pull fixed versions of both images: `docker pull nousresearch/hermes-agent:<version>` and `docker pull openclaw/openclaw:<version>-slim`.
2. Copy `services/helpers/broker.py`, `services/helpers/hermes_pages.py` and `deploy/helpers/firewall.sh` to `/opt/aadhi-helpers/`, owned by root. After a new version of these files, restart the service: customers' helpers get the new settings with their next task.
3. Copy `deploy/helpers/helpers.env.example` to `/etc/aadhi/helpers.env` (root, mode 600), and fill it in.
4. Copy `deploy/helpers/aadhi-helpers.service` to `/etc/systemd/system/`, then `systemctl enable --now aadhi-helpers`.
5. From vps1, forward `127.0.0.1:18200` to the same address there, with an SSH key that may do only this (`restrict,port-forwarding,permitopen="127.0.0.1:18200"`).

Check from inside a running container that this server and private addresses do not answer:
`docker exec <container> curl -m 4 http://<this server>:22` must time out.

On vps4 two containers that never start, `aadhi-helpers-keep-hermes` and `aadhi-helpers-keep-openclaw`, keep the images
from the daily image cleanup. Make them again when an image version changes.

## Set up n8n on vps1

1. Make `deploy/n8n/.env` (mode 600) with `N8N_VERSION`, `AADHI_N8N_TOKEN` and `N8N_ENCRYPTION_KEY`. The last two are random. Tested with version 3.7.6.
2. `docker compose -f deploy/n8n/docker-compose.yml up -d`. It loads the workflows at every start.
3. Add its volume and the encryption key to the nightly backup.

To add a workflow: put its file in `deploy/n8n/workflows`, and add an operation with the same
name to `ready_n8n` in `services/core/connector_catalogue.py`.

## Turn it on in Aadhi

In `/etc/aadhi/platform.env` on vps1, then restart the api and the worker:

```
AADHI_HELPERS_URL=http://127.0.0.1:18200
AADHI_HELPERS_TOKEN=<the same as in helpers.env>
AADHI_N8N_URL=http://172.30.231.2:5678
AADHI_N8N_TOKEN=<the same as in deploy/n8n/.env>
```

Changing `AADHI_HELPERS_TOKEN` also changes every model key. "Check connection" gives a helper
its new key.

To take the helpers away again, empty these settings and restart. The connections stay, and say
that the helper is not available.
