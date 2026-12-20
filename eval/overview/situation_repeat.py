"""How often does a situation answer come back WITHOUT its "For your situation" block? The miss is
intermittent (~1 in 6 on 2026-11-22), so each question is generated several times from ONE cached
retrieval. Usage:  PYTHONPATH=.:eval/overview ./venv/bin/python eval/overview/situation_repeat.py <outdir> [repeats=3] [ids=s01,s06|all] [effort] [retr.pkl]
Costs repeats x questions Haiku calls. Retrieval is cached in <outdir>/retr.pkl (delete after retrieval changes)."""
import os, pickle, sys, concurrent.futures as cf
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import retrieve, generate
from situation_check import QS  # noqa: E402  (same questions as the single-run check)

out = sys.argv[1]; os.makedirs(out, exist_ok=True)
reps = int(sys.argv[2]) if len(sys.argv) > 2 else 3
only = set(sys.argv[3].split(",")) if len(sys.argv) > 3 and sys.argv[3] != "all" else None
if len(sys.argv) > 4 and sys.argv[4] not in ("", "-"):
    from foothold_config import CFG
    CFG["generation"]["effort"] = sys.argv[4]
qs = [(i, q) for i, q, explain in QS if i.startswith("s") and (not only or i in only)]
cp = sys.argv[5] if len(sys.argv) > 5 else os.path.join(out, "retr.pkl")
cache = pickle.load(open(cp, "rb")) if os.path.exists(cp) else {}
for qid, q in qs:
    if qid not in cache:
        hits = retrieve.hybrid(q, None, False, False); nh = retrieve.note_hits(q, None, False)
        cache[qid] = (hits, nh, retrieve.caveat_siblings(list(hits)) if hits else [])
pickle.dump(cache, open(cp, "wb"))


def run(x):
    qid, q, n = x
    hits, nh, cav = cache[qid]
    box = any(h.get("box_named") for h in nh)
    parts, val, done = [], {}, {}
    for ev in generate.stream_overview(q, hits, caveat_hits=cav, note_hits=nh, situation=generate.is_situation(q) and not box):
        if ev["type"] == "token": parts.append(ev["text"])
        elif ev["type"] == "validation": val = ev
        elif ev["type"] == "done": done = ev
    a = "".join(parts)
    open(os.path.join(out, f"{qid}-{n}.md"), "w").write(f"# Q: {q}\n\n{a}\n")
    return qid, n, generate.has_situation_block(a) if hasattr(generate, "has_situation_block") else "For your situation" in a, \
        len(val.get("unverified", [])), val.get("checked"), done.get("stop_reason"), done.get("situation_missing")


jobs = [(qid, q, n) for qid, q in qs for n in range(reps)]
miss = 0
with cf.ThreadPoolExecutor(4) as ex:
    for qid, n, ok, unv, chk, stop, flag in ex.map(run, jobs):
        miss += not ok
        print(f"{qid}-{n} situation block: {ok!s:5} | unverified {unv} of {chk} | {stop} | flagged missing: {flag}")
print(f"\n{len(jobs) - miss}/{len(jobs)} answers have the block ({miss} missing)")
