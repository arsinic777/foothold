"""Structural lint of captured answers against the Google-overview shape. No model calls."""
import json, re, sys, glob, os
PH = re.compile(r"<[^<>\n`]{1,70}>|\{\{[^}\n]{1,70}\}\}|\$\{?[A-Za-z_][A-Za-z0-9_]{1,40}\}?")
def norm(p): return re.sub(r"[`*<>{}\[\]$]", "", p).strip().lower()
def bold_lead(t):
    """The lead opens with ONE bold run of 60+ characters: a bolded sentence, not a bolded term. Same walk as
    the page's unwrapLead, so the nested form "**Use **smbclient** to ... .**" is caught too (the old test,
    ^\\*\\*[^*]{60,}\\*\\*, missed it)."""
    if not re.match(r"\*\*\S", t): return False
    inner = False
    for m in re.finditer(r"\*\*", t[2:]):
        i = m.start() + 2
        if t[:i].count("`") % 2: continue
        opens = (t[i - 1] in " \t([\"'“") and i + 2 < len(t) and not t[i + 2].isspace()
        if inner: inner = False; continue
        if opens: inner = True; continue
        return i - 2 >= 60
    return False
def lint(path):
    t = open(path).read(); meta = json.loads(re.match(r"<!-- (.*?) -->", t).group(1))
    body = t.split("\n", 2)[2].strip(); issues = []
    paras = [p for p in body.split("\n\n") if p.strip()]
    lead = paras[0] if paras else ""
    lw = len(lead.split())
    if lead.startswith("#"): issues.append("lead:heading-first")
    if lw > 45: issues.append(f"lead:{lw}w")
    if bold_lead(lead): issues.append("lead:whole-sentence-bold")
    if "**" not in lead: issues.append("lead:no-bold")
    fences = re.findall(r"```[^\n]*\n(.*?)```", body, re.S)
    code = [f.strip() for f in fences]
    dup = len(code) - len(set(code))
    if dup: issues.append(f"dup-code:{dup}")
    # words before first fence (for answers that have commands)
    first = body.find("```")
    wbf = len(re.sub(r"[#*`]", "", body[:first]).split()) if first >= 0 else None
    # headings
    heads = re.findall(r"^(#+)\s+(.*)$", body, re.M)
    for lvl, h in heads:
        hl = h.lower()
        if "from your notes" in hl and h.strip() != "📓 From your notes": issues.append(f"head:notes-variant[{h}]")
        if "tools" == re.sub(r"[^a-z]", "", hl) and h.strip() != "🛠 Tools": issues.append(f"head:tools-variant[{h}]")
        if re.match(r"fill\s*in|example", hl): issues.append(f"head:label-as-heading[{h}]")
    # sections that are not lists: heading followed by a paragraph (not list/table/fence)
    notlist = 0
    for m in re.finditer(r"^##+ .*\n+(.+)$", body, re.M):
        nxt = m.group(1).strip()
        if not re.match(r"([-*]\s|\d+[.)]\s|\||```)", nxt): notlist += 1
    if notlist: issues.append(f"section-not-list:{notlist}")
    if re.search(r"\*\*Example:?\*\*:?\s*$", body): issues.append("example:dangling")
    if re.search(r"^Source:", body, re.M): issues.append("source-line")
    if re.search(r"\b(the (search results|sources|retrieved sources) (cover|describe|show|include|don't|do not)|i'll walk|i will walk)\b", body, re.I): issues.append("narrates-sources")
    # fill-in coverage + position
    fm = re.search(r"^\*\*\s*Fill[\s-]?in\s*:?\s*\*\*:?\s*$", body, re.M | re.I)
    tokens = set()
    for c in code:
        for m in PH.finditer(c):
            if "://" not in m.group(0): tokens.add(norm(m.group(0)))
    tokens.discard("")
    if fm:
        after = body[fm.end():]
        bullets = re.findall(r"^\s*[-*]\s+(.*)$", after, re.M)
        fk = set()
        for b in bullets:
            for m in PH.finditer(b.split(":")[0] if ":" in b else b): fk.add(norm(m.group(0)))
        miss = sorted(k for k in tokens if k not in fk)
        extra = sorted(k for k in fk if k and k not in tokens)
        if miss: issues.append(f"fill:missing{miss}")
        if extra: issues.append(f"fill:extra{extra}")
        if re.search(r"^## ", after, re.M): issues.append("fill:not-last")
    elif tokens: issues.append(f"fill:absent{sorted(tokens)}")
    if meta.get("situation") and code and not meta.get("situation_block"): issues.append("SITUATION-BLOCK-MISSING")
    if meta.get("situation") and re.search(r"^\*\*Example:?\*\*", body, re.M): issues.append("situation:has-example")
    v = meta.get("unverified") or {}
    unv = len(v.get("unverified", [])) if isinstance(v, dict) else 0
    if unv: issues.append(f"UNVERIFIED:{unv}")
    if (meta.get("usage") or {}).get("truncated"): issues.append("TRUNCATED")
    return dict(qid=os.path.basename(path)[:3], words=meta["words"], lead=lw, wbf=wbf, code=len(code), issues=issues, ttft=meta["ttft"], t_hits=meta.get("t_hits"))
tot = 0
rows = [lint(f) for f in sorted(glob.glob(sys.argv[1] + "/*.md"))]
for r in rows:
    tot += len(r["issues"])
    print(f"{r['qid']} {r['words']:4d}w lead {r['lead']:3d}w  before-1st-cmd {str(r['wbf']):>4}w  code {r['code']:2d} | {' '.join(r['issues']) or 'clean'}")
n = len(rows) or 1
print(f"--- {sys.argv[1].split('/')[-1]}: {tot} issues over {len(rows)} answers | avg words {sum(r['words'] for r in rows)//n} | avg lead {sum(r['lead'] for r in rows)//n}w | avg words before first command {sum(r['wbf'] for r in rows if r['wbf'] is not None)//max(1,sum(1 for r in rows if r['wbf'] is not None))}")
