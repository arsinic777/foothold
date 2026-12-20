#!/usr/bin/env bash
# Start the local SearXNG for the live /web tier. Serves JSON at http://127.0.0.1:8888
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$ROOT/searxng"
mkdir -p "$DIR/config" "$DIR/data"

# Install our settings with a fresh random secret (only if not already customized)
if ! grep -q 'secret_key: "[0-9a-f]\{32,\}"' "$DIR/config/settings.yml" 2>/dev/null; then
  SECRET="$(openssl rand -hex 32)"
  sed "s/CHANGE_ME_SECRET/$SECRET/" "$ROOT/scripts/searxng-settings.yml" > "$DIR/config/settings.yml"
  echo "wrote $DIR/config/settings.yml with a new secret_key"
fi

if docker ps -a --format '{{.Names}}' | grep -qx searxng; then
  echo "restarting existing searxng container…"
  docker restart searxng
else
  echo "starting searxng…"
  docker run -d --name searxng --restart unless-stopped \
    -p 127.0.0.1:8888:8080 \
    --dns 1.1.1.1 --dns 8.8.8.8 \
    -v "$DIR/config:/etc/searxng" \
    -v "$DIR/data:/var/cache/searxng" \
    docker.io/searxng/searxng:latest
fi

echo "waiting for SearXNG JSON API…"
for i in $(seq 1 30); do
  if curl -sf 'http://127.0.0.1:8888/search?q=test&format=json' >/dev/null 2>&1; then
    echo "SearXNG up: http://127.0.0.1:8888 (JSON API OK)"; exit 0
  fi
  sleep 2
done
echo "SearXNG started but JSON API not confirmed yet — check: docker logs searxng"
