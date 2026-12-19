# kb — Full Sources Catalog (verified Nov 2026)

**INGEST** = local index (clone/scrape/offline). **LIVE** = dynamic app/API → live tier (SearXNG) + bookmarks.
Tiers = ingest order (quality/signal per token). Status tags are the durable signal; real dates
are stamped at build time by `ingest.py` (`git log -1 --format=%cs` → `repo_date` per chunk).

> **Status 2026-11-19:** 22 sources / ~45.7k chunks indexed. Tier 1 (12) done. Tier 2 drop-ins
> ingested: Orange Arsenal, HighOn.Coffee, NetExec (the **NetExec-Wiki** repo, not the code repo),
> 0xdf, Nmap docs, GTFOArgs, hashcat. Tier 3 drop-ins ingested: **Nightmare** (GitHub-cited),
> **ROP Emporium** (scrape), **Hacking the Cloud** (live-site-cited). Tier 2/3 "careful" sources
> (SecLists, nuclei-templates, FuzzDB, HijackLibs) are blocked on an unbuilt **paths-only-BM25**
> ingest path — do NOT embed them; user chose to leave all yellows out. Remaining Tier 3 = out-of-scope skips.

## ★ TIER 1 — core doc wikis (ingest first)
| Source | Repo / URL | Notes |
|---|---|---|
| HackTricks | `github.com/HackTricks-wiki/hacktricks` | **INGESTED.** Site book.hacktricks.wiki (Jan 2025 move, Google-delisted — cite the clone). |
| HackTricks Cloud | `github.com/HackTricks-wiki/hacktricks-cloud` | Cloud/K8s/container. |
| The Hacker Recipes | `github.com/Hackndo/The-Hacker-Recipes` | Deepest free AD + web methodology. |
| PayloadsAllTheThings | `github.com/swisskyrepo/PayloadsAllTheThings` | Payload/bypass reference per vuln class. |
| InternalAllTheThings | `github.com/swisskyrepo/InternalAllTheThings` | AD + internal cheatsheets. |
| ired.team | `github.com/mantvydasb/RedTeaming-Tactics-and-Techniques` | Red-team notes. |
| 0xffsec Handbook | `0xffsec.com/handbook` (scrape) | `scrape.py --source 0xffsec`. |
| GTFOBins | `github.com/GTFOBins/GTFOBins.github.io` | **INGESTED.** Canonical now **gtfobins.org**. |
| LOLBAS | `github.com/LOLBAS-Project/LOLBAS` | Cloned; URL scheme pending verify. |
| WADComs | `github.com/WADComs/WADComs.github.io` | Windows/AD command cheatsheet. |
| PEASS-ng | `github.com/peass-ng/PEASS-ng` | Privesc enum (index READMEs/checks). **Org moved carlospolop→peass-ng.** |
| OWASP WSTG | `github.com/OWASP/wstg` | Web Security Testing Guide. |

## ★ TIER 2 — cheatsheets, payloads, privesc, wordlist refs
| Source | Repo / URL | Notes |
|---|---|---|
| 0xdf | `0xdf.gitlab.io` (scrape) | `scrape.py --source 0xdf` (cheatsheets). |
| HighOn.Coffee | `highon.coffee/...cheat-sheet` (scrape) | `scrape.py --source highon`. |
| Orange Cyberdefense Arsenal | `github.com/Orange-Cyberdefense/arsenal` | Command inventory. |
| OCD mindmaps | `github.com/Orange-Cyberdefense/ocd-mindmaps` | AD attack mindmap. |
| GTFOArgs | `github.com/GTFOArgs/GTFOArgs.github.io` | Argument-injection abuse. |
| GTFONow | `github.com/Frissi0n/GTFONow` | Automates GTFOBins privesc. |
| Sushant747 Total OSCP | gitbooks (scrape) | **DEAD (401) → Wayback only.** |
| hashcat example hashes | `hashcat.net/wiki` (scrape) | `scrape.py --source hashcat` (GitHub-raw md). |
| nuclei-templates | `github.com/projectdiscovery/nuclei-templates` | YAML vuln templates. |
| FuzzDB | `github.com/fuzzdb-project/fuzzdb` | Attack patterns. |
| SecLists | `github.com/danielmiessler/SecLists` | **Index file PATHS in BM25 only — do NOT embed the lists.** |
| NetExec | `github.com/Pennyw0rth/NetExec` | CME successor. |
| Nmap NSE / man | `nmap.org/book/man.html` (scrape) | `scrape.py --source nmap`. |

## ★ TIER 3 — domain wikis
Hacking the Cloud, OWASP MASTG/MASVS, LOOBins, LOLDrivers, HijackLibs, Nightmare, CTF101
(**outage 2026-11-19**), ROP Emporium (`scrape.py --source ropemporium`), Aircrack-ng
(`scrape.py --source aircrack`), WiFi Arsenal, HardwareAllTheThings.

## ★ TIER 4 — tool docs, C2, recon, meta, reporting
Impacket (**SecureAuthCorp→fortra**), hashcat, BloodHound CE, Ligolo-ng, Chisel,
reverse-shell-generator, Penelope, pwncat-cs (**archived 2026-08-17 — UNMAINTAINED**), Sliver,
Mythic, GhostPack/Rubeus, Havoc (**archived 2026-02-20 — UNMAINTAINED**), awesome-osint,
OSINT-Framework, awesome-pentest, Awesome-Hacking, awesome-lol, Awesome-Cybersecurity-Handbooks,
public-pentesting-reports, trophyroom, OSCP note templates.
> For tool repos (Sliver/Mythic/Impacket/chisel/BloodHound) index the **docs/README/wiki**, not src.

## OFFLINE-EXPORT (not git clones)
- Exploit-DB → `searchsploit -u` or `gitlab.com/exploit-database/exploitdb` (**moved to GitLab**).
- Assetnote wordlists → `wget -r --no-parent -R "index.html*" https://wordlists-cdn.assetnote.io/data/ -nH`
- CVE bulk → `github.com/CVEProject/cvelistV5`. CISA KEV → the KEV JSON feed.

## LIVE tier (SearXNG + bookmarks — NOT ingested)
revshells.com, CrackStation, Hashes.com, PortSwigger Academy, Shodan, crt.sh, DNSDumpster,
NVD API, Exploit-DB/GHDB, HTB/HTB Academy/PG/THM/OverTheWire, pwn.college, crackmes.one,
VulnHub, **IppSec (ippsec.rocks)**, r/oscp, C2 Matrix, TJ Null list.

## Accuracy caveats (handled)
- **Link hygiene is the #1 RAG risk.** URL mappers point at current domains (HackTricks `.wiki`,
  GTFOBins `.org`); re-crawl on a schedule; old awesome-lists carry stale `.xyz` links.
- **Archived ≠ broken:** tag Havoc/pwncat-cs/PowerSploit `maintained=False` (overview can note it).
- **SecLists/wordlists:** index paths in BM25 only; never embed.
