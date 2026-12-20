"""Fast prompt-iteration loop: retrieval cached on disk (same calls app.py makes), generation run
directly through generate.stream_overview in parallel. Usage: gen_bench.py <outdir> [qids] [effort]"""
import json, os, sys, time, pickle, concurrent.futures as cf
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
S = os.path.dirname(os.path.abspath(__file__))
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
only = set(sys.argv[2].split(",")) if len(sys.argv) > 2 and sys.argv[2] != "all" else None
effort = sys.argv[3] if len(sys.argv) > 3 else None
QS = json.load(open(os.path.join(S, "queries.json")))
cache_p = os.path.join(S, "retr_cache.pkl")
cache = pickle.load(open(cache_p, "rb")) if os.path.exists(cache_p) else {}
need = [x for x in QS if (not only or x["id"] in only) and x["id"] not in cache]
if need:
    import retrieve
    for x in need:
        q = x["q"]; t0 = time.time()
        hits = retrieve.hybrid(q, None, False, False)
        thits = retrieve.tool_hits(q, None, False) if x.get("tools") else []
        nhits = retrieve.note_hits(q, None, False)
        cav = retrieve.caveat_siblings(list(hits) + list(thits)) if (hits or thits) else []
        cache[x["id"]] = dict(hits=hits, thits=thits, nhits=nhits, cav=cav, secs=round(time.time() - t0, 1))
        print("retrieved", x["id"], cache[x["id"]]["secs"], "s", flush=True)
    pickle.dump(cache, open(cache_p, "wb"))
import generate
from foothold_config import CFG
if effort: CFG["generation"]["effort"] = effort
if os.environ.get("FOOTHOLD_VARIANT"):          # a prompt variant under test: eval/overview/<name>.py with apply(generate)
    sys.path.insert(0, S); __import__(os.environ["FOOTHOLD_VARIANT"]).apply(generate); print("variant:", os.environ["FOOTHOLD_VARIANT"], flush=True)
TARGET = json.loads(os.environ["FOOTHOLD_TARGET"]) if os.environ.get("FOOTHOLD_TARGET") else None      # "My target" details, e.g. '{"ip":"10.10.10.5","password":true}'
def run(x):
    c = cache[x["id"]]; t0 = time.time(); first = None; parts = []; cites = 0; meta = {}; think_at = None
    box = any(h.get("box_named") for h in c["nhits"])      # same switch app.py uses: situation layout unless the question is about one of the reader's boxes
    sit = generate.is_situation(x["q"]) and not box
    for ev in generate.stream_overview(x["q"], c["hits"], tool_hits=c["thits"], caveat_hits=c["cav"], note_hits=c["nhits"], situation=sit, target=None if box else TARGET):
        t = ev["type"]
        if t == "token":
            if first is None: first = time.time() - t0
            parts.append(ev["text"])
        elif t == "citation": cites += 1
        elif t == "validation": meta["unverified"] = ev
        elif t == "status": think_at = round(time.time() - t0, 1)
        elif t == "error": meta["error"] = ev
        elif t == "done": meta["usage"] = ev
    a = "".join(parts)
    meta.update(situation=sit, situation_block=generate.has_situation_block(a), q=x["q"], extra="&tools=1" if x.get("tools") else "", ttft=round(first or 0, 1), total=round(time.time() - t0, 1),
                words=len(a.split()), chars=len(a), citations=cites, fences=a.count("```") // 2, thinking_status_at=think_at,
                src_fences=sum((h.get("text") or "").count("```") // 2 for g in ("hits", "thits", "nhits") for h in c[g]))
    open(os.path.join(out, x["id"] + ".md"), "w").write(f"<!-- {json.dumps(meta)} -->\n# Q: {x['q']}\n\n{a}\n")
    return x["id"], meta
todo = [x for x in QS if not only or x["id"] in only]
with cf.ThreadPoolExecutor(6) as ex:
    for qid, m in ex.map(run, todo):
        u = (m.get("usage") or {}).get("usage") or {}
        print(qid, "model-ttft", m["ttft"], "s | gen", m["total"], "s |", m["words"], "w |", m["fences"], "code | think", (u.get("output_tokens_details") or {}).get("thinking_tokens"), "|", m.get("error", ""), flush=True)
