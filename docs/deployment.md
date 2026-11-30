# Deployment plan (not yet executable)
VPS 1: gateway and web; VPS 2: retain Ollama; VPS 3: factory and orchestration; VPS 4: runtime; VPS 5: data and control. Verify existing workloads before installation. Use private encrypted networking, no public database or Ollama port. DNS changes only after health checks. Do not commit credentials or private keys.
Run bash scripts/preflight.sh on each host before deployment. Review output for sensitive details before sharing. Production deployment is blocked until implementation, security validation and recovery testing are complete.

## Database recovery check

The VPS 5 integration workflow backs up the disposable PostgreSQL integration database
with `pg_dump` and restores it into a separate empty database. It compares fixture
records and checks that the application can sign in and read runs, schedules and
artifact validations from the restored database. The workflow retains the check
output as evidence and discards the databases when the job finishes.

For staging, restore the backup into an isolated database with the same application
version. Keep workers and outbound integrations stopped while checking tenant access,
scheduled work and artifact integrity. Record the elapsed recovery time and the age
of the backup. Infrastructure recovery across hosts, backup storage and retention,
and the agreed recovery objectives require validation in the five-VPS environment.

## Private inference staging check

From an approved staging host, use the deployment's configured model route and
run a low-volume probe against the private inference service.

```sh
python -m scripts.check_ai_models --model qwen3:8b --samples 5 --timeout-seconds 30
```

The probe sends a fixed synthetic prompt and reports status and elapsed time per
sample, median and maximum latency. Supply `--max-latency-ms` once a staging
latency target has been agreed. The command exits with a failure status when any
sample fails or exceeds the supplied limit. Save the output alongside the staging
evidence. These sequential samples measure basic reachability and response time.
Concurrent capacity requires a separate staging load test.
