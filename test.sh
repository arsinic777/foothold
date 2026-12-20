#!/usr/bin/env bash
# Run the tests. The first four need nothing but ./setup.sh --no-build (no index, no API key, no network).
# The retrieval check runs only once the index is built.
cd "$(dirname "$0")"
if [ ! -x venv/bin/python ]; then echo "Run ./setup.sh first."; exit 1; fi
export PYTHONPATH=.
failed=0
run() {
  printf '%-28s' "$1"
  if out=$(./venv/bin/python "eval/$1" 2>&1); then echo "pass"
  else echo "FAIL"; echo "$out" | tail -20; failed=1; fi
}
run test_polish.py
run test_situation_flag.py
run test_stream_order.py
run test_live_notice.py
if [ -d index/lancedb/foothold.lance ]; then
  printf '%-28s' run_eval.py
  if out=$(./venv/bin/python eval/run_eval.py 2>&1); then
    echo "done, top-3 hit rate:"; echo "$out" | grep -- '---' | sed 's/^ *--- /    /'
  else echo "FAIL"; echo "$out" | tail -20; failed=1; fi
else
  printf '%-28s%s\n' run_eval.py "skipped (no index yet, run ./build.sh)"
fi
exit $failed
