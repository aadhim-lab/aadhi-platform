# Deploying the Aadhi platform on VPS1

This page covers how vps1 is set up. For the step-by-step deploy, checks, rollback
and key changes, use the [operations runbook](operations-runbook.md).

VPS1 (`69.62.81.165`, Ubuntu) runs nginx with TLS in front of the platform
containers. The platform API listens only on `127.0.0.1:18100`.

```
Internet ── nginx :443 ──┬─ aadhi.io, www.aadhi.io, aadhi.online,
                         │  aadhi.shop, www.aadhi.shop ───────────────► 127.0.0.1:18100 (platform API)
                         ├─ legacy.aadhi.online ──────────────────────► previous Next.js app :3000 / API :8000
                         └─ *.aadhi.online ─► platform first (App Builder apps, AADHI_SITES_DOMAIN=aadhi.online);
                                              a 404 falls back to Traefik :8080 (existing customer sites)
platform API + worker (docker, host network) ── shared volume aadhi-platform_platform_data (SQLite)
                                             └─ Ollama on VPS2 via the SSH tunnel 127.0.0.1:11435
                                             └─ more Ollama servers (vps3) from AADHI_AI_EXTRA_BASE_URLS, reachable only from vps1
```

## Files

| File | Purpose |
|---|---|
| `deploy/vps1/deploy.sh` | Backup, fetch code, build, start, health-check, install nginx includes |
| `deploy/vps1/docker-compose.yml` | `api` (uvicorn, 2 workers) and `worker`, host networking |
| `deploy/vps1/platform.env.example` | Template for `/etc/aadhi/platform.env` (`root:docker 640`, never committed) |
| `deploy/vps1/nginx-aadhi-platform.conf` | Upstream + websocket map → `/etc/nginx/conf.d/aadhi-platform.conf` |
| `deploy/vps1/proxy-platform.inc` | Proxy headers and 330 s timeouts → `/etc/nginx/snippets/aadhi-proxy-platform.inc` |

## Deploy or update

```sh
ssh vps1
curl -fsSL https://raw.githubusercontent.com/aadhim-lab/aadhi-platform/<branch>/deploy/vps1/deploy.sh -o /tmp/deploy.sh
bash /tmp/deploy.sh <branch-or-tag>
```

Each run backs up `/etc/nginx`, the container list and the data volume to
`/var/backups/aadhi/<timestamp>/`, builds `aadhi-platform:<commit>`, restarts
the containers and waits for `/api/ready`.

## nginx server blocks (site file `/etc/nginx/sites-enabled/aadhi`)

```nginx
# aadhi.online (existing TLS block): everything goes to the platform
location / { include snippets/aadhi-proxy-platform.inc; }

# aadhi.shop
server {
    server_name aadhi.shop www.aadhi.shop;
    location / { include snippets/aadhi-proxy-platform.inc; }
    # certbot --nginx adds listen 443 ssl + the redirect
}

# aadhi.io (main site, same platform; "/" serves the public site with downloads)
server {
    server_name aadhi.io www.aadhi.io;
    location / { include snippets/aadhi-proxy-platform.inc; }
}

# *.aadhi.online wildcard block (keeps its aadhi.online, *.aadhi.online certificate)
location / {
    proxy_intercept_errors on;
    error_page 404 = @aadhi_traefik;      # unknown names keep going to the existing customer sites
    include snippets/aadhi-proxy-platform.inc;
}
location @aadhi_traefik { proxy_pass http://127.0.0.1:8080; ... }
```

Certificates: `sudo certbot --nginx -d aadhi.shop -d www.aadhi.shop --redirect` and
`sudo certbot --nginx -d aadhi.io -d www.aadhi.io --redirect`.
Renewal runs from certbot's systemd timer. Caution: when certbot is run for a
single `*.aadhi.online` subdomain it may attach that certificate to the wildcard
server block; the wildcard block must keep the `aadhi.online, *.aadhi.online`
certificate (expires 2027-01-31, renews automatically). `sites-enabled/aadhi`
is a symlink to `sites-available/aadhi`.

## App Builder on the local model

App builds run in the background: the browser starts a build and polls
`GET /api/tenants/{tenant}/builds/{id}`, so no proxy timeout applies. On the CPU-only
VPS2, qwen3:8b writes about 16 tokens a second, so a whole app takes several minutes.
Set `AADHI_OLLAMA_NUM_CTX=16384` (Ollama's default 4096-token window truncates apps) and
`AADHI_FACTORY_TIMEOUT=1200`. Apps are generated as an App Kit spec (JSON) rendered by a built-in runtime,
so the local model produces complete apps; with Claude enabled (below), builds are faster.

Publishing: `AADHI_SITES_DOMAIN=aadhi.online` serves each published app at `https://<name>.aadhi.online/`.

## AI plans

Organizations start on Aadhi Free. A Pro/Enterprise request appears as a notification for the organization and
in the `ai_plan_requests` table. After billing is agreed, switch it on:
`docker compose -f deploy/vps1/docker-compose.yml exec api python -c "from services.core import ai_plans; ai_plans.set_plan('<tenant-id>','pro')"`.
Paid organizations use `AADHI_PREMIUM_MODEL` (a route alias from `AADHI_AI_ROUTES`, e.g. a Claude route) for builds and agents.

## Enabling Claude

1. `sudoedit /etc/aadhi/platform.env`
2. Set `ANTHROPIC_API_KEY=...` and uncomment the three Claude lines
   (`AADHI_AI_ROUTES`, `AADHI_AI_ALLOWED_MODELS`, `AADHI_FACTORY_MODEL`). To keep Free organizations on the local
   model and give Claude only to paid plans, set `AADHI_PREMIUM_MODEL` to the Claude route alias instead of
   `AADHI_FACTORY_MODEL`.
3. `cd /opt/aadhi-platform && docker compose -f deploy/vps1/docker-compose.yml up -d`

The key is read from the environment only; it is never logged or shown in the UI.

## Operations

```sh
cd /opt/aadhi-platform
docker compose -f deploy/vps1/docker-compose.yml ps
docker compose -f deploy/vps1/docker-compose.yml logs -f --tail 100 api worker
curl -fsS http://127.0.0.1:18100/api/ready
```

## Rollback

- **Application:** `docker tag aadhi-platform:<previous-commit> aadhi-platform:current && docker compose -f deploy/vps1/docker-compose.yml up -d`
- **nginx:** `sudo cp -a /var/backups/aadhi/<stamp>/nginx/. /etc/nginx/ && sudo nginx -t && sudo systemctl reload nginx`
  restores the previous routing (the old Next.js app and API keep running and are also at `legacy.aadhi.online`).
- **Data:** stop the containers and restore `platform-data.tgz` into the volume.

## Security notes

- The API binds to loopback only; nginx is the only public entry point (ufw allows 22, 80, 443).
- Ollama on VPS2 accepts connections only from VPS1 (ufw); VPS1 reaches it through an SSH tunnel.
- `/etc/aadhi/platform.env` is `root:docker 640` (readable only by root and docker-group operators) and holds all secrets.
