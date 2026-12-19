#!/usr/bin/env bash
# Download the reference sources and build the search index (./setup.sh runs this for you).
# later, scripts/sync.sh refreshes everything. Needs git and about 5 GB of free disk for the clones.
set -e
cd "$(dirname "$0")"
if [ ! -x venv/bin/python ]; then echo "Run ./setup.sh first."; exit 1; fi
command -v git >/dev/null || { echo "git is needed: sudo apt install git"; exit 1; }

echo "== 1/3  Downloading sources into ./repos (shallow git clones) =="
scripts/clone-corpus.sh

echo "== 2/3  Building the index (local embeddings on the CPU; this is the long step) =="
./venv/bin/python ingest.py

if [ "${1:-}" != "--no-scrape" ]; then
  echo "== 3/3  Adding documentation websites (polite scraping; skip with ./build.sh --no-scrape) =="
  for s in 0xffsec highon 0xdf nmap hashcat ropemporium ir0nstone msfu hashcat_wiki pwntools wireshark; do
    echo "  -> $s"
    ./venv/bin/python scrape.py --source "$s" 2>&1 | tail -1 || echo "     (failed, skipped)"
  done
fi
echo
echo "Index built. Start Foothold with:  ./run.sh"
