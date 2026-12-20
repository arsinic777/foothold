"""Foothold server. Two modes over ONE index, plus a live web tier.
  GET /                -> the search UI
  GET /api/status      -> index + key status
  GET /api/k?q=        -> keyword (BM25) hits as JSON. Offline. No AI, no network.
  GET /api/ai?q=&model=-> SSE: hits first, then a streamed, cited AI Overview.
  GET /api/web?q=      -> SSE: live overview over the web (SearXNG), cited.
Run: python app.py  (then open http://127.0.0.1:8080)"""
import asyncio
import json

import uvicorn
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse
from starlette.concurrency import run_in_threadpool

from foothold_config import CFG, ROOT, path, TABLE_NAME
import retrieve
import generate

app = FastAPI(title="Foothold")
STATIC = ROOT / "static"
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")

PREVIEW = 320


def resolve_model(m):
    if m in (None, "", "default", "haiku"):
        return CFG["generation"]["default_model"]
    if m in ("escalate", "sonnet"):
        return CFG["generation"]["escalate_model"]
    return m


def slim(hits):
    out = []
    for h in hits:
        t = h.get("text") or ""
        out.append({
            "source": h.get("source"),
            "title": h.get("title"),
            "heading_path": h.get("heading_path"),
            "url": h.get("url"),
            "repo_date": h.get("repo_date"),
            "maintained": h.get("maintained", True),
            "tier": h.get("tier"),
            "score": h.get("score"),
            "origin": h.get("origin", "corpus"),   # corpus | tool | web — for the source-card tag
            "bi": h.get("bi"),                     # index of this source in the model's input == citation.index
            "preview": t[:PREVIEW] + ("…" if len(t) > PREVIEW else ""),
        })
    return out


def _tag(hits, origin):
    for h in hits:
        h["origin"] = origin
    return hits


async def _pump(sync_gen):
    """Pull items from a blocking generator without stalling the event loop."""
    it = iter(sync_gen)
    sentinel = object()
    while True:
        item = await run_in_threadpool(next, it, sentinel)
        if item is sentinel:
            break
        yield item


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text()


@app.get("/api/status")
async def status():
    info = {"key": generate.has_key(),
            "default_model": CFG["generation"]["default_model"],
            "escalate_model": CFG["generation"]["escalate_model"],
            "live_enabled": CFG["live"].get("enabled", False),
            "search_api": __import__("live")._api_provider()[0],     # "brave" / "tavily" when a key is in .env, else null (free engines only)
            "indexed": False, "chunks": 0, "sources": []}
    import indexdb
    meta = indexdb.read_meta()
    if meta.get("total"):
        info["chunks"] = meta["total"]
        info["sources"] = sorted(meta.get("sources", {}).keys())
        info["indexed"] = True
        info["updated"] = meta.get("updated")
    else:
        try:
            info["chunks"] = retrieve.table().count_rows()
            info["indexed"] = info["chunks"] > 0
        except Exception:
            pass
    return JSONResponse(info)


@app.get("/api/k")
async def api_k(q: str = Query(...), k: int = Query(None)):
    hits = await run_in_threadpool(retrieve.keyword, q, k)
    return JSONResponse({"mode": "keyword", "q": q, "hits": slim(hits)})


@app.get("/api/ai")
async def api_ai(q: str = Query(...), model: str = Query("default"), k: int = Query(None),
                 corpus: bool = Query(True), tools: bool = Query(False), web: bool = Query(False),
                 deep: bool = Query(False), notes: bool = Query(True), explain: bool = Query(False),
                 situation: bool = Query(False),
                 t_ip: str = Query(""), t_me: str = Query(""), t_dom: str = Query(""), t_user: str = Query(""),
                 t_pw: bool = Query(False), t_hash: bool = Query(False)):
    """Composable overview: any mix of ✦ Corpus + 🛠 Tools + 🌐 Web, one answer.
    deep=1 selects the max-accuracy reranker profile (the 🎯 Deep switch / validator auto-escalate)."""
    resolved = resolve_model(model)
    # "My target" panel on the page. The password and the hash stay in the browser: only the fact that the
    # reader holds one arrives here (t_pw / t_hash). Used for writing the answer only: never for retrieval,
    # never sent to a search engine.
    target = generate.clean_target({"ip": t_ip, "me": t_me, "domain": t_dom, "user": t_user,
                                    "password": t_pw, "hash": t_hash})

    async def events():
        # Everything, retrieval included, runs INSIDE the stream so the page hears from the server at
        # once (a `status` event) instead of staring at a silent connection until retrieval is done.
        yield {"event": "status", "data": json.dumps({"stage": "searching",
               "detail": "corpus + your notes" + (" + tools" if tools else "")})}
        try:
            jobs = {}
            if corpus:
                jobs["hits"] = run_in_threadpool(retrieve.hybrid, q, k, False, deep)
            if tools:
                jobs["thits"] = run_in_threadpool(retrieve.tool_hits, q, None, deep)
            if notes:
                jobs["nhits"] = run_in_threadpool(retrieve.note_hits, q, None, deep)   # the user's own vault notes
            done = dict(zip(jobs.keys(), await asyncio.gather(*jobs.values()))) if jobs else {}
        except Exception as e:
            yield {"event": "error", "data": json.dumps({"message": f"retrieval failed: {type(e).__name__}: {e}"})}
            yield {"event": "done", "data": json.dumps({"type": "done", "usage": None, "stop_reason": "error", "truncated": False})}
            return
        hits = done.get("hits", [])
        thits = done.get("thits", [])
        nhits = done.get("nhits", [])
        own_notes = [h for h in nhits if h.get("note_kind") != "course"]
        course_notes = [h for h in nhits if h.get("note_kind") == "course"]
        # Weld same-page warnings onto any command chunk that lost its caveat to chunking (post-rerank,
        # appended as context — never fed back into ranking). Failure here must not break the answer.
        cav = []
        if hits or thits:
            try:
                cav = await run_in_threadpool(retrieve.caveat_siblings, list(hits) + list(thits))
            except Exception:
                cav = []
        # Live web tier. Fire when the user checked 🌐 Web, OR auto-fire a DEEP pass when the corpus is
        # thin (and web wasn't already requested) so the web tier carries the answer. Deep (more angles/
        # pages/longer reads) is SCOPED: a normal web query stays fast; only the auto-trigger or an
        # explicit Deep flip goes deep. corpus_weak is one cheap vector probe; web failure never breaks
        # the corpus answer.
        whits = []
        auto_web = False
        web_notice = ""      # set when the web pass came back short (engines rate-limited), shown on the page
        # (skipped for a question ABOUT one of the user's boxes — 'how did I root <box>' is personal, and
        # a web search for it only returns junk. Merely having relevant notes does NOT skip it: a how-to
        # the corpus can't answer still deserves the web pass.)
        about_box = any(h.get("box_named") for h in own_notes)
        strength = "medium"
        if corpus and (web or (CFG["live"].get("enabled") and (CFG["live"].get("auto_deep", {}) or {}).get("enabled"))):
            try:
                strength = await run_in_threadpool(retrieve.corpus_strength, q, hits)
            except Exception:
                strength = "medium"
        if (not web) and corpus and (not about_box) and CFG["live"].get("enabled") and (CFG["live"].get("auto_deep", {}) or {}).get("enabled"):
            auto_web = strength == "weak"
        if web or auto_web:
            # Size the web pass to what the corpus is missing: a strong corpus answer gets a few pages
            # as a top-up (more only adds noise), a thin one gets the full deep pass.
            ad = CFG["live"].get("adaptive", {}) or {}
            if not corpus:
                strength = "weak"                       # web-only question: nothing local to lean on
            pages = {"strong": int(ad.get("strong_pages", 3)), "medium": int(ad.get("medium_pages", 6)),
                     "weak": int(ad.get("weak_pages", 12))}[strength]
            webdeep = bool(strength == "weak" or deep)  # deep = more query angles + longer page reads
            note = {"strong": "your corpus covers this well, adding a few web pages",
                    "medium": "adding web pages", "weak": "your corpus is thin here, reading more of the web"}[strength]
            yield {"event": "status", "data": json.dumps({"stage": "web", "detail": f"{note} (up to {pages})"})}
            try:
                import live
                from urllib.parse import urlparse
                winfo = {}
                raw = await run_in_threadpool(live.search_and_fetch, q, webdeep, pages, None, winfo)
                web_notice = winfo.get("notice", "")
                for h in raw:
                    dom = urlparse(h["url"]).netloc.replace("www.", "")
                    whits.append({"url": h["url"], "title": h["title"], "heading_path": h["title"],
                                  "text": h["text"], "private": False, "source": dom})
            except Exception as e:
                whits = []  # graceful: web failure doesn't break the corpus answer
                web_notice = f"The web search failed ({type(e).__name__}), so no web pages were added to this answer."

        # number every source the way the model will see it, so a citation finds its card
        generate.assign_block_index(hits, tool_hits=thits, web_hits=whits, caveat_hits=cav, note_hits=nhits)
        cards = (slim(_tag(own_notes, "notes")) + slim(_tag(course_notes, "course")) + slim(_tag(hits, "corpus")) + slim(_tag(thits, "tool"))
                 + slim(_tag(whits, "web")) + slim(_tag(cav, "caveat")))
        yield {"event": "hits", "data": json.dumps({"hits": cards, "model": resolved, "auto_web": auto_web,
                                                "web_notice": web_notice})}
        yield {"event": "status", "data": json.dumps({"stage": "writing", "detail": ""})}
        async for ev in _pump(generate.stream_overview(q, hits, tool_hits=thits, web_hits=whits,
                                                       caveat_hits=cav, model=resolved, note_hits=nhits, explain=explain,
                                                       target=None if about_box else target,   # a question about one of the reader's own boxes is about the past, not the current target
                                                       situation=situation or (generate.is_situation(q) and not about_box))):   # switch forces it; else automatic
            yield {"event": ev["type"], "data": json.dumps(ev)}

    return EventSourceResponse(events())


@app.get("/api/web")
async def api_web(q: str = Query(...), model: str = Query("default")):
    import live
    resolved = resolve_model(model)

    async def events():
        try:
            hits = await run_in_threadpool(live.search_and_fetch, q, True)  # dedicated Web mode => deep
        except Exception as e:
            yield {"event": "error", "data": json.dumps({"message": f"live search failed: {e}"})}
            return
        yield {"event": "hits", "data": json.dumps({"hits": hits, "model": resolved})}
        srblocks = [{"source": h["url"], "title": h["title"], "text": h["text"]} for h in hits]
        gen_hits = [{"url": h["url"], "title": h["title"], "heading_path": h["title"],
                     "text": h["text"], "private": False} for h in hits]
        async for ev in _pump(generate.stream_overview(q, gen_hits, model=resolved)):
            yield {"event": ev["type"], "data": json.dumps(ev)}

    return EventSourceResponse(events())


# ---- keep the user's own notes fresh: re-index the vault source whenever a note changes ----
def _notes_files(src):
    """{abs path: "mtime:size"} for every indexed .md file of the vault source — the change probe."""
    import os
    out = {}
    skip = set(src.extra.get("exclude_dirs") or [])
    for top in src.extra.get("include_top") or [""]:
        for dp, dn, fns in os.walk(os.path.join(str(src.local_path), top)):
            dn[:] = [d for d in dn if d not in skip and not d.startswith((".", "_"))]
            for fn in fns:
                if fn.endswith(".md") and not fn.startswith("_"):
                    p = os.path.join(dp, fn)
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    out[p] = f"{int(st.st_mtime)}:{st.st_size}"
    return out


def _notes_watch(every=120):
    """Re-index only the notes that changed (new/edited/deleted). First run does the whole vault."""
    import time
    import indexdb
    import ingest
    import sources
    src = next((s for s in sources.SOURCES if s.name == sources.NOTES_SOURCE), None)
    if src is None:
        return
    state = path("index_dir").parent / "notes.files.json"
    while True:
        try:
            if src.exists():
                now = _notes_files(src)
                try:
                    old = json.loads(state.read_text()) if state.exists() else None
                except Exception:
                    old = None
                indexed = src.name in (indexdb.read_meta().get("sources") or {})
                if old is None or not indexed:
                    recs = list(ingest.iter_records(src))
                    if recs:
                        indexdb.upsert_source(recs, src.name)
                        retrieve.reopen()
                        state.write_text(json.dumps(now))
                        print(f"[notes] indexed {src.name}: {len(recs)} chunks from {len(now)} notes", flush=True)
                elif now != old:
                    changed = {p for p, sig in now.items() if old.get(p) != sig}
                    gone = set(old) - set(now)
                    recs = [r for r in ingest.iter_records(src) if r["local_path"] in changed]
                    indexdb.upsert_files(recs, src.name, sorted(changed | gone))
                    retrieve.reopen()
                    state.write_text(json.dumps(now))
                    print(f"[notes] re-indexed {len(changed)} changed + {len(gone)} removed notes "
                          f"({len(recs)} chunks)", flush=True)
        except Exception as e:
            print(f"[notes] refresh failed: {type(e).__name__}: {e}", flush=True)
        time.sleep(every)


@app.on_event("startup")
def _start_notes_watch():
    import threading
    threading.Thread(target=_notes_watch, daemon=True, name="notes-watch").start()


@app.on_event("startup")
def _start_warmup():
    """Load the embedder and the reranker in the background at start-up, so the first search of the
    day is as fast as the rest instead of paying ~10-30s of model loading."""
    import threading

    def _warm():
        try:
            import embed
            import rerank
            embed.dim()
            rerank.warm()
            retrieve.table()
        except Exception as e:
            print(f"[warmup] skipped: {type(e).__name__}: {e}", flush=True)
    threading.Thread(target=_warm, daemon=True, name="warmup").start()


if __name__ == "__main__":
    uvicorn.run(app, host=CFG["server"]["host"], port=CFG["server"]["port"], log_level="info")
