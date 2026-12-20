# Foothold

A local pentest search engine with cited AI answers. One search box over a large corpus of
offensive-security reference material (HackTricks, GTFOBins, PayloadsAllTheThings, The Hacker Recipes,
LOLBAS, tool docs and wikis, and more). You get back an "AI overview" with every claim cited to
the real upstream page, plus a fully offline keyword mode and a live web search tier.

Built for OSCP / HTB-style study: stop hunting through ten tabs for the right command.

![Foothold answering a SUID privesc question](screenshots/foothold-suid.png)

## What it does

- Corpus: hybrid retrieval (local vectors + BM25, fused with RRF, then a local cross-encoder rerank).
  Claude writes a grounded answer whose citations link to the source page. It can't invent a link,
  because citations come from Anthropic `search_result` blocks.
- Tools: answers centred on how to run a tool, drawn from tool READMEs, wikis and man-style docs.
- Web: live search (Brave or Tavily API, or a local SearXNG) over trusted security sites, then
  the same cited-answer writer. Use it for CVEs, exploits and recent writeups.
- Keyword: BM25 only. No AI and no network, so it's exam-safe.
- My target: save the target IP, your tun0 IP, domain and credentials in the browser. Command
  placeholders like `<target>` and `<LHOST>` get filled in for you.
- Your notes (optional): point it at your own markdown folder (e.g. an Obsidian vault) and
  relevant notes show up under "From your notes". Edits are picked up within about two minutes.

Embeddings and reranking run locally (fastembed / ONNX, on the CPU by default). The Anthropic key is used
only to write the answers.

## Screenshots

Corpus + Tools, dark theme: "how do I kerberoast with impacket"

![Kerberoasting answer with Impacket commands, dark theme](screenshots/foothold-kerberoast-dark.png)

My target: saved target values filled into the commands

![SMB share listing with the target IP filled in](screenshots/foothold-target.png)

Web: a recent CVE, cited to NVD and write-ups

![CVE-2024-6387 answer from the live web tier](screenshots/foothold-web.png)

Keyword: offline, no AI, no network

![Keyword search results for kerberoasting](screenshots/foothold-keyword.png)

## Quick start (Linux / macOS)

You need Python 3.12+, git, about 8 GB of free disk and 8 GB of RAM, and an
[Anthropic API key](https://console.anthropic.com/) for AI answers.

```bash
git clone https://github.com/arsinic777/foothold.git
cd foothold
./setup.sh      # once: asks for your API key, then downloads the sources and builds the index
./run.sh        # every time: starts it and opens http://127.0.0.1:8080
```

The first build downloads 56 sources plus 11 documentation sites and indexes about 72,000 chunks on your CPU:
about 1 hour 15 minutes on a 24-core desktop, longer on a laptop. You only do it once.

That's it. Stop it with `Ctrl+C`. Keys live in `.env` (never committed); edit it any time and restart.

### Live web search (optional)

`./setup.sh` asks for a Brave key. Or put one of these in `.env` and restart:

```bash
BRAVE_API_KEY=...     # https://brave.com/search/api/  (free tier works)
TAVILY_API_KEY=...    # https://tavily.com/
```

No key? With Docker installed, `scripts/searxng-up.sh` runs a local SearXNG and Foothold uses it.

### Your own notes (optional)

```bash
# in .env
FOOTHOLD_NOTES_DIR=~/path/to/your/notes
FOOTHOLD_NOTES_FOLDERS=Box Notes,Cheatsheets   # optional: only these top-level folders
FOOTHOLD_COURSE_DIRS=Course Notes              # optional: folders of course/study notes
```

If your notes contain `Box Notes/<box name>/...`, asking "how did I root <box>" answers from that box's notes.

## Privacy: what leaves your machine

| Mode | What is sent |
|---|---|
| Keyword | Nothing. BM25 over your local index. |
| Corpus / Tools | Your question + the ~8 retrieved chunks → Anthropic. |
| Web | Your question → the search API / SearXNG; fetched page text + question → Anthropic. |

Your notes are only sent when they're among the chunks retrieved for a question.

## Keeping it fresh

```bash
scripts/sync.sh               # git-pull every source, rebuild the index, re-scrape the doc sites (about an hour)
scripts/sync.sh --no-scrape   # git sources only
```

Nightly, with systemd (adjust the path in the `.service` file first):

```bash
mkdir -p ~/.config/systemd/user
cp scripts/foothold-sync.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now foothold-sync.timer
```

## Adding a source

Git repo: add a `Source(...)` row in `sources.py`, a line in `scripts/clone-corpus.sh`, then

```bash
scripts/clone-corpus.sh
./venv/bin/python ingest.py --add --sources "<name>"
```

Documentation website: add an entry in `scrape.py`, then `./venv/bin/python scrape.py --source <name>`.
`./venv/bin/python scrape.py --list` shows the ones already wired. `SOURCES-CATALOG.md` lists candidates.

## Files

| File | Purpose |
|---|---|
| `config.yaml` | paths, models, retrieval sizes, live-web allow-list |
| `sources.py` | corpus registry (one row per source) |
| `chunker.py` | heading-aware markdown chunking, never splits a code block |
| `urlmap.py` | local file → canonical upstream URL (the citation) |
| `embed.py` / `rerank.py` | local embeddings / cross-encoder reranker (fastembed, ONNX) |
| `ingest.py` / `scrape.py` | build the index from git sources / documentation websites |
| `retrieve.py` | keyword (BM25) and hybrid retrieval |
| `generate.py` / `polish.py` | the cited, streamed answer and its clean-up |
| `live.py` | live web tier |
| `app.py` + `static/index.html` | server + UI |
| `eval/` | retrieval and page tests |

## Notes

- Default model: Claude Haiku. The Escalate → Sonnet button re-runs a hard question on Sonnet.
- A GPU is optional. If you place an onnxruntime-gpu runtime in `gpu-runtime/`, the reranker uses it.
- Foothold indexes public documentation that you download yourself; each source keeps its own license.
  Use it only against systems you're authorized to test.
