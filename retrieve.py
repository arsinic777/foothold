"""Retrieval over the single LanceDB table.
  /k  -> keyword(): BM25 full-text ONLY. No embeddings, no network. Exam-safe.
  /ai -> hybrid():  vector + BM25 candidates fused with Reciprocal Rank Fusion (RRF).
Per-query pull is top_k (~8), same as Google's AI Overview."""
import re
import lancedb

from foothold_config import CFG, path, TABLE_NAME
import embed
import rerank

_DB = None
_TBL = None
TOPK = CFG["retrieval"]["top_k"]
CANDK = CFG["retrieval"]["candidate_k"]
RRF_K = CFG["retrieval"]["rrf_k"]
_RRCFG = CFG["retrieval"].get("rerank", {}) or {}
RERANK_POOL = int(_RRCFG.get("pool", 64))
_EXCFG = CFG["retrieval"].get("expand", {}) or {}
EXPAND_ENABLED = bool(_EXCFG.get("enabled", False))
MAX_VARIANTS = int(_EXCFG.get("max_variants", 2))

FIELDS = ["id", "source", "title", "heading_path", "text", "url", "local_path",
          "anchor", "repo_date", "tier", "maintained", "private", "kind"]

_CVE = re.compile(r"cve-\d{4}-\d{4,7}", re.I)
_PORT = re.compile(r"\b\d{1,5}/(?:tcp|udp)\b", re.I)
# service/scan noise stripped when deriving a clean "core" query variant (mirrors live._expand)
_NOISE = re.compile(r"\b(open|filtered|closed|unknown|syn-ack|ssl|tls|tcp|udp|http|https)\b", re.I)
_FTS_UNSAFE = re.compile(r"[^0-9A-Za-z_\-./ ]+")

# --- multi-step decomposition + curated vocab expansion (deterministic, offline) ---
# Sequential-step markers ONLY (never bare "and" — so "scan tcp and udp ports" does NOT split).
_STEP = re.compile(r"\b(?:and then|then|after that|afterwards?|next)\b|;|(?:^|\s)(?:step\s*)?[1-9][.)]\s", re.I)
# Curated pentest synonym table: a matching query/clause gets the extra terms appended, pulling the
# tools/content (which ARE in the corpus) that a paraphrase would otherwise miss. This is a LIVING
# DIAL — when a new query mis-retrieves, the fix is usually one new row here, not a code change; the
# probe battery is how you find them. Grounded (terms map to indexed tools), predictable, zero-LLM.
#
# Each row is (trigger, terms, unless). `unless` (optional, built with _veto) VETOES the row when the
# query is really about a neighbouring topic that happens to share a word with the trigger. This
# matters more than it looks: the appended terms don't just widen the candidate pool, they become the
# PRIMARY rerank query (_rerank_goal / _fuse), so a row that fires on the wrong topic drags the whole
# top-k off-target — "upgrade to an interactive shell" used to rank Evil-WinRM pages above the
# TTY-upgrade pages. When a row misfires, add to its `unless` rather than deleting the row.
def _veto(hard=None, *soft_keep):
    """Build a row's `unless` test. `hard` always vetoes. Each (soft, keep) pair vetoes only when
    `keep` — positive evidence the row IS wanted — is absent, so an incidental word ('linux' as the
    attack box, 'admin' on a web app) can't suppress a query that says outright what it wants."""
    def test(s):
        if hard is not None and hard.search(s):
            return True
        return any(soft.search(s) and not keep.search(s) for soft, keep in soft_keep)
    return test


_SYN = [
    # moving a file to/from a box — NOT the web "file upload" vulnerability class. The veto is tied to
    # the upload context: bare "restricted"/"filtered"/"bypass" are how real file-transfer questions
    # are phrased ("transfer files when outbound http is filtered") and must not suppress the row.
    (re.compile(r"\b(file ?transfer|transfer\b.*\bfile|exfiltrat\w*|upload\b|pull\b.*\bfile|serve\b.*\bfile)", re.I),
     "certutil wget http.server smbserver download Invoke-WebRequest",
     _veto(re.compile(r"\bupload\w*\b.{0,30}\b(bypass|filter|restrict|vulnerab|extension|whitelist|blacklist)|"
                      r"\b(bypass|filter|restrict|vulnerab|extension|whitelist|blacklist)\w*\b.{0,30}\bupload|"
                      r"\bunrestricted\b|\bweb ?shell|\bmagic bytes?\b|\bmime\b|\bcontent-type\b|"
                      r"\bupload (form|function|attack)", re.I))),
    # "crackmapexec" is a tool name, not a request to crack something
    (re.compile(r"\bcrack(?!mapexec)\w*\b", re.I), "hashcat john mode", None),
    # LINUX privesc — bare "privilege escalation" lands here, so veto it when the query is Windows:
    # outright (hard), or by a Windows-leaning word with no Linux word alongside it (soft).
    (re.compile(r"\b(get root|root shell|privesc|privilege escalation|become root)\b|\b(escalat|elevat)\w*\b.{0,20}\b(root|linux|suid|unix)\b", re.I),
     "gtfobins sudo exec shell",
     _veto(re.compile(r"\b(windows|win(7|8|10|11|2k\d*)|nt authority|se\w+privilege|seimpersonate|\w*potato|winpeas|uac|"
                      r"active directory|unquoted|alwaysinstallelevated|printnightmare|printspoofer|powerup|icacls|"
                      r"powershell|server 20\d\d)\b", re.I),
           (re.compile(r"\b(admin\w*|(to|as|become) system|tokens?|dll|registry|service (path|binar\w+)|msi|"
                       r"scheduled tasks?|impersonat\w*|domain)\b", re.I),
            re.compile(r"\b(linux|unix|root|sudo|suid|sgid|gtfobins|cron\w*|capabilit\w+)\b", re.I)))),
    (re.compile(r"\b(brute[\s-]?force|bruteforce|password spray\w*)\b", re.I), "hydra wordlist", None),
    (re.compile(r"\b(dump\w*|extract\w*)\b.{0,15}\b(cred\w*|hash\w*|ntds|lsass|sam)\b", re.I), "secretsdump mimikatz lsass ntds", None),
    (re.compile(r"\b(pass[\s-]?the[\s-]?hash|pth|use\b.*\bhash\b.*\bto\b)\b", re.I), "wmiexec psexec evil-winrm -hashes", None),
    # situation phrasing of the same thing: "i have an ntlm hash for administrator and winrm is open"
    (re.compile(r"\b(have|got|found|dumped|with)\b.{0,40}\b(nt|ntlm|nthash)\s?hash", re.I),
     "pass the hash evil-winrm psexec wmiexec -hashes", _veto(re.compile(r"\bcrack\w*", re.I))),
    # --- attack-lifecycle bridges (all content corpus-verified before adding) ---
    # remote exec on Windows with creds — NOT upgrading/stabilising a shell you already have, and NOT
    # a reverse/bind/web shell or a shell through a web exploit (hard). "reverse"/"restricted" and
    # "linux" are soft: creds (or a Windows word, for "linux") in the query keep the row.
    (re.compile(r"\b(get (a |an )?shell|pop (a )?shell|shell access|get a shell on|interactive shell|remote shell|get code exec\w*)\b", re.I),
     "psexec evil-winrm wmiexec winrm smbexec",
     _veto(re.compile(r"\b(upgrad\w*|stabili[sz]\w*|s?tty|pty|bind|web ?shell|rbash|socat|netcat|ncat|nc|rlwrap|"
                      r"msfvenom|payloads?|sql\w*|lfi|rfi|ssti|xxe|inject\w*|deserial\w*|upload\w*|ssh|php|rce)\b", re.I),
           (re.compile(r"\b(reverse|restricted)\b", re.I),
            re.compile(r"\b(creds?|credentials?|passwords?|hash(es)?|winrm|psexec|wmiexec|smbexec)\b", re.I)),
           (re.compile(r"\blinux\b", re.I),
            re.compile(r"\b(windows|winrm|psexec|wmiexec|smbexec)\b", re.I)))),
    # web content discovery — "find files"/"find directories" alone is a filesystem question, and
    # "active directory ... list" is AD: a host/filesystem word vetoes the row unless a web word is there.
    (re.compile(r"\b(web ?enum\w*|find hidden (director|file|page)\w*|find (web )?(director(y|ies)|pages|endpoints)|"
                r"(?<!active )director(y|ies)\b.{0,16}(enum\w*|brute\w*|fuzz\w*|discover\w*|find|list)|"
                r"fuzz\w*\b.{0,12}(site|web|url|path|endpoint)\w*|content discovery|dirbust\w*)\b", re.I),
     "gobuster ffuf feroxbuster dirsearch",
     _veto(None,
           (re.compile(r"\b(writable|world-writable|permissions?|owned|suid|sgid|filesystem|chmod|my user|home|disk|"
                       r"linux|windows|ldap\w*|kerberos)\b", re.I),
            re.compile(r"\b(web\w*|site|urls?|https?|server|app|vhosts?|endpoints?|gobuster|ffuf|feroxbuster|"
                       r"dirsearch|dirb\w*)\b", re.I)))),
    (re.compile(r"\b(windows (priv\w*|privilege escalation)|get (local )?admin\w*|become (system|admin)|nt authority|seimpersonate|impersonate privilege)\b|\b(escalat|elevat)\w*\b.{0,20}\b(admin|administrator|system|windows)\b", re.I),
     "winpeas seimpersonate juicypotato printnightmare printspoofer", None),
    (re.compile(r"\b(pivot\w*|tunnel\w*|port ?forward\w*|forward a port|reach (another|a different) (network|subnet|host)|double hop)\b", re.I),
     "chisel ligolo socat proxychains ssh -L", None),
    (re.compile(r"\b(persistenc\w*|maintain access|backdoor\w*|stay (on|in)|re-?entry)\b", re.I),
     "schtasks scheduled task crontab authorized_keys run key", None),
    (re.compile(r"\b(find (passwords|creds|credentials)|search\w* for (creds|password|credential)|creds? in files|hunt\w* (for )?(cred|password)|password\w* in (files|config))\b", re.I),
     "findstr lazagne", None),
]


def _syn_terms(s):
    """Synonym term-strings for every row whose trigger matches `s` and whose `unless` does not."""
    s = s or ""
    return [terms for rx, terms, unless in _SYN if rx.search(s) and not (unless and unless(s))]
# filler/question words stripped when distilling a query into its intent for the goal rerank pass —
# so the cross-encoder sees "kerberoast crack hash hashcat" not "how do i ... then crack ... to get".
_FILLER = set((
    "a an the of for to from with and or then than next after that this these those is am are was were "
    "be been being it its as at on in into onto by i me my we us our you your he she they them their how "
    "do does did can could would should will shall may might must want wants wanted need needs please let "
    "lets run running use using used so if when where why what which who whom just also more most very get "
    "getting got there here then also how-to a-user"
).split())


def table():
    global _DB, _TBL
    if _TBL is None:
        _DB = lancedb.connect(str(path("index_dir")))
        _TBL = _DB.open_table(TABLE_NAME)
    return _TBL


def _fts_safe(q):
    """Neutralize FTS query-parser metacharacters so pasted payloads/commands don't error."""
    q = _FTS_UNSAFE.sub(" ", q or "")
    return re.sub(r"\s+", " ", q).strip()


def _normalize(q):
    """Cheap, no-LLM query normalization: surface CVE IDs / ports as boosted BM25 terms."""
    boosts = _CVE.findall(q or "") + _PORT.findall(q or "")
    base = _fts_safe(q)
    if boosts:
        base = (base + " " + " ".join(boosts)).strip()
    return base or (q or "").strip()


def _steps(q):
    """Split a query into sequential sub-steps, ONLY on clear step markers (then/after/;/numbered),
    NEVER on bare 'and'. Returns [] unless the split yields >=2 real clauses (each >=2 words)."""
    parts = [p.strip() for p in _STEP.split(q or "")]
    parts = [p for p in parts if p and len(p) >= 8 and len(p.split()) >= 2]
    return parts if len(parts) >= 2 else []


def _synonyms(s):
    """Append curated synonym terms for any trigger the query/clause matches (else None)."""
    extra = _syn_terms(s)
    return ((s or "").strip() + " " + " ".join(extra)).strip() if extra else None


# --- SITUATION questions -------------------------------------------------------------------------
# "sudo -l shows i can run /usr/bin/find as root on 10.10.10.5, how do i get root" is a description
# of where the reader is, not a search query: the IP, the first-person narrative and the full path
# drown the two words that matter (sudo, find). _focus() boils it down to those; _expand_corpus adds
# it as a search variant and _rerank_goal ranks against it. (generate.is_situation mirrors _SITU.)
_SITU = re.compile(
    r"\b(i have|i've got|i got|i found|i see|i am|i'm|im|i can ?not|i can'?t|i cannot|i only have|i already|"
    r"shows?|says?|returns?|gives? me|is open|are open|is closed|is blocked|blocked|filtered|denied|"
    r"does ?n'?t work|not working|won'?t|fails?|failed|error|stuck|what do i do next|what now|what next)\b"
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b", re.I)
_IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
_HEXHASH = re.compile(r"\b[a-fA-F0-9]{16,}(?::[a-fA-F0-9]{16,})?\b")
_CRED = re.compile(r"(?<![\w/])[\w.\-$]{2,}:[^\s:/]{4,}")                 # user:password
_PATHTOK = re.compile(r"(?<![\w.])(?:/[\w.+\-]+){2,}")                  # /usr/bin/find, /etc/passwd
_BINDIR = re.compile(r"^/(usr/local/s?bin|usr/s?bin|s?bin|opt|snap)/")
_SITU_DROP = set(("have has having shows show showing says say said see seeing found told tells already "
                  "only box machine target host server next now dont doesnt wont work works working im ive "
                  "enabled got user called named").split())
_PORT_SVC = {"21": "ftp", "22": "ssh", "23": "telnet", "25": "smtp", "53": "dns", "69": "tftp", "79": "finger",
             "80": "http web", "88": "kerberos", "110": "pop3", "111": "rpcbind", "135": "msrpc", "139": "smb netbios",
             "143": "imap", "161": "snmp", "389": "ldap", "443": "https web", "445": "smb", "873": "rsync",
             "1433": "mssql", "1521": "oracle", "2049": "nfs", "3306": "mysql", "3389": "rdp", "5432": "postgresql",
             "5900": "vnc", "5985": "winrm", "5986": "winrm", "6379": "redis", "8080": "http web", "27017": "mongodb"}


def is_situation(q):
    """True when the query states facts about the reader's own position (what they have/see/can't do)."""
    return bool(_SITU.search(q or ""))


def _focus(q):
    """The few terms a situation question is really about (else None): credentials, hashes and IPs
    removed, a binary's path reduced to its name, narrative words dropped, and a named port spelled
    out as its service ("445" -> "pentesting smb")."""
    if not is_situation(q):
        return None
    s = _HEXHASH.sub(" ", q)
    s = _CRED.sub(" ", s)
    s = _IPV4.sub(" ", s)

    def _path(m):
        p = m.group(0)
        base = p.rstrip("/").split("/")[-1]
        return f" {base} " if _BINDIR.match(p) else f" {p} {base} "
    s = _PATHTOK.sub(_path, s)
    ports = [p for p in re.findall(r"(?<![\w.])\d{2,5}(?![\w.])", s) if p in _PORT_SVC]
    toks = [t for t in _distill(s).split() if t.lower() not in _SITU_DROP]
    if ports:   # the scanner that reported the port is not what the reader wants to know about
        toks = [t for t in toks if t.lower() != "nmap"]
        for p in dict.fromkeys(ports):
            toks += ["pentesting"] + _PORT_SVC[p].split()
    f = " ".join(toks)
    return f if len(f) >= 3 and f.lower() != (q or "").strip().lower() else None


_PRIV_CUE = re.compile(r"\b(sudo|suid|sgid|setuid|root|privesc|escalat\w*|capabilit\w*|cap_\w+|getcap|"
                       r"rbash|restricted shell|break ?out|nopasswd)\b", re.I)
_RUN_BIN = re.compile(r"\b(?:can run|run|running|execute|executing|suid binary|suid on|sudo on|sudo for)\s+"
                      r"(?:the\s+|a\s+)?([a-z][\w.+\-]{1,24})\b", re.I)
_GTFO_PREF = ("shell", "sudo", "suid", "limited suid", "capabilities", "command", "file write", "file read")


def _gtfo_hits(q, limit=3):
    """A situation question that names a binary in a privilege context ("sudo -l shows i can run
    /usr/bin/find") -> that binary's GTFOBins entries, looked up BY NAME. Search cannot do this: the
    GTFOBins text for `find` never says "sudo", and "find" is one of the commonest words in the corpus.
    Returns [] unless the name really is a GTFOBins binary, so ordinary words cost nothing."""
    if not is_situation(q) or not _PRIV_CUE.search(q or ""):
        return []
    names = []
    for m in _PATHTOK.finditer(q):
        if _BINDIR.match(m.group(0)):
            names.append(m.group(0).rstrip("/").split("/")[-1])
    for m in _RUN_BIN.finditer(q):
        if m.group(1).lower() not in _FILLER:
            names.append(m.group(1))
    out, seen = [], set()
    for n in names:
        n = n.lower()
        for cand in dict.fromkeys([n, re.sub(r"[\d.]+$", "", n)]):      # python3.8 -> python
            if not re.fullmatch(r"[a-z][\w.+\-]{1,24}", cand) or cand in seen:
                continue
            seen.add(cand)
            try:
                rows = (table().search().where(
                    f"source = 'GTFOBins' AND heading_path LIKE 'GTFOBins > {_sqlq(cand)} > %' AND private = false")
                    .limit(30).to_list())
            except Exception:
                rows = []
            if not rows:
                continue

            def _rank(r):
                sec = (r.get("heading_path") or "").split(" > ")[-1].strip().lower()
                return _GTFO_PREF.index(sec) if sec in _GTFO_PREF else len(_GTFO_PREF)
            for r in sorted(rows, key=_rank)[:limit]:
                d = _clean(r)
                d["gtfo_named"] = True
                out.append(d)
            break
    return out


def _core(q):
    """Core-term variant: strip nmap port tokens + service-noise words + separators."""
    core = _PORT.sub(" ", q)
    core = _NOISE.sub(" ", core)
    core = re.sub(r"[|/]+", " ", core)
    return re.sub(r"\s+", " ", core).strip(" -")


def _expand_corpus(q, mode=None):
    """Deterministic, offline query expansion -> a short list of variants that _fuse unions into the
    candidate pool (the reranker then sorts by true relevance). Variants, priority order: raw q; each
    sequential sub-step (synonym-expanded); raw q + synonyms; core-term. Multi-step decomposition and
    the curated synonym table are COMPLEMENTARY — the synonyms are what make a split sub-step actually
    pull the later-step content. Capped per-mode (fast fewer than deep) to bound latency. No LLM/network."""
    q = (q or "").strip()
    if not q or not EXPAND_ENABLED:
        return [q] if q else []
    cap = int(rerank.profile(mode).get("max_variants", MAX_VARIANTS) or MAX_VARIANTS)
    cands = [q]
    focus = _focus(q)
    if focus:
        cands.append(_synonyms(focus) or focus)     # situation question -> its focus terms (see _focus)
    for clause in _steps(q):
        cands.append(_synonyms(clause) or clause)   # sub-step, synonym-expanded if a trigger hits
    rs = _synonyms(q)
    if rs:
        cands.append(rs)                            # raw + synonyms (non-step vocab misses)
    core = _core(q)
    if core and len(core) >= 3 and core.lower() != q.lower():
        cands.append(core)
    out, seen = [], set()
    for v in cands:
        k = v.lower().strip()
        if k and k not in seen:
            seen.add(k)
            out.append(v)
    return out[:cap]


def _clean(r):
    d = {k: r.get(k) for k in FIELDS if k in r}
    return d


def keyword(q, k=None, include_private=False):
    """BM25-only. Fully offline."""
    k = k or TOPK
    s = table().search(_normalize(q), query_type="fts", fts_columns="text")
    if not include_private:
        s = s.where("private = false")
    out = []
    for r in s.limit(k).to_list():
        d = _clean(r)
        d["score"] = r.get("_score")
        out.append(d)
    return out


def _distill(q):
    """Strip filler/question words -> the query's intent terms (keeps subjects + verbs), for the goal
    rerank pass. 'how do i kerberoast then crack the hash' -> 'kerberoast crack hash'."""
    toks = re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-/]*", q or "")
    kept = [t for t in toks if t.lower() not in _FILLER]
    return " ".join(kept) if kept else (q or "").strip()


# A question that asks for a checklist or a methodology wants THAT page, not the individual
# techniques the synonym table names. With the synonym terms in the rerank goal, "windows privilege
# escalation checklist" ranked MSSQL / token / potato chunks first and the HackTricks checklist
# nowhere in the top 8; ranked against the question itself, the checklist chunks take 4 of 8 and
# winPEAS the rest (measured 2026-11-23, same for the Linux one). The synonyms still widen the
# candidate pool. "cheat sheet" is deliberately NOT here: without the goal it ranked worse.
_WHOLE_PAGE_ASK = re.compile(r"\b(?:check[\s-]?lists?|methodolog(?:y|ies))\b", re.I)


def _rerank_goal(q):
    """Distilled, SUBJECT-CARRYING intent for the 2nd rerank pass — fires only when the query is
    multi-step or matches a synonym (else None -> single pass, no latency hit). The cross-encoder
    needs the subject ('kerberoast') to connect a generic 'crack the hash' to the mode-13100 chunk,
    and the full narrative query floats generic chunks high; so we rerank against distilled intent
    terms + curated synonyms and let THIS pass dominate the merge (see _fuse)."""
    syn_terms = _syn_terms(q)
    focus = _focus(q)
    if focus:      # a situation question is always ranked against its focus terms, not its narrative
        goal = (focus + " " + " ".join(syn_terms)).strip()
        return goal if goal.lower() != (q or "").lower() else None
    if not syn_terms and not _steps(q):
        return None
    if _WHOLE_PAGE_ASK.search(q or "") and not _steps(q):
        return None    # "... checklist": rank against the question itself, see _WHOLE_PAGE_ASK
    goal = (_distill(q) + " " + " ".join(syn_terms)).strip()
    return goal if goal and goal.lower() != (q or "").lower() else None


def _fuse(q, k, where=None, mode=None):
    """Retrieve-and-rerank. (1) Expand q into deterministic variants; (2) for each, pull vector +
    BM25 candidates and fuse with RRF (the union + cross-variant score accumulation is free, and
    stabilizes recall across phrasings); (3) rerank the top RRF candidates with the chosen mode's
    cross-encoder — against the full query AND (for multi-step/expanded queries) the goal sub-intent,
    merged by MAX so step-2 content isn't buried — for a precise, phrasing-stable top-k. Falls back to
    pure RRF order when the reranker is off/unavailable. `mode` picks the profile. Optional `where`."""
    tbl = table()
    scores, store, per_variant = {}, {}, []
    for variant in (_expand_corpus(q, mode) or [q]):
        fs = tbl.search(_normalize(variant), query_type="fts", fts_columns="text")
        vs = tbl.search(embed.embed_query(variant), query_type="vector")
        if where:
            fs = fs.where(where)
            vs = vs.where(where)
        try:
            frows = fs.limit(CANDK).to_list()
        except Exception:
            frows = []
        vrows = vs.limit(CANDK).to_list()
        local = {}
        for rank, r in enumerate(frows):
            i = r["id"]; w = 1.0 / (RRF_K + rank + 1)
            scores[i] = scores.get(i, 0.0) + w
            local[i] = local.get(i, 0.0) + w
            store[i] = r
        for rank, r in enumerate(vrows):
            i = r["id"]; w = 1.0 / (RRF_K + rank + 1)
            scores[i] = scores.get(i, 0.0) + w
            local[i] = local.get(i, 0.0) + w
            store.setdefault(i, r)
        per_variant.append(sorted(local, key=lambda i: local[i], reverse=True))

    ranked = sorted(scores, key=lambda i: scores[i], reverse=True)

    # Build the rerank pool GUARANTEEING each variant's top candidates are included — so a step-2 /
    # off-phrasing chunk that one variant ranks high isn't drowned out of the pool by cross-variant
    # RRF accumulation of the repeated step-1 content. Remaining slots go to the global RRF order.
    pool = int(rerank.profile(mode).get("pool", RERANK_POOL))
    reserve = max(1, pool // (len(per_variant) + 1)) if per_variant else 0
    pool_ids, seen = [], set()
    for lst in per_variant:
        for i in lst[:reserve]:
            if i not in seen:
                seen.add(i); pool_ids.append(i)
    for i in ranked:
        if len(pool_ids) >= pool:
            break
        if i not in seen:
            seen.add(i); pool_ids.append(i)
    pool_ids = pool_ids[:pool]
    docs = [(store[i].get("text") or "") for i in pool_ids]
    # Two possible rerank passes: the GOAL (distilled subject-carrying intent; multi-step/synonym
    # queries only) and the FULL query. When there is a goal it decides the order and the full pass
    # only breaks exact ties — so the full pass is skipped unless such a tie exists (measured
    # 2026-11-22: identical top-k in 61 of 61 pools, and it was half the rerank time on these queries).
    rr = rr2 = None
    if len(pool_ids) > 1:
        goal = _rerank_goal(q)
        rr2 = rerank.rerank(goal, docs, mode=mode) if goal else None
        if rr2 is None or len(set(rr2)) < len(rr2):
            rr = rerank.rerank(q, docs, mode=mode)
            if rr is None:
                rr2 = None                       # reranker unavailable -> RRF order below
    if rr is not None or rr2 is not None:
        if rr2 is not None:
            # GOAL-PRIMARY: rank by the subject-carrying intent; the full-query pass only breaks ties.
            # (A MAX or weighted blend distorts — the full pass floats generic chunks high and scores a
            # terse on-target chunk extremely low, re-burying it.)
            tie = rr if rr is not None else [0.0] * len(rr2)
            order = sorted(range(len(pool_ids)), key=lambda j: (rr2[j], tie[j]), reverse=True)
            # KNOWN LIMIT: the synonym terms in the goal can outvote a distinctive word in the query.
            # Reserving slots for the full-query pass's top picks was tried 2026-11-22 and measured a
            # wash (recovered the checklist + "ZIPs tricks", but swapped good chunks for generic ones
            # on 3 other queries), so it was not kept. The checklist case is handled by dropping the
            # goal for such questions instead (_WHOLE_PAGE_ASK).
            best = [(pool_ids[j], rr2[j]) for j in order[:k]]
        else:
            best = sorted(zip(pool_ids, rr), key=lambda t: t[1], reverse=True)[:k]
        out = []
        for i, s in best:
            d = _clean(store[i])
            d["score"] = round(float(s), 5)
            out.append(d)
        return out

    # Fallback: pure RRF order.
    out = []
    for i in ranked[:k]:
        d = _clean(store[i])
        d["score"] = round(scores[i], 5)
        out.append(d)
    return out


def hybrid(q, k=None, include_private=False, deep=False):
    """Knowledge answer (/ai). Vector+BM25 RRF, EXCLUDING tool-doc chunks (those go to the
    Tools section via tool_hits), so the main overview stays knowledge-grounded. `deep` picks
    the max-accuracy reranker profile (and its top_k); default is the fast profile."""
    mode = "deep" if deep else rerank.default_mode()
    k = k or int(rerank.profile(mode).get("top_k", TOPK))
    conds = ["kind != 'tooldoc'", "kind != 'notes'"]
    if not include_private:
        conds.append("private = false")
    out = _fuse(q, k, " AND ".join(conds), mode=mode)
    named = _gtfo_hits(q)
    if named:      # the binary the reader named goes first; the searched results fill the rest
        ids = {h.get("id") for h in named}
        top = max([h.get("score") or 0 for h in out] or [0])
        for h in named:
            h["score"] = top
        out = (named + [h for h in out if h.get("id") not in ids])[:max(k, len(named))]
    return out


# First-person / "my notes" phrasing: the question is about something the user did, not a how-to.
# Deliberately PAST tense only — "how do i ..." opens most questions and says nothing about a box.
_BOX_CUE = re.compile(
    r"\b(?:did i|have i|i (?:did|used|got|ran|rooted|owned|pwned|found|exploited|solved|cracked|wrote|noted)"
    r"|my (?:notes?|box(?:es)?|write-?ups?|walk-?throughs?)|box notes?)\b", re.I)
_BOX_NOUNS = r"box|notes?|write-?ups?|walk-?throughs?"
_BOX_WORD = r"(?:" + _BOX_NOUNS + r")"
# what may follow a box name used AS a name: the end, punctuation, or a function word. This is what
# separates "what did i do on active to get user" from "i found a hash in active directory".
_BOX_AFTER = (r"(?=\s*(?:$|[,.?!;:]|(?:and|then|but|so|how|what|why|where|when|did|was|is|i|to|with|using|"
              r"via|again|box|machine|notes?)\b))")
_COMMON_MIN = 25      # a name in >= this many reference chunks is an ordinary word, not a box name
_COMMON = {}


def _common_word(name):
    """True when `name` is an ordinary word in the reference corpus ('active', 'included', 'unified'),
    so a bare mention says nothing about a box. Distinctive names ('oopsie', 'vaccine') barely occur.
    One cached FTS probe per name; on error assume common (the strict rules then apply)."""
    if name not in _COMMON:
        try:
            rows = (table().search(_fts_safe(name), query_type="fts")
                    .where("kind != 'notes'").limit(_COMMON_MIN).to_list())
            _COMMON[name] = len(rows) >= _COMMON_MIN
        except Exception:
            return True
    return _COMMON[name]


def _box_evidence(ql, n, cue):
    """Does the (lowercased) query use the box name `n` (regex-escaped) AS a box name?"""
    the = r"(?:the\s+)?"
    # the query is nothing but the name                 ("vaccine", "htb: active", "active machine")
    if re.fullmatch(r"(?:the\s+)?(?:(?:htb|hack ?the ?box)\s*[:\-/]?\s*)?" + n
                    + r"(?:\s+(?:machine|htb|" + _BOX_NOUNS + r"))?[\s?.!]*", ql):
        return True
    # a box word right after the name, or a possessive  ("active box", "unified walkthrough")
    if re.search(r"\b" + n + r"(?:\s+" + _BOX_WORD + r"\b|'s\b)", ql):
        return True
    # named outright                                    ("the box called included")
    if re.search(r"\b(?:box|machine)\s+(?:called|named)\s+" + n + r"\b", ql):
        return True
    # notes/writeup OF the name                         ("walkthrough of active", "my notes on unified")
    if re.search(r"\b(?:notes?|write-?ups?|walk-?throughs?)\s+(?:of|for|on|from|about)\s+" + the + n + r"\b" + _BOX_AFTER, ql):
        return True
    # a box word / rooting verb / preposition right before the name, name last ("how do i root active")
    if re.search(r"\b(?:box|machine|htb|hack ?the ?box|(?:to|i|we|you)\s+root|root(?:ed|ing)|own(?:ed|ing)|"
                 r"pwn(?:ed|ing)?|solv(?:e|ed|ing)|on|for|about|from|in)\s*[:\-]?\s*" + the + n + r"\s*[?.!]*$", ql):
        return True
    # the name opens the query after a preposition      ("on included, how was the lfi exploited")
    if re.match(r"(?:on|in|for|from)\s+" + the + n + r"\b" + _BOX_AFTER, ql):
        return True
    # first-person phrasing LINKED to the name          ("what did i do on included to get the flag")
    if cue and re.search(r"\b(?:on|in|for|from|against|at)\s+" + the + n + r"\b" + _BOX_AFTER, ql):
        return True
    if re.search(r"\bi\s+(?:rooted|owned|pwned|solved|exploited)\s+" + the + n + r"\b" + _BOX_AFTER, ql):
        return True
    return False


def _named_box(q):
    """Folder name of a box under the vault's 'Box Notes/' that the query is ABOUT (else None).

    Some HTB box names are ordinary words ('active', 'included', 'unified'), so "enumerate active
    directory" must NOT be read as a question about the Active box. Two tiers:
      - a name used AS a name (see _box_evidence): a box word beside it, a rooting verb or preposition
        before it at the end of the query, first-person phrasing linked to it by a preposition, or the
        query being nothing but the name. A first-person cue alone is NOT enough — "i found a hash in
        active directory" is a how-to.
      - a DISTINCTIVE name ('oopsie', 'vaccine': not an ordinary word in the reference corpus, see
        _common_word) counts on a bare mention                ("oopsie privesc path").
    With two names in the query, one with evidence wins over a bare mention, in query order.
    Anything else returns None and note_hits falls back to the normal relevance gate, so a relevant
    box note can still surface — it just has to earn it."""
    import os
    try:
        import sources
        src = next(s for s in sources.SOURCES if s.name == sources.NOTES_SOURCE)
        boxes = os.listdir(os.path.join(str(src.local_path), "Box Notes"))
    except Exception:
        return None
    ql = (q or "").lower().strip()
    present = []
    for b in boxes:
        if not re.fullmatch(r"[A-Za-z0-9_\-]{3,}", b):
            continue
        m = re.search(r"(?<!\w)" + re.escape(b.lower()) + r"(?!\w)", ql)
        if m:
            present.append((m.start(), -len(b), b))
    if not present:
        return None
    present.sort()
    cue = bool(_BOX_CUE.search(ql))
    for _, _, b in present:
        if _box_evidence(ql, re.escape(b.lower()), cue):
            return b
    for _, _, b in present:
        if not _common_word(b.lower()):
            return b
    return None


def _course_dirs():
    try:
        import sources
        src = next(s for s in sources.SOURCES if s.name == sources.NOTES_SOURCE)
        return list(src.extra.get("course_dirs") or [])
    except Exception:
        return []


# words that ask for a definition; they are not part of the term being asked about
_DEF_WORDS = set("meaning mean means definition define defined explain explained stand stands called".split())
_PHRASE_MAX = 15      # a phrase in more notes chunks than this is everyday wording, not a term


def _term_runs(q):
    """The terms a question is about: runs of consecutive content words, longest first.
    'what is the CIA triad' -> [['CIA', 'triad']]. A single word counts only when it is the whole
    question ('non-repudiation meaning') and is at least six characters long."""
    toks = re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-/]*", q or "")
    runs, cur = [], []
    for w in toks + [""]:
        if w and w.lower().strip(".-/") not in _FILLER and w.lower() not in _DEF_WORDS:
            cur.append(w.strip(".-/"))
        else:
            if cur:
                runs.append(cur)
            cur = []
    multi = [r for r in runs if len(r) >= 2]
    if not multi and len(runs) == 1 and len(runs[0][0]) >= 6:
        multi = runs
    return sorted(multi, key=len, reverse=True)[:3]


def _phrase_hits(q, where, k, mode=None):
    """Notes that contain a term of the question word for word, for when the meaning gate said no.
    The embedding puts "what is the CIA triad" far from every note (0.72 against a gate of 0.65)
    although three notes define it; a literal match is stronger evidence than the distance.
    Only DISTINCTIVE phrases count (found in at most _PHRASE_MAX notes chunks): "ip address" is in
    dozens of notes and says nothing, and a question really about a common topic passes the meaning
    gate anyway. Returns only the chunks that contain the phrase, best first, tagged phrase_match."""
    found = {}
    try:
        tbl = table()
        for run in _term_runs(q):
            rx = re.compile(r"(?<![A-Za-z0-9])" + r"[\s\-_/]+".join(re.escape(w) for w in run)
                            + r"(?:e?s)?(?![A-Za-z0-9])", re.I)
            rows = (tbl.search(_fts_safe(" ".join(run)), query_type="fts", fts_columns="text")
                    .where(where).limit(CANDK).to_list())
            rows = [r for r in rows if rx.search(r.get("text") or "")]
            if rows and len(rows) <= _PHRASE_MAX:
                for r in rows:
                    found.setdefault(r["id"], r)
    except Exception:
        return []
    if not found:
        return []
    rows = list(found.values())
    sc = rerank.rerank(q, [(r.get("text") or "") for r in rows], mode=mode) if len(rows) > 1 else None
    order = sorted(range(len(rows)), key=lambda j: sc[j], reverse=True) if sc else range(len(rows))
    out = []
    for j in list(order)[:k]:
        d = _clean(rows[j])
        d["score"] = round(float(sc[j]), 5) if sc else None
        d["phrase_match"] = True
        out.append(d)
    return out


def note_hits(q, k=None, deep=False):
    """The user's vault notes (kind='notes') for the "📓 From your notes" section, in TWO separately
    gated groups so one never crowds out the other:
      own    - their box notes / command sheets            (note_kind='own',    notes_k slots)
      course - course/study notes, the FOOTHOLD_COURSE_DIRS folders (note_kind='course', course_k slots)
    Each group is kept only when its nearest chunk is semantically close (vector distance <=
    notes_relevance_max) or, failing that, when notes contain a term of the question word for word
    (_phrase_hits). A question ABOUT one of the user's boxes (see _named_box) pulls that box's
    notes ungated, and those hits carry box_named=True so app.py can tell a personal "what did I do
    on <box>" question (no web fallback wanted) from a how-to that merely has relevant notes."""
    mode = "deep" if deep else rerank.default_mode()
    k = k or int(CFG["retrieval"].get("notes_k", 4))
    ck = int(CFG["retrieval"].get("course_k", 4))
    gate = float(CFG["retrieval"].get("notes_relevance_max", 0.65))
    base = "kind = 'notes' AND private = false"
    cdirs = _course_dirs()
    is_course = " OR ".join(f"local_path LIKE '%/{_sqlq(d)}/%'" for d in cdirs)
    own_where = base + (f" AND NOT ({is_course})" if is_course else "")

    def _gated(where, kk):
        vs = table().search(embed.embed_query(q), query_type="vector").where(where).limit(1).to_list()
        if not vs or vs[0].get("_distance") is None or vs[0]["_distance"] > gate:
            return _phrase_hits(q, where, kk, mode)     # far in meaning, but do the notes SAY it?
        return _fuse(q, kk, where, mode=mode)

    out = []
    try:
        box = _named_box(q)
        if box:   # the question names one of the user's boxes -> answer from THAT box's notes, no gate
            own = _fuse(q, k, own_where + f" AND local_path LIKE '%/Box Notes/{_sqlq(box)}/%'", mode=mode)
        else:
            own = _gated(own_where, k)
        for h in own:
            h["note_kind"] = "own"
            h["box_named"] = bool(box)
        out += own
    except Exception:
        pass
    if is_course:
        try:
            course = _gated(base + f" AND ({is_course})", ck)
            for h in course:
                h["note_kind"] = "course"
            out += course
        except Exception:
            pass
    return out


def _sqlq(s):
    return str(s).replace("'", "''")


def reopen():
    """Drop the cached table handle so the next query sees a just-rewritten index."""
    global _DB, _TBL
    _DB = None
    _TBL = None
    _COMMON.clear()


def corpus_strength(q, hits=None):
    """How well the local corpus covers q: 'strong' | 'medium' | 'weak'. app.py sizes the web pass
    from this — a few pages to top up a strong corpus answer, many when the corpus is thin (blind
    test 2026-11-23: web pages help when the corpus lacks the answer and add noise when it has it).

    Signal: the cross-encoder scores of the top corpus hits (mean of the best three). Measured on 22
    questions 2026-11-23: covered topics score 3.2-8.3, uncovered ones -7.7 to 3.1; the old vector
    distance did NOT separate them (it called "transfer files to a windows target" thin and "penelope
    shell handler" covered). Overrides: a CVE in the question that no retrieved chunk mentions = weak;
    a binary found in GTFOBins by name (_gtfo_hits) = strong. Without reranker scores it falls back
    to the distance probe. Fails to 'medium' on error."""
    try:
        ad = CFG["live"].get("adaptive", {}) or {}
        hits = list(hits or [])
        cves = {c.lower() for c in _CVE.findall(q or "")}
        if cves:
            blob = " ".join((h.get("text") or "") for h in hits).lower()
            if not any(c in blob for c in cves):
                return "weak"
        if any(h.get("gtfo_named") for h in hits):
            return "strong"
        scores = [float(h.get("score") or 0) for h in hits if not h.get("gtfo_named")]
        reranked = rerank.enabled() and scores and (max(scores) > 0.5 or min(scores) < 0)   # RRF-only scores are ~0.01-0.05
        if reranked:
            top3 = sum(scores[:3]) / len(scores[:3])
            if top3 < float(ad.get("weak_below", 2.5)):
                return "weak"
            return "strong" if top3 >= float(ad.get("strong_from", 4.0)) else "medium"
        return "weak" if corpus_weak(q) else "medium"
    except Exception:
        return "medium"


def corpus_weak(q, gate=None):
    """True if the corpus likely CAN'T answer q — the nearest KNOWLEDGE (non-tooldoc) chunk is farther
    than `gate` (L2 distance), or there is none. app.py uses this to auto-fire a DEEP web pass so the
    live tier carries the answer when the corpus comes up thin. One cheap vector query, no rerank.
    Fail-CLOSED (False) on error: never force a web pass just because the probe broke."""
    try:
        gate = float(gate if gate is not None
                     else (CFG["live"].get("auto_deep", {}) or {}).get("max_corpus_distance", 0.55))
    except Exception:
        gate = 0.55
    try:
        vs = (table().search(embed.embed_query(q), query_type="vector")
              .where("kind != 'tooldoc' AND kind != 'notes' AND private = false").limit(1).to_list())
        if not vs:
            return True
        d = vs[0].get("_distance")
        return d is None or float(d) > gate
    except Exception:
        return False


_STOPWORDS = {"usage", "example", "common", "tools", "tool", "linux", "windows"}
# tool names that are also ordinary English verbs/nouns — must NOT trigger the named-tool override
_NAME_STOP = {"find", "test", "time", "date", "which", "who", "make", "sort", "join", "kill", "top",
              "free", "less", "more", "head", "tail", "cut", "paste", "yes", "true", "false", "echo",
              "printf", "read", "help", "history", "type", "file", "link", "touch", "wait", "jobs",
              "seq", "env", "set", "dir", "open", "look", "split", "run", "info", "man", "use", "get"}


def tool_hits(q, k=None, deep=False):
    """Tool-doc chunks only (kind='tooldoc') for the 🛠 Tools section. Public-only.
    Kept when EITHER a tool doc is semantically close (vector distance <= gate) OR the query
    explicitly NAMES a tool we have docs for. So "what is the CIA triad" gets no Tools section,
    but "crack hashes with hashcat" does even if the generic hashcat doc isn't a close vector match.
    `deep` picks the max-accuracy reranker profile (and its tool_k); default is the fast profile."""
    mode = "deep" if deep else rerank.default_mode()
    k = k or int(rerank.profile(mode).get("tool_k", CFG["retrieval"].get("tool_k", 4)))
    gate = CFG["retrieval"].get("tool_relevance_max", 0.55)
    where = "kind = 'tooldoc' AND private = false"
    ql = (q or "").lower()
    keep = False
    try:
        tbl = table()
        vs = tbl.search(embed.embed_query(q), query_type="vector").where(where).limit(1).to_list()
        if vs and vs[0].get("_distance") is not None and vs[0]["_distance"] <= gate:
            keep = True
        if not keep:  # named-tool override: does the query name a tool whose doc we hold?
            fs = tbl.search(_normalize(q), query_type="fts", fts_columns="text").where(where).limit(3).to_list()
            for r in fs:
                toks = [t for t in re.findall(r"[a-z0-9]{3,}", (r.get("title") or "").lower())
                        if t not in _STOPWORDS]
                name = toks[0] if toks else ""     # PRIMARY token = the tool name, not a subcommand
                if name and name not in _NAME_STOP and re.search(r"\b" + re.escape(name) + r"\b", ql):
                    keep = True
                    break
    except Exception:
        keep = True  # fail open rather than silently drop the Tools section
    return _fuse(q, k, where, mode=mode) if keep else []


# --- command <-> caveat welding -------------------------------------------------------------------
# Chunking frequently SPLITS a command from the warning that qualifies it ("JuicyPotato is patched on
# Server 2019+", "this locks accounts"): the command chunk retrieves, the caveat chunk doesn't, and
# the reader runs the command without the guardrail. We pull the orphaned caveat from a SIBLING chunk
# of the SAME source page and APPEND it as context (never into the rerank ranking). SAFETY BAR: a
# MIS-attached caveat misdirects as badly as a missing one, so attachment is heading-gated and, off
# the exact section, allowed ONLY on a small single-topic page — on a large multi-topic page a
# cross-section caveat may belong to a DIFFERENT technique, so we skip it (prefer missing over wrong).
_HAS_CMD = re.compile(r"```|(?:^|\n)[ \t]*(?:\$\s*)?[A-Za-z][\w.\-]*\s+-{1,2}[A-Za-z]")
# A caveat must be WARNING-SHAPED — an explicit marker, or an obsolescence / lockout / noise statement
# with real context — NOT a bare token ("legacy", "patched", "unsupported") sitting in an option list
# or an offensive step ("upload the patched DLL to the target"). HIGH PRECISION beats recall here: a
# MISSED caveat is safe (reader just sees no extra warning); a MIS-attached one actively misleads. The
# obsolescence verbs (patched/fixed/removed/disabled/unsupported/broken) require a nearby version/OS/
# year token so "removed in the cleanup step" or "upload the patched DLL" do NOT qualify.
_CAVEAT = re.compile(
    r"⚠|\bwarning\b|\bcaution\b|deprecat\w+|\bobsolete\b|"
    r"no longer (?:work|support|maintain|recommend)\w*|"
    r"(?:does ?n[o']?t|do ?n[o']?t|did ?n[o']?t|will not|won[o']?t|can ?not|can[o']?t) work\b|"
    r"\bdead\b[^.\n]{0,15}\b(?:on|since|after|as of)\b|"
    r"(?:patched|fixed|removed|disabled|unsupported|broken)\b[^.\n]{0,25}\b(?:version|build|server|windows|win ?\d|v\d|\d{4})\b|"
    r"been patched\b|is patched\b|"
    r"only works?\b[^.\n]{0,25}\b(?:up to|before|on server|on windows|version|build|\d{4})\b|"
    r"is (?:now )?legacy\b|considered legacy\b|"
    r"\block[\s-]?out\b|locks?\b[^.\n]{0,15}\b(?:account|out)\b|account lock\w*|"
    r"too loud\b|very loud\b|\bnoisy\b|\bopsec\b|\bKB\d{5,}\b",
    re.I)
# A page with <= this many chunks is treated as single-topic (JuicyPotato's own page is ~15): a caveat
# in ANY of its sections is about the page's one subject, so cross-section welding is allowed. Set near
# the ~15 the design targets (corpus p95 is 17 chunks/page) rather than loose, so the multi-topic guard
# (exact-heading-only) engages on more pages. KNOWN RESIDUAL (minor): a SMALL page that still covers
# several tools (e.g. the roguepotato/printspoofer/godpotato page, 14 chunks) can cross-weld one tool's
# caveat onto another tool's command; the generator's "omit a caveat naming a different tool/version"
# instruction is the semantic backstop for that case.
_SINGLE_TOPIC_MAX = 18


def _has_command(text):
    return bool(_HAS_CMD.search(text or ""))


def _has_caveat(text):
    return bool(_CAVEAT.search(text or ""))


def caveat_siblings(hits, include_private=False, max_out=2):
    """For command-bearing result chunks whose OWN text carries no warning, pull one strong caveat
    (deprecated / patched / dead-on-<version> / lockout / loud / ...) from a SIBLING chunk of the SAME
    source page that chunking split away. Heading-gated: an exact heading_path match is always safe; a
    cross-section same-file caveat is attached ONLY on a small single-topic page, else skipped. Returns
    cleaned chunk dicts tagged origin='caveat', APPENDED as generator context — NEVER reranked."""
    out, seen_ids = [], {h.get("id") for h in hits if h.get("id")}
    seen_paths, seen_ph = set(), set()
    try:
        tbl = table()
    except Exception:
        return out
    for h in hits:
        if len(out) >= max_out:
            break
        lp = h.get("local_path")
        if not lp or lp in seen_paths:   # already welded a caveat from this page
            continue
        hp = h.get("heading_path") or ""
        if (lp, hp) in seen_ph:          # this exact (page, section) already evaluated this call
            continue
        seen_ph.add((lp, hp))
        # only weld onto a chunk that shows a command but carries NO warning of its own
        if not _has_command(h.get("text")) or _has_caveat(h.get("text")):
            continue
        cond = "local_path = '" + str(lp).replace("'", "''") + "'"
        if not include_private:
            cond += " AND private = false"
        # limit(200) caps the per-page sibling scan (4 corpus pages exceed 200 chunks; largest ~1618).
        # On those, single_topic is always False (multi-topic skip), so only same-heading welds remain
        # and a same-heading caveat past row 200 is simply missed — a safe-direction miss, never a
        # mis-attachment.
        try:
            sib = tbl.search().where(cond).limit(200).to_list()
        except Exception:
            continue
        single_topic = len(sib) <= _SINGLE_TOPIC_MAX
        cands = []
        for r in sib:
            if r.get("id") in seen_ids:
                continue
            if not _has_caveat(r.get("text")):
                continue
            if (r.get("heading_path") or "") == hp:
                cands.append((0, r))          # tier 1: same section — always safe
            elif single_topic:
                cands.append((1, r))          # tier 2: single-topic page — cross-section ok
            # else: multi-topic cross-heading -> skip (prefer a missing caveat over a mis-attached one)
        if not cands:
            continue
        cands.sort(key=lambda t: t[0])
        r = cands[0][1]
        seen_ids.add(r.get("id"))
        seen_paths.add(lp)              # mark the page done ONLY after a weld actually fires
        d = _clean(r)
        d["score"] = None
        d["origin"] = "caveat"
        out.append(d)
    return out
