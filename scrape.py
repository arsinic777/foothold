"""Scrape HTML doc-sites that can't be git-cloned, into the SAME index (cited to the real page).
  python scrape.py --list
  python scrape.py --source ropemporium           # scrape + index one site
  python scrape.py --source 0xffsec --limit 40
  python scrape.py --all
Each page -> canonical URL (read from <link rel=canonical>/og:url) + per-heading anchor.
Anchor style per site: hyphen (Jekyll/Hugo/kramdown), underscore (DokuWiki), none (unpredictable ids).
"""
import argparse
import datetime
import hashlib
import re
import time

import httpx
from bs4 import BeautifulSoup
from markdownify import markdownify

import chunker
import indexdb

UA = "Mozilla/5.0 (compatible; foothold-indexer/1.0)"
TODAY = datetime.date.today().isoformat()


BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"


def _get(url, timeout=25, ua=None):
    return httpx.get(url, timeout=timeout, headers={"User-Agent": ua or UA}, follow_redirects=True)


def _sha(*p):
    return hashlib.sha1("|".join(map(str, p)).encode("utf-8", "replace")).hexdigest()[:16]


def slug_underscore(t):
    t = re.sub(r"`", "", t or "").strip().lower()
    t = re.sub(r"[^\w\s-]", "", t)
    return re.sub(r"[\s-]+", "_", t).strip("_")


# ---------------- generic HTML -> records ----------------
def _canonical(soup, fallback):
    l = soup.find("link", rel="canonical")
    if l and l.get("href"):
        return l["href"]
    og = soup.find("meta", attrs={"property": "og:url"})
    if og and og.get("content"):
        return og["content"]
    return fallback


def _main(soup):
    for sel in [("article", {}), ("main", {}), (None, {"id": "content"}),
                (None, {"class": "md-content"}), (None, {"role": "main"})]:
        node = soup.find(sel[0], **({"attrs": sel[1]} if sel[1] else {})) if sel[0] else soup.find(attrs=sel[1])
        if node:
            return node
    return soup.body or soup


def html_to_records(html, page_url, display, anchor_style, tier, record_kind="webdoc"):
    soup = BeautifulSoup(html, "lxml")
    canon = _canonical(soup, page_url)
    for junk in soup(["script", "style", "nav", "footer", "header"]):
        junk.decompose()
    main = _main(soup)
    ptitle = (soup.title.get_text().strip() if soup.title else "") or display
    md = markdownify(str(main), heading_style="ATX", strip=["img"])
    return _md_to_records(md, canon, page_url, display, ptitle, anchor_style, tier, record_kind)


def _md_to_records(md, cite_url, page_url, display, ptitle, anchor_style, tier, record_kind="webdoc"):
    recs = []
    for i, ch in enumerate(chunker.chunk_markdown(md, display, ptitle)):
        if anchor_style == "none":
            anchor = None
        elif anchor_style == "underscore":
            anchor = slug_underscore(ch.get("title") or "") or None
        else:
            anchor = ch.get("anchor") or None
        url = cite_url + (("#" + anchor) if anchor else "")
        recs.append({
            "id": _sha(display, page_url, anchor, i),
            "source": display, "title": (ch.get("title") or ptitle)[:300],
            "heading_path": ch.get("heading_path") or display, "text": ch["text"],
            "url": url, "local_path": page_url, "anchor": anchor or "",
            "repo_date": TODAY, "tier": tier, "maintained": True, "private": False,
            "kind": record_kind, "hash": _sha(ch["text"]),
        })
    return recs


# ---------------- per-source enumerators ----------------
def enum_sitemap(url, keep=None):
    r = _get(url)
    r.raise_for_status()
    locs = re.findall(r"<loc>\s*(.*?)\s*</loc>", r.text)
    return [u for u in locs if (keep is None or keep(u))]


def enum_0xffsec():
    r = _get("https://0xffsec.com/handbook/")
    hrefs = re.findall(r'href=[\'"]?([^\'" >]*?/handbook/[^\'" >#]*)', r.text)  # absolute OR relative
    pages, skip = set(), (".css", ".js", ".png", ".svg", ".xml", ".json", ".woff", ".woff2", ".ico")
    for h in hrefs:
        m = re.search(r"/handbook/(.*)$", h)
        if not m:
            continue
        path = m.group(1).strip("/")
        if not path or path.lower().endswith(skip):
            continue
        pages.add(f"https://0xffsec.com/handbook/{path}/")
    return sorted(pages)


def enum_ropemporium():
    base = "https://ropemporium.com/"
    ch = ["ret2win", "split", "callme", "write4", "badchars", "fluff", "pivot", "ret2csu"]
    return [base, base + "guide.html"] + [f"{base}challenge/{c}.html" for c in ch]


def enum_nmap():
    # man-*.html = reference-guide sections; nse*.html = the NSE (scripting engine) docs
    urls = ["https://nmap.org/book/man.html", "https://nmap.org/book/nse.html"]
    try:
        r = _get("https://nmap.org/book/toc.html")
        urls += ["https://nmap.org/book/" + m
                 for m in re.findall(r'href="((?:man|nse)-?[^"#]*\.html)"', r.text)]
    except Exception:
        pass
    # dedupe, preserve order
    seen, out = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u); out.append(u)
    return out


def enum_aircrack():
    r = _get("https://www.aircrack-ng.org/doku.php?id=sitemap")
    ids = set(re.findall(r"doku\.php\?id=([a-z0-9_-]+)", r.text))
    ids = {i for i in ids if i not in ("sitemap", "start")}
    return [f"https://www.aircrack-ng.org/doku.php?id={i}" for i in sorted(ids)]


def enum_ir0nstone():
    # GitBook, server-rendered -> enumerate via sitemap
    for sm in ("https://ir0nstone.gitbook.io/notes/sitemap-pages.xml",
               "https://ir0nstone.gitbook.io/notes/sitemap.xml"):
        try:
            locs = re.findall(r"<loc>\s*(.*?)\s*</loc>", _get(sm).text)
            if locs:
                return [u for u in locs if "ir0nstone" in u]
        except Exception:
            pass
    return []


def enum_msfu():
    base = "https://www.offsec.com"
    r = _get(base + "/metasploit-unleashed/")
    hrefs = re.findall(r'href=[\'"](?:https://www\.offsec\.com)?(/metasploit-unleashed/[^\'"#?]*)', r.text)
    pages = {base + h.rstrip("/") + "/" for h in hrefs if "donate" not in h}
    return sorted(pages)


def enum_burp():
    r = _get("https://portswigger.net/burp/documentation/contents", ua=BROWSER_UA)
    hrefs = re.findall(r'href=[\'"](?:https://portswigger\.net)?(/burp/documentation/[^\'"#?]+)', r.text)
    # scope to the Suite-desktop tool usage; skip /dast (Enterprise)
    keep = [h for h in hrefs if "/burp/documentation/dast" not in h]
    return sorted({"https://portswigger.net" + h.rstrip("/") for h in keep})


def enum_hashcat_wiki():
    r = _get("https://hashcat.net/wiki/")
    ids = set(re.findall(r"doku\.php\?id=([a-z0-9_:+-]+)", r.text))
    ids = {i for i in ids if i not in ("start", "sitemap")}
    return [f"https://hashcat.net/wiki/doku.php?id={i}" for i in sorted(ids)]


def enum_pwntools():
    base = "https://docs.pwntools.com/en/stable/"
    mods = ["tubes", "tubes/ssh", "asm", "shellcraft", "elf", "elf/corefile", "rop/rop", "rop/srop",
            "gdb", "util/packing", "util/cyclic", "util/fiddling", "context", "fmtstr"]
    return [base + m + ".html" for m in mods]


def enum_gdb():
    base = "https://sourceware.org/gdb/current/onlinedocs/gdb/"
    r = _get(base)
    hrefs = re.findall(r'href=[\'"]([A-Za-z0-9_.-]+\.html)[\'"]', r.text)
    return sorted({base + h for h in set(hrefs) if not h.lower().startswith("index")})


def enum_wireshark():
    base = "https://www.wireshark.org/docs/wsug_html_chunked/"
    r = _get(base)
    hrefs = re.findall(r'href=[\'"](Ch[A-Za-z0-9_]+\.html)[\'"]', r.text)
    return sorted({base + h for h in set(hrefs)})


# name -> {enum, anchor, tier, display, [md_only]}
SCRAPE_SOURCES = {
    "0xffsec":     {"enum": enum_0xffsec, "anchor": "hyphen", "tier": 1, "display": "0xffsec"},
    "highon":      {"enum": lambda: enum_sitemap("https://highon.coffee/sitemap.xml", lambda u: "/blog/" in u),
                    "anchor": "hyphen", "tier": 2, "display": "HighOn.Coffee"},
    "0xdf":        {"enum": lambda: enum_sitemap("https://0xdf.gitlab.io/sitemap.xml", lambda u: "/cheatsheets/" in u),
                    "anchor": "hyphen", "tier": 2, "display": "0xdf"},
    "nmap":        {"enum": enum_nmap, "anchor": "none", "tier": 2, "display": "Nmap docs", "delay": 0.8},
    "ropemporium": {"enum": enum_ropemporium, "anchor": "none", "tier": 3, "display": "ROP Emporium"},
    "aircrack":    {"enum": enum_aircrack, "anchor": "underscore", "tier": 3, "display": "Aircrack-ng"},
    "ir0nstone":   {"enum": enum_ir0nstone, "anchor": "hyphen", "tier": 3, "display": "ir0nstone",
                    "record_kind": "tooldoc", "delay": 0.3},
    "msfu":        {"enum": enum_msfu, "anchor": "hyphen", "tier": 2, "display": "Metasploit Unleashed",
                    "record_kind": "tooldoc", "delay": 0.5},
    "burp":        {"enum": enum_burp, "anchor": "hyphen", "tier": 2, "display": "Burp Suite docs",
                    "record_kind": "tooldoc", "user_agent": BROWSER_UA, "delay": 0.3},
    "hashcat_wiki": {"enum": enum_hashcat_wiki, "anchor": "underscore", "tier": 2, "display": "hashcat wiki",
                     "record_kind": "tooldoc", "delay": 0.3},
    "pwntools":    {"enum": enum_pwntools, "anchor": "hyphen", "tier": 3, "display": "pwntools",
                    "record_kind": "tooldoc", "delay": 0.3},
    "gdb":         {"enum": enum_gdb, "anchor": "hyphen", "tier": 3, "display": "GDB manual",
                    "record_kind": "tooldoc", "delay": 0.3},
    "wireshark":   {"enum": enum_wireshark, "anchor": "hyphen", "tier": 3, "display": "Wireshark docs",
                    "record_kind": "tooldoc", "delay": 0.3},
    # hashcat example hashes: authoritative GitHub-raw markdown, cited to the wiki page
    "hashcat":     {"md_url": "https://raw.githubusercontent.com/hashcat/hashcat/master/docs/hashcat-example-hashes.md",
                    "cite_url": "https://hashcat.net/wiki/doku.php?id=example_hashes",
                    "anchor": "underscore", "tier": 2, "display": "hashcat"},
    # DOWN / MOVED (verified 2026-11-19) — left here so they're one flip away once reachable:
    # "ctf101":    nginx 500 outage; "sushant747": GitBook dead (401) -> Wayback-only.
}


def scrape_source(name, limit=None):
    cfg = SCRAPE_SOURCES.get(name)
    if not cfg:
        print(f"Unknown source '{name}'. --list to see options.")
        return
    display = cfg["display"]
    rkind = cfg.get("record_kind", "webdoc")
    records = []

    ua = cfg.get("user_agent")
    if cfg.get("md_url"):  # already-markdown source (hashcat)
        r = _get(cfg["md_url"], ua=ua)
        r.raise_for_status()
        records = _md_to_records(r.text, cfg["cite_url"], cfg["md_url"], display, display,
                                 cfg["anchor"], cfg["tier"], rkind)
    else:
        try:
            pages = cfg["enum"]()
        except Exception as e:
            print(f"[{name}] enumeration failed: {e}")
            return
        if limit:
            pages = pages[:limit]
        print(f"[{name}] {len(pages)} pages to fetch")
        delay = cfg.get("delay", 0)
        for j, u in enumerate(pages, 1):
            if delay and j > 1:
                time.sleep(delay)
            try:
                r = _get(u, ua=ua)
                if r.status_code != 200 or not r.text:
                    print(f"  [{r.status_code}] {u}")
                    continue
                recs = html_to_records(r.text, u, display, cfg["anchor"], cfg["tier"], rkind)
                records.extend(recs)
                print(f"  ({j}/{len(pages)}) {u} -> {len(recs)} chunks", flush=True)
            except Exception as e:
                print(f"  ERR {u}: {e}")

    if not records:
        print(f"[{name}] no records produced.")
        return
    print(f"[{name}] embedding + indexing {len(records)} chunks ...")
    total = indexdb.upsert_source(records, display)
    print(f"[{name}] done. index now has {total} chunks.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    if args.list or (not args.source and not args.all):
        print("Scrapeable web doc-sites:")
        for k, v in SCRAPE_SOURCES.items():
            print(f"  {k:14} tier {v['tier']}  ({v['display']})")
        print("\n  (down/moved, auto-skipped: ctf101 [outage], sushant747 [GitBook dead -> Wayback])")
        return
    if args.all:
        for k in SCRAPE_SOURCES:
            scrape_source(k, args.limit)
    else:
        scrape_source(args.source, args.limit)


if __name__ == "__main__":
    main()
