#!/usr/bin/env bash
# Refresh the WHOLE corpus: git-pull every clone, full reindex, re-scrape every web/tool doc site.
#   scripts/sync.sh              # full refresh (pull + reindex + re-scrape)   about an hour
#   scripts/sync.sh --no-scrape  # skip the web scrapes (git/clone sources only)
# For a quick single-source refresh instead, see the per-source commands in README "Updating".
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/venv/bin/python"
LOG="$ROOT/logs/sync.log"; mkdir -p "$ROOT/logs"
exec >>"$LOG" 2>&1
echo "===== foothold sync $(date -Is) ====="

pull() { # $1 = repo dir
  [ -d "$1/.git" ] || return 0
  echo "--- git pull $(basename "$1")"
  git -C "$1" pull --ff-only 2>&1 | tail -2 || echo "  (pull failed — keeping existing clone)"
}

# 1) every cloned repo under repos/ (scripts/clone-corpus.sh put them there)
for d in "$ROOT"/repos/*/ "$ROOT"/repos/tooldocs/*/; do pull "${d%/}"; done

# 2) full reindex of ALL enabled git/clone sources (rebuilds the table)
echo "--- reindex (ingest.py: all enabled clone/repo sources)"
"$PY" "$ROOT/ingest.py" 2>&1 | grep -vE 'it/s|Fetching' | tail -8

# 3) re-scrape the web + tool-doc sites (they live outside git, so re-add after the rebuild)
if [ "${1:-}" != "--no-scrape" ]; then
  echo "--- re-scrape web + tool-doc sites"
  for s in 0xffsec highon 0xdf nmap hashcat ropemporium \
           ir0nstone msfu hashcat_wiki pwntools wireshark; do
    echo "  scrape: $s"
    "$PY" "$ROOT/scrape.py" --source "$s" 2>&1 | tail -1
  done
fi
echo "===== done $(date -Is) ====="
