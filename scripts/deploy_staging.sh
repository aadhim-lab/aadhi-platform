#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
revision=$(git rev-parse --short=12 HEAD)
if [[ -n $(git status --porcelain --untracked-files=no) ]]; then
    echo "Commit or restore tracked changes before deploying a staging revision." >&2
    exit 1
fi

if ! curl -fsS --max-time 5 http://127.0.0.1:11435/api/version >/dev/null; then
    echo "The VPS 2 Ollama tunnel is unavailable on 127.0.0.1:11435." >&2
    exit 1
fi

export AADHI_PREVIEW_IMAGE="aadhi-platform-staging:$revision"
compose=(docker compose -p aadhi-platform-staging -f docker-compose.yml -f infra/staging/compose.yml)
"${compose[@]}" config --quiet
"${compose[@]}" up --build -d --wait --wait-timeout 90
"${compose[@]}" ps
curl -fsS --max-time 5 http://127.0.0.1:18082/api/ready
printf '\nStaging revision %s is ready.\n' "$revision"
