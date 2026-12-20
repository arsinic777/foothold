#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ ! -x venv/bin/python ]; then echo "Run ./setup.sh first."; exit 1; fi
if [ ! -d index/lancedb/foothold.lance ]; then echo "No search index yet. Run ./build.sh first."; exit 1; fi
URL="http://127.0.0.1:8080"
echo "Foothold is starting on $URL  (Ctrl+C stops it; the first start loads the models, give it half a minute)"
( for i in $(seq 1 90); do
    if curl -s -m 2 -o /dev/null "$URL/api/status" 2>/dev/null; then
      (xdg-open "$URL" || open "$URL") >/dev/null 2>&1; break
    fi; sleep 1
  done ) &
exec ./venv/bin/python app.py
