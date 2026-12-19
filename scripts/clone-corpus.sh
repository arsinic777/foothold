#!/usr/bin/env bash
# Download every reference source Foothold indexes into ./repos (shallow clones, idempotent).
# Re-running it skips anything already there. A failed clone is reported and skipped, never fatal.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/repos/tooldocs"

# dest (relative to repos/) | git url
LIST='
hacktricks|https://github.com/HackTricks-wiki/hacktricks.git
hacktricks-cloud|https://github.com/HackTricks-wiki/hacktricks-cloud.git
GTFOBins.github.io|https://github.com/GTFOBins/GTFOBins.github.io.git
The-Hacker-Recipes|https://github.com/Hackndo/The-Hacker-Recipes.git
PayloadsAllTheThings|https://github.com/swisskyrepo/PayloadsAllTheThings.git
InternalAllTheThings|https://github.com/swisskyrepo/InternalAllTheThings.git
RedTeaming-Tactics-and-Techniques|https://github.com/mantvydasb/RedTeaming-Tactics-and-Techniques.git
WADComs.github.io|https://github.com/WADComs/WADComs.github.io.git
PEASS-ng|https://github.com/peass-ng/PEASS-ng.git
wstg|https://github.com/OWASP/wstg.git
LOLBAS|https://github.com/LOLBAS-Project/LOLBAS.git
arsenal|https://github.com/Orange-Cyberdefense/arsenal.git
netexec-wiki|https://github.com/Pennyw0rth/NetExec-Wiki.git
gtfoargs|https://github.com/GTFOArgs/GTFOArgs.github.io.git
nightmare|https://github.com/guyinatuxedo/nightmare.git
htc|https://github.com/Hacking-the-Cloud/hackingthe.cloud.git
kali-tools|https://gitlab.com/kalilinux/documentation/kali-tools.git
tldr|https://github.com/tldr-pages/tldr.git
tooldocs/Responder|https://github.com/lgandx/Responder.git
tooldocs/Rubeus|https://github.com/GhostPack/Rubeus.git
tooldocs/smbmap|https://github.com/ShawnDEvans/smbmap.git
tooldocs/enum4linux-ng|https://github.com/cddmp/enum4linux-ng.git
tooldocs/evil-winrm|https://github.com/Hackplayers/evil-winrm.git
tooldocs/kerbrute|https://github.com/ropnop/kerbrute.git
tooldocs/chisel|https://github.com/jpillora/chisel.git
tooldocs/thc-hydra|https://github.com/vanhauser-thc/thc-hydra.git
tooldocs/gobuster|https://github.com/OJ/gobuster.git
tooldocs/pspy|https://github.com/DominicBreuker/pspy.git
tooldocs/wpscan|https://github.com/wpscanteam/wpscan.git
tooldocs/checksec|https://github.com/slimm609/checksec.sh.git
tooldocs/ROPgadget|https://github.com/JonathanSalwan/ROPgadget.git
tooldocs/one_gadget|https://github.com/david942j/one_gadget.git
tooldocs/ffuf|https://github.com/ffuf/ffuf.git
tooldocs/dirsearch|https://github.com/maurosoria/dirsearch.git
tooldocs/sqlmap-wiki|https://github.com/sqlmapproject/sqlmap.wiki.git
tooldocs/Certipy-wiki|https://github.com/ly4k/Certipy.wiki.git
tooldocs/metasploit-wiki|https://github.com/rapid7/metasploit-framework.wiki.git
tooldocs/mimikatz-wiki|https://github.com/gentilkiwi/mimikatz.wiki.git
tooldocs/ligolo-ng-wiki|https://github.com/nicocha30/ligolo-ng.wiki.git
tooldocs/nikto-wiki|https://github.com/sullo/nikto.wiki.git
tooldocs/ffuf-wiki|https://github.com/ffuf/ffuf.wiki.git
tooldocs/pd-docs|https://github.com/projectdiscovery/docs.git
tooldocs/feroxbuster-docs|https://github.com/epi052/feroxbuster-docs.git
tooldocs/bettercap-website|https://github.com/bettercap/website.git
tooldocs/gef|https://github.com/hugsy/gef.git
tooldocs/pwndbg|https://github.com/pwndbg/pwndbg.git
tooldocs/impacket|https://github.com/fortra/impacket.git
tooldocs/mitm6|https://github.com/dirkjanm/mitm6.git
tooldocs/EyeWitness|https://github.com/RedSiege/EyeWitness.git
tooldocs/amass|https://github.com/owasp-amass/amass.git
tooldocs/bloodhound-docs|https://github.com/SpecterOps/bloodhound-docs.git
tooldocs/radare2book|https://github.com/radareorg/radare2book.git
tooldocs/gowitness-wiki|https://github.com/sensepost/gowitness.wiki.git
tooldocs/RustScan-wiki|https://github.com/RustScan/RustScan.wiki.git
tooldocs/john|https://github.com/openwall/john.git
tooldocs/exploitdb|https://gitlab.com/exploit-database/exploitdb.git
'

ok=0; fail=0
while IFS='|' read -r dest url; do
  [ -z "$dest" ] && continue
  if [ -d "$ROOT/repos/$dest/.git" ]; then echo "[have]  $dest"; continue; fi
  echo "[clone] $dest"
  if git clone --quiet --depth 1 "$url" "$ROOT/repos/$dest"; then ok=$((ok+1)); else echo "  FAILED: $dest (skipped)"; fail=$((fail+1)); fi
done <<< "$LIST"
echo "cloned $ok new, $fail failed."
