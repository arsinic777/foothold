"""Shared index writes. upsert_source() embeds records, replaces that source's rows, and
reindexes — used by scrape.py (and future incremental ingest). Full rebuilds use ingest.build().
Also maintains index/meta.json (cheap source/chunk counts for the status pill)."""
import datetime
import json

import lancedb

from foothold_config import path, TABLE_NAME
import embed


def _conn():
    return lancedb.connect(str(path("index_dir")))


def meta_path():
    return path("index_dir").parent / "meta.json"


def read_meta():
    p = meta_path()
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            return {}
    return {}


def write_meta(m):
    meta_path().write_text(json.dumps(m, indent=2))


def write_full_meta(source_counts, total):
    write_meta({"sources": dict(source_counts), "total": int(total),
                "updated": datetime.date.today().isoformat()})


def set_source_count(source, count, total):
    m = read_meta()
    m.setdefault("sources", {})[source] = count
    m["total"] = int(total)
    m["updated"] = datetime.date.today().isoformat()
    write_meta(m)


def embed_records(records, batch=1000):
    for s in range(0, len(records), batch):
        b = records[s:s + batch]
        for r, v in zip(b, embed.embed_docs([r["text"] for r in b])):
            r["vector"] = v


def _ensure_fts(tbl):
    try:
        from lancedb.index import FTS
        tbl.create_index("text", config=FTS(with_position=True))
    except Exception:
        try:
            tbl.create_fts_index("text", with_position=True, replace=True)
        except Exception:
            pass


# NOTE: deliberately NO vector ANN index. At this corpus size exact/flat vector search is already
# fast (and it was measured to give ZERO latency benefit here), and it is LOSSLESS — an IVF_PQ index
# trades recall for speed we don't need and can silently bury a rare correct chunk. If the corpus ever
# grows to hundreds of thousands of rows where exact scan time hurts, add IVF_FLAT (exact distances),
# never PQ.
def _sqlq(s):
    return str(s).replace("'", "''")


def upsert_files(records, source_name, paths):
    """Replace only the rows of `source_name` whose local_path is in `paths` (changed or deleted
    files) with `records` (the fresh chunks of the changed files). Used by the notes watcher so one
    edited note re-embeds one file, not the whole vault. Returns the table's total row count."""
    paths = [str(p) for p in paths]
    if records:
        embed_records(records)
    tbl = _conn().open_table(TABLE_NAME)
    for i in range(0, len(paths), 40):
        inlist = ", ".join("'" + _sqlq(p) + "'" for p in paths[i:i + 40])
        tbl.delete(f"source = '{_sqlq(source_name)}' AND local_path IN ({inlist})")
    if records:
        tbl.add(records)
    _ensure_fts(tbl)
    try:
        tbl.optimize()
    except Exception:
        pass
    total = tbl.count_rows()
    set_source_count(source_name, tbl.count_rows(f"source = '{_sqlq(source_name)}'"), total)
    return total


def upsert_source(records, source_name):
    """Replace all rows for `source_name` with `records`, then reindex."""
    if not records:
        return 0
    embed_records(records)
    db = _conn()
    if TABLE_NAME in db.table_names():
        # Existing index: replace only THIS source's rows. If add fails, let it raise — NEVER fall
        # back to create_table(mode="overwrite"), which would wipe every other source's rows.
        tbl = db.open_table(TABLE_NAME)
        try:
            tbl.delete(f"source = '{_sqlq(source_name)}'")
        except Exception:
            pass
        tbl.add(records)
    else:
        # First-time creation only.
        tbl = db.create_table(TABLE_NAME, data=records, mode="overwrite")
    _ensure_fts(tbl)
    try:
        tbl.optimize()
    except Exception:
        pass
    total = tbl.count_rows()
    set_source_count(source_name, len(records), total)
    return total
