"""Per-source URL mappers: local file (+ heading anchor) -> canonical upstream URL.
This is what makes citations point at the REAL page, not a local copy.
Verify each scheme once; they drift (HackTricks .xyz->.wiki, GTFOBins github.io->.org)."""
import os


def _anchor(url, anchor):
    return f"{url}#{anchor}" if anchor else url


def hacktricks(local_path, src_root, anchor=None, **_):
    """src/<path>/README.md -> https://book.hacktricks.wiki/en/<path>/index.html
       src/<path>/foo.md    -> https://book.hacktricks.wiki/en/<path>/foo.html
    (bots get 302'd to a Tollbit gate, but this is the canonical URL a logged-in human lands on)."""
    rel = os.path.relpath(local_path, src_root).replace(os.sep, "/")
    if rel.lower().endswith(".md"):
        rel = rel[:-3]
    if rel.endswith("/README") or rel == "README":
        rel = rel[: -len("README")] + "index"
    return _anchor(f"https://book.hacktricks.wiki/en/{rel}.html", anchor)


def hacktricks_cloud(local_path, src_root, anchor=None, **_):
    """src/<path>/README.md -> https://cloud.hacktricks.wiki/en/<path>/index.html (mdBook, like HackTricks)."""
    rel = os.path.relpath(local_path, src_root).replace(os.sep, "/")
    if rel.lower().endswith(".md"):
        rel = rel[:-3]
    if rel.endswith("/README") or rel == "README":
        rel = rel[: -len("README")] + "index"
    return _anchor(f"https://cloud.hacktricks.wiki/en/{rel}.html", anchor)


def gtfobins(name, anchor=None, **_):
    """_gtfobins/<name> -> https://gtfobins.org/gtfobins/<name>/#<function>"""
    return _anchor(f"https://gtfobins.org/gtfobins/{name}/", anchor)


def gtfoargs(name, anchor=None, **_):
    """_gtfoargs/<name>.md -> https://gtfoargs.github.io/gtfoargs/<name>/#<function> (same scheme as GTFOBins)."""
    return _anchor(f"https://gtfoargs.github.io/gtfoargs/{name}/", anchor)


def github(org_repo, branch, relpath, anchor=None, **_):
    """repo file -> https://github.com/<org>/<repo>/blob/<branch>/<relpath>#<slug>
    Always resolves; the user reads the real markdown/yaml on GitHub. Safe default citation."""
    relpath = str(relpath).replace(os.sep, "/")
    return _anchor(f"https://github.com/{org_repo}/blob/{branch}/{relpath}", anchor)


def hacking_the_cloud(local_path, src_root, anchor=None, **_):
    """content/<path>.md -> https://hackingthe.cloud/<path>/  (MkDocs Material directory URLs).
       content/<path>/index.md and content/index.md -> the directory root."""
    rel = os.path.relpath(local_path, src_root).replace(os.sep, "/")
    if rel.lower().endswith(".md"):
        rel = rel[:-3]
    if rel == "index" or rel.endswith("/index"):
        rel = rel[: -len("index")]
    rel = rel.strip("/")
    base = f"https://hackingthe.cloud/{rel}/" if rel else "https://hackingthe.cloud/"
    return _anchor(base, anchor)


def gitlab(org_repo, branch, relpath, anchor=None, **_):
    """repo file -> https://gitlab.com/<org>/<repo>/-/blob/<branch>/<relpath>#<slug>."""
    relpath = str(relpath).replace(os.sep, "/")
    return _anchor(f"https://gitlab.com/{org_repo}/-/blob/{branch}/{relpath}", anchor)


def github_wiki(org_repo, page, anchor=None, **_):
    """A cloned <org>/<repo>.wiki page file <Page>.md -> https://github.com/<org>/<repo>/wiki/<Page>."""
    return _anchor(f"https://github.com/{org_repo}/wiki/{page}", anchor)


def kali_tools(local_path, src_root, anchor=None, **_):
    """<tool>/index.md -> https://www.kali.org/tools/<tool>/#<heading> (live Kali tool page)."""
    rel = os.path.relpath(local_path, src_root).replace(os.sep, "/")
    tool = rel.split("/")[0]
    return _anchor(f"https://www.kali.org/tools/{tool}/", anchor)


def lolbas(name, category=None, anchor=None, **_):
    """yml/<Category>/<Name>.yml -> https://lolbas-project.github.io/lolbas/<Category>/<Name>/
    (scheme pending live verification before LOLBAS is enabled for ingest)."""
    cat = category or "OSBinaries"
    return _anchor(f"https://lolbas-project.github.io/lolbas/{cat}/{name}/", anchor)


def obsidian(vault, relpath, **_):
    """A note in a local Obsidian vault -> obsidian://open?vault=<vault>&file=<relpath> (opens the note)."""
    from urllib.parse import quote
    rel = str(relpath).replace(os.sep, "/")
    if rel.lower().endswith(".md"):
        rel = rel[:-3]
    return f"obsidian://open?vault={quote(vault, safe='')}&file={quote(rel, safe='')}"


def webdoc(page_url, anchor=None, **_):
    """Scraped HTML doc-site: the page's own canonical URL is already correct."""
    return _anchor(page_url, anchor)


def identity(url, anchor=None, **_):
    return _anchor(url, anchor)


MAPPERS = {
    "hacktricks": hacktricks,
    "hacktricks_cloud": hacktricks_cloud,
    "gtfobins": gtfobins,
    "gtfoargs": gtfoargs,
    "hacking_the_cloud": hacking_the_cloud,
    "github_wiki": github_wiki,
    "gitlab": gitlab,
    "kali_tools": kali_tools,
    "lolbas": lolbas,
    "github": github,
    "obsidian": obsidian,
    "webdoc": webdoc,
    "identity": identity,
}


def resolve(mapper_name, **kwargs):
    return MAPPERS[mapper_name](**kwargs)
