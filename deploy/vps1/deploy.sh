#!/usr/bin/env bash
# Build and (re)start the Aadhi platform containers on VPS1. Safe to re-run.
# Usage: deploy/vps1/deploy.sh [git-ref]   (run as a sudo-capable user in the docker group)
set -euo pipefail
# One deploy at a time: a second run waits (up to 20 minutes) instead of racing the first
# over the same containers.
LOCK=/var/lock/aadhi-deploy.lock
[ -w /var/lock ] || LOCK=/tmp/aadhi-deploy.lock
exec 9>"$LOCK"
if ! flock -n 9; then
  echo "== Another deploy is running; waiting for it to finish"
  flock -w 1200 9 || { echo "gave up waiting for the other deploy"; exit 1; }
fi
REF="${1:-claude/monday-demo-erp-appfactory}"
APP_DIR=/opt/aadhi-platform
REPO=https://github.com/aadhim-lab/aadhi-platform.git
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP=/var/backups/aadhi/$STAMP

echo "== Backup to $BACKUP"
sudo install -d -m 700 "$BACKUP"  # holds a copy of the database: root only
sudo cp -a /etc/nginx "$BACKUP/nginx"
docker ps -a --format '{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}' | sudo tee "$BACKUP/docker-ps.txt" >/dev/null
if docker volume inspect aadhi-platform_platform_data >/dev/null 2>&1; then
  docker run --rm -v aadhi-platform_platform_data:/data -v "$BACKUP":/backup alpine:3.20 \
    sh -c 'cd /data && tar czf /backup/platform-data.tgz .' || echo "warning: data volume backup failed"
fi

echo "== Code ($REF)"
if [ ! -d "$APP_DIR/.git" ]; then
  sudo mkdir -p "$APP_DIR" && sudo chown "$(id -u):$(id -g)" "$APP_DIR"
  git clone "$REPO" "$APP_DIR"
fi
cd "$APP_DIR"
git fetch origin "$REF"
git checkout -q -B deploy FETCH_HEAD
COMMIT=$(git rev-parse --short HEAD)
echo "deploying $COMMIT"

echo "== Environment"
if ! sudo test -f /etc/aadhi/platform.env; then
  # Group docker can read it so docker compose (run by a docker-group user) can load it; nobody else can.
  sudo install -d -m 750 -o root -g docker /etc/aadhi
  sudo install -m 640 -o root -g docker deploy/vps1/platform.env.example /etc/aadhi/platform.env
  echo "created /etc/aadhi/platform.env from the example"
fi

echo "== Build and start"
export AADHI_IMAGE_TAG="$COMMIT"
docker compose -f deploy/vps1/docker-compose.yml build api
docker tag "aadhi-platform:$COMMIT" aadhi-platform:current
# An interrupted earlier recreate can leave a renamed, never-started container (<id>_aadhi-platform-worker-1)
# that makes the next "up" fail with "No such container". Remove such leftovers first; running containers are untouched.
docker ps -a --filter status=created --filter status=exited --format '{{.Names}}' \
  | grep -E '^[0-9a-f]{12}_aadhi-platform-(api|worker)-[0-9]+$' | xargs -r docker rm -f >/dev/null || true
if ! docker compose -f deploy/vps1/docker-compose.yml up -d --remove-orphans; then
  echo "compose up failed; removing stopped platform containers and retrying once"
  docker ps -a --filter status=created --filter status=exited --format '{{.Names}}' \
    | grep -E '(^|_)aadhi-platform-(api|worker)-[0-9]+$' | xargs -r docker rm -f >/dev/null || true
  docker compose -f deploy/vps1/docker-compose.yml up -d --remove-orphans
fi
for i in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:18100/api/ready >/dev/null; then echo "api ready ($COMMIT)"; break; fi
  sleep 2
  [ "$i" = 40 ] && { echo "api did not become ready"; docker compose -f deploy/vps1/docker-compose.yml logs --tail 80 api; exit 1; }
done

echo "== nginx include files"
sudo install -m 644 deploy/vps1/nginx-aadhi-platform.conf /etc/nginx/conf.d/aadhi-platform.conf
sudo install -m 644 deploy/vps1/proxy-platform.inc /etc/nginx/snippets/aadhi-proxy-platform.inc
sudo nginx -t
sudo systemctl reload nginx
echo "== Done: $COMMIT (backup in $BACKUP)"
