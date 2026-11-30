#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
revision=$(git rev-parse --short=12 HEAD)
if [[ -n $(git status --porcelain --untracked-files=no) ]]; then
    echo "Commit or restore tracked changes before deploying a staging revision." >&2
    exit 1
fi

if ! inventory=$(curl -fsS --noproxy 127.0.0.1 --max-time 5 http://127.0.0.1:11435/api/tags); then
    echo "The VPS 2 Ollama tunnel is unavailable on 127.0.0.1:11435." >&2
    exit 1
fi

if ! python3 -c '
import json
import sys

try:
    models = json.load(sys.stdin)["models"]
    available = any(model["name"] == "qwen3:8b" for model in models)
except (ValueError, TypeError, KeyError):
    sys.exit("Ollama returned an invalid model inventory.")
if not available:
    sys.exit("qwen3:8b is missing from the VPS 2 Ollama model inventory.")
' <<< "$inventory"; then
    exit 1
fi

export AADHI_PREVIEW_IMAGE="aadhi-platform-staging:$revision"
compose=(docker compose -p aadhi-platform-staging -f docker-compose.yml -f infra/staging/compose.yml)
"${compose[@]}" config --quiet
"${compose[@]}" up --build -d --wait --wait-timeout 90
"${compose[@]}" ps
curl -fsS --max-time 5 http://127.0.0.1:18082/api/ready
printf '\nStaging revision %s is ready.\n' "$revision"
