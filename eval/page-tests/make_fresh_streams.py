#!/usr/bin/env python3
"""Turn a folder of captured answers (gen_bench / situation_repeat output) into mock streams, so the
whole render test can be run over FRESH model output instead of only the twelve recorded answers:

    python3 make_fresh_streams.py <answers dir>            # writes streams/fresh_<id>.jsonl + .expect.json
    FOOTHOLD_STREAMS=$(python3 make_fresh_streams.py <dir>) node test_render.js
    python3 make_fresh_streams.py --clean                  # removes streams/fresh_*

No model call. Source cards are borrowed from new_q01 (the answers carry no citation events)."""
import glob, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ST = os.path.join(HERE, "streams")
if sys.argv[1] == "--clean":
    for f in glob.glob(os.path.join(ST, "fresh_*")): os.remove(f)
    sys.exit(0)
base = [json.loads(l) for l in open(os.path.join(ST, "new_q01.jsonl"))]
head = [e for e in base if e["ev"] in ("status", "hits")]
hits = next(e for e in base if e["ev"] == "hits")["data"]["hits"]
names = []
for f in sorted(glob.glob(os.path.join(sys.argv[1], "*.md"))):
    t = open(f, encoding="utf-8").read()
    if t.startswith("<!--"): t = t.split("\n", 1)[1]
    m = re.match(r"# Q: (.*)\n", t)
    q = m.group(1).strip() if m else "fresh"
    md = re.sub(r"^(# [^\n]*\n)+", "", t).strip()
    name = "fresh_" + os.path.basename(f)[:-3].replace("-", "_")
    tt = max(e["t"] for e in head) + 0.2; evs = list(head)
    for i in range(0, len(md), 24):
        tt += 0.01; evs.append({"t": round(tt, 3), "ev": "token", "data": {"type": "token", "text": md[i:i + 24]}})
    evs.append({"t": round(tt + 0.05, 3), "ev": "validation", "data": {"unverified": [], "checked": len(re.findall(r"^\s*```", md, re.M)) // 2}})
    evs.append({"t": round(tt + 0.1, 3), "ev": "done", "data": {"usage": None, "stop_reason": "end_turn", "truncated": False}})
    with open(os.path.join(ST, name + ".jsonl"), "w", encoding="utf-8") as o:
        for e in evs: o.write(json.dumps(e, ensure_ascii=False) + "\n")
    json.dump({"name": name, "q": q, "md": md, "new": True, "expect": [], "note": "", "hits": hits},
              open(os.path.join(ST, name + ".expect.json"), "w", encoding="utf-8"), ensure_ascii=False)
    names.append(name)
print(",".join(names))
