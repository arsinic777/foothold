"""Live web tier. Fan a query into several ANGLE-DIVERSE, intent-aware SearXNG searches (JSON API),
merge + dedupe, rank with the right sources boosted for the query type (security sources for exploit/
CVE queries; high-signal technical sources — Stack Overflow, official docs, GitHub — for how-to/tooling
queries; junk dropped), then fetch and READ THE FULL page text with trafilatura, in parallel. app.py
feeds the result to the same cited-overview generator, under the IDENTICAL grounding discipline.

A `deep` pass (more query angles + more pages fetched + longer page reads) runs when the user asks for
Web, and AUTOMATICALLY when the local corpus is thin — app.py checks corpus confidence (retrieve.
corpus_weak) and, if no close chunk exists, fires a deep web pass so the web tier carries the answer.
Deeper != looser: more and better sources, same cite-everything / right-at-all-cost rules.

Modes (config `live`):
  strict_allowlist: true   -> ONLY keep allow_domains + high_signal_domains
  strict_allowlist: false  -> OPEN web: trusted/high-signal boosted, block_domains dropped, rest allowed.
"""
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

import httpx
import trafilatura

from foothold_config import CFG, path as _kbpath

L = CFG["live"]
UA = "Mozilla/5.0 (compatible; foothold/1.0)"

_TRUSTED = [d.lower() for d in L.get("allow_domains", [])]
_HIGH = [d.lower() for d in L.get("high_signal_domains", [])]
_BLOCKED = [d.lower() for d in L.get("block_domains", [])]
_STRICT = bool(L.get("strict_allowlist", False))
_MAXQ = int(L.get("max_queries", 4))
_DEEP_MAXQ = int(L.get("deep_max_queries", 6))
_FETCH_N = int(L.get("fetch_top_n", 8))
_DEEP_FETCH_N = int(L.get("deep_fetch_top_n", 12))
_CHARS = int(L.get("max_fetch_chars", 6000))
_DEEP_CHARS = int(L.get("deep_max_fetch_chars", 8000))
_TIMEOUT = L.get("timeout_s", 14)

# nmap/noise tokens stripped when deriving a clean "core" search term
_PORT = re.compile(r"\b\d{1,5}/(tcp|udp)\b", re.I)
_NOISE = re.compile(r"\b(open|filtered|closed|unknown|syn-ack|ssl|tls|tcp|udp|http|https)\b", re.I)

# cheap intent detection -> which sources + which query angles to favor
_SEC_HINT = re.compile(r"\b(cve|exploit\w*|poc|proof of concept|rce|lfi|rfi|sqli|xss|ssrf|payload|"
                       r"reverse shell|privesc|priv esc|privilege escalation|vuln\w*|bypass|0 ?day|"
                       r"metasploit|msf\w*|shellcode|buffer overflow|deserial\w*|advisory|writeup|"
                       r"hackthebox|\bhtb\b|\boscp\b|backdoor)\b", re.I)
_HOWTO_HINT = re.compile(r"\b(how (to|do|can)|install\w*|configur\w*|set ?up|connect\w*|\berror\b|"
                         r"not working|does ?n'?t work|won'?t|can'?t|cannot|unable to|fix\w*|"
                         r"troubleshoot\w*|version\w*|compatib\w*|incompatib\w*|upgrad\w*|migrat\w*|"
                         r"deprecat\w*|command|usage|syntax|example|tutorial|docs?|documentation|"
                         r"why (does|is|am|can'?t))\b", re.I)


def _domain(url):
    try:
        return urlparse(url).netloc.lower().split(":")[0]
    except Exception:
        return ""


def _match(net, domains):
    return any(net == d or net.endswith("." + d) for d in domains)


def _intent(q):
    """security (exploit/CVE), howto (tooling/errors/compat), or neutral — picks angles + ranking."""
    s = q or ""
    sec = bool(_SEC_HINT.search(s))
    how = bool(_HOWTO_HINT.search(s))
    if sec and not how:
        return "security"
    if how and not sec:
        return "howto"
    return "neutral"


def _rank(url, intent):
    """Drop (0) or rank (>=1) a result by domain, boosted for the query intent. Security sources win
    on exploit/CVE queries; high-signal technical sources (Stack Overflow, docs, GitHub) win on how-to/
    tooling queries; both sit above generic open-web, which sits above dropped junk."""
    net = _domain(url)
    if not net:
        return 0
    if _match(net, _BLOCKED):
        return 0
    sec = _match(net, _TRUSTED)
    hi = _match(net, _HIGH)
    if _STRICT and not (sec or hi):
        return 0
    base = 2 if (sec or hi) else 1
    if intent == "security" and sec:
        base += 1
    elif intent == "howto" and hi:
        base += 1
    return base


def _core(q):
    core = _PORT.sub(" ", q or "")
    core = _NOISE.sub(" ", core)
    core = re.sub(r"[|/]+", " ", core)
    return re.sub(r"\s+", " ", core).strip(" -")


def _expand(q, deep=False):
    """Fan one query into ANGLE-DIVERSE variants — different angles on the SAME subject, chosen by
    intent (security vs how-to/tooling), the way the corpus synonym expansion works. Dedupe, preserve
    order, cap (deep = more angles). Deterministic, offline, no LLM."""
    q = (q or "").strip()
    if not q:
        return []                 # empty/None query -> no search (never fan bare angle words)
    variants = [q]
    core = _core(q)
    base = core if (core and len(core) >= 3) else q
    if core and core.lower() != (q or "").lower():
        variants.append(core)
    if L.get("expand_queries", True):
        intent = _intent(q)
        if intent == "security":
            variants += [base + " exploit", base + " CVE proof of concept"]
            if deep:
                variants += [base + " advisory", base + " github", base + " writeup"]
        elif intent == "howto":
            variants += [base + " documentation", base + " error fix"]
            if deep:
                variants += [base + " version compatibility", base + " stackoverflow", base + " github issue"]
        else:
            variants += [base + " exploit", base + " documentation"]
            if deep:
                variants += [base + " example", base + " github", base + " error"]
    out, seen = [], set()
    for v in variants:
        k = v.lower().strip()
        if k and k not in seen:
            seen.add(k)
            out.append(v)
    return out[:(_DEEP_MAXQ if deep else _MAXQ)]


# --- caches, kept ON DISK (web_cache/) so a server restart does not send every search back to the
# engines (that burst is what gets them to block). Queries are stored after _web_query stripped IPs,
# credentials and hashes, so nothing about the reader's target is written here.
import html as _html
import json as _json
import os as _os
import threading as _threading
import time as _time

_CACHE_DIR = str(_kbpath("web_cache_dir"))
_CACHE_LOCK = _threading.Lock()


def _cache_load(name, ttl):
    try:
        with open(_os.path.join(_CACHE_DIR, name), encoding="utf-8") as f:
            raw = _json.load(f)
        now = _time.time()
        return {k: (v[0], v[1]) for k, v in raw.items() if isinstance(v, list) and len(v) == 2 and now - v[0] < ttl}
    except Exception:
        return {}


def _cache_save(name, cache, ttl, cap):
    """Whole-file rewrite (a few hundred small entries), atomic so a crash cannot leave half a file.
    The server and the eval scripts each hold their own copy of the cache, so entries another process
    wrote since we loaded are merged in first (newest wins) instead of being overwritten, and the
    temp file carries the process id so two writers cannot share it."""
    try:
        _os.makedirs(_CACHE_DIR, exist_ok=True)
        dst = _os.path.join(_CACHE_DIR, name)
        tmp = f"{dst}.{_os.getpid()}.tmp"
        with _CACHE_LOCK:
            for k, v in _cache_load(name, ttl).items():
                if k not in cache or cache[k][0] < v[0]:
                    cache[k] = v
            if len(cache) > cap:
                for k in sorted(cache, key=lambda k: cache[k][0])[:len(cache) - cap]:
                    cache.pop(k, None)
            with open(tmp, "w", encoding="utf-8") as f:
                _json.dump({k: [v[0], v[1]] for k, v in list(cache.items())}, f)
            _os.replace(tmp, dst)
    except Exception:
        pass                # the cache is a convenience: never let it break a search


_SEARX_TTL = 6 * 3600
_SEARX_PARTIAL_TTL = 3600     # results gathered while some engines were blocked: good enough to reuse for an hour, not six
_SEARX_CACHE = _cache_load("searx.json", _SEARX_TTL)   # query -> (time, results); repeat searches must not hit the engines again
_SEARX_KEEP = ("url", "title", "content", "score", "engines")   # all the rest of a SearXNG result is unused


# --- SEARCH API (optional, paid): dependable where the free engines rate-limit -------------------------
# Put ONE of these in .env and restart the server:   BRAVE_API_KEY=...   or   TAVILY_API_KEY=...
# With a key the API is asked first and SearXNG becomes the fallback (API down, quota used up, key
# rejected). What is sent is the same cleaned query SearXNG gets: _web_query has already removed IPs,
# credentials and hashes. Results use the SearXNG result shape, so ranking and caching are unchanged.
_API_LOCK = _threading.Lock()
_API_LAST = [0.0]
_API_DOWN = [0.0, ""]        # (until, reason): after a failure the API is left alone for a while instead of being asked,
                             # and failing, for every query (a rejected key would cost 8 s per search and never recover)


def _api_provider():
    for var, prov in (("BRAVE_API_KEY", "brave"), ("BRAVE_SEARCH_API_KEY", "brave"), ("TAVILY_API_KEY", "tavily")):
        key = (_os.environ.get(var) or "").strip()
        if key:
            return prov, key
    return None, None


def _api_search(q):
    """One search through the configured API -> (results, error or ""). Calls are spaced out
    (live.api_min_interval_s, default 1.1 s: Brave's entry plan allows one request per second)."""
    prov, key = _api_provider()
    if not prov:
        return [], ""
    gap = float(L.get("api_min_interval_s", 1.1))
    tmo = min(float(_TIMEOUT), 8.0)

    def down(reason, pause):
        _API_DOWN[0], _API_DOWN[1] = _time.time() + pause, reason
        return [], reason

    with _API_LOCK:
        if _time.time() < _API_DOWN[0]:
            return [], _API_DOWN[1]
        wait = _API_LAST[0] + gap - _time.time()
        if wait > 0:
            _time.sleep(wait)
        _API_LAST[0] = _time.time()
        try:
            if prov == "brave":
                r = httpx.get("https://api.search.brave.com/res/v1/web/search",
                              params={"q": q, "count": 20, "search_lang": "en"}, timeout=tmo,
                              headers={"X-Subscription-Token": key, "Accept": "application/json", "User-Agent": UA})
                r.raise_for_status()
                items = ((r.json().get("web") or {}).get("results")) or []
                rows = [(x.get("url"), x.get("title"), " ".join([x.get("description") or ""] + list(x.get("extra_snippets") or []))) for x in items]
                scores = [None] * len(rows)
            else:
                r = httpx.post("https://api.tavily.com/search", json={"query": q, "max_results": 10},
                               timeout=tmo, headers={"Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": UA})
                r.raise_for_status()
                items = r.json().get("results") or []
                rows = [(x.get("url"), x.get("title"), x.get("content") or "") for x in items]
                scores = [x.get("score") for x in items]
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            why = {401: "key rejected", 403: "key rejected", 402: "quota used up", 429: "rate limit or quota reached"}.get(code, f"HTTP {code}")
            return down(f"{prov} api: {why}", 600 if code in (401, 402, 403) else 120)
        except Exception as e:
            return down(f"{prov} api: {type(e).__name__}", 60)
    out = []
    for i, (u, t, c) in enumerate(rows):
        if u and _domain(u):
            sc = scores[i] if isinstance(scores[i], (int, float)) else 1.0 - i * 0.02     # keep the API's own order
            out.append({"url": u, "title": _html.unescape(re.sub(r"<[^>]+>", "", t or u)), "content": _html.unescape(re.sub(r"<[^>]+>", "", c or "")).strip(),
                        "score": float(sc), "engines": [prov + " api"]})
    return out, ""


def _searx_ex(q):
    """One search -> (results, blocked): the search API when a key is configured, else (or when the API
    fails) SearXNG. `blocked` lists the engines that did not answer
    (CAPTCHA, rate limit, access denied) as "name: reason"; ["searxng: ..."] when SearXNG itself is
    unreachable. A cached answer reports no blocked engines."""
    key = (q or "").strip().lower()
    hit = _SEARX_CACHE.get(key)
    if hit and _time.time() - hit[0] < _SEARX_TTL:
        return hit[1], []
    api_err = ""
    if _api_provider()[0]:
        res, api_err = _api_search(q)
        if res:
            _SEARX_CACHE[key] = (_time.time(), res)
            _cache_save("searx.json", _SEARX_CACHE, _SEARX_TTL, 400)
            return res, []
    try:
        r = httpx.get(L["searxng_url"].rstrip("/") + "/search",
                      params={"q": q, "format": "json", "categories": "general", "language": "en"},
                      timeout=_TIMEOUT, headers={"User-Agent": UA})
        r.raise_for_status()
        d = r.json()
    except Exception as e:
        return [], [f"searxng: {type(e).__name__}"] + ([api_err] if api_err else [])
    res = [{k: x.get(k) for k in _SEARX_KEEP if x.get(k) is not None} for x in (d.get("results") or [])]
    # brave hands back most links as host-less redirect stubs ("http:///go/v1/..."): unusable, drop them
    res = [x for x in res if _domain(x.get("url") or "")]
    blocked = [api_err] if api_err else []
    for u in d.get("unresponsive_engines") or []:
        if isinstance(u, (list, tuple)) and u:
            blocked.append(f"{u[0]}: {str(u[1]).replace('Suspended: ', '') if len(u) > 1 else 'no answer'}")
    if res:                 # never cache an empty answer: it is usually a temporary engine block
        # a partly blocked answer (fewer engines than usual) is stamped so that it expires after an hour
        age = (_SEARX_TTL - _SEARX_PARTIAL_TTL) if blocked else 0
        _SEARX_CACHE[key] = (_time.time() - age, res)
        _cache_save("searx.json", _SEARX_CACHE, _SEARX_TTL, 400)
    return res, blocked


def _searx(q):
    return _searx_ex(q)[0]


def searxng(q):
    """Back-compat single-query helper."""
    return _searx(q)


def _fetch(url):
    try:
        r = httpx.get(url, timeout=_TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True)
        if r.status_code != 200 or not r.text:
            return None
        return trafilatura.extract(r.text, include_comments=False, include_tables=True, favor_recall=True)
    except Exception:
        return None


# --- DIRECT SOURCES: no search engine involved, so a CAPTCHA or rate-limit cannot empty them -------
_CVE_ID = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.I)
_DIRECT_TTL = 24 * 3600
_DIRECT_CACHE = _cache_load("direct.json", _DIRECT_TTL)   # key -> (time, value)


def _cached(key, fn):
    hit = _DIRECT_CACHE.get(key)
    if hit and _time.time() - hit[0] < _DIRECT_TTL:
        return hit[1]
    val = fn()
    if val:
        _DIRECT_CACHE[key] = (_time.time(), val)
        _cache_save("direct.json", _DIRECT_CACHE, _DIRECT_TTL, 300)
    return val


def _nvd(cve):
    """The official NVD record for one CVE id as a source page: description, severity, affected
    version ranges, reference links. Public API, no key (limit ~5 requests / 30s; results cached)."""
    cve = cve.upper()

    def go():
        try:
            r = httpx.get("https://services.nvd.nist.gov/rest/json/cves/2.0", params={"cveId": cve},
                          timeout=_TIMEOUT, headers={"User-Agent": UA})
            r.raise_for_status()
            vulns = r.json().get("vulnerabilities") or []
            if not vulns:
                return None
            c = vulns[0].get("cve", {})
        except Exception:
            return None
        desc = next((d.get("value") for d in c.get("descriptions", []) if d.get("lang") == "en"), "") or ""
        lines = [f"{cve} (NVD record)", "", desc.strip()]
        for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
            ms = (c.get("metrics") or {}).get(key) or []
            if ms:
                d = ms[0].get("cvssData", {})
                sev = d.get("baseSeverity") or ms[0].get("baseSeverity") or ""
                lines += ["", f"Severity: CVSS {d.get('version', '')} base score {d.get('baseScore', '?')} {sev} ({d.get('vectorString', '')})".strip()]
                break
        if c.get("published"):
            lines.append(f"Published: {c['published'][:10]}   Last modified: {(c.get('lastModified') or '')[:10]}")
        weak = [w.get("value") for x in c.get("weaknesses", []) for w in x.get("description", []) if w.get("lang") == "en"]
        if weak:
            lines.append("Weakness: " + ", ".join(dict.fromkeys(weak)))
        aff = []
        for conf in c.get("configurations", []) or []:
            for node in conf.get("nodes", []) or []:
                for m in node.get("cpeMatch", []) or []:
                    if not m.get("vulnerable"):
                        continue
                    parts = (m.get("criteria") or "").split(":")
                    name = " ".join(x for x in parts[3:5] if x and x != "*") if len(parts) > 5 else m.get("criteria", "")
                    ver = parts[5] if len(parts) > 5 and parts[5] not in ("*", "-") else ""
                    rng = []
                    if m.get("versionStartIncluding"): rng.append(f"from {m['versionStartIncluding']} (inclusive)")
                    if m.get("versionStartExcluding"): rng.append(f"after {m['versionStartExcluding']}")
                    if m.get("versionEndIncluding"): rng.append(f"up to {m['versionEndIncluding']} (inclusive)")
                    if m.get("versionEndExcluding"): rng.append(f"before {m['versionEndExcluding']}")
                    aff.append((name + " " + (ver or " ".join(rng) or "all listed versions")).strip())
        aff = list(dict.fromkeys(aff))
        if aff:
            lines += ["", "Affected (vulnerable configurations listed by NVD):"] + [f"- {a}" for a in aff[:40]]
            if len(aff) > 40:
                lines.append(f"- ... and {len(aff) - 40} more")
        refs = [(x.get("url"), ", ".join(x.get("tags") or [])) for x in c.get("references", []) if x.get("url")]
        if refs:
            lines += ["", "References:"] + [f"- {u}" + (f" ({t})" if t else "") for u, t in refs[:15]]
        return {"url": f"https://nvd.nist.gov/vuln/detail/{cve}", "title": f"NVD - {cve}", "text": "\n".join(lines)}
    return _cached("nvd:" + cve, go)


def _github(query, n=3, min_stars=15):
    """Top GitHub repositories for a query (by stars) with the start of each README, as source pages.
    Public API, no key (limit ~10 searches / minute; results cached). Used for proof-of-concept repos
    of a CVE, and as a fallback when every search engine comes back empty. READMEs of third-party
    repos are leads to check, not vetted tools - the page shows the repo and its star count."""
    def go():
        try:
            r = httpx.get("https://api.github.com/search/repositories",
                          params={"q": query, "sort": "stars", "order": "desc", "per_page": 8},
                          timeout=_TIMEOUT, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
            r.raise_for_status()
            items = [i for i in (r.json().get("items") or []) if (i.get("stargazers_count") or 0) >= min_stars
                     and not i.get("archived") and not i.get("fork")][:n]
        except Exception:
            return None
        out = []
        for it in items:
            readme = ""
            try:
                rr = httpx.get(f"https://raw.githubusercontent.com/{it['full_name']}/HEAD/README.md",
                               timeout=_TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True)
                if rr.status_code == 200:
                    readme = rr.text
            except Exception:
                pass
            head = (f"GitHub repository {it['full_name']} ({it.get('stargazers_count', 0)} stars, "
                    f"last pushed {(it.get('pushed_at') or '')[:10]}). {it.get('description') or ''}").strip()
            out.append({"url": it.get("html_url"), "title": f"GitHub - {it['full_name']}", "text": head + "\n\n" + readme})
        return out or None
    return _cached("gh:" + query.lower(), go) or []


def _direct_sources(q, engines_empty):
    """Engine-free pages for q: the NVD record for every CVE id in it, GitHub proof-of-concept repos
    for those CVEs, and - only when the search engines returned nothing - GitHub repos for the
    question's key terms."""
    out = []
    cves = list(dict.fromkeys(c.upper() for c in _CVE_ID.findall(q or "")))[:2]
    for c in cves:
        rec = _nvd(c)
        if rec:
            out.append(rec)
    for c in cves:
        out += _github(c, n=2)
    if engines_empty and not cves:
        try:
            import retrieve
            terms = retrieve._distill(q)
        except Exception:
            terms = q
        terms = " ".join(terms.split()[:6])
        if len(terms) >= 3:
            out += _github(terms, n=3)
    return out


def _web_query(q):
    """What actually goes to the search engines. (1) PRIVACY: never send the reader's target IPs,
    credentials (user:password) or hashes to a third party. (2) A situation question ("sudo -l shows
    i can run /usr/bin/find as root on 10.10.10.5 ...") is a poor web query as written; search its
    focus terms instead (retrieve._focus), plus the curated synonyms for the task."""
    try:
        import retrieve
        focus = retrieve._focus(q)
        if focus:
            syn = " ".join(retrieve._syn_terms(q))
            return (focus + " " + syn).strip()
        s = retrieve._HEXHASH.sub(" ", q or "")
        s = retrieve._CRED.sub(" ", s)
        s = retrieve._IPV4.sub(" ", s)
        s = " ".join(s.split())
        return s or q
    except Exception:
        return q


def search_and_fetch(q, deep=False, fetch_n=None, chars=None, info=None):
    """Fan out ANGLE-DIVERSE queries, rank intent-aware, then fetch+read FULL page bodies in parallel
    (falling back to the SearXNG snippet only if a page won't fetch). `deep` => more query angles, more
    pages, longer reads — used when the user asks for Web, or auto-triggered when the local corpus is
    thin. Grounding is unchanged: more+better sources, same cite-everything rules.

    `info` (optional dict) is filled with what happened, so the page can SAY when the engines were
    blocked instead of quietly showing fewer pages: engine_results, engine_pages, direct_pages,
    blocked (["duckduckgo: CAPTCHA", ...]) and notice (a sentence for the reader, "" when all is well)."""
    q = _web_query(q)
    intent = _intent(q)
    queries = _expand(q, deep)
    if _api_provider()[0]:
        queries = queries[:max(1, int(L.get("api_max_queries", 2)))]      # each variant is a paid call, and API results need less fan-out
    fetch_n = int(fetch_n) if fetch_n else (_DEEP_FETCH_N if deep else _FETCH_N)   # caller may size the pass
    chars = int(chars) if chars else (_DEEP_CHARS if deep else _CHARS)

    # 1) fan out several targeted searches in parallel, merge + dedupe by url
    merged = {}
    blocked = {}             # engine -> reason, across all the searches of this pass
    calls = failed = 0       # searches sent / searches SearXNG itself did not answer

    def note(bl):
        nonlocal calls, failed
        calls += 1
        for b in bl:
            name = b.split(":")[0]
            if name == "searxng":
                failed += 1
            else:
                blocked.setdefault(name, b)
    # Two at a time, not six: a burst of parallel searches is what gets the engines to answer with a
    # CAPTCHA (measured 2026-11-22: DuckDuckGo blocked after ~5 quick queries and the tier went empty).
    with ThreadPoolExecutor(max_workers=min(2, len(queries) or 1)) as ex:
        for res, bl in ex.map(_searx_ex, queries):
            note(bl)
            for r in res:
                u = r.get("url")
                if not u:
                    continue
                score = float(r.get("score", 0) or 0)
                if u in merged:
                    merged[u]["score"] = max(merged[u]["score"], score)
                    merged[u]["hits"] += 1
                else:
                    merged[u] = {"r": r, "score": score, "hits": 1}

    if not merged and queries:
        # Every engine came back empty: almost always a short rate-limit. Wait a moment and ask once
        # more with the plain question before giving up on the web tier.
        _time.sleep(2.5)
        res, bl = _searx_ex(queries[0])
        note(bl)
        core = _core(queries[0])
        if not res and core and core != queries[0]:
            res, bl = _searx_ex(core)
            note(bl)
        for r in res:
            u = r.get("url")
            if u and u not in merged:
                merged[u] = {"r": r, "score": float(r.get("score", 0) or 0), "hits": 1}

    # 2) rank: intent-boosted domain tier, then frequency across queries, then engine score
    ranked = []
    for u, m in merged.items():
        t = _rank(u, intent)
        if t == 0:
            continue
        ranked.append((t, m["hits"], m["score"], u, m["r"]))
    ranked.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    # 3) direct sources for a CVE in the question (NVD record, GitHub proof-of-concept repos). They are
    #    fetched BEFORE the engine pages so the engine pass can be sized around them: they used to take
    #    the whole budget of a small pass (3 pages for a well-covered topic), so three engine pages
    #    were downloaded and then none shown. Now the engines always keep at least two places.
    try:
        direct = _direct_sources(q, engines_empty=False)
    except Exception:
        direct = []
    n_engine = fetch_n if not direct else min(fetch_n, max(fetch_n - len(direct), 2))
    picked = ranked[:n_engine]

    # 4) fetch page bodies in parallel; fall back to the search-result summary if a page won't fetch
    def _one(item):
        _t, _h, _s, u, r = item
        body = _fetch(u)
        full = bool(body and body.strip())
        if not full:
            body = r.get("content") or ""
        if not body.strip():
            return None
        return {"url": u, "title": (r.get("title") or u)[:250], "text": body[:chars], "summary_only": not full}

    with ThreadPoolExecutor(max_workers=min(10, len(picked) or 1)) as ex:
        futs = [ex.submit(_one, it) for it in picked]
        order = {f: i for i, f in enumerate(futs)}
        done = [None] * len(futs)
        for f in as_completed(futs):
            done[order[f]] = f.result()
    pages = [h for h in done if h]
    n_full = sum(1 for h in pages if not h.get("summary_only"))
    if not pages and not direct:
        # the engines gave nothing readable and there is no CVE to look up: GitHub by key terms
        try:
            direct = _direct_sources(q, engines_empty=True)
        except Exception:
            direct = []
    # direct pages go first: they are authoritative for a CVE and all there is when the engines are blocked
    seen, out = set(), []
    durls = {(h.get("url") or "").rstrip("/").lower() for h in direct}
    for h in direct + pages:
        u = (h.get("url") or "").rstrip("/").lower()
        if u and u not in seen and (h.get("text") or "").strip():
            seen.add(u)
            out.append({"url": h["url"], "title": (h.get("title") or h["url"])[:250], "text": h["text"][:chars],
                        "summary_only": bool(h.get("summary_only")) and u not in durls})
    if info is not None:
        n_direct = sum(1 for h in out if h["url"].rstrip("/").lower() in durls)
        info.update({"engine_results": len(merged), "engine_ranked": len(ranked), "engine_read": len(pages),
                     "engine_full": n_full, "engine_pages": len(out) - n_direct, "direct_pages": n_direct,
                     "blocked": sorted(blocked.values()),
                     "notice": _notice(len(merged), len(ranked), len(pages), n_direct, blocked,
                                       service_down=bool(calls) and failed == calls, full=n_full)})
        api = sorted(v for k, v in blocked.items() if k.endswith(" api"))
        info["search_api"] = _api_provider()[0]
        if api and not info["notice"]:               # the paid API failed and the free engines carried the search: say so,
            info["notice"] = f"The search API did not answer ({api[0]}), so the free search engines were used for this answer."   # or a bad key goes unnoticed
    return out


def _notice(results, ranked, read, direct_pages, blocked, service_down=False, full=None):
    """A sentence for the reader when the web pass came back short, "" when it worked. Says WHY and WHAT
    is shown instead, so fewer web pages is never a silent failure. results = links the engines
    returned, ranked = those left after the blocked-sites filter, read = pages that gave any text,
    full = how many of those were really opened (the rest are the two-line search-result summary)."""
    if read and full == 0:
        also = f" and {direct_pages} NVD/GitHub page{'s' if direct_pages != 1 else ''}" if direct_pages else ""
        return ("The search engines answered, but none of the pages could be opened, so the web part of this "
                f"answer is built from the short search-result summaries only ({read}){also}. Details may be missing.")
    if read:
        return ""                                   # the engines worked and pages were read
    names = ", ".join(v if k.endswith(" api") else k for k, v in sorted(blocked.items()))   # an API failure is shown with its reason (key rejected, quota)
    retry = True
    if results == 0 and service_down:
        why = "The local search service (SearXNG) is not answering"
    elif results == 0 and blocked:
        why = f"The search engines are rate-limited right now ({names})"
    elif results == 0:
        why, retry = "The search engines found nothing for this question", False
    elif ranked == 0:
        why, retry = "The search engines only returned pages from sites that are filtered out (video, social, Q&A farms)", False
    else:
        why = "The search engines answered, but none of the pages could be read"
    if direct_pages:
        return why + f", so the web part of this answer comes from NVD/GitHub only ({direct_pages} page{'s' if direct_pages != 1 else ''})."
    return why + ", so no web pages were added to this answer." + (" Try again in a few minutes." if retry else "")
