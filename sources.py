"""Corpus source registry. Adding a git-cloned source = append one Source row + reindex.
Scraped HTML doc-sites (0xffsec, 0xdf, nmap book, ...) live in scrape.py -> WEB_SOURCES.
Live-only sources (CVE, Sploitus, IppSec) are never ingested; they go through the /web tier."""
import os as _os
from dataclasses import dataclass, field

from foothold_config import abspath, path



@dataclass
class Source:
    name: str
    kind: str                 # mdbook | gtfobins | lolbas
    local_path: str           # dir to walk
    url_mapper: str           # key in urlmap.MAPPERS
    breadcrumb_root: str
    tier: int = 1
    maintained: bool = True
    private: bool = False
    enabled: bool = True
    src_root: str = None      # for mdbook relpath; defaults to local_path
    repo_root: str = None     # for `git log` freshness; defaults to local_path
    extra: dict = field(default_factory=dict)

    def exists(self):
        import os
        return os.path.isdir(str(self.local_path))


_REPOS = path("repos_dir")

SOURCES = [
    # ---- Milestone 1 (proven first) ----
    Source(
        name="HackTricks", kind="mdbook",
        local_path=str(_REPOS / "hacktricks/src"),
        src_root=str(_REPOS / "hacktricks/src"),
        repo_root=str(_REPOS / "hacktricks"),
        url_mapper="hacktricks", breadcrumb_root="HackTricks", tier=1,
    ),
    Source(
        name="GTFOBins", kind="gtfobins",
        local_path=str(_REPOS / "GTFOBins.github.io" / "_gtfobins"),
        repo_root=str(_REPOS / "GTFOBins.github.io"),
        url_mapper="gtfobins", breadcrumb_root="GTFOBins", tier=1,
        extra={"func_meta": str(_REPOS / "GTFOBins.github.io" / "_data" / "functions.yml")},
    ),
    # ---- Rest of Tier 1 ----
    Source(name="HackTricks Cloud", kind="mdbook",
           local_path=str(_REPOS / "hacktricks-cloud" / "src"), src_root=str(_REPOS / "hacktricks-cloud" / "src"),
           repo_root=str(_REPOS / "hacktricks-cloud"), url_mapper="hacktricks_cloud",
           breadcrumb_root="HackTricks Cloud", tier=1),
    Source(name="The Hacker Recipes", kind="mdrepo",
           local_path=str(_REPOS / "The-Hacker-Recipes"), repo_root=str(_REPOS / "The-Hacker-Recipes"),
           url_mapper="github", breadcrumb_root="The Hacker Recipes", tier=1),
    Source(name="PayloadsAllTheThings", kind="mdrepo",
           local_path=str(_REPOS / "PayloadsAllTheThings"), repo_root=str(_REPOS / "PayloadsAllTheThings"),
           url_mapper="github", breadcrumb_root="PayloadsAllTheThings", tier=1),
    Source(name="InternalAllTheThings", kind="mdrepo",
           local_path=str(_REPOS / "InternalAllTheThings" / "docs"), repo_root=str(_REPOS / "InternalAllTheThings"),
           url_mapper="github", breadcrumb_root="InternalAllTheThings", tier=1),
    Source(name="ired.team", kind="mdrepo",
           local_path=str(_REPOS / "RedTeaming-Tactics-and-Techniques"), repo_root=str(_REPOS / "RedTeaming-Tactics-and-Techniques"),
           url_mapper="github", breadcrumb_root="ired.team", tier=1),
    Source(name="WADComs", kind="wadcoms",
           local_path=str(_REPOS / "WADComs.github.io" / "_wadcoms"), repo_root=str(_REPOS / "WADComs.github.io"),
           url_mapper="github", breadcrumb_root="WADComs", tier=1),
    Source(name="PEASS-ng", kind="mdrepo",
           local_path=str(_REPOS / "PEASS-ng"), repo_root=str(_REPOS / "PEASS-ng"),
           url_mapper="github", breadcrumb_root="PEASS-ng", tier=1),
    Source(name="OWASP WSTG", kind="mdrepo",
           local_path=str(_REPOS / "wstg" / "document"), repo_root=str(_REPOS / "wstg"),
           url_mapper="github", breadcrumb_root="OWASP WSTG", tier=1),
    Source(name="LOLBAS", kind="lolbas",
           local_path=str(_REPOS / "LOLBAS" / "yml"), repo_root=str(_REPOS / "LOLBAS"),
           url_mapper="github", breadcrumb_root="LOLBAS", tier=1),
    # ---- Tier 2 (verified drop-in, Nov 2026) ----
    Source(name="Orange Arsenal", kind="mdrepo",
           local_path=str(_REPOS / "arsenal/arsenal/data/cheats"),   # cheats only; skip the Python TUI + root img/mindmap binaries
           repo_root=str(_REPOS / "arsenal"),
           url_mapper="github", breadcrumb_root="Orange Arsenal", tier=2),
    Source(name="NetExec", kind="mdrepo",
           local_path=str(_REPOS / "netexec-wiki"), repo_root=str(_REPOS / "netexec-wiki"),
           url_mapper="github", breadcrumb_root="NetExec", tier=2),   # the WIKI repo (not the code repo); .gitbook assets auto-skipped
    Source(name="GTFOArgs", kind="gtfobins",
           local_path=str(_REPOS / "gtfoargs/_gtfoargs"), repo_root=str(_REPOS / "gtfoargs"),
           url_mapper="gtfoargs", breadcrumb_root="GTFOArgs", tier=2,
           extra={"func_meta": str(_REPOS / "gtfoargs/_data/functions.yml")}),
    # ---- Tier 3 (verified drop-in, Nov 2026) ----
    Source(name="Nightmare", kind="mdrepo",
           local_path=str(_REPOS / "nightmare"), repo_root=str(_REPOS / "nightmare"),
           url_mapper="github", breadcrumb_root="Nightmare", tier=3),   # cite GitHub blob (github.io 404s); .md only, binaries ignored
    Source(name="Hacking the Cloud", kind="mdrepo",
           local_path=str(_REPOS / "htc/content"), src_root=str(_REPOS / "htc/content"),
           repo_root=str(_REPOS / "htc"),
           url_mapper="hacking_the_cloud", breadcrumb_root="Hacking the Cloud", tier=3),
    # ROP Emporium is scrape-only (no repo) — wired in scrape.py as --source ropemporium
    # ---- Tool docs (kind=tooldoc) — Part C, top 2 (Nov 2026) ----
    Source(name="Kali Tools", kind="kali",
           local_path=str(_REPOS / "kali-tools"), src_root=str(_REPOS / "kali-tools"),
           repo_root=str(_REPOS / "kali-tools"),
           url_mapper="kali_tools", breadcrumb_root="Kali Tools", tier=2,
           extra={"record_kind": "tooldoc"}),
    Source(name="tldr", kind="mdrepo",
           local_path=str(_REPOS / "tldr/pages"), repo_root=str(_REPOS / "tldr"),
           url_mapper="github", breadcrumb_root="tldr", tier=2,
           extra={"record_kind": "tooldoc", "angle_placeholders": True}),
]

# ---- Part C tool-doc drop-ins (kind=tooldoc), verified Nov 2026 ----
_TD = str(_REPOS / "tooldocs")


def _t(name, kind, local, mapper, repo=None, **extra):
    extra.setdefault("record_kind", "tooldoc")
    return Source(name=name, kind=kind, local_path=f"{_TD}/{local}",
                  repo_root=f"{_TD}/{repo or local.split('/')[0]}",
                  url_mapper=mapper, breadcrumb_root=name, tier=2, extra=extra)


SOURCES += [
    # README-only (code repos whose docs live in the README)
    _t("Responder", "readme", "Responder", "github"),
    _t("Rubeus", "readme", "Rubeus", "github"),
    _t("smbmap", "readme", "smbmap", "github"),
    _t("enum4linux-ng", "readme", "enum4linux-ng", "github"),
    _t("Evil-WinRM", "readme", "evil-winrm", "github"),
    _t("Kerbrute", "readme", "kerbrute", "github"),
    _t("Chisel", "readme", "chisel", "github"),
    _t("Hydra", "readme", "thc-hydra", "github"),            # README has no extension
    _t("gobuster", "readme", "gobuster", "github"),
    _t("pspy", "readme", "pspy", "github"),
    _t("wpscan", "readme", "wpscan", "github"),
    _t("checksec", "readme", "checksec", "github"),
    _t("ROPgadget", "readme", "ROPgadget", "github"),
    _t("one_gadget", "readme", "one_gadget", "github"),
    _t("ffuf", "readme", "ffuf", "github"),
    _t("dirsearch", "readme", "dirsearch", "github", also_dirs=["docs"]),
    # GitHub wikis (cloned .wiki.git -> cite to /wiki/<Page>)
    _t("sqlmap", "wiki", "sqlmap-wiki", "github_wiki"),
    _t("Certipy", "wiki", "Certipy-wiki", "github_wiki"),
    _t("Metasploit", "wiki", "metasploit-wiki", "github_wiki"),
    _t("Mimikatz", "wiki", "mimikatz-wiki", "github_wiki"),
    _t("Ligolo-ng", "wiki", "ligolo-ng-wiki", "github_wiki"),
    _t("Nikto", "wiki", "nikto-wiki", "github_wiki"),
    _t("ffuf wiki", "wiki", "ffuf-wiki", "github_wiki"),
    # docs-subfolder repos (markdown/MDX)
    _t("ProjectDiscovery", "mdrepo", "pd-docs/opensource", "github", repo="pd-docs"),
    _t("feroxbuster", "mdrepo", "feroxbuster-docs/src/content/docs", "github", repo="feroxbuster-docs"),
    _t("bettercap", "mdrepo", "bettercap-website/src/content/docs", "github", repo="bettercap-website"),
    _t("GEF", "mdrepo", "gef/docs", "github", repo="gef"),
    _t("pwndbg", "mdrepo", "pwndbg/docs/commands", "github", repo="pwndbg"),
]

# ---- "careful" batch 1 (verified org/branch/path, existing mechanisms) ----
SOURCES += [
    _t("Impacket", "readme", "impacket", "github"),          # fortra/impacket
    _t("mitm6", "readme", "mitm6", "github"),                # Readme.md (mixed case)
    _t("EyeWitness", "readme", "EyeWitness", "github"),      # RedSiege/EyeWitness
    _t("Amass", "readme", "amass", "github"),                # owasp-amass/amass (README only, v5)
    _t("bloodhound-docs", "mdrepo", "bloodhound-docs/docs", "github", repo="bloodhound-docs",
       include_top=["collect-data", "analyze-data", "get-started"]),   # usage only; skip opengraph/resources/snippets bloat
    _t("radare2", "mdrepo", "radare2book/src", "github", repo="radare2book"),
    _t("gowitness", "wiki", "gowitness-wiki", "github_wiki"),
    _t("RustScan", "wiki", "RustScan-wiki", "github_wiki"),
]

# ---- "careful" batch 2 (small new code: plain-text doc dir, gitlab mapper) ----
SOURCES += [
    _t("John the Ripper", "readme", "john", "github", also_dirs=["doc"]),   # doc/OPTIONS,MODES,MASK,EXAMPLES (plain text)
    _t("searchsploit", "readme", "exploitdb", "gitlab"),                    # GitLab, README only
]

# ---- Optional: your own markdown notes (e.g. an Obsidian vault) ----
# kind=notes keeps these OUT of the reference answer pool; they are retrieved by a dedicated pass
# (retrieve.note_hits) and shown as "📓 From your notes". app.py re-indexes them when a note changes.
# Off unless FOOTHOLD_NOTES_DIR is set in .env. Conventions (both optional):
#   <notes>/Box Notes/<box name>/...   lets "how did I root <box>" answer from that box's notes
#   FOOTHOLD_COURSE_DIRS=Folder A,Folder B   top-level folders of course/study notes, retrieved in their own slots
NOTES_SOURCE = "My Notes"
_NOTES_DIR = _os.environ.get("FOOTHOLD_NOTES_DIR", "").strip()
_COURSE_DIRS = [d.strip() for d in _os.environ.get("FOOTHOLD_COURSE_DIRS", "").split(",") if d.strip()]
_NOTES_TOP = [d.strip() for d in _os.environ.get("FOOTHOLD_NOTES_FOLDERS", "").split(",") if d.strip()]
if _NOTES_DIR:
    _NOTES_DIR = _os.path.expanduser(_NOTES_DIR)
    _nx = {"record_kind": "notes", "vault": _os.path.basename(_NOTES_DIR.rstrip("/")),
           "course_dirs": _COURSE_DIRS, "exclude_dirs": ["logs", ".obsidian", ".git"]}
    if _NOTES_TOP:   # index only these top-level folders (default: the whole folder)
        _nx["include_top"] = _NOTES_TOP
    SOURCES += [
        Source(name=NOTES_SOURCE, kind="mdrepo",
               local_path=_NOTES_DIR, repo_root=_NOTES_DIR,
               url_mapper="obsidian", breadcrumb_root=NOTES_SOURCE, tier=1, extra=_nx),
    ]


def enabled_sources(names=None):
    out = []
    for s in SOURCES:
        if names and s.name not in names:
            continue
        if not names and not s.enabled:
            continue
        out.append(s)
    return out
