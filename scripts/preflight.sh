#!/usr/bin/env bash
# Read-only host inventory; no installation or configuration changes.
set -u
echo "=== AADHI preflight ==="
hostname
cat /etc/os-release
nproc
free -h
df -h /
if command -v docker >/dev/null; then
 docker --version
 docker compose version
 docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Ports}}'
fi
ss -lnt
if command -v ollama >/dev/null; then
 ollama --version
 ollama list
fi
