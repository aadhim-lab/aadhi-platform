# AADHI deployment and staging

Follow the [private preview guide](foundation-preview.md) to start the local
workspace and worker. The [architecture](architecture.md#five-vps-target-deployment)
maps the five existing hosts to their intended production roles. Run the
read-only `scripts/preflight.sh` inventory on an authorized host before changing
its configuration and review the output before sharing it. See the
[five-host setup runbook](vps1-5-production-setup.md) for the one-command inventory,
role-specific rollout order, and production activation gates.

| Gate | Current status |
|---|---|
| Private preview, PostgreSQL migration and logical restore | Verified on VPS 5 CI |
| Local Ollama inference | Verified on VPS 2 |
| Model-backed workspace task over the private network | Pending |
| Dedicated VPS 4 runtime isolation | Pending |
| Distributed deployment, load, failover and cross-host recovery | Pending |
| Production approval, DNS cutover and live billing | Pending |

## Database recovery check

The VPS 5 integration workflow backs up the disposable PostgreSQL integration database
with `pg_dump` and restores it into a separate empty database. It compares fixture
records and checks that the application can sign in and read runs, schedules and
artifact validations, pending invitations and team audit history from the restored database. The workflow retains the check
output as evidence and discards the databases when the job finishes.

For staging, restore the backup into an isolated database with the same application
version. Keep workers and outbound integrations stopped while checking tenant access,
scheduled work and artifact integrity. Record the elapsed recovery time and the age
of the backup. Infrastructure recovery across hosts, backup storage and retention,
and the agreed recovery objectives require validation in the five-VPS environment.

## Private Compose acceptance

VPS 5 CI starts the workspace and worker from the same tested image on an
internal Docker network without published ports. It uses an Ollama-compatible
fixture to exercise sign-in, planning, approval, worker execution and result
retrieval, then removes the disposable services and volume. The live Ollama
path and persistent five-VPS staging deployment require separate validation.

## Private inference staging check

From an approved staging host, use the deployment's configured model route and
run a low-volume probe against the private inference service.

```sh
python -m scripts.check_ai_models --model qwen3:8b --samples 5 --timeout-seconds 30 --warmup-timeout-seconds 120
```

The probe sends a fixed synthetic prompt and reports status and elapsed time per
sample, median and maximum latency. The optional warm-up request is reported
separately and is excluded from the latency threshold and measured samples.
If warm-up fails, the probe exits before sending measured samples. Supply `--max-latency-ms` once a staging
latency target has been agreed. The command exits with a failure status when any
sample fails or exceeds the supplied limit. Save the output alongside the staging
evidence. These sequential samples measure basic reachability and response time.
Concurrent capacity requires a separate staging load test.

On 30 November 2026, an operator verified local Ollama inference for `qwen3:8b`
on VPS 2. The short request with thinking disabled took 31.11 seconds cold
(30.48 seconds of model load) and 0.377 seconds warm (22 of 23 prompt tokens
cached). These results describe those two local requests. For the default Ollama route, set `AADHI_OLLAMA_THINK=false` to match the
thinking setting used by the local check. For an explicit Ollama route in
`AADHI_AI_ROUTES`, use the JSON boolean `"think": false`. Omitting the
setting lets Ollama choose the model default. Match these settings in the
workspace and worker environments. The probe does not set the output token
cap used in the local diagnostic. Verify the gateway path over the
private staging network and assess concurrent capacity separately.

## VPS 1 private staging

The live staging acceptance at revision `0e649b9` completed one approved
model-backed step through VPS 2 `qwen3:8b` (run
`99b4402c-4585-48f9-9966-aa9496a39a29`).

From a clean tracked checkout on VPS 1, run `bash scripts/deploy_staging.sh`.
The script checks the SSH forward at `127.0.0.1:11435` before starting the
`aadhi-platform-staging` project and verifying workspace readiness on
`127.0.0.1:18082`. It reuses the staging project's SQLite volume. Both services
use Linux host networking to reach the loopback tunnel, and the workspace
binds to loopback.

The current manual tunnel must stay connected for model access. Persistent
tunnel credentials and deployment runner access are still staging prerequisites
for unattended releases.

### Automated private staging releases

The GitHub staging workflow can roll out a verified `main` revision after the
VPS 5 and hosted browser workflows pass. It runs on a dedicated VPS 1 runner
with the `aadhi-vps1-staging` label. Before enabling it, provision that runner
with access to the staging Docker project and ensure the VPS 2 tunnel stays
available on VPS 1 loopback. Set the repository variable
`AADHI_STAGING_AUTO_DEPLOY` to `true` only after those prerequisites are verified.
Existing Compose project and volume names are reused. Public domains and DNS
continue through their separate deployment and acceptance steps.

## Public domains and host preparation

| Domain | Gateway destination |
|---|---|
| `aadhi.io` | Serve `/public/platform.html` at the site root |
| `aadhi.online` | Workspace routes and same-origin API |
| `aadhi.shop` | Serve `/public/marketplace.html` at the site root |

The public pages are packaged with the workspace image. On the marketing and
marketplace hosts, expose the site assets and keep the workspace API scoped to
the workspace host. Marketplace installation and payment are pending.

Before gateway changes, inventory the currently running VPS 1 proxy, listener
ports, existing routes, and certificate ownership. Use a separate gateway
route and workspace environment for public access. Keep Ollama, the build
service, database, and browser runtime on approved private networks. Validate
VPS 3 build isolation and VPS 4 browser isolation before enabling those
capabilities. Keep VPS 5's CI identity separate from production data access.

Verify DNS, HTTPS, and the intended root page from an external client on each
domain before announcing a release. Workspace readiness and sign-in should be
checked through the gateway in addition to the existing staging CI. A single
gateway on VPS 1 remains a single point of failure until failover is tested.
