"""Does sizing the web pass to the corpus (3 pages when the corpus is strong, 6 when medium) beat the
old fixed pass (live.fetch_top_n pages)? Weak-corpus questions get the same deep pass either way, so
only strong/medium ones are compared. Questions come from queries.json (retrieval from retr_cache.pkl,
the same cache gen_bench.py uses); nothing here states a question of its own.

    PYTHONPATH=. ./venv/bin/python eval/overview/web_size_ab.py <outdir> [max_questions]
    PYTHONPATH=. ./venv/bin/python eval/overview/web_size_ab.py <outdir> judge

Step 1 writes <id>.adaptive.md / <id>.fixed.md + meta.json. Step 2 ("judge") asks Foothold's own model
(Haiku) to compare each pair blind, twice with the order swapped, and prints the tally."""
import json, os, pickle, random, re, sys, time
from urllib.parse import urlparse
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
S = os.path.dirname(os.path.abspath(__file__))
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
import generate
from foothold_config import CFG

META = os.path.join(out, "meta.json")


def answer(q, c, wh, sit):
    t0 = time.time(); first = None; parts = []; meta = {}
    for ev in generate.stream_overview(q, c["hits"], tool_hits=c["thits"], web_hits=wh, caveat_hits=c["cav"], note_hits=c["nhits"], situation=sit):
        if ev["type"] == "token":
            first = first or time.time() - t0; parts.append(ev["text"])
        elif ev["type"] == "validation":
            meta["unverified"] = len(ev.get("unverified") or []); meta["checked"] = ev.get("checked")
        elif ev["type"] == "done":
            u = ev.get("usage") or {}
            meta["in_tok"] = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0); meta["truncated"] = ev.get("truncated")
    a = "".join(parts)
    meta.update(first_word=round(first or 0, 1), words=len(a.split()), boxes=a.count("```") // 2)
    return a, meta


def make():
    import retrieve, live
    QS = json.load(open(os.path.join(S, "queries.json")))
    cache = pickle.load(open(os.path.join(S, "retr_cache.pkl"), "rb"))
    ad = CFG["live"].get("adaptive", {}) or {}
    size = {"strong": int(ad.get("strong_pages", 3)), "medium": int(ad.get("medium_pages", 6))}
    fixed = int(CFG["live"].get("fetch_top_n", 8))
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    meta = json.load(open(META)) if os.path.exists(META) else {}
    for x in QS:
        if len(meta) >= limit:
            break
        qid, q = x["id"], x["q"]; c = cache.get(qid)
        if qid in meta or not c or any(h.get("box_named") for h in c["nhits"]):
            continue
        strength = retrieve.corpus_strength(q, c["hits"])
        if strength not in size or size[strength] == fixed:
            print(qid, "skipped:", strength, flush=True); continue
        sit = generate.is_situation(q)
        row = {"q": q, "strength": strength}
        for name, pages in (("adaptive", size[strength]), ("fixed", fixed)):
            info = {}; t0 = time.time()
            raw = live.search_and_fetch(q, False, pages, None, info)
            wh = [{"url": h["url"], "title": h["title"], "heading_path": h["title"], "text": h["text"], "private": False,
                   "source": urlparse(h["url"]).netloc.replace("www.", "")} for h in raw]
            web_s = round(time.time() - t0, 1)
            a, m = answer(q, c, wh, sit)
            m.update(pages_asked=pages, pages=len(wh), web_s=web_s, web_chars=sum(len(h["text"]) for h in wh), notice=info.get("notice", ""))
            open(os.path.join(out, f"{qid}.{name}.md"), "w").write(a)
            row[name] = m
        meta[qid] = row
        json.dump(meta, open(META, "w"), indent=1)
        print(qid, strength, {k: (row[k]["pages"], row[k]["web_s"], row[k]["first_word"], row[k]["words"], row[k]["unverified"]) for k in ("adaptive", "fixed")}, flush=True)


RUBRIC = ("You compare two answers that a study reference tool gave to the same question from a student working on "
          "their own lab machines. Judge only which answer serves that reader better. Score three things, then overall:\n"
          "- on_target: answers the question that was asked, with the most useful thing first\n"
          "- clean: free of material that does not belong (side topics, repeated or near-duplicate commands, filler)\n"
          "- complete: nothing a reader of this question needs is missing\n"
          "Reply with ONE line of JSON and nothing else: "
          '{"on_target":"1|2|tie","clean":"1|2|tie","complete":"1|2|tie","overall":"1|2|tie","why":"<max 25 words>"}')


def judge():
    meta = json.load(open(META)); cl = generate.client(); model = CFG["generation"]["default_model"]
    rnd = random.Random(7); tally = {k: {"adaptive": 0, "fixed": 0, "tie": 0} for k in ("on_target", "clean", "complete", "overall")}
    per = {}; bad = 0
    for qid, row in meta.items():
        A = open(os.path.join(out, f"{qid}.adaptive.md")).read(); F = open(os.path.join(out, f"{qid}.fixed.md")).read()
        first = rnd.random() < 0.5
        for flip in (first, not first):                       # each pair is judged twice, in both orders
            one, two = (A, F) if flip else (F, A); names = ("adaptive", "fixed") if flip else ("fixed", "adaptive")
            msg = f"Question: {row['q']}\n\n===== ANSWER 1 =====\n{one}\n\n===== ANSWER 2 =====\n{two}"
            try:
                r = cl.messages.create(model=model, max_tokens=600, system=RUBRIC, thinking={"type": "disabled"},
                                       messages=[{"role": "user", "content": msg}])
                txt = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
                v = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
            except Exception as e:
                bad += 1; print(qid, "judge failed:", type(e).__name__, str(e)[:120], flush=True); continue
            for k in tally:
                w = str(v.get(k, "tie")).strip()
                who = names[0] if w == "1" else names[1] if w == "2" else "tie"
                tally[k][who] += 1
                if k == "overall":
                    per.setdefault(qid, []).append(who)
            print(qid, row["strength"], "overall ->", per[qid][-1], "|", str(v.get("why", ""))[:110], flush=True)
    print("\nTALLY (each pair judged twice, order swapped; failed judgments: %d)" % bad)
    for k, t in tally.items():
        print(f"  {k:10s} adaptive {t['adaptive']:2d}  fixed {t['fixed']:2d}  tie {t['tie']:2d}")
    for s in ("strong", "medium"):
        rows = [r for r in meta.values() if r["strength"] == s]
        if rows:
            avg = lambda name, key: round(sum(r[name][key] for r in rows) / len(rows), 1)
            print(f"  {s}: {len(rows)} questions | pages {avg('adaptive','pages')} vs {avg('fixed','pages')} | web pass {avg('adaptive','web_s')}s vs {avg('fixed','web_s')}s | "
                  f"input tokens {int(avg('adaptive','in_tok'))} vs {int(avg('fixed','in_tok'))} | words {avg('adaptive','words')} vs {avg('fixed','words')} | "
                  f"unverified {sum(r['adaptive']['unverified'] or 0 for r in rows)} vs {sum(r['fixed']['unverified'] or 0 for r in rows)}")
    json.dump({"tally": tally, "per_question": per}, open(os.path.join(out, "judged.json"), "w"), indent=1)


judge() if len(sys.argv) > 2 and sys.argv[2] == "judge" else make()
