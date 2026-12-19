#!/usr/bin/env bash
# One-time set-up: a private Python environment inside this folder.
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3.13 python3.12 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then PY="$c"; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "Python 3.12 or newer is needed and was not found."
  echo "  Debian/Ubuntu/Mint/Kali:  sudo apt install python3.12 python3.12-venv"
  echo "  macOS:                    brew install python@3.12"
  exit 1
fi
echo "Using $($PY --version)"
"$PY" -m venv venv || { echo "Could not create the environment. On Debian/Ubuntu: sudo apt install python3-venv"; exit 1; }
./venv/bin/python -m pip install --quiet --upgrade pip
./venv/bin/python -m pip install -r requirements.txt
if [ ! -f .env ]; then
  cp .env.example .env
  echo
  echo "Created .env from .env.example: open it and put your Anthropic key in it (ANTHROPIC_API_KEY=...)."
fi
chmod 600 .env 2>/dev/null || true
echo
echo "Done. Next: ./build.sh  (downloads the sources and builds the search index, once)"
