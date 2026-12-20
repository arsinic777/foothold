# Sources

Everything Foothold indexes. `./build.sh` downloads all of it, and `scripts/sync.sh` keeps it up to
date. Each source belongs to its own authors and keeps its own license. Answers cite and link to the
original pages.

## Reference wikis and cheat sheets

| Source | Where it comes from |
|---|---|
| HackTricks | github.com/HackTricks-wiki/hacktricks |
| HackTricks Cloud | github.com/HackTricks-wiki/hacktricks-cloud |
| The Hacker Recipes | github.com/Hackndo/The-Hacker-Recipes |
| PayloadsAllTheThings | github.com/swisskyrepo/PayloadsAllTheThings |
| InternalAllTheThings | github.com/swisskyrepo/InternalAllTheThings |
| ired.team | github.com/mantvydasb/RedTeaming-Tactics-and-Techniques |
| GTFOBins | github.com/GTFOBins/GTFOBins.github.io |
| GTFOArgs | github.com/GTFOArgs/GTFOArgs.github.io |
| LOLBAS | github.com/LOLBAS-Project/LOLBAS |
| WADComs | github.com/WADComs/WADComs.github.io |
| PEASS-ng | github.com/peass-ng/PEASS-ng |
| OWASP WSTG | github.com/OWASP/wstg |
| Orange Cyberdefense Arsenal | github.com/Orange-Cyberdefense/arsenal |
| NetExec wiki | github.com/Pennyw0rth/NetExec-Wiki |
| Hacking the Cloud | github.com/Hacking-the-Cloud/hackingthe.cloud |
| Nightmare (binary exploitation) | github.com/guyinatuxedo/nightmare |
| Kali Tools | gitlab.com/kalilinux/documentation/kali-tools |
| tldr pages | github.com/tldr-pages/tldr |

## Tool documentation

READMEs, wikis and docs sites for the tools you use most:

Amass, BloodHound, bettercap, Certipy, checksec, Chisel, dirsearch, enum4linux-ng, Evil-WinRM,
EyeWitness, feroxbuster, ffuf, GEF, gobuster, gowitness, Hydra, Impacket, John the Ripper, Kerbrute,
Ligolo-ng, Metasploit, Mimikatz, mitm6, Nikto, one_gadget, ProjectDiscovery (nuclei, httpx,
subfinder and the rest), pspy, pwndbg, radare2, Responder, ROPgadget, Rubeus, RustScan, searchsploit,
smbmap, sqlmap and wpscan.

The exact repo for each one is in `scripts/clone-corpus.sh`.

## Websites

These have no git repo, so `scrape.py` downloads them politely, with a delay between requests:

| Site | Command |
|---|---|
| 0xffsec Handbook | `scrape.py --source 0xffsec` |
| HighOn.Coffee cheat sheets | `scrape.py --source highon` |
| 0xdf cheat sheets | `scrape.py --source 0xdf` |
| Nmap reference guide | `scrape.py --source nmap` |
| hashcat example hashes | `scrape.py --source hashcat` |
| hashcat wiki | `scrape.py --source hashcat_wiki` |
| ROP Emporium | `scrape.py --source ropemporium` |
| ir0nstone's binary exploitation notes | `scrape.py --source ir0nstone` |
| Metasploit Unleashed | `scrape.py --source msfu` |
| pwntools docs | `scrape.py --source pwntools` |
| Wireshark docs | `scrape.py --source wireshark` |

`scrape.py` also knows Aircrack-ng, the Burp Suite docs and the GDB manual. They aren't in the
default build, but you can add any of them with the same command.

## Not indexed

Some useful resources don't fit an offline index, because they're interactive tools or change every
day. Web mode covers the ones that matter for answers, like NVD and Exploit-DB. Keep the rest
bookmarked: revshells.com, CrackStation, crt.sh, PortSwigger Web Security Academy,
and IppSec's video search at ippsec.rocks.

Wordlist collections like SecLists are left out on purpose. They're huge and they're lists, not
documentation, so they would only add noise to the search.
