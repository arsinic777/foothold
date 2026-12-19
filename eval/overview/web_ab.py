"""Do web pages make the final answer better? For each question: same corpus+notes, answered
(A) without web, (B) with web via the cleaned query, and for situation questions (C) with web via the
question as typed (the old behaviour). Usage: web_ab.py <outdir>"""
import json, os, sys, time
from urllib.parse import urlparse
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import retrieve, generate, live
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
QS = [
 ("w1", "CVE-2024-3094 xz backdoor how do i check if a box is vulnerable"),
 ("w2", "how do i exploit CVE-2023-4911 looney tunables glibc for privilege escalation"),
 ("w3", "what is regreSSHion CVE-2024-6387 and which openssh versions are affected"),
 ("w4", "CVE-2024-4577 php cgi argument injection on windows how does the exploit work"),
 ("s1", "i found tomcat 9.0.30 with ajp port 8009 open on 10.10.10.9, what can i do"),
 ("s2", "i have creds bob:Winter2025! on 10.129.5.5 and port 6379 is open, what now"),
 ("s3", "gitlab 13.10.2 is running on 10.10.11.5 port 80 and i have no account, how do i get a shell"),
 ("s4", "sudo -l shows i can run /usr/bin/find as root on 10.10.10.5, how do i get root"),
]
def web(q, typed=False):
    orig = live._web_query
    if typed: live._web_query = lambda x: x
    try: raw = live.search_and_fetch(q, False)
    finally: live._web_query = orig
    return [{"url": h["url"], "title": h["title"], "heading_path": h["title"], "text": h["text"], "private": False,
             "source": urlparse(h["url"]).netloc.replace("www.", "")} for h in raw]
def gen(q, hits, nh, cav, wh, sit):
    parts = []; val = {}; cites = []
    for ev in generate.stream_overview(q, hits, web_hits=wh, caveat_hits=cav, note_hits=nh, situation=sit):
        if ev["type"] == "token": parts.append(ev["text"])
        elif ev["type"] == "validation": val = ev
        elif ev["type"] == "citation": cites.append(ev["citation"].get("source") or "")
    return "".join(parts), val, cites
rows = []
for qid, q in QS:
    hits = retrieve.hybrid(q, None, False, False); nh = retrieve.note_hits(q, None, False)
    cav = retrieve.caveat_siblings(list(hits)) if hits else []
    sit = generate.is_situation(q) and not any(h.get("box_named") for h in nh)
    weak = retrieve.corpus_weak(q)
    variants = {"A": []}
    variants["B"] = web(q); time.sleep(5)
    if qid.startswith("s"):
        variants["C"] = web(q, typed=True); time.sleep(5)
    for v, wh in variants.items():
        a, val, cites = gen(q, [dict(h) for h in hits], [dict(h) for h in nh], [dict(h) for h in cav], [dict(h) for h in wh], sit)
        weburls = {h["url"] for h in wh}
        rec = dict(qid=qid, v=v, q=q, words=len(a.split()), code=a.count("```") // 2, web_pages=len(wh),
                   web_cites=sum(1 for c in cites if c in weburls), cites=len(cites), unverified=len(val.get("unverified", [])),
                   checked=val.get("checked"), admits_gap=bool(__import__("re").search(r"(sources|search results|corpus)[^.]{0,60}(do not|don't|doesn't|does not|no )[^.]{0,40}(cover|include|contain|document|mention)|not in your corpus", a, 2)),
                   corpus_weak=weak)
        rows.append(rec); open(os.path.join(out, f"{qid}_{v}.md"), "w").write(a)
        print(f"{qid} {v} | web pages {rec['web_pages']:2d} | web cites {rec['web_cites']:2d}/{rec['cites']:2d} | {rec['words']:4d}w {rec['code']:2d} code | unverified {rec['unverified']} of {rec['checked']} | says-sources-lack-it {rec['admits_gap']} | corpus thin {weak}", flush=True)
json.dump(rows, open(os.path.join(out, "rows.json"), "w"), indent=1)
