# Aadhi operations runbook

Step-by-step procedures for the live platform. For how the parts fit together,
see the [architecture](architecture.md). For every setting, see the
[configuration reference](configuration.md).

Ground rules:

- **Never paste secrets** into chat, commits, PRs, issues or logs. Secrets live only in `/etc/aadhi/platform.env` (vps1) and `/etc/aadhi/agents.env` (vps2).
- **One deploy at a time.** Several people or sessions may work on the live branch. Before you deploy, check that nobody else is deploying, and announce when you're done.
- **The live branch is `claude/monday-demo-erp-appfactory`.** Merge reviewed PRs into it, then deploy from it.

## 1. Deploy a change to vps1

Hosts and IPs are in the [host inventory](architecture.md#host-inventory).

Prerequisites: the PR is merged into the live branch, CI is green, and you hold
the deploy slot.

```sh
ssh <deploy-user>@69.62.81.165   # vps1: a sudo-capable user in the docker group, or your ~/.ssh/config alias
cd /opt/aadhi-platform
git fetch origin claude/monday-demo-erp-appfactory
git checkout -q -B deploy FETCH_HEAD          # makes sure deploy.sh itself is current
bash deploy/vps1/deploy.sh claude/monday-demo-erp-appfactory
```

`deploy.sh` does the following, in order:

1. Backs up `/etc/nginx`, the container list (`docker-ps.txt`) and the data volume (`platform-data.tgz`) to `/var/backups/aadhi/<YYYYmmdd-HHMMSS>/`.
2. Checks out the ref into `/opt/aadhi-platform` as branch `deploy`.
3. Creates `/etc/aadhi/platform.env` from the example only if it doesn't exist yet. An existing file is never touched.
4. Builds `aadhi-platform:<short-commit>`, tags it `aadhi-platform:current`, and restarts `api` and `worker`.
5. Waits up to 80 s for `http://127.0.0.1:18100/api/ready`. If the API isn't ready, it prints the API logs and exits with an error.
6. Installs the nginx include files, runs `nginx -t` and reloads nginx.

It ends with `== Done: <commit> (backup in /var/backups/aadhi/<stamp>)`. Note
both values in the deploy announcement.

### Verify after every deploy

```sh
cd /opt/aadhi-platform
docker compose -f deploy/vps1/docker-compose.yml ps                     # api healthy, worker up
docker inspect -f '{{.Config.Image}}' aadhi-platform-api-1 aadhi-platform-worker-1   # both on the new commit
for u in https://aadhi.online/api/ready https://aadhi.online/app https://aadhi.online/chat https://aadhi.io https://aadhi.shop; do
  printf '%s %s\n' "$(curl -s -o /dev/null -w '%{http_code}' "$u")" "$u"; done   # all 200
curl -s -o /dev/null -w '%{http_code}\n' https://aadhi.online/api/openai/v1/models  # 401 without a token (not 404)
docker compose -f deploy/vps1/docker-compose.yml logs --since 5m api worker | grep -iE 'error|traceback' | tail -20
```

Container names follow Compose's `<project>-<service>-1` pattern. If `docker
inspect` can't find them, use `docker compose ... ps` to get the names.

Local model check from inside the API container (needs no token):

```sh
docker compose -f deploy/vps1/docker-compose.yml exec -T api python -c "
import time; from services.core import ai_router
t=time.time(); a,r=ai_router.complete([{'role':'user','content':'What is 17*23? Reply with just the number.'}],mode='local')
print(repr(a[:40]), r.get('provider'), r.get('model'), round(time.time()-t,1),'s')"
```

A warm local model answers in seconds. About 90 s means a cold load. See
[the model is slow](#the-first-answer-takes-a-minute-or-more).

### Roll back

| What | Command |
|---|---|
| Application | `docker tag aadhi-platform:<previous-commit> aadhi-platform:current && docker compose -f deploy/vps1/docker-compose.yml up -d` |
| nginx | `sudo cp -a /var/backups/aadhi/<stamp>/nginx/. /etc/nginx/ && sudo nginx -t && sudo systemctl reload nginx` |
| Data | Stop both containers, restore `platform-data.tgz` into the `aadhi-platform_platform_data` volume, start them again (see below) |
| Environment | `sudo cp /var/backups/aadhi/<file> /etc/aadhi/platform.env`, then `docker compose -f deploy/vps1/docker-compose.yml up -d` |

The previous commit is in the `docker-ps.txt` of the newest backup, and the
older images stay on the host (`docker images aadhi-platform`).

Data restore:

```sh
cd /opt/aadhi-platform
docker compose -f deploy/vps1/docker-compose.yml stop api worker
docker run --rm -v aadhi-platform_platform_data:/data -v /var/backups/aadhi/<stamp>:/backup alpine:3.20 \
  sh -c 'cd /data && rm -rf ./* && tar xzf /backup/platform-data.tgz'
docker compose -f deploy/vps1/docker-compose.yml up -d
```

A data restore loses everything written since that backup, so take a fresh
backup of the current volume first.

## 2. Change a setting or add an API key

1. Back up the file: `sudo cp -a /etc/aadhi/platform.env /var/backups/aadhi/platform.env.$(date +%Y%m%d-%H%M%S)`
2. Edit it: `sudoedit /etc/aadhi/platform.env`. Add or change one `NAME=value` line per setting. Don't add quotes or spaces around `=`.
3. Apply it: `cd /opt/aadhi-platform && docker compose -f deploy/vps1/docker-compose.yml up -d`. Compose recreates both containers with the new environment.
4. Check that the setting is present without printing its value:
   `sudo grep -oE '^(AADHI_DEEPSEEK_API_KEY|AADHI_ANTHROPIC_API_KEY)=.+' /etc/aadhi/platform.env | cut -d= -f1`
5. Run the checks in [Verify after every deploy](#verify-after-every-deploy).

Cloud model keys (any subset works, and Auto starts using them right away):

| Key | Gives |
|---|---|
| `AADHI_DEEPSEEK_API_KEY` | Fast, low-cost everyday answers (recommended first) |
| `AADHI_ANTHROPIC_API_KEY` | Claude for writing, code, documents and App Builder |
| `AADHI_OPENAI_API_KEY` | OpenAI models |
| `AADHI_OLLAMA_API_KEY` | Open models on Ollama Cloud (backup, limited parallelism) |

To check which providers the router sees:

```sh
docker compose -f deploy/vps1/docker-compose.yml exec -T api python -c "
from services.core import ai_providers as p
print({m: bool(p.provider_config(m)) for m in ('claude','openai','deepseek','ollama_cloud','local')})"
```

## 3. Add a local model server

Each CPU Ollama server answers one request at a time. Adding servers adds
capacity and removes the single point of failure. This is how vps3 was added.

On the new server (as root):

1. Install Ollama as a systemd service, with the same version and service overrides as vps2 (`systemctl cat ollama` on vps2). Bind it with `OLLAMA_HOST=0.0.0.0:11434`.
2. Pull the same models as vps2 (`ollama list` on vps2, at least `qwen3:8b`).
3. Firewall: `ufw default deny incoming`, `ufw allow OpenSSH`, `ufw allow from 69.62.81.165 to any port 11434 proto tcp` (vps1), `ufw enable`.
4. Check from vps1: `curl -s http://<new-server-ip>:11434/api/tags` (for vps3: `http://179.197.253.154:11434`) lists the models. From any other machine the port must be refused.

On vps1:

5. Back up `platform.env`, then add or extend `AADHI_AI_EXTRA_BASE_URLS=http://<new-server-ip>:11434` (today: `http://179.197.253.154:11434` for vps3) (comma-separated for several servers, at most 8 in total).
6. `docker compose -f deploy/vps1/docker-compose.yml up -d`, then wait for `/api/ready`.
7. Within 5 minutes the worker's warm-up loads the model on every server. Check on the new server: `curl -s 127.0.0.1:11434/api/ps` shows the model with context `16384` (the `AADHI_OLLAMA_NUM_CTX` value).
8. Send 4 chats at once in `mode='local'` and check that both servers' Ollama logs (`journalctl -u ollama -f`) show requests.

To take a server out, remove it from `AADHI_AI_EXTRA_BASE_URLS` and restart.
Until then, requests fail over to the other servers if it's down.

## 4. Outside agents: n8n and Hermes Agent (vps2)

Both use **Aadhi Universe** as their model and Aadhi's tools over MCP, with one
token issued to the "Aadhi Universe" organization. See
[external agents](external-agents.md) for how they're wired.

| Task | How |
|---|---|
| Open n8n | `https://n8n.aadhi.io` (owner account set up by the business owner). Credentials "Aadhi Universe" (OpenAI type, base URL `https://aadhi.online/api/openai/v1`) and "Aadhi MCP" (`https://aadhi.online/mcp`, Bearer token) are ready to use. |
| n8n status and logs | On vps2: `docker ps --filter name=n8n` and `docker logs --tail 100 <n8n-container>` |
| Hermes status and logs | On vps2: `systemctl list-units --type=service \| grep -i hermes`, then `systemctl status <unit>` and `journalctl -u <unit> -f` |
| Restart Hermes | `sudo systemctl restart <unit>` |

### Rotate the agents' token

The token is read/write for 90 days from 20 Dec 2026, so it needs renewing
before **mid-March 2027**.

1. In the workspace, open the Aadhi Universe organization, then **Integrations → AI clients**, and create a new token. Alternatively, inside the vps1 API container: `mcp_server.create_token(owner_uid, tenant_id, "Aadhi agents (n8n, Hermes)", "write", 90)`. Don't print the token. Pipe it straight to the next step.
2. On vps2, replace `AADHI_TOKEN=` in `/etc/aadhi/agents.env` (`root:aadhi-agent`, mode 640). Restart the Hermes unit.
3. In n8n, update the key in the "Aadhi Universe" and "Aadhi MCP" credentials.
4. Revoke the old token in **Integrations → AI clients**.

## 5. Troubleshooting

### The first answer takes a minute or more

The local model had to load. Check on vps2 (and vps3): `curl -s 127.0.0.1:11434/api/ps`.

- No model listed: the warm-up isn't reaching that server. Check the worker log for `Model warm-up failed`, and on vps1 check the tunnel (`curl -s 127.0.0.1:11435/api/tags`).
- The context differs from `AADHI_OLLAMA_NUM_CTX`: a client sent another context size, so Ollama reloaded. Every platform path sends the same value. Look for an outside client that calls Ollama directly.
- No cloud key is set: answers on the CPU model take 10 to 60 s by design. Add `AADHI_DEEPSEEK_API_KEY` or another cloud key.

### Agent streams stop after a few minutes

The OpenAI-compatible endpoint sends keep-alive comments. If a client still
drops, raise its own read timeout. Agent calls on the local model may run up to
`AADHI_AGENT_LOCAL_TIMEOUT_SECONDS` (900 s).

### App Builder build "interrupted"

Builds checkpoint their progress every 15 s and resume after worker restarts, up
to `AADHI_BUILD_MAX_ATTEMPTS` (8). Several deploys during one build can use those
up. Avoid deploying while a demo build is running. The user can press **Retry**,
which resumes from the checkpoint.

### Email agent says "Not sent"

There's no organization mailbox connected and no platform SMTP
(`AADHI_SMTP_*`), or the organization reached `AADHI_AGENT_MAIL_DAILY`. Every
message is recorded in `email_outbox`. Operators can see it at `/admin`.

### A live figure is missing (exchange rate, weather, news)

Live sources fail loudly instead of guessing. Check the run's error, then call
the source from the API container. For example, exchange rates come from
`api.frankfurter.dev` (ECB). AED and SAR are worked out from their US dollar
pegs.

### Sites return 502

The API is down or restarting. Run `docker compose -f deploy/vps1/docker-compose.yml ps` and check the
`api` logs. If a deploy just failed, [roll back](#roll-back) the application image.

## 6. Live health check

The workflow [Aadhi live smoke test](../.github/workflows/aadhi-live-smoke.yml) is on `main`. It runs every 6 hours, and you can start it by hand from GitHub Actions (or `gh workflow run aadhi-live-smoke.yml --repo aadhim-lab/aadhi-platform --ref main`). It signs in with the test-only QA account (secrets `AADHI_QA_EMAIL` and `AADHI_QA_PASSWORD`). Then it checks the agents catalogue, streamed chat (it fails if the first token takes over 20 s), context, reading a link, upload, search, an agent task end to end, session renewal and sign-out. The first run on 20 Dec 2026 passed all 15 steps, with a first token in 0.9 to 1.5 s on qwen3:8b.

## 7. Backups

| What | Where | When |
|---|---|---|
| nginx, container list, data volume | `/var/backups/aadhi/<stamp>/` on vps1 | Every deploy |
| `platform.env` copies | `/var/backups/aadhi/platform.env.<stamp>` on vps1 | Before every edit (by hand, as above) |

Backups stay on vps1, and there's no off-host copy or automatic pruning yet.
Check free disk space now and then (`df -h /var/backups`), and copy important
backups off the host.
