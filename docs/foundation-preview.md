# Private workspace preview

Build and start the existing preview with `docker compose up --build -d --wait`.
Compose builds one image for both the workspace API and worker. The worker starts
after the workspace readiness check passes. The workspace binds to
`127.0.0.1:18080`. Use an approved SSH tunnel for access from another machine.

An already loaded, validated image can be used with
`AADHI_PREVIEW_IMAGE=<image-tag> docker compose up -d --no-build --wait`.
Use a unique version tag for each release candidate. For an image-only rollback,
point the same command at a previously verified image compatible with the stored
data. Database rollback and production cutover require separate validation.

This environment supports the catalogue, customer accounts, approved plans,
supported execution, recurring schedules, and offline browser sessions.
See [requirements traceability](requirements-traceability.md) for release status.
