# VPS1–VPS5 production setup runbook

## What can be launched today

The five-host command below runs a readiness inventory. The repository also ships a one-command **private staging** deploy. The production deployment remains gated on host-specific networking and secret provisioning, runtime deployment, and acceptance evidence listed below. Use a reviewed Git revision throughout.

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

Keep production data, backups and credentials separate from staging and CI. Validate the rehearsal before scheduling migration or redirecting users. Open an original Application Factory bundle and one of its revisions after the restore. Compare the source digest, parent bundle, change request and recorded validation result with the source snapshot.

## Requirements for the production one-click entry point

1. Require an approved release revision and fixed five-host inventory. Resolve secrets from the deployment environment. Validate host identity, private reachability, storage and incompatible listeners before any writes.
2. Deploy immutable, matching API and worker images. Apply database initialization or migration under a separate operator identity and take a verified pre-release backup. Stop old workers before switching queue ownership.
3. Verify HTTPS routes, sign-in and tenant isolation, run an approved agent chain end to end, and check the revision on each host. Keep live connectors and billing disabled pending their release checks.
4. Record per-host results, image digests and previous revision/configuration. On a failed gate, stop promotion and retain the previous gateway and workers. Roll back a database change through the rehearsed recovery procedure rather than automatically overwriting productive data.
5. Keep public DNS cutover and production activation gated on authorized approval, verified rollback, and sign-off for the relevant product release criteria.

The repository ships separate launch profiles for the VPS1 application and VPS3 worker. A fleet-wide installer remains open. Production acceptance also needs a cross-host recovery rehearsal, VPS4 isolation evidence and explicit public activation approval.

## Operator walkthrough and evidence

Use a release record with the full Git SHA, previous healthy SHA, operator, UTC timestamp, environment, and test links. Record the host alias and result for each step below. Store backup identifiers and secret references in the operations system.

### Rehearse staging on the existing five hosts

1. From an authorized operations machine, run `bash scripts/preflight_vps.sh`. Resolve inaccessible aliases and unexpected listeners before rollout.
2. On VPS2, verify `ollama list` includes `qwen3:8b`. From VPS1, establish or verify the existing loopback forward. For a supervised rehearsal with the preconfigured VPS2 alias, run the following in a separate VPS1 terminal and keep it open for the rehearsal.

   ```bash
   ssh -NT -o BatchMode=yes -o StrictHostKeyChecking=yes \
     -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
     -L 127.0.0.1:11435:127.0.0.1:11434 aadhi-vps2
   ```

   Use the configured forward if it already owns port 11435. An unattended deployment needs a supervised, operator-provisioned forward or a private inference route.

3. On VPS1, run the existing staging script from the clean release checkout and retain its revision and readiness output.

   ```bash
   git rev-parse HEAD
   bash scripts/deploy_staging.sh
   curl -fsS --max-time 5 http://127.0.0.1:18082/api/ready
   docker compose -p aadhi-platform-staging -f docker-compose.yml \
     -f infra/staging/compose.yml ps
   ```

4. On VPS5, confirm the integration job and isolated PostgreSQL restore evidence for the same revision. Check the hosted browser workflow and VPS1 deployment step. Keep the CI database, runner identity, and production database independently scoped.
5. Before enabling VPS3 or VPS4 production work, complete the runtime checks in the next section. The verified VPS1 staging topology keeps its workspace and worker together and uses a staging SQLite volume.

### Distributed production release checks

| Host | Required configuration | Evidence to record |
|---|---|---|
| VPS5 | PostgreSQL 16 reachable through private TLS from the two application hosts. Provision independent application, migration and backup credentials. The included PostgreSQL Compose starts a standalone service without a host port. Configure private connectivity and TLS before using it cross-host. | Verified backup and restore into an empty recovery database, access tests from VPS1 and VPS3, and recorded recovery time and backup age. |
| VPS2 | Ollama serves the approved model through the private route. Configure identical operator-approved model settings on API and workers. | Run `python -m scripts.check_ai_models --model qwen3:8b --samples 5 --timeout-seconds 30 --warmup-timeout-seconds 120` from both approved consumers using their configured route. Record capacity results separately. |
| VPS3 | Run `python -m services.core.worker` from the same immutable application image as VPS1. Set `AADHI_DATABASE_URL` and the approved `AADHI_AI_*` environment through service secrets. Start with a single queue owner during migration. | Approved background execution with the browser closed, followed by worker restart, retry, cancellation and result verification. |
| VPS4 | Provision separate browser and build runtime identities and private ingress. The repository supplies a network-isolated static validator via `python -m scripts.validate_artifact --user-id USER --tenant-id TENANT --artifact-id BUNDLE`. Invoke it with an authorized operator identity and a test bundle. | Tenant isolation, resource and egress limits, cleanup, and artifact integrity. The static validator evidence covers source structure. |
| VPS1 | Run the reviewed application image and production database configuration. Configure public TLS and route `aadhi.io` to `/public/platform.html`, `aadhi.online` to workspace/API, and `aadhi.shop` to `/public/marketplace.html`. | External HTTPS checks, intended home page on each host, same-origin workspace sign-in, tenant isolation and a model-backed business journey. |

### Launch the application and worker on separate hosts

Use the same reviewed checkout on VPS1 and VPS3. Publish the tested application image to your approved registry and record its full digest. Provision a restricted environment file on each host, for example `/etc/aadhi/production.env`, through the operations secret process.

| Setting | Required value |
|---|---|
| `AADHI_PRODUCTION_IMAGE` | The same registry image reference including `@sha256:<digest>` on both hosts. |
| `AADHI_DATABASE_URL` | Private PostgreSQL URI with `sslmode=verify-full`. Use the hostname in the server certificate and percent-encode reserved characters in credentials. |
| `AADHI_POSTGRES_CA_FILE` | Absolute host path to the trusted public CA certificate. The application container user must be able to read it. |
| `AADHI_AI_BASE_URL`, `AADHI_AI_MODEL` | Approved private inference route and model. Supply any provider credential through the restricted environment file. |

Before rollout, sign in to the approved image registry with the deployment identity. Ensure VPS5 database access and the release's schema initialization path are ready. Run the matching check on each host first.

```bash
# On VPS1
python3 -m scripts.production_service check vps1 --env-file /etc/aadhi/production.env
# On VPS3
python3 -m scripts.production_service check vps3 --env-file /etc/aadhi/production.env
```

After approval to start the release, bring up VPS1 first and verify its private readiness. Then start the worker on VPS3 after stopping the previous worker for the same queue.

```bash
# On VPS1
python3 -m scripts.production_service up vps1 --env-file /etc/aadhi/production.env
curl -fsS http://127.0.0.1:18083/api/ready
# On VPS3
python3 -m scripts.production_service up vps3 --env-file /etc/aadhi/production.env
```

The VPS1 profile listens on loopback for the local TLS gateway. The VPS3 profile exposes no inbound port. After starting the worker, verify it by completing an approved workflow backed by the shared database. Keep public traffic on its current gateway until each enabled product passes its release gate.

### Cutover and rollback

1. Back up database and gateway configuration. Record the previous image digest and verify its compatibility with the release schema using a restore rehearsal.
2. Pause queue intake, stop old workers, apply the reviewed database migration, start the new API on the private upstream, and check readiness. Start one new worker and run a controlled workflow. Capture the result and build identifiers before changing public routes.
3. After activation approval, update the gateway, confirm certificates and domain routes from an external client, and monitor readiness, errors and queue progress.
4. If a gate fails, pause queue intake and stop the new workers. Restore the previous gateway target and image when schema compatibility has been verified. Incompatible schema recovery uses the rehearsed database restore with writers stopped. Preserve the failed release logs and avoid deleting either environment's persistent volume.

For the **5 December 2026 EOD IST** target, record deployed staging, distributed production readiness, exact visual parity, and platform acceptance separately. Evidence still required includes VPS4 isolation, the distributed recovery rehearsal, all-agent operation coverage, native builds, and public activation sign-off.
