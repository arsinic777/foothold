"""Retrieval eval. Runs each query through /k (BM25) and /ai (hybrid) and checks whether a
relevant chunk reaches the top-3. Prints per-query pass/fail + aggregate. No API calls (retrieval only).
  python eval/run_eval.py            # both modes
  python eval/run_eval.py --mode hybrid
"""
import argparse
import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import retrieve  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def hit_matches(h, case):
    blob = " ".join(str(h.get(k, "")) for k in ("url", "heading_path", "title", "text")).lower()
    if case.get("expect_url"):
        return case["expect_url"].lower() in blob
    terms = [t.lower() for t in case.get("expect_any", [])]
    return any(t in blob for t in terms) if terms else True


def rank_of_match(hits, case, topn=3):
    for i, h in enumerate(hits[:topn]):
        if hit_matches(h, case):
            return i + 1
    return 0


def run(mode, cases):
    fn = retrieve.hybrid if mode == "hybrid" else retrieve.keyword
    passed, rr = 0, 0.0
    print(f"\n===== {mode.upper()} =====")
    for c in cases:
        hits = fn(c["q"], k=8)
        rank = rank_of_match(hits, c, topn=3)
        ok = rank > 0
        passed += ok
        rr += (1.0 / rank) if rank else 0.0
        mark = "PASS" if ok else "miss"
        top = hits[0]["heading_path"] if hits else "(no hits)"
        print(f"  [{mark}] top3_rank={rank or '-'}  {c['q'][:46]:46}  -> {top[:60]}")
    n = len(cases)
    print(f"  --- {mode}: {passed}/{n} in top-3  ({100*passed/n:.0f}%)   MRR@3={rr/n:.3f}")
    return passed, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["keyword", "hybrid", "both"], default="both")
    args = ap.parse_args()
    cases = yaml.safe_load(open(os.path.join(HERE, "eval_queries.yaml")))
    modes = ["keyword", "hybrid"] if args.mode == "both" else [args.mode]
    broken = False
    for m in modes:
        try:
            run(m, cases)
        except Exception as e:
            print(f"  {m} failed: {type(e).__name__}: {e}")
            broken = True
    sys.exit(1 if broken else 0)


if __name__ == "__main__":
    main()
