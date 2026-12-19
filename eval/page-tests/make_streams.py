#!/usr/bin/env python3
"""Build mock SSE streams (old and new server contract) from the twelve captured answers.

Writes streams/<name>.jsonl (replayed by dev_server.py) and streams/<name>.expect.json (what the test
suite should find: the exact markdown, the question, and for every citation the block it supports).
No model calls: source cards come from the three captured streams and from the free /api/k endpoint.
"""
import json, os, random, re, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "streams")
os.makedirs(OUT, exist_ok=True)
MODEL_ORDER = ["corpus", "tool", "web", "caveat", "notes", "course"]   # order of sources in the model's input


def load_md(n):
    lines = open(os.path.join(ROOT, "before", "q%02d.md" % n), encoding="utf-8").read().split("\n")
    assert lines[0].startswith("<!--") and lines[1].startswith("# Q: "), lines[:2]
    q = lines[1][5:].strip()
    body = "\n".join(lines[3:] if lines[2].strip() == "" else lines[2:])
    if body.endswith("\n"):
        body = body[:-1]
    return q, body


def captured_hits(name):
    with open(os.path.join(ROOT, "ui", name + ".jsonl"), encoding="utf-8") as f:
        return json.loads(f.readline())["data"]["hits"]


CAP = {3: captured_hits("sse_q03"), 4: captured_hits("sse_q04"), 7: captured_hits("sse_q07")}
KCACHE = os.path.join(OUT, "_khits.json")
try:
    KH = json.load(open(KCACHE))
except Exception:
    KH = {}


def khits(q):
    if q not in KH:
        url = "http://127.0.0.1:8080/api/k?q=" + urllib.parse.quote(q)
        KH[q] = json.load(urllib.request.urlopen(url, timeout=30))["hits"]
        json.dump(KH, open(KCACHE, "w"))
    return [dict(h) for h in KH[q]]


def hits_for(n, q):
    if n in CAP:
        return [dict(h) for h in CAP[n]]
    notes = [dict(h) for h in (CAP[4] if n in (8, 9, 10, 11) else CAP[7]) if h["origin"] in ("notes", "course")]
    hs = notes[:2] + notes[4:6] + khits(q)
    if n in (2, 6):                       # exercise the stale / unmaintained badges
        c = [h for h in hs if h["origin"] == "corpus"]
        if len(c) > 1:
            c[0]["repo_date"], c[0]["maintained"] = "2020-08-17", False
            c[1]["repo_date"] = "2026-03-02"
    return hs


def model_index(hits):
    order = sorted(range(len(hits)), key=lambda k: (MODEL_ORDER.index(hits[k]["origin"]) if hits[k]["origin"] in MODEL_ORDER else 9, k))
    return {k: i for i, k in enumerate(order)}


def cite_title(h):
    pre = {"notes": "[MY NOTES] ", "course": "[MY COURSE NOTES] "}.get(h["origin"], "")
    return pre + (h.get("heading_path") or h.get("title") or "")


RE_FILL = re.compile(r"^\s*\*\*\s*fill[\s-]?in\s*:?\s*\*\*:?\s*$", re.I)
RE_SEP = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


def snippet(line):
    s = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line)
    parts = [p.strip() for p in re.split(r"[`*|_\[\]\\<>~]", s)]
    parts = [p for p in parts if len(p) >= 14]
    return max(parts, key=len)[:60] if parts else ""


def classify(md):
    """-> (lines, starts, targets). targets: {"kind":"line","line":i,"snippet":..,"notes":bool} or
    {"kind":"fence","line":opener,"close":closer,"ord":n,"notes":bool}"""
    lines = md.split("\n")
    starts, o = [], 0
    for l in lines:
        starts.append(o)
        o += len(l) + 1
    T, i, ford, notes = [], 0, 0, False
    while i < len(lines):
        l = lines[i]
        m = re.match(r"^(\s*)(`{3,}|~{3,})", l)
        if m:
            j = i + 1
            while j < len(lines) and not re.match(r"^\s*" + re.escape(m.group(2)[0]) + r"{3,}\s*$", lines[j]):
                j += 1
            T.append({"kind": "fence", "line": i, "close": min(j, len(lines) - 1), "ord": ford, "notes": notes})
            ford += 1
            i = j + 1
            continue
        if RE_FILL.match(l):
            i += 1
            while i < len(lines) and (re.match(r"^\s*[-*+]\s+", lines[i]) or (lines[i].strip() == "" and i + 1 < len(lines) and re.match(r"^\s*[-*+]\s+", lines[i + 1]))):
                i += 1
            continue
        if re.match(r"^\s{0,3}#{1,6}\s", l):
            if re.match(r"^\s{0,3}#{1,2}\s", l):
                notes = bool(re.search(r"from your", l, re.I))
            i += 1
            continue
        if "|" in l and i + 1 < len(lines) and RE_SEP.match(lines[i + 1]) and "|" in lines[i + 1]:
            i += 2
            while i < len(lines) and lines[i].strip() and "|" in lines[i]:
                if any(c.strip() for c in lines[i].strip().strip("|").split("|")):
                    T.append({"kind": "line", "line": i, "snippet": snippet(lines[i]), "notes": notes, "row": True})
                i += 1
            continue
        if l.strip() == "" or re.match(r"^\s*\*\*[^*]+\*\*:?\s*$", l) or re.match(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$", l) or re.match(r"^\s{0,3}>", l):
            i += 1
            continue
        T.append({"kind": "line", "line": i, "snippet": snippet(l), "notes": notes})
        i += 1
    snips = [t["snippet"] for t in T if t["kind"] == "line"]
    T = [t for t in T if t["kind"] == "fence" or (t["snippet"] and snips.count(t["snippet"]) == 1 and md.count(t["snippet"]) == 1)]
    return lines, starts, T


def nonblank_before(lines, i):
    j = i - 1
    while j >= 0 and lines[j].strip() == "":
        j -= 1
    return j


def nonblank_after(lines, i):
    j = i + 1
    while j < len(lines) and lines[j].strip() == "":
        j += 1
    return j if j < len(lines) else -1


def safe_mid(line):
    """offsets inside the line that sit on a sentence boundary outside code and bold"""
    out = []
    for m in re.finditer(r"[.!?] (?=[A-Z])", line):
        pre = line[: m.end()]
        if pre.count("`") % 2 == 0 and pre.count("**") % 2 == 0 and len(pre.strip()) > 20 and line[m.end():].strip():
            out.append(m.end())
    return out


def plan_cites(md, hits, rng, new, dens=0.55):
    lines, starts, T = classify(md)
    mi = model_index(hits)
    notes_cards = [k for k, h in enumerate(hits) if h["origin"] in ("notes", "course")]
    other_cards = [k for k, h in enumerate(hits) if h["origin"] in ("corpus", "tool", "web")]
    cites, expect = [], []
    for t in T:
        if rng.random() > (dens if t["kind"] == "line" else 0.3):
            continue
        pool = notes_cards if (t["notes"] and notes_cards) else (other_cards or notes_cards)
        ks = [rng.choice(pool)]
        if rng.random() < 0.3 and len(pool) > 1:
            ks.append(rng.choice([k for k in pool if k != ks[0]]))
        if rng.random() < 0.2:
            ks.append(ks[0])                                   # the API often cites the same chunk twice in a row
        L = t["line"]
        Lend = t["close"] if t["kind"] == "fence" else L
        for k in ks:
            line = lines[L]
            if new:      # citation arrives right AFTER the supported text
                v = rng.choice("AABC" + ("M" if t["kind"] == "line" and not t.get("row") else ""))
                nxt = nonblank_after(lines, Lend)
                if v == "B":
                    off = starts[nxt] if nxt >= 0 else len(md)
                elif v == "C" and Lend + 1 < len(lines) and lines[Lend + 1].strip() == "":
                    off = starts[Lend] + len(lines[Lend]) + 1
                elif v == "M" and safe_mid(line):
                    off = starts[L] + rng.choice(safe_mid(line)) - 1
                else:
                    off = starts[Lend] + len(lines[Lend])
            else:        # citation arrives BEFORE the supported text
                v = rng.choice("AABC" + ("M" if t["kind"] == "line" and not t.get("row") else ""))
                prv = nonblank_before(lines, L)
                lab = re.match(r"^(\s*(?:[-*+]|\d+[.)])\s+)?\*\*[^*]+\*\*:?\s+(?=\S)", line) if t["kind"] == "line" else None
                if v == "B" and lab:
                    off = starts[L] + lab.end()
                elif v == "C" and prv >= 0:
                    off = starts[prv] + len(lines[prv])
                elif v == "M" and safe_mid(line):
                    off = starts[L] + rng.choice(safe_mid(line))
                else:
                    off = starts[L]
            h = hits[k]
            cites.append((off, {"cited_text": (h.get("preview") or "")[:400], "source": h["url"], "title": cite_title(h), "index": mi[k]}))
            e = {"kind": t["kind"], "line": L, "source": h["url"], "card": k}
            if t["kind"] == "fence":
                e["ord"] = t["ord"]
            else:
                e["snippet"] = t["snippet"]
            expect.append(e)
    cites.sort(key=lambda c: c[0])
    return cites, expect


def tokens(text, rng):
    parts = re.findall(r"\S+\s*|\s+", text)
    out, i = [], 0
    while i < len(parts):
        n = rng.choice([1, 1, 2, 2, 3])
        out.append("".join(parts[i:i + n]))
        i += n
    return out


USAGE = {"input_tokens": 16102, "output_tokens": 1528, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}


def build(name, q, md, hits, new, rng, cites=None, expect=None, t_hits=None, validation="auto", done=None, cut=None,
          tail=None, auto_web=False, statuses=None, model="claude-haiku-5-5", note=""):
    """cut: fraction of the text to emit before `tail` (list of events) replaces validation+done"""
    if cites is None:
        cites, expect = plan_cites(md, hits, rng, new)
    hs = [dict(h) for h in hits]
    if new:
        mi = model_index(hs)
        for k, h in enumerate(hs):
            h["bi"] = mi[k]
    ev, t = [], 0.0
    if new:
        st = statuses or [(0.05, "searching", "Searching 75,502 chunks and your notes"), (1.6, "searching", "Reranking 60 candidates"),
                          (3.0, "writing", "Writing the answer from %d sources" % len(hs))]
        th = t_hits if t_hits is not None else 2.4
    else:
        st, th = [], (t_hits if t_hits is not None else 6.5)
    for (ts, stage, detail) in [s for s in st if s[0] <= th]:
        ev.append({"t": ts, "ev": "status", "data": {"stage": stage, "detail": detail}})
    ev.append({"t": th, "ev": "hits", "data": {"hits": hs, "model": model, "auto_web": auto_web}})
    for (ts, stage, detail) in [s for s in st if s[0] > th]:
        ev.append({"t": ts, "ev": "status", "data": {"stage": stage, "detail": detail}})
    t = max(th, max([s[0] for s in st] or [0])) + 0.6
    limit = len(md) if cut is None else int(len(md) * cut)
    pos, ci = 0, 0
    bounds = sorted(set([c[0] for c in cites if c[0] <= limit] + [limit]))
    for b in bounds:
        if b > pos:
            for tok in tokens(md[pos:b], rng):
                t += rng.uniform(0.015, 0.05)
                ev.append({"t": round(t, 3), "ev": "token", "data": {"text": tok}})
            pos = b
        while ci < len(cites) and cites[ci][0] == b:
            ev.append({"t": round(t, 3), "ev": "citation", "data": {"citation": cites[ci][1]}})
            ci += 1
    emitted = md[:limit]
    t += 0.3
    if tail is not None:
        for e in tail:
            t += 0.1
            ev.append(dict(e, t=round(t, 3)))
    else:
        nf = len(re.findall(r"^\s*(```|~~~)", md, re.M)) // 2
        if validation == "auto":
            validation = {"unverified": [], "checked": nf} if new else None
        if validation is not None:
            ev.append({"t": round(t, 3), "ev": "validation", "data": validation})
        d = {"usage": dict(USAGE)}
        if new:
            d.update({"stop_reason": "end_turn", "truncated": False})
        if done:
            d.update(done)
        ev.append({"t": round(t + 0.05, 3), "ev": "done", "data": d})
    with open(os.path.join(OUT, name + ".jsonl"), "w", encoding="utf-8") as f:
        for e in ev:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    exp = [e for e in (expect or []) if cut is None]
    json.dump({"name": name, "q": q, "md": emitted, "new": new, "expect": exp, "note": note,
               "hits": [{"url": h["url"], "origin": h["origin"], "source": h["source"]} for h in hs]},
              open(os.path.join(OUT, name + ".expect.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return ev


NEW_SHAPE = open(os.path.join(HERE, "new_shape.md"), encoding="utf-8").read().rstrip("\n")


def main():
    index = []
    for n in range(1, 13):
        q, md = load_md(n)
        hits = hits_for(n, q)
        for new in (False, True):
            name = ("new" if new else "old") + "_q%02d" % n
            done = None
            if n == 6:   # this capture really did hit the output limit (ends mid-table)
                done = {"stop_reason": "max_tokens", "truncated": True} if new else None
            build(name, q, md, hits, new, random.Random(1000 + n * 2 + int(new)), done=done)
            index.append(name)
    q1, md1 = load_md(1)
    h1 = hits_for(1, q1)
    first_cmd = re.search(r"```[^\n]*\n(.*?)\n```", md1, re.S).group(1).split("\n")[0]
    # old server: validation only when something failed -> page re-runs in Deep automatically
    build("old_unverified", q1, md1, h1, False, random.Random(1), validation={"unverified": [{"command": first_cmd, "missing": ["-outputfile", "hashes.kerberoast"]}]})
    build("old_unverified__deep", q1, md1, h1, False, random.Random(2), t_hits=5.0)
    q7, md7 = load_md(7)
    h7 = hits_for(7, q7)
    cmds7 = [c.split("\n")[0] for c in re.findall(r"```[^\n]*\n(.*?)\n```", md7, re.S)]
    unv7 = {"unverified": [{"command": cmds7[0], "missing": ["-outputfile"]}, {"command": cmds7[-1], "missing": ["--force", "wordlist.txt"]}], "checked": len(cmds7)}
    build("new_unverified", q7, md7, h7, True, random.Random(3), validation=unv7)
    build("new_unverified__deep", q7, md7, h7, True, random.Random(4), validation=unv7)
    q8, md8 = load_md(8)
    build("new_valfail", q8, md8, hits_for(8, q8), True, random.Random(5), validation={"unverified": [], "checked": None, "failed": True})
    q6, md6 = load_md(6)
    build("new_truncated", q6, md6, hits_for(6, q6), True, random.Random(6), done={"stop_reason": "max_tokens", "truncated": True})
    q3, md3 = load_md(3)
    h3 = hits_for(3, q3)
    err = {"ev": "error", "data": {"message": "Anthropic API error: overloaded_error (529). Try again in a moment."}}
    build("new_error_done", q3, md3, h3, True, random.Random(7), cut=0.4, tail=[err, {"ev": "done", "data": {"usage": {}, "stop_reason": "error", "truncated": False}}])
    build("old_error_nodone", q3, md3, h3, False, random.Random(8), cut=0.3, t_hits=1.0, tail=[err, {"ev": "__close"}])
    build("error_first", q3, md3, h3, False, random.Random(9), cut=0.0, t_hits=1.0, tail=[err, {"ev": "__close"}])
    build("drop", q3, md3, h3, False, random.Random(10), cut=0.3, t_hits=1.0, tail=[{"ev": "__close"}])
    open(os.path.join(OUT, "http500.jsonl"), "w").write(json.dumps({"ev": "__http", "status": 500}) + "\n")
    json.dump({"name": "http500", "q": q3, "md": "", "new": False, "expect": [], "hits": []}, open(os.path.join(OUT, "http500.expect.json"), "w"))
    # a slow 12-second search with an automatic web pass
    q9, md9 = load_md(9)
    h9 = hits_for(9, q9)
    web = [{"source": "learn.microsoft.com", "title": "bitsadmin transfer", "heading_path": "bitsadmin transfer", "url": "https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/bitsadmin-transfer",
            "repo_date": "unknown", "maintained": True, "tier": 3, "score": 0.5, "origin": "web", "preview": "Transfers one or more files. bitsadmin /transfer <name> [<type>] [/priority <job_priority>] [/ACLflags <flags>] [/DYNAMIC] <remotefilename> <localfilename>"},
           {"source": "", "title": "File transfer cheatsheet: Windows and Linux", "heading_path": "", "url": "https://steflan-security.com/shell-file-transfer-cheat-sheet/",
            "repo_date": "unknown", "maintained": True, "tier": 3, "score": 0.4, "origin": "web", "preview": "A cheat sheet of file transfer techniques for when you have a shell on a Windows or Linux target."}]
    build("new_slow", q9, md9, h9 + web, True, random.Random(11), t_hits=12.0, auto_web=True,
          statuses=[(0.05, "searching", "Searching 75,502 chunks and your notes"), (3.0, "searching", "Reranking 60 candidates"),
                    (6.0, "web", "Corpus looked thin — searching the live web"), (9.5, "web", "Reading 2 web pages"),
                    (12.3, "writing", "Writing the answer from %d sources" % (len(h9) + 2))])
    build("old_autoweb", q9, md9, h9 + web, False, random.Random(12), auto_web=True)
    # the shape the rewritten writing instructions will produce
    c, e = plan_cites(NEW_SHAPE, h7, random.Random(13), True, dens=0.7)
    build("new_shape", "how do i archive a folder with tar", NEW_SHAPE, h7, True, random.Random(13), cites=c, expect=e)
    c, e = plan_cites(NEW_SHAPE, h7, random.Random(14), False, dens=0.7)
    build("old_shape", "how do i archive a folder with tar", NEW_SHAPE, h7, False, random.Random(14), cites=c, expect=e)
    # small ones
    build("notincorpus", "zzz nothing", "Not in your corpus.", h7[:3], True, random.Random(15), cites=[], expect=[], validation={"unverified": [], "checked": 0})
    short = "**Port 88** is Kerberos. It is the ticket service on a Domain Controller, so finding it open usually means you are looking at Active Directory."
    k = next(i for i, h in enumerate(h7) if h["origin"] == "corpus")
    build("short", "what is port 88", short, h7, True, random.Random(16),
          cites=[(len(short), {"cited_text": "", "source": h7[k]["url"], "title": cite_title(h7[k]), "index": model_index(h7)[k]})],
          expect=[{"kind": "line", "line": 0, "snippet": "It is the ticket service on a Domain Controller", "source": h7[k]["url"], "card": k}],
          validation={"unverified": [], "checked": 0})
    build("empty", "nothing comes back", "", h7[:2], False, random.Random(17), cites=[], expect=[])
    # hostile content: nothing here may execute or inject markup
    xh = [{"source": "<img src=x onerror=window.__xss=1>", "title": "<img src=x onerror=window.__xss=2>\"'><script>window.__xss=3</script>", "heading_path": "A > <b onmouseover=window.__xss=4>B</b>",
           "url": "javascript:window.__xss=5", "repo_date": "<i>2020</i>", "maintained": False, "tier": 1, "score": 1, "origin": "corpus", "preview": "<script>window.__xss=6</script> \"onmouseover=\"window.__xss=7"},
          {"source": "Evil\" onclick=\"window.__xss=8", "title": "ok title", "heading_path": "Evil > ok", "url": "https://example.invalid/a\"onmouseover=\"window.__xss=9\" x=\"", "repo_date": "2026-11-01",
           "maintained": True, "tier": 1, "score": 1, "origin": "web", "preview": "plain"},
          {"source": "data", "title": "data url", "heading_path": "data", "url": "data:text/html,<script>window.__xss=10</script>", "repo_date": "2026-11-01", "maintained": True, "tier": 1, "score": 1, "origin": "notes", "preview": "x"}]
    xmd = ("**Bold <img src=x onerror=window.__xss=11>** text with <script>window.__xss=12</script> and a [link](javascript:window.__xss=13) and "
           "[ok](https://example.invalid/\"onmouseover=\"window.__xss=14) and `<img src=x onerror=window.__xss=15>` code.\n\n"
           "```<img src=x onerror=window.__xss=16>\n<img src=x onerror=window.__xss=17>\n```\n\n"
           "| a | b |\n|---|---|\n| <img src=x onerror=window.__xss=18> | `<svg onload=window.__xss=19>` |\n\n"
           "## Heading <img src=x onerror=window.__xss=20>\n\n- item <iframe src=javascript:window.__xss=21>\n\n"
           "**Fill in:**\n- **<img src=x onerror=window.__xss=22>**: explain <img src=x onerror=window.__xss=23>\n")
    xc = [(len(xmd) - 5, {"cited_text": "", "source": "javascript:window.__xss=24", "title": "<img src=x onerror=window.__xss=25>", "index": 99}),
          (20, {"cited_text": "", "source": xh[0]["url"], "title": "x", "index": 0}),
          (30, {"cited_text": "", "source": xh[1]["url"], "title": "x", "index": 1})]
    build("xss", "<img src=x onerror=window.__xss=26>", xmd, xh, True, random.Random(18), cites=sorted(xc, key=lambda c: c[0]), expect=[],
          validation={"unverified": [{"command": "<img src=x onerror=window.__xss=27>", "missing": ["<img src=x onerror=window.__xss=28>"]}], "checked": 1},
          statuses=[(0.05, "searching", "<img src=x onerror=window.__xss=29>")], model="<img src=x onerror=window.__xss=30>")
    print("wrote", len([f for f in os.listdir(OUT) if f.endswith(".jsonl")]), "streams to", OUT)


if __name__ == "__main__":
    main()
