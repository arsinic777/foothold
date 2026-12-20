# Foothold

Foothold is a search engine for pentesting that runs on your own machine. You ask a question like
"how do I kerberoast with impacket" and get a short answer with the commands you need, cited to the
pages they came from in HackTricks, GTFOBins, PayloadsAllTheThings, The Hacker Recipes, tool wikis
and about 60 other sources.

I built it for HTB and OSCP-style practice, where half the time goes into digging through tabs for
the right flag or the right syntax.

![Foothold answering a SUID privilege escalation question](screenshots/foothold-suid.png)

## Install

You need Linux or macOS, Python 3.12 or newer, git, and an
[Anthropic API key](https://console.anthropic.com/). Plan on about 8 GB of free disk space and 8 GB
of RAM.

```bash
git clone https://github.com/arsinic777/foothold.git
cd foothold
./setup.sh
```

`setup.sh` installs the Python packages, asks for your API key, then downloads the sources and builds
the search index. The build is the slow part, about an hour and a quarter on a fast desktop and
longer on a laptop. You only do it once.

When it finishes, start Foothold:

```bash
./run.sh
```

Your browser opens at http://127.0.0.1:8080. Press Ctrl+C in the terminal to stop it, and run
`./run.sh` again whenever you want it back.

If Python 3.12 is missing, `setup.sh` tells you how to install it. On Ubuntu, Debian or Kali that's
`sudo apt install python3.12 python3.12-venv`.

## Search modes

There are four modes, picked with the buttons under the search box.

- Corpus searches the downloaded sources and writes an answer with citations.
- Tools works the same way but sticks to tool documentation, for questions like "ffuf vhost
  fuzzing" where you want the right flags.
- Web searches the live internet, limited to trusted security sites. Use it for CVEs, new exploits
  and recent writeups.
- Keyword is a plain text search over the sources. It sends nothing over the network and uses no
  AI, so it's fine to use where AI tools aren't allowed.

The My target panel saves the target IP, your own IP, the domain and any credentials in your
browser. Commands in the answer get those values filled in, so `<target>` becomes `10.10.10.5`.
Passwords stay in the browser and are never sent anywhere.

Answers use Claude Haiku by default. If an answer comes back weak, the Escalate button asks Claude
Sonnet the same question.

## Screenshots

Corpus and Tools mode in the dark theme, asking "how do I kerberoast with impacket":

![Kerberoasting answer with Impacket commands](screenshots/foothold-kerberoast-dark.png)

My target filled in, asking "how do I list SMB shares with smbclient":

![SMB share listing with the target IP filled in](screenshots/foothold-target.png)

Web mode on a recent CVE:

![CVE-2024-6387 answer from web search](screenshots/foothold-web.png)

Keyword mode, which works fully offline:

![Keyword search results for kerberoasting](screenshots/foothold-keyword.png)

## Web search setup (optional)

Web mode needs a search provider. The easiest is a Brave Search API key, and the free tier is
enough. `setup.sh` asks for one, or you can add it later: open `.env` in the foothold folder, fill in
one of these, and restart with `./run.sh`.

```bash
BRAVE_API_KEY=your-key-here      # https://brave.com/search/api/
TAVILY_API_KEY=your-key-here     # https://tavily.com/ (instead of Brave, if you prefer)
```

If you'd rather not sign up for anything and you have Docker installed, run a local SearXNG instead.
Foothold picks it up on its own.

```bash
scripts/searxng-up.sh
```

## Adding your own notes (optional)

If you keep notes in markdown, like an Obsidian vault, Foothold can search those too. Matching notes
show up under "From your notes" next to the answer. Add the folder to `.env` and restart:

```bash
FOOTHOLD_NOTES_DIR=~/path/to/your/notes
```

The notes are indexed on startup, and edits are picked up within a couple of minutes. If you keep a
folder per box, for example `Box Notes/Active/`, you can ask "how did I root Active" and it answers
from those notes. `.env.example` has two more settings for choosing which folders get indexed.

## What gets sent where

| Mode | Sent over the network |
|---|---|
| Keyword | Nothing |
| Corpus and Tools | Your question and the 8 or so matching passages, to Anthropic |
| Web | Your question to the search provider, then the page text and your question to Anthropic |

Target IPs, hashes and credentials are taken out of your question before it goes to a search
provider. Your notes are only sent when they match the question.

## Updating the sources

The sources change over time. This pulls the latest version of everything and rebuilds the index,
which takes about an hour:

```bash
scripts/sync.sh
```

To run that every night with systemd, use the included timer. It expects the folder at `~/foothold`,
so if you cloned it somewhere else, change the path in `scripts/foothold-sync.service` first.

```bash
mkdir -p ~/.config/systemd/user
cp scripts/foothold-sync.service scripts/foothold-sync.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now foothold-sync.timer
```

## Adding a source

[SOURCES.md](SOURCES.md) lists everything that gets indexed.

For a git repo, add a line to `scripts/clone-corpus.sh` and a `Source(...)` entry to `sources.py`,
then:

```bash
scripts/clone-corpus.sh
./venv/bin/python ingest.py --add --sources "Your Source Name"
```

For a documentation website, add an entry to `SCRAPE_SOURCES` in `scrape.py`, then run
`./venv/bin/python scrape.py --source yourname`.

## Tests

```bash
./test.sh
```

The first four tests work right after `./setup.sh`, with no index, key or network. Once the index is
built, it also runs 30 common questions and reports how often the right page lands in the top three.

## How it works

1. `build.sh` clones the sources and splits every page into chunks by heading, without ever cutting a
   code block in half. The chunks go into a local LanceDB database, each with an embedding from a
   small model that runs on your CPU.
2. A question is matched two ways, by keywords (BM25) and by meaning (the embeddings). The two
   result lists are merged, and a local reranking model picks the best eight passages.
3. Claude writes the answer from those passages only. Citations come from the API's search result
   blocks, so every link points at a page that was actually retrieved.
4. Each command in the answer is checked against the passages, and any command or flag that doesn't
   appear in them is marked as unverified.

| File | What it does |
|---|---|
| `app.py`, `static/index.html` | Web server and the page |
| `sources.py` | The list of indexed sources |
| `ingest.py`, `scrape.py` | Build the index from git repos and from websites |
| `chunker.py`, `urlmap.py` | Split pages into chunks, map each file to its public URL |
| `embed.py`, `rerank.py` | Local embedding and reranking models |
| `retrieve.py` | Keyword and hybrid search |
| `generate.py`, `polish.py`, `validate.py` | Write the answer, tidy the wording, check the commands |
| `live.py` | Web search |
| `config.yaml` | Models, search sizes, and the allowed web domains |

A GPU is optional. Everything runs on the CPU by default.

## License

MIT, see [LICENSE](LICENSE). The indexed sources are downloaded from their own projects and keep
their own licenses. Only use this against systems you have permission to test.
