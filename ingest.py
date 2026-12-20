"""Build the LanceDB index from the corpus.
  python ingest.py                      # all enabled sources
  python ingest.py --sources HackTricks,GTFOBins
  python ingest.py --sample /path/dir   # test chunking on a folder of .md
  python ingest.py --limit 50           # cap files per source (quick smoke test)
Stamps each chunk with its repo's real last-commit date (repo_date) for per-citation freshness."""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import time

import lancedb
import yaml

from foothold_config import CFG, path, TABLE_NAME
import chunker
import embed
import urlmap
from sources import enabled_sources, Source

SKIP_DIRS = {"banners", "translations", ".git", ".github", "images", "theme", "assets",
             "_includes", "_layouts", "_site", "node_modules", "overrides", "scripts"}
SKIP_FILES = {"SUMMARY.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md",
              "DISCLAIMER.md", "CHANGELOG.md", "AGENTS.md", "TODO.md", "style_guide.md",
              "LICENSE.md", "LICENSE", "NOTICE.md"}


def _git(repo_root, *args):
    try:
        return subprocess.run(["git", "-C", str(repo_root), *args],
                              capture_output=True, text=True, timeout=15).stdout.strip()
    except Exception:
        return ""


def _gh(repo_root):
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", _git(repo_root, "remote", "get-url", "origin"))
    return m.group(1) if m else ""


def _remote_path(repo_root):
    m = re.search(r"(?:github|gitlab)\.com[:/](.+?)(?:\.git)?/?$", _git(repo_root, "remote", "get-url", "origin"))
    return m.group(1) if m else ""


def _branch(repo_root):
    return _git(repo_root, "rev-parse", "--abbrev-ref", "HEAD") or "master"


def _sha(*parts):
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8", "replace")).hexdigest()[:16]


def repo_date(repo_root):
    try:
        r = subprocess.run(["git", "-C", str(repo_root), "log", "-1", "--format=%cs"],
                           capture_output=True, text=True, timeout=15)
        d = r.stdout.strip()
        return d or "unknown"
    except Exception:
        return "unknown"


def _first_h1(text):
    m = re.search(r"^#\s+(.+)$", text, re.M)
    return m.group(1).strip() if m else None


def _humanize(stem):
    return re.sub(r"[-_]+", " ", stem).strip().title()


def _record(source, rd, local_path, chunk, idx, category=None):
    anchor = chunk.get("anchor") or ""
    um = source.url_mapper
    if um == "hacktricks":
        url = urlmap.hacktricks(local_path=local_path, src_root=source.src_root or source.local_path, anchor=anchor or None)
    elif um == "hacktricks_cloud":
        url = urlmap.hacktricks_cloud(local_path=local_path, src_root=source.src_root or source.local_path, anchor=anchor or None)
    elif um == "gtfobins":
        url = urlmap.gtfobins(name=os.path.basename(local_path), anchor=anchor or None)
    elif um == "gtfoargs":
        url = urlmap.gtfoargs(name=os.path.splitext(os.path.basename(local_path))[0], anchor=anchor or None)
    elif um == "hacking_the_cloud":
        url = urlmap.hacking_the_cloud(local_path=local_path, src_root=source.src_root or source.local_path, anchor=anchor or None)
    elif um == "kali_tools":
        url = urlmap.kali_tools(local_path=local_path, src_root=source.src_root or source.local_path, anchor=anchor or None)
    elif um == "github":
        rel = os.path.relpath(local_path, source.repo_root or source.local_path)
        url = urlmap.github(org_repo=source.extra.get("gh", ""),
                            branch=source.extra.get("branch", "master"), relpath=rel, anchor=anchor or None)
    elif um == "github_wiki":
        page = os.path.splitext(os.path.basename(local_path))[0]
        url = urlmap.github_wiki(org_repo=source.extra.get("gh", ""), page=page, anchor=anchor or None)
    elif um == "gitlab":
        rel = os.path.relpath(local_path, source.repo_root or source.local_path)
        url = urlmap.gitlab(org_repo=source.extra.get("gh", ""),
                            branch=source.extra.get("branch", "main"), relpath=rel, anchor=anchor or None)
    elif um == "obsidian":
        rel = os.path.relpath(local_path, source.local_path)
        url = urlmap.obsidian(vault=source.extra.get("vault") or os.path.basename(str(source.local_path)), relpath=rel)
    else:
        url = local_path
    return {
        "id": _sha(source.name, local_path, anchor, idx),
        "source": source.name,
        "title": (chunk.get("title") or source.name)[:300],
        "heading_path": chunk.get("heading_path") or source.name,
        "text": chunk["text"],
        "url": url,
        "local_path": local_path,
        "anchor": anchor,
        "repo_date": rd,
        "tier": int(source.tier),
        "maintained": bool(source.maintained),
        "private": bool(source.private),
        # stored category: overridable (e.g. "tooldoc") without changing the ingest walker (source.kind)
        "kind": source.extra.get("record_kind") or source.kind,
        "hash": _sha(chunk["text"]),
    }


def iter_records(source, limit=None):
    rd = repo_date(source.repo_root or source.local_path)
    if source.url_mapper == "github":
        source.extra.setdefault("gh", _gh(source.repo_root or source.local_path))
        source.extra.setdefault("branch", _branch(source.repo_root or source.local_path))
    elif source.url_mapper == "github_wiki":
        source.extra.setdefault("gh", _gh(source.repo_root or source.local_path).replace(".wiki", ""))
    elif source.url_mapper == "gitlab":
        source.extra.setdefault("gh", _remote_path(source.repo_root or source.local_path))
        source.extra.setdefault("branch", _branch(source.repo_root or source.local_path))
    root = str(source.local_path)
    n_files = 0

    if source.kind in ("mdbook", "mdrepo"):
        include_top = source.extra.get("include_top")   # whitelist of top-level subdirs to index
        exclude_dirs = set(source.extra.get("exclude_dirs") or [])
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and d not in exclude_dirs
                           and not d.startswith((".", "_"))]
            if include_top and os.path.relpath(dirpath, root) == ".":
                dirnames[:] = [d for d in dirnames if d in include_top]
                continue   # only descend into whitelisted top-level dirs; skip loose root files
            for fn in sorted(filenames):
                stem, ext = os.path.splitext(fn)
                if ext not in (".md", ".mdx") or fn in SKIP_FILES or fn.startswith("_"):
                    continue
                lp = os.path.join(dirpath, fn)
                try:
                    text = open(lp, encoding="utf-8", errors="replace").read()
                except Exception:
                    continue
                if ext == ".mdx":
                    text = chunker.clean_mdx(text)
                if source.extra.get("angle_placeholders"):   # tldr uses {{x}} -> render as <x>
                    text = re.sub(r"\{\{\s*(.+?)\s*\}\}", r"<\1>", text)
                title = _first_h1(text) or (_humanize(os.path.basename(os.path.dirname(lp)))
                                            if stem.lower() in ("readme", "index") else _humanize(stem))
                crumb_root = source.breadcrumb_root
                is_notes = source.extra.get("record_kind") == "notes"
                if is_notes:   # personal notes: the FILE (e.g. Box Notes/vaccine/Vaccine) is the identity,
                    crumb_root = f"{crumb_root} > {os.path.splitext(os.path.relpath(lp, root))[0]}"   # not its first H1
                    title = stem
                for i, ch in enumerate(chunker.chunk_markdown(text, crumb_root, title)):
                    if is_notes and ch.get("title") and ch["title"] != stem:
                        ch["title"] = f"{stem} — {ch['title']}"
                    yield _record(source, rd, lp, ch, i)
                n_files += 1
                if limit and n_files >= limit:
                    return

    elif source.kind == "readme":
        # README(s) at the repo root — any case, any/no extension (Hydra = 'README', mitm6 = 'Readme.md')
        for fn in sorted(os.listdir(root)):
            lp = os.path.join(root, fn)
            if not os.path.isfile(lp) or not re.match(r"(?i)^readme$", os.path.splitext(fn)[0]):
                continue
            text = open(lp, encoding="utf-8", errors="replace").read()
            title = _first_h1(text) or source.breadcrumb_root
            for i, ch in enumerate(chunker.chunk_markdown(text, source.breadcrumb_root, title)):
                yield _record(source, rd, lp, ch, i)
            n_files += 1
        for sub in source.extra.get("also_dirs", []):   # optional extra docs dirs (e.g. dirsearch docs/)
            sdir = os.path.join(root, sub)
            if not os.path.isdir(sdir):
                continue
            for dirpath, dirnames, filenames in os.walk(sdir):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith((".", "_"))]
                for fn in sorted(filenames):
                    stem, ext = os.path.splitext(fn)
                    if ext not in (".md", ".mdx", ".txt", "") or fn in SKIP_FILES:
                        continue
                    lp = os.path.join(dirpath, fn)
                    if ext == "":   # plain-text doc files (John's doc/OPTIONS, MODES, ...) — skip non-doc + binary
                        if stem.lower() in ("makefile", "dockerfile", "copying", "authors", "install", "configure"):
                            continue
                        try:
                            if b"\x00" in open(lp, "rb").read(2048):
                                continue
                        except Exception:
                            continue
                    text = open(lp, encoding="utf-8", errors="replace").read()
                    if ext == ".mdx":
                        text = chunker.clean_mdx(text)
                    title = _first_h1(text) or _humanize(stem)
                    for i, ch in enumerate(chunker.chunk_markdown(text, source.breadcrumb_root, title)):
                        yield _record(source, rd, lp, ch, i)
                    n_files += 1

    elif source.kind == "wiki":
        # a cloned <repo>.wiki.git — flat set of .md pages
        for fn in sorted(os.listdir(root)):
            lp = os.path.join(root, fn)
            if not os.path.isfile(lp) or not fn.endswith(".md") or fn.startswith("_"):
                continue
            text = open(lp, encoding="utf-8", errors="replace").read()
            title = _first_h1(text) or _humanize(fn[:-3])
            for i, ch in enumerate(chunker.chunk_markdown(text, source.breadcrumb_root, title)):
                yield _record(source, rd, lp, ch, i)
            n_files += 1
            if limit and n_files >= limit:
                return

    elif source.kind == "wadcoms":
        for fn in sorted(os.listdir(root)):
            if not fn.endswith(".md"):
                continue
            lp = os.path.join(root, fn)
            if not os.path.isfile(lp):
                continue
            raw = open(lp, encoding="utf-8", errors="replace").read()
            for i, ch in enumerate(chunker.chunk_wadcoms(fn[:-3], raw)):
                yield _record(source, rd, lp, ch, i)
            n_files += 1
            if limit and n_files >= limit:
                return

    elif source.kind == "gtfobins":
        func_meta = {}
        fm = source.extra.get("func_meta")
        if fm and os.path.exists(fm):
            try:
                func_meta = yaml.safe_load(open(fm)) or {}
            except Exception:
                func_meta = {}
        for name in sorted(os.listdir(root)):
            lp = os.path.join(root, name)
            if not os.path.isfile(lp) or name.startswith("."):
                continue
            binname = name[:-3] if name.endswith(".md") else name   # GTFOArgs files are *.md; GTFOBins are bare
            raw = open(lp, encoding="utf-8", errors="replace").read()
            for i, ch in enumerate(chunker.chunk_gtfobins(binname, raw, func_meta, root=source.breadcrumb_root)):
                yield _record(source, rd, lp, ch, i)
            n_files += 1
            if limit and n_files >= limit:
                return

    elif source.kind == "lolbas":
        for dirpath, dirnames, filenames in os.walk(root):
            for fn in sorted(filenames):
                if not fn.endswith(".yml"):
                    continue
                lp = os.path.join(dirpath, fn)
                category = os.path.basename(os.path.dirname(lp))
                raw = open(lp, encoding="utf-8", errors="replace").read()
                for i, ch in enumerate(chunker.chunk_lolbas(fn[:-4], raw, category)):
                    yield _record(source, rd, lp, ch, i, category=category)
                n_files += 1
                if limit and n_files >= limit:
                    return

    elif source.kind == "kali":
        for d in sorted(os.listdir(root)):
            lp = os.path.join(root, d, "index.md")
            if not os.path.isfile(lp) or d.startswith("."):
                continue
            raw = open(lp, encoding="utf-8", errors="replace").read()
            for i, ch in enumerate(chunker.chunk_kali_tools(d, raw)):
                yield _record(source, rd, lp, ch, i)
            n_files += 1
            if limit and n_files >= limit:
                return


def build(records):
    if not records:
        print("No records to index. Nothing ingested.")
        return
    print(f"[embed] embedding {len(records)} chunks (dim={embed.dim()}, threaded) ...")
    t0 = time.time()
    B = 4000
    for s in range(0, len(records), B):
        batch = records[s:s + B]
        vecs = embed.embed_docs([r["text"] for r in batch])
        for r, v in zip(batch, vecs):
            r["vector"] = v
        print(f"  {min(s + B, len(records))}/{len(records)}  ({time.time() - t0:.0f}s)", flush=True)
    print(f"[lancedb] writing table '{TABLE_NAME}' ...")
    db = lancedb.connect(str(path("index_dir")))
    tbl = db.create_table(TABLE_NAME, data=records, mode="overwrite")
    print("[lancedb] building native BM25 full-text index on 'text' ...")
    try:
        from lancedb.index import FTS
        tbl.create_index("text", config=FTS(with_position=True))
    except Exception as e:
        print(f"  (new FTS API unavailable, using create_fts_index: {e})")
        tbl.create_fts_index("text", with_position=True, replace=True)
    try:
        tbl.optimize()
    except Exception as e:
        print(f"  (optimize skipped: {e})")
    import collections
    import indexdb
    indexdb.write_full_meta(collections.Counter(r["source"] for r in records), tbl.count_rows())
    print(f"[done] {tbl.count_rows()} chunks indexed.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", help="comma-separated source names")
    ap.add_argument("--sample", help="ingest .md files under this dir as a test source")
    ap.add_argument("--limit", type=int, help="max files per source")
    ap.add_argument("--add", action="store_true",
                    help="incrementally add new sources to the existing index (skip already-indexed)")
    args = ap.parse_args()

    if args.add:
        import indexdb
        existing = set(indexdb.read_meta().get("sources", {}).keys())
        names = set(args.sources.split(",")) if args.sources else None
        did = False
        for s in enabled_sources(names):
            if not s.exists():
                print(f"[skip] {s.name}: not found at {s.local_path}"); continue
            if not names and s.name in existing:
                print(f"[skip] {s.name}: already indexed"); continue
            recs = list(iter_records(s, args.limit))
            if not recs:
                print(f"[skip] {s.name}: 0 records"); continue
            print(f"[add] {s.name}: {len(recs)} chunks — embedding + indexing ...", flush=True)
            total = indexdb.upsert_source(recs, s.name)
            print(f"[add] {s.name} done. index now has {total} chunks.", flush=True)
            did = True
        if not did:
            print("Nothing to add.")
        return

    records = []
    report = []

    if args.sample:
        s = Source(name="Sample", kind="mdbook", local_path=args.sample, src_root=args.sample,
                   repo_root=args.sample, url_mapper="identity", breadcrumb_root="Sample")
        recs = list(iter_records(s, args.limit))
        records.extend(recs)
        report.append(("Sample", "local", len(recs)))
    else:
        names = set(args.sources.split(",")) if args.sources else None
        srcs = enabled_sources(names)
        if not srcs:
            print("No sources selected/enabled. Check sources.py (enabled=) or pass --sources.")
            sys.exit(1)
        for s in srcs:
            if not s.exists():
                print(f"[skip] {s.name}: path not found: {s.local_path}")
                continue
            recs = list(iter_records(s, args.limit))
            records.extend(recs)
            report.append((s.name, repo_date(s.repo_root or s.local_path), len(recs)))

    print("\n=== freshness / chunk report ===")
    for name, d, n in report:
        print(f"  {name:16} last-updated {d:12} {n:>7} chunks")
    print(f"  {'TOTAL':16} {'':12} {len(records):>20} chunks\n")

    build(records)


if __name__ == "__main__":
    main()
