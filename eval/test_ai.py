"""Run one /ai query end-to-end (hybrid retrieve -> streamed cited overview) and print it.
  python eval/test_ai.py "how do I find and exploit SUID binaries" [haiku|sonnet]"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import retrieve  # noqa
import generate  # noqa


def main():
    q = sys.argv[1]
    model = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5"}.get(
        sys.argv[2] if len(sys.argv) > 2 else "", None)
    hits = retrieve.hybrid(q)
    print(f"\n{'='*70}\nQUERY: {q}\n{'='*70}")
    print("RETRIEVED SOURCES:")
    for i, h in enumerate(hits):
        print(f"  [{i+1}] {h['heading_path'][:66]}")
        print(f"       {h['url']}")
    print(f"\n{'-'*70}\nAI OVERVIEW:\n{'-'*70}")
    ans, cites, usage = "", [], None
    t = time.time()
    for ev in generate.stream_overview(q, hits, model=model):
        if ev["type"] == "token":
            ans += ev["text"]
            sys.stdout.write(ev["text"]); sys.stdout.flush()
        elif ev["type"] == "citation":
            cites.append(ev["citation"])
        elif ev["type"] == "done":
            usage = ev.get("usage")
        elif ev["type"] == "error":
            print(f"\n[ERROR] {ev['message']}")
    dt = time.time() - t
    print(f"\n\n{'-'*70}")
    print(f"[{dt:.1f}s | {len(cites)} citations | usage={usage}]")
    if cites:
        print("CITATIONS (model-attributed, link to real pages):")
        seen = set()
        for c in cites:
            key = (c.get("index"), c.get("source"))
            if key in seen:
                continue
            seen.add(key)
            print(f"  [{(c.get('index') or 0)+1}] {c.get('source')}")


if __name__ == "__main__":
    main()
