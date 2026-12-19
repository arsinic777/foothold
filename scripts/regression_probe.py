#!/usr/bin/env python3
"""Single-step regression probe — the gate for any CORE-PATH change (synonym row, reranker, chunker,
query expansion). Those changes flow through the reranker and can quietly regress queries they were
never about: recall up for the target, precision down somewhere else. This asserts a fixed set of
unrelated single-tool queries each still surface their primary tool/command in the fast-mode top-k.

Run it BEFORE and AFTER any core-path edit and diff the output:
    PYTHONPATH=. ./venv/bin/python scripts/regression_probe.py
Exit code 0 = all pass, 1 = at least one regression. No network, no LLM — retrieval only.
"""
import sys

import retrieve

# (query, [acceptable primary-tool markers — ANY one present in the top-k text = pass])
PROBES = [
    ("how do i brute force an ssh login with hydra", ["hydra"]),
    ("crack ntlm hashes offline",                    ["hashcat", "john"]),
    ("scan all tcp ports on a host with nmap",       ["nmap"]),
    ("fuzz a website for hidden directories",        ["ffuf", "gobuster", "feroxbuster", "dirsearch"]),
    ("connect to a windows box with evil-winrm",     ["evil-winrm"]),
    ("directory brute force with gobuster",          ["gobuster"]),
    ("exploit sql injection with sqlmap",            ["sqlmap"]),
    ("scan a web server for vulnerabilities with nikto", ["nikto"]),
]


def _blob(q):
    hits = retrieve.hybrid(q)
    try:
        thits = retrieve.tool_hits(q)
    except Exception:
        thits = []
    return "\n".join((h.get("text") or "") for h in (list(hits) + list(thits))).lower()


def main():
    fails = 0
    print(f"{'RESULT':7} {'MARKER':14} QUERY")
    print("-" * 72)
    for q, markers in PROBES:
        try:
            blob = _blob(q)
            hit = next((m for m in markers if m.lower() in blob), None)
        except Exception as e:
            hit = None
            print(f"{'ERROR':7} {type(e).__name__:14} {q}")
            fails += 1
            continue
        ok = hit is not None
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL':7} {(hit or '/'.join(markers)):14} {q}")
    print("-" * 72)
    total = len(PROBES)
    print(f"{total - fails}/{total} passed" + ("" if not fails else f"  — {fails} REGRESSION(S)"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
