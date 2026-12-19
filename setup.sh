#!/usr/bin/env bash
# One-time set-up: Python environment, your API key(s), then the search index.
#   ./setup.sh            everything (asks for keys, then builds the index: about an hour or more)
#   ./setup.sh --no-build environment + keys only (build later with ./build.sh)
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
[ -f .env ] || cp .env.example .env
chmod 600 .env 2>/dev/null || true

# put KEY=value into .env (replacing an empty or existing line)
setkey() { grep -v "^$1=" .env > .env.tmp || true; echo "$1=$2" >> .env.tmp; mv .env.tmp .env; chmod 600 .env; }
haskey() { grep -qE "^$1=.+" .env; }

if [ -t 0 ]; then
  echo
  if ! haskey ANTHROPIC_API_KEY; then
    echo "Anthropic API key (for AI answers; get one at https://console.anthropic.com/)."
    read -r -s -p "Paste it and press Enter (or just Enter to skip; Keyword mode works without it): " k; echo
    [ -n "$k" ] && setkey ANTHROPIC_API_KEY "$k" && echo "  saved to .env"
  fi
  if ! haskey BRAVE_API_KEY && ! haskey TAVILY_API_KEY; then
    echo "Optional: Brave Search API key for the Web mode (https://brave.com/search/api/)."
    read -r -s -p "Paste it and press Enter (or just Enter to skip): " k; echo
    [ -n "$k" ] && setkey BRAVE_API_KEY "$k" && echo "  saved to .env"
  fi
fi

if [ "${1:-}" = "--no-build" ]; then
  echo; echo "Done. Build the index with ./build.sh, then start with ./run.sh"; exit 0
fi
echo
./build.sh
