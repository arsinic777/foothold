"""Chunking. Splits markdown on H1-H3, NEVER inside a code fence, prepends a breadcrumb
(e.g. 'HackTricks > Linux PrivEsc > SUID binaries') to every chunk. Source-specific chunkers
for GTFOBins (one chunk per binary x function) and LOLBAS (one chunk per entry)."""
import re
import yaml

from foothold_config import CFG

TARGET = CFG["chunk"]["target_chars"]
MAXC = CFG["chunk"]["max_chars"]
MINC = CFG["chunk"]["min_chars"]
FENCE_SPLIT = int(CFG["chunk"].get("fence_split_chars", MAXC) or 0)  # 0 = never split a fence
HARDCAP = MAXC * 3  # absolute ceiling for any single atomic unit; beyond this is a data-dump
                    # (e.g. hashcat's 257KB LUKS example line) — truncate so one unit can't swamp a chunk

_FENCE = re.compile(r"^\s*(```|~~~)")
_FENCE_MARK = re.compile(r"^\s*(`{3,}|~{3,})")  # capture the exact marker (char + length) of a fence
_HEAD = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")

# mdBook preprocessor directives / banners to strip before chunking
_STRIP_LINE = re.compile(r"^\s*\{\{#(include|ref|endref|tabs|endtab|tab|endtabs).*?\}\}\s*$")
_REF_INLINE = re.compile(r"\{\{#ref\}\}.*?\{\{#endref\}\}", re.S)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_SUP = re.compile(r"<sup>.*?</sup>", re.S)
_PERMALINK = re.compile(r"\[[#¶\s]*\]\([^)]*\)")  # heading permalink markers like [#](#slug) from markdownify


_FRONTMATTER = re.compile(r"^\s*---\n.*?\n---\n", re.S)
_MDX_IE = re.compile(r"^\s*(import|export)\s+.*$", re.M)      # MDX import/export lines
_MDX_EXPR = re.compile(r"\{/\*.*?\*/\}", re.S)               # {/* mdx comments */}
_JSX_TAG = re.compile(r"</?[A-Z][A-Za-z0-9]*(?:\s[^>]*?)?/?>")  # <Tabs>, </Tab>, <Note ...>, <Card/>


def drop_frontmatter(text):
    """Remove a leading '--- ... ---' YAML frontmatter block, keep the body."""
    return _FRONTMATTER.sub("", text or "", count=1)


def clean_mdx(text):
    """MDX (Mintlify/Astro Starlight) -> plain markdown: drop frontmatter, import/export lines,
    JSX component tags (keep their inner text), and mdx comments."""
    text = drop_frontmatter(text)
    text = _MDX_IE.sub("", text)
    text = _MDX_EXPR.sub("", text)
    text = _JSX_TAG.sub("", text)
    return text


def slugify(text):
    """mdBook/GitHub-style heading anchor."""
    text = text or ""
    text = re.sub(r"\]\([^)]*\)", "", text)          # drop the (url) of a [text](url) link in a heading
    text = text.replace("[", "").replace("]", "")
    text = re.sub(r"`", "", text)
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"\s+", "-", text)
    return re.sub(r"-{2,}", "-", text).strip("-")


def clean_markdown(text):
    text = _HTML_COMMENT.sub("", text)
    text = _REF_INLINE.sub("", text)
    text = _SUP.sub("", text)
    text = _PERMALINK.sub("", text)
    out = []
    for line in text.split("\n"):
        if _STRIP_LINE.match(line):
            continue
        out.append(line)
    return "\n".join(out)


def _split_sections(text):
    """Yield {'heads': [(level, text)...], 'lines': [...]} honoring code fences."""
    sections, cur_heads, cur_lines, in_fence = [], [], [], False
    for line in text.split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
            cur_lines.append(line)
            continue
        if not in_fence:
            m = _HEAD.match(line)
            if m and len(m.group(1)) <= 3:
                if cur_lines:
                    sections.append({"heads": list(cur_heads), "lines": cur_lines})
                level = len(m.group(1))
                cur_heads = [h for h in cur_heads if h[0] < level]
                cur_heads.append((level, m.group(2).strip()))
                cur_lines = []
                continue
        cur_lines.append(line)
    if cur_lines:
        sections.append({"heads": list(cur_heads), "lines": cur_lines})
    return sections


def _split_fence(buf):
    """Split an oversized fenced block into several VALID fenced units at line boundaries, each
    re-wrapped with the opening fence marker + a closing fence. Turns one giant usage/--help dump
    (e.g. feroxbuster's 5749-char 'Command Line Parsing') into retrievable sub-chunks that fit a
    small reranker's context, instead of a single chunk. No split when disabled or already small."""
    whole = "\n".join(buf)
    if FENCE_SPLIT <= 0 or len(whole) <= FENCE_SPLIT or len(buf) < 4:
        return [whole]
    open_line = buf[0]
    mk = _FENCE_MARK.match(open_line)
    fence = mk.group(1) if mk else "```"      # close with the SAME marker (char + length) as the open
    body = buf[1:]
    # drop a trailing close line ONLY if it is this exact fence marker (don't consume a different
    # marker that appears as content, e.g. a '~~~' line inside a '```' block)
    if body and body[-1].strip() == fence:
        body = body[:-1]
    pieces, cur, curlen = [], [], 0
    for ln in body:
        if cur and curlen + len(ln) + 1 > FENCE_SPLIT:
            pieces.append(open_line + "\n" + "\n".join(cur) + "\n" + fence)
            cur, curlen = [], 0
        cur.append(ln)
        curlen += len(ln) + 1
    if cur:
        pieces.append(open_line + "\n" + "\n".join(cur) + "\n" + fence)
    return pieces or [whole]


def _atomic_units(lines):
    """Split a section's lines into units: each fenced code block is one atomic unit (oversized
    fences are split into re-wrapped sub-units via _split_fence); prose runs are split into
    paragraphs (blank-line separated)."""
    units, buf, in_fence = [], [], False
    for line in lines:
        if _FENCE.match(line):
            if not in_fence:
                if buf:
                    units.extend(_paras("\n".join(buf)))
                    buf = []
                in_fence = True
                buf.append(line)
            else:
                buf.append(line)
                units.extend(_split_fence(buf))  # whole fence (split if oversized)
                buf = []
                in_fence = False
        else:
            buf.append(line)
    if buf:
        if in_fence:  # unterminated fence; keep as one unit (split if oversized)
            units.extend(_split_fence(buf))
        else:
            units.extend(_paras("\n".join(buf)))
    out = []
    for u in units:
        if not u.strip():
            continue
        if len(u) > HARDCAP:          # pathological single unit (huge table cell / data line) -> truncate
            u = u[:HARDCAP].rstrip() + " …[truncated]"
        out.append(u)
    return out


def _paras(block):
    return [p for p in re.split(r"\n\s*\n", block) if p.strip()]


def _is_fence_unit(u):
    return bool(_FENCE.match(u.split("\n", 1)[0]))


def _pack(units, breadcrumb):
    """Greedily pack units into chunk bodies near TARGET, hard cap MAXC, never splitting a unit."""
    bodies, cur, curlen = [], [], 0
    for u in units:
        ulen = len(u)
        if cur and curlen + ulen > MAXC:
            bodies.append("\n\n".join(cur))
            cur, curlen = [], 0
        cur.append(u)
        curlen += ulen + 2
        if curlen >= TARGET:
            bodies.append("\n\n".join(cur))
            cur, curlen = [], 0
    if cur:
        bodies.append("\n\n".join(cur))
    chunks = []
    for b in bodies:
        if len(b.strip()) < MINC and not any(_is_fence_unit(u) for u in b.split("\n\n")):
            continue
        chunks.append(f"{breadcrumb}\n\n{b}".strip())
    return chunks


_EMPH = re.compile(r"(\*\*|__)(.+?)\1")


def _plain(h):
    """Heading text for display (titles, breadcrumbs): drop **bold**/__bold__ markers. Anchors still use the raw heading."""
    return _EMPH.sub(r"\2", h).strip() if h else h


def chunk_markdown(text, root, doc_title):
    """Generic markdown chunker. Returns list of {text, heading_path, anchor, title}."""
    text = clean_markdown(text)
    out = []
    for sec in _split_sections(text):
        heads = sec["heads"]
        crumb_parts = [root] + [_plain(h[1]) for h in heads]
        if not heads and doc_title:
            crumb_parts.append(doc_title)
        breadcrumb = " > ".join(crumb_parts)
        anchor = slugify(heads[-1][1]) if heads else None
        title = _plain(heads[-1][1]) if heads else doc_title
        units = _atomic_units(sec["lines"])
        for body in _pack(units, breadcrumb):
            out.append({"text": body, "heading_path": breadcrumb, "anchor": anchor, "title": title})
    return out


def _strip_frontmatter(raw):
    """Return the YAML body of a Jekyll '--- ... ---' frontmatter block, or raw as-is.
    GTFOBins files are bare YAML (leading '---' only); GTFOArgs wraps YAML in '--- ... ---'
    which yaml.safe_load rejects as two documents — extract the inner block for both."""
    body = (raw or "").lstrip()
    if body.startswith("---"):
        parts = body.split("---", 2)
        if len(parts) >= 3:            # '', <yaml>, <rest>  -> fenced frontmatter
            return parts[1]
    return raw


def chunk_gtfobins(name, raw, func_meta=None, root="GTFOBins"):
    """One chunk per binary x function. anchor = function key (e.g. #shell).
    Serves GTFOBins (root='GTFOBins') and GTFOArgs (root='GTFOArgs', fenced frontmatter)."""
    func_meta = func_meta or {}
    try:
        data = yaml.safe_load(_strip_frontmatter(raw)) or {}
    except Exception:
        return []
    funcs = (data.get("functions") or {}) if isinstance(data, dict) else {}
    out = []
    for fkey, entries in funcs.items():
        meta = func_meta.get(fkey, {}) if isinstance(func_meta, dict) else {}
        label = meta.get("label", fkey)
        crumb = f"{root} > {name} > {label}"
        parts = [crumb]
        if meta.get("description"):
            parts.append(meta["description"])
        for ent in entries or []:
            if not isinstance(ent, dict):
                continue
            if ent.get("description"):
                parts.append(ent["description"])
            if ent.get("code"):
                parts.append("```\n" + str(ent["code"]).strip() + "\n```")
            ctx = ent.get("contexts")
            if isinstance(ctx, dict):
                for cname, cval in ctx.items():
                    com = cval.get("comment") if isinstance(cval, dict) else None
                    if com:
                        parts.append(f"[{cname}] {com}")
        text = "\n\n".join(p for p in parts if p and str(p).strip())
        out.append({"text": text, "heading_path": crumb, "anchor": fkey, "title": f"{name} — {label}"})
    return out


_KALI_FM = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.S)
_SHORTCODE = re.compile(r"\{\{[%<].*?[%>]\}\}", re.S)
_SPOILER = re.compile(r"\{\{<\s*spoiler.*?\{\{<\s*/\s*spoiler\s*>\}\}", re.S)


def _kali_clean(t):
    t = _SPOILER.sub("", t or "")        # drop dependency spoiler blocks
    t = _SHORTCODE.sub("", t)            # drop remaining Hugo shortcodes
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def chunk_kali_tools(name, raw):
    """Kali Tools docs: content is split between the Hugo frontmatter `PackagesInfo` (apt
    description + install + --help) and the body (`## <tool> Usage Example` worked commands).
    Pull both, strip Hugo shortcodes, chunk as markdown. anchor -> live kali.org heading."""
    m = _KALI_FM.match(raw or "")
    if not m:
        return []
    fm_raw, body = m.group(1), m.group(2)
    try:
        fm = yaml.safe_load(fm_raw) or {}
    except Exception:
        fm = {}
    if not isinstance(fm, dict):
        fm = {}
    title = fm.get("Title") or name
    pkg = _kali_clean(str(fm.get("PackagesInfo") or ""))
    body = _kali_clean(body)
    parts = [f"# {title}"]
    if pkg:
        parts.append(pkg)
    if body:
        parts.append(body)
    content = "\n\n".join(parts)
    if len(content.strip()) < MINC:
        return []
    return chunk_markdown(content, "Kali Tools", title)


def chunk_wadcoms(name, raw):
    """One chunk per WADComs entry (Jekyll frontmatter: description, command, services, items, OS)."""
    body = (raw or "").strip()
    fm = body
    if body.startswith("---"):
        parts = body.split("---", 2)
        if len(parts) >= 3:
            fm = parts[1]
    try:
        data = yaml.safe_load(fm) or {}
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    crumb = f"WADComs > {name}"
    out = [crumb]
    if data.get("description"):
        out.append(str(data["description"]).strip())
    if data.get("command"):
        out.append("```\n" + str(data["command"]).strip() + "\n```")
    meta = []
    for k in ("services", "items", "OS"):
        v = data.get(k)
        if v:
            meta.append(f"{k}: {', '.join(map(str, v)) if isinstance(v, list) else v}")
    if meta:
        out.append("\n".join(meta))
    text = "\n\n".join(p for p in out if p and str(p).strip())
    return [{"text": text, "heading_path": crumb, "anchor": None, "title": name}]


def chunk_lolbas(name, raw, category=None):
    """One chunk per LOLBAS entry."""
    try:
        data = yaml.safe_load(raw) or {}
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    nm = data.get("Name", name)
    crumb = f"LOLBAS > {category + ' > ' if category else ''}{nm}"
    parts = [crumb]
    if data.get("Description"):
        parts.append(str(data["Description"]))
    for c in data.get("Commands", []) or []:
        if not isinstance(c, dict):
            continue
        seg = []
        if c.get("Command"):
            seg.append("```\n" + str(c["Command"]).strip() + "\n```")
        for fld in ("Description", "Usecase", "Category", "Privileges", "MitreID", "OperatingSystem"):
            if c.get(fld):
                seg.append(f"{fld}: {c[fld]}")
        if seg:
            parts.append("\n".join(seg))
    fp = data.get("Full_Path") or []
    paths = [p.get("Path") for p in fp if isinstance(p, dict) and p.get("Path")]
    if paths:
        parts.append("Full path: " + ", ".join(paths))
    text = "\n\n".join(p for p in parts if p and str(p).strip())
    return [{"text": text, "heading_path": crumb, "anchor": None, "title": nm}]
