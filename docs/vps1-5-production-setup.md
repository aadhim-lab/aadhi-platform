# VPS1–VPS5 production setup runbook

## What can be launched today

The five-host command below runs a readiness inventory. The repository also ships a one-command **private staging** deploy. The production deployment remains gated on the distributed manifests, secret provisioning, and acceptance evidence listed below. Use a reviewed Git revision throughout.

### One-command five-host readiness check

Configure OpenSSH aliases `aadhi-vps1` through `aadhi-vps5` for the approved private paths and the correct account on each host. Verify the host keys through the normal operations process. Use a deployment identity separate from GitHub Actions CI.

```bash
bash scripts/preflight_vps.sh
```

The wrapper runs the existing host inventory on each server and returns nonzero if any host cannot be checked. Review listener bindings, Docker/Compose availability, disk space and role-specific processes privately. No installation, DNS changes, or service restarts take place.

### One-command private staging delivery

On VPS1, from a clean checkout of the verified revision and with the VPS2 Ollama forward established at `127.0.0.1:11435`:

```bash
bash scripts/deploy_staging.sh
```

The script checks `qwen3:8b`, starts the private staging Compose project, retains the existing volume and checks `127.0.0.1:18082/api/ready`. The gated GitHub staging workflow can run this command automatically when the hosted preview and VPS5 integration checks for the same `main` revision pass.

## Production provisioning and order

| Order | Host | Setup and verification before activation |
|---|---|---|
| 1 | VPS5 | Provision PostgreSQL 16 on the private network with persistent storage, TLS, scoped application/backup roles, retention and off-host backups. Keep rootless CI isolated. Use `infra/postgres/compose.yml` as the standalone database foundation. Verify logical restore and tenant-owned fixture data. |
| 2 | VPS2 | Keep Ollama and the approved model reachable only to the service identities that use it. Verify the model route from VPS1 and VPS3 with `scripts.check_ai_models`. Record cold/warm latency and concurrent capacity. |
| 3 | VPS3 | Prepare the worker and scheduler from the same pinned image and configuration as the API. Set private PostgreSQL and model access using deployment secrets. Start with one worker. Validate approval, two-step checkpointed execution, retry, cancellation and restart recovery. |
| 4 | VPS4 | Prepare separate browser and application-build runtimes using the repository foundations. Verify private ingress, isolation and restricted egress, resource limits, cleanup and artifact integrity. Enable live usage only after the corresponding acceptance tests pass. |
| 5 | VPS1 | Prepare private workspace upstreams, reverse proxy routes and certificates. Verify the routes before public cutover. Route `aadhi.io` to the public platform, `aadhi.online` to the workspace and its API, and `aadhi.shop` to the marketplace. |

For an offline SQLite-to-PostgreSQL rehearsal, stop writers and use a backup snapshot and an empty, isolated target with `AADHI_DATABASE_URL` supplied securely:

```bash
python -m scripts.migrate_sqlite /path/to/rehearsal-snapshot.db --confirm-offline
```

Keep production data, backups and credentials separate from staging and CI. Validate the rehearsal before scheduling migration or redirecting users.

## Requirements for the production one-click entry point

1. Require an approved release revision and fixed five-host inventory. Resolve secrets from the deployment environment. Validate host identity, private reachability, storage and incompatible listeners before any writes.
2. Deploy immutable, matching API and worker images. Apply database initialization or migration under a separate operator identity and take a verified pre-release backup. Stop old workers before switching queue ownership.
3. Verify HTTPS routes, sign-in and tenant isolation, run an approved agent chain end to end, and check the revision on each host. Keep live connectors and billing disabled pending their release checks.
4. Record per-host results, image digests and previous revision/configuration. On a failed gate, stop promotion and retain the previous gateway and workers. Roll back a database change through the rehearsed recovery procedure rather than automatically overwriting productive data.
5. Keep public DNS cutover and production activation gated on authorized approval, verified rollback, and sign-off for the relevant product release criteria.

The repository currently has no production-wide installer implementing these steps. Production acceptance also needs a cross-host recovery rehearsal, VPS4 isolation evidence and explicit public activation approval.
