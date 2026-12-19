#!/usr/bin/env python3
"""Mock streams for the 2026-11-23 page changes (web-short notice, missing situation block, situation
answer with an all-bold lead and a repeated Example). Built from an existing stream + one captured
situation answer, so no model call.   python3 make_streams_1123.py <captured situation answer .md>"""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ST = os.path.join(HERE, "streams")
base = [json.loads(l) for l in open(os.path.join(ST, "new_q01.jsonl"))]


def write(name, evs):
    with open(os.path.join(ST, name + ".jsonl"), "w", encoding="utf-8") as f:
        for e in evs: f.write(json.dumps(e, ensure_ascii=False) + "\n")


def patched(fn):
    out = []
    for e in base:
        e = json.loads(json.dumps(e)); fn(e); out.append(e)
    return out


NOTICE = "The search engines are rate-limited right now (brave, duckduckgo), so no web pages were added to this answer. Try again in a few minutes."
write("t1123_web_short", patched(lambda e: e["data"].update(auto_web=True, web_notice=NOTICE) if e["ev"] == "hits" else None))
write("t1123_sit_missing", patched(lambda e: e["data"].update(situation_missing=True) if e["ev"] == "done" else None))

# thin corpus + the automatic web pass was rate-limited + the model had nothing: the notice must survive the "miss" card
miss = [e for e in patched(lambda e: e["data"].update(auto_web=True, web_notice=NOTICE) if e["ev"] == "hits" else None) if e["ev"] in ("status", "hits")]
t0 = max(e["t"] for e in miss)
miss += [{"t": t0 + 0.2, "ev": "token", "data": {"type": "token", "text": "Not in your corpus."}},
         {"t": t0 + 0.3, "ev": "validation", "data": {"unverified": [], "checked": 0}},
         {"t": t0 + 0.4, "ev": "done", "data": {"usage": None, "stop_reason": "end_turn", "truncated": False}}]
write("t1123_miss_web", miss)

# an answer with every kind of repeat: main command again as step 1, a command spelled out in the sentence above its
# box, the same box again under Tools, and the reader's own copy under "From your notes" (which must stay)
REP = """To list every open TCP port, run a full **Nmap** scan and then a version scan on what it finds.

```
nmap -p- 10.10.10.5
```

## Steps

1. **Scan all ports:** start with the full range.

```
nmap -p- 10.10.10.5
```

2. **Check versions:** then run `nmap -sV -p 22,80 10.10.10.5` on the open ports.

```
nmap -sV -p 22,80 10.10.10.5
```

## Key Options

- **Faster:** raise the packet rate when the link is stable.

```
nmap -p- --min-rate 5000 10.10.10.5
```

- **Quieter:** slow the scan down.

```
nmap -p- -T2 10.10.10.5
```

- **Save it:** write all three output formats.

```
nmap -p- -oA full 10.10.10.5
```

## 🛠 Tools

**Nmap** — the standard scanner for this.

```
nmap -p- --min-rate 5000 10.10.10.5
```

## 📓 From your notes

- **Oopsie:** you ran the full scan first.

```
nmap -p- 10.10.10.5
```
"""
head2 = [e for e in base if e["ev"] in ("status", "hits")]
t2 = max(e["t"] for e in head2) + 0.2; ev2 = list(head2)
for i in range(0, len(REP), 24):
    t2 += 0.02; ev2.append({"t": round(t2, 3), "ev": "token", "data": {"type": "token", "text": REP[i:i + 24]}})
ev2 += [{"t": round(t2 + 0.05, 3), "ev": "validation", "data": {"unverified": [], "checked": 5}},
        {"t": round(t2 + 0.1, 3), "ev": "done", "data": {"usage": None, "stop_reason": "end_turn", "truncated": False}}]
write("t1123_repeats", ev2)
json.dump({"md": REP.strip()}, open(os.path.join(ST, "t1123_repeats.expect.json"), "w"), ensure_ascii=False)

md = open(sys.argv[1], encoding="utf-8").read()
md = md.split("\n", 2)[2].strip() if md.startswith("<!--") else md.strip()      # drop gen_bench's meta + "# Q:" lines
head = [e for e in base if e["ev"] in ("status", "hits")]
t = max(e["t"] for e in head) + 0.2; evs = list(head)
for i in range(0, len(md), 24):
    t += 0.02; evs.append({"t": round(t, 3), "ev": "token", "data": {"type": "token", "text": md[i:i + 24]}})
ncmd = len(re.findall(r"^```", md, re.M)) // 2
evs.append({"t": round(t + 0.05, 3), "ev": "validation", "data": {"unverified": [], "checked": ncmd}})
evs.append({"t": round(t + 0.1, 3), "ev": "done", "data": {"usage": None, "stop_reason": "end_turn", "truncated": False}})
write("t1123_sit_ok", evs)
json.dump({"md": md}, open(os.path.join(ST, "t1123_sit_ok.expect.json"), "w"), ensure_ascii=False)
print("wrote 5 streams;", ncmd, "command boxes in the situation answer")
