"""Web-tier notice + cache checks with every network call stubbed (no search, no fetch, no model).
    PYTHONPATH=. ./venv/bin/python eval/test_live_notice.py
Covers the 2026-11-23 review findings: the notice is decided before the page budget cuts the list, each
short-pass reason gets its own wording, SearXNG is blamed only when every call failed, partly blocked
results expire early, and two processes sharing the cache file do not overwrite each other."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import live

tmp = tempfile.mkdtemp(prefix="kbcache-")
live._CACHE_DIR = tmp; live._SEARX_CACHE.clear(); live._DIRECT_CACHE.clear()
live._time.sleep = lambda s: None
live._web_query = lambda q: q
fails = 0


def ok(name, cond, detail=""):
    global fails
    fails += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))


def res(n, dom="example.org"):
    return [{"url": f"https://{dom}/p{i}", "title": f"t{i}", "content": f"snippet {i}", "score": 1.0} for i in range(n)]


def run(q, searx, fetch=lambda u: "page body " + u, direct=lambda q, engines_empty: [], n=3):
    live._searx_ex = searx; live._fetch = fetch; live._direct_sources = direct
    info = {}
    out = live.search_and_fetch(q, False, n, None, info)
    return out, info


three_direct = lambda q, engines_empty: [{"url": f"https://nvd.nist.gov/d{i}", "title": "d", "text": "direct"} for i in range(3)]
out, i = run("covered cve question", lambda q: (res(8), []), direct=three_direct, n=3)
ok("CVE pages no longer take the whole budget: 3 direct + 2 engine pages shown, only 2 fetched, no notice", i["notice"] == "" and i["engine_read"] == 2 and i["engine_pages"] == 2 and i["direct_pages"] == 3 and len(out) == 5 and [h["url"] for h in out[:3]] == [f"https://nvd.nist.gov/d{k}" for k in range(3)], i)
fetched = []
out, i = run("covered cve question", lambda q: (res(20), []), fetch=lambda u: fetched.append(u) or "body", direct=three_direct, n=12)
ok("a big pass keeps its size: 3 direct + 9 engine pages, 9 fetched", len(out) == 12 and i["engine_pages"] == 9 and len(fetched) == 9, (len(out), i, len(fetched)))
out, i = run("x", lambda q: (res(8), []), fetch=lambda u: None)
ok("every page failed to open, summaries used -> the page is told", "could be opened" in i["notice"] and "summaries only (3)" in i["notice"] and i["engine_full"] == 0 and len(out) == 3 and all(h["summary_only"] for h in out), i)
out, i = run("x", lambda q: (res(8), []), fetch=lambda u: None, direct=three_direct)
ok("summaries only + NVD/GitHub -> both named, direct pages not marked as summaries", "summaries only (2) and 3 NVD/GitHub pages" in i["notice"] and not any(h["summary_only"] for h in out[:3]), i)
out, i = run("x", lambda q: (res(8), []), fetch=lambda u: None if u.endswith("p0") else "body")
ok("one page failed, the others opened -> no notice", i["notice"] == "" and i["engine_full"] == 2 and sum(h["summary_only"] for h in out) == 1, i)
term_calls = []
def term_direct(q, engines_empty):
    term_calls.append(engines_empty); return [{"url": "https://github.com/a/b", "title": "g", "text": "readme"}] if engines_empty else []
out, i = run("x", lambda q: ([], ["duckduckgo: CAPTCHA"]), direct=term_direct)
ok("engines empty, no CVE -> GitHub by key terms is still asked", term_calls == [False, True] and len(out) == 1 and "NVD/GitHub only (1 page)" in i["notice"], (term_calls, i))
out, i = run("x", lambda q: (res(8), []))
ok("normal pass -> no notice", i["notice"] == "" and len(out) == 3, i)
out, i = run("x", lambda q: ([], ["duckduckgo: CAPTCHA", "brave: too many requests"]))
ok("all engines blocked -> rate-limited, names the engines, offers a retry", "rate-limited right now (brave, duckduckgo)" in i["notice"] and "Try again" in i["notice"], i)
out, i = run("x", lambda q: ([], ["duckduckgo: CAPTCHA"]), direct=three_direct)
ok("blocked but NVD/GitHub answered -> says so", "rate-limited" in i["notice"] and "NVD/GitHub only (3 pages)" in i["notice"], i)
out, i = run("x", lambda q: ([], []))
ok("no results and nothing blocked -> 'found nothing', no retry advice, no 'rate-limited'", "found nothing" in i["notice"] and "rate-limited" not in i["notice"] and "Try again" not in i["notice"], i)
out, i = run("x", lambda q: (res(4, "youtube.com"), []))
ok("only filtered sites -> says filtered, not 'could not be read'", "filtered out" in i["notice"] and "could not be read" not in i["notice"], i)
out, i = run("x", lambda q: ([{"url": "https://example.org/a", "title": "t", "score": 1.0}], []), fetch=lambda u: None)
ok("pages found but unreadable -> 'could not be read'", "none of the pages could be read" in i["notice"], i)
calls = []
def mixed(q):
    calls.append(q)
    return ([], ["searxng: ReadTimeout"]) if len(calls) == 1 else ([], ["duckduckgo: CAPTCHA"])
out, i = run("alpha beta gamma", mixed)
ok("one failed SearXNG call among blocked engines -> engines blamed, not the local service", "rate-limited" in i["notice"] and "SearXNG" not in i["notice"], i)
out, i = run("x", lambda q: ([], ["searxng: ConnectError"]))
ok("every call failed -> the local service is named", "SearXNG) is not answering" in i["notice"], i)
seen = []
run("445/tcp open", lambda q: (seen.append(q) or ([], [])))
ok("the retry never sends an empty query", all(s.strip() for s in seen), seen)

# search API (optional key): parsed into the same shape, SearXNG is the fallback, a failing key is reported
import importlib as _il
api = _il.reload(live); api._CACHE_DIR = tmp; api._SEARX_CACHE.clear(); api._time.sleep = lambda s: None
class _Resp:
    def __init__(s, d, code=200): s.d = d; s.status_code = code
    def raise_for_status(s):
        if s.status_code >= 400: raise api.httpx.HTTPStatusError("x", request=None, response=s)
    def json(s): return s.d
sent = []
def _get(url, **k):
    sent.append((url, k))
    if "brave.com" in url:
        return _Resp({"web": {"results": [{"url": "https://a.example/1", "title": "A", "description": "<strong>desc</strong> one &amp; two"}, {"url": "https://b.example/2", "title": "B", "description": "two"}]}})
    return _Resp({"results": res(3), "unresponsive_engines": []})
def _post(url, **k):
    sent.append((url, k)); return _Resp({"results": [{"url": "https://t.example/1", "title": "T", "content": "tav", "score": 0.9}]})
api.httpx.get = _get; api.httpx.post = _post
for v in ("BRAVE_API_KEY", "BRAVE_SEARCH_API_KEY", "TAVILY_API_KEY"): os.environ.pop(v, None)
r0, b0 = api._searx_ex("no key query")
ok("no key: only SearXNG is asked", all("brave.com" not in u and "tavily" not in u for u, _ in sent) and len(r0) == 3, [u for u, _ in sent])
os.environ["BRAVE_API_KEY"] = "test-key"; sent.clear()
r1, b1 = api._searx_ex("brave query")
ok("Brave key: API asked first with the key in the header, results in the usual shape, tags stripped", len(sent) == 1 and sent[0][1]["headers"]["X-Subscription-Token"] == "test-key" and r1[0] == {"url": "https://a.example/1", "title": "A", "content": "desc one & two", "score": 1.0, "engines": ["brave api"]} and b1 == [], (sent, r1))
ok("Brave key: SearXNG was not asked when the API answered", all("127.0.0.1" not in u for u, _ in sent))
sent.clear(); api._searx_ex("brave query"); ok("API results are cached (second ask sends nothing)", sent == [], sent)
api.httpx.get = lambda url, **k: (_Resp({}, 401) if "brave.com" in url else _Resp({"results": res(3), "unresponsive_engines": []}))
r2, b2 = api._searx_ex("rejected key query")
ok("rejected key: falls back to SearXNG and reports why", len(r2) == 3 and b2 == ["brave api: key rejected"], (len(r2), b2))
hits = []
api.httpx.get = lambda url, **k: (hits.append(url) or (_Resp({}, 401) if "brave.com" in url else _Resp({"results": res(3), "unresponsive_engines": []})))
r2b, b2b = api._searx_ex("second query while the key is rejected")
ok("rejected key: the API is NOT asked again for a while, the reason is still reported", not any("brave.com" in u for u in hits) and b2b == ["brave api: key rejected"] and len(r2b) == 3, (hits, b2b))
api._web_query = lambda q: q; api._fetch = lambda u: "body"; api._direct_sources = lambda q, engines_empty: []
i2 = {}; api.search_and_fetch("another rejected key query", False, 3, None, i2)
ok("rejected key: the page is told the free engines were used", "search API did not answer (brave api: key rejected)" in i2["notice"] and i2["search_api"] == "brave", i2)
del os.environ["BRAVE_API_KEY"]; os.environ["TAVILY_API_KEY"] = "tvly-test"; sent.clear(); api.httpx.get = _get; api._API_DOWN[0] = 0.0
r3, b3 = api._searx_ex("tavily query")
ok("Tavily key: POST with a bearer token, score kept", len(sent) == 1 and "tavily" in sent[0][0] and sent[0][1]["headers"]["Authorization"] == "Bearer tvly-test" and r3[0]["score"] == 0.9 and r3[0]["engines"] == ["tavily api"], (sent, r3))
seenq = []
api._searx_ex = lambda q: (seenq.append(q) or (res(2), []))
api.search_and_fetch("how to configure the thing error fix", True, 3, None, {})
ok("with a key at most api_max_queries variants are sent per question", len(seenq) <= int(api.L.get("api_max_queries", 2)), seenq)
del os.environ["TAVILY_API_KEY"]

# caching: real _searx_ex against a stubbed httpx
import importlib
real = importlib.reload(live); real._CACHE_DIR = tmp; real._SEARX_CACHE.clear()
class R:
    def __init__(s, d): s.d = d
    def raise_for_status(s): pass
    def json(s): return s.d
real.httpx.get = lambda *a, **k: R({"results": res(2), "unresponsive_engines": [["brave", "Suspended: too many requests"]]})
r1, b1 = real._searx_ex("partial query")
age = time.time() - real._SEARX_CACHE["partial query"][0]
ok("partly blocked results are cached to expire after about an hour", b1 == ["brave: too many requests"] and abs(age - (real._SEARX_TTL - real._SEARX_PARTIAL_TTL)) < 5, age)
real.httpx.get = lambda *a, **k: R({"results": res(2), "unresponsive_engines": []})
real._searx_ex("healthy query")
ok("healthy results get the full lifetime", time.time() - real._SEARX_CACHE["healthy query"][0] < 5)
# another process wrote an entry meanwhile: our next save must keep it
disk = json.load(open(os.path.join(tmp, "searx.json")))
disk["from other process"] = [time.time(), res(1)]
json.dump(disk, open(os.path.join(tmp, "searx.json"), "w"))
real._searx_ex("third query")
disk = json.load(open(os.path.join(tmp, "searx.json")))
ok("a save keeps entries another process wrote", {"from other process", "partial query", "healthy query", "third query"} <= set(disk), list(disk))
ok("no temp file left behind", not [f for f in os.listdir(tmp) if f.endswith(".tmp")], os.listdir(tmp))
open(os.path.join(tmp, "searx.json"), "w").write("{ not json")
ok("a corrupt cache file loads as empty instead of raising", real._cache_load("searx.json", 3600) == {})
print(f"\n{'ALL PASS' if not fails else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
