#!/bin/bash
# Deploy the working tree to the Docker host and restart the stack.
#
#   deploy/deploy.sh              # back up the database, sync, rebuild, check
#   DEPLOY_HOST=nas deploy/deploy.sh
#
# The host needs: ssh access, rsync, docker-compose, and an existing
# $DEPLOY_DIR/.env (see .env.example).  .env, the Postgres data directory,
# media and backups on the host are never touched by the sync.
set -euo pipefail

HOST="${DEPLOY_HOST:-synology}"
DIR="${DEPLOY_DIR:-/volume1/docker/training}"
URL="${DEPLOY_URL:-https://training.andyreagan.com}"
REMOTE_PATH='export PATH="$PATH:/usr/local/bin";'

cd "$(dirname "$0")/.."

echo "==> Backing up database on $HOST"
ssh "$HOST" "$REMOTE_PATH mkdir -p $DIR/backups && cd $DIR && \
  if docker ps --format '{{.Names}}' | grep -qx training-db; then \
    docker exec training-db sh -c 'pg_dump -U \"\$POSTGRES_USER\" \"\$POSTGRES_DB\"' \
      | gzip > backups/pre-deploy-\$(date +%Y%m%d-%H%M%S).sql.gz && \
    ls -t backups/pre-deploy-*.sql.gz | tail -n +11 | xargs -r rm -f && \
    ls -lh backups | tail -1; \
  else echo 'no running database, skipping backup'; fi"

echo "==> Syncing code to $HOST:$DIR"
rsync -az --delete \
  --exclude '.env' --exclude 'postgres/' --exclude 'data/' --exclude 'media/' \
  --exclude 'backups/' --exclude '.git/' --exclude '.venv/' --exclude '__pycache__/' \
  --exclude '.pytest_cache/' --exclude '.ruff_cache/' --exclude '*.sqlite3' \
  --exclude 'staticfiles/' --exclude '.DS_Store' --exclude '@eaDir/' \
  ./ "$HOST:$DIR/"

echo "==> Building and restarting"
ssh "$HOST" "$REMOTE_PATH cd $DIR && docker-compose up -d --build --remove-orphans 2>&1 | tail -15"

echo "==> Waiting for $URL"
for _ in $(seq 1 40); do
  code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "$URL/about/" || true)
  [ "$code" = 200 ] && break
  sleep 5
done
echo "/about/ -> $code"
[ "$code" = 200 ] || { echo "site did not come up"; exit 1; }

demo=$(curl -s -o /dev/null -m 10 -w '%{http_code} %{redirect_url}' "$URL/demo/")
echo "/demo/  -> $demo"
ssh "$HOST" "$REMOTE_PATH docker logs --tail 3 training-demo-reset 2>&1"
