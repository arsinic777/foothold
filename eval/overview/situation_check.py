"""Situation-mode check: run situation questions (and one Explain-mode run) straight through
retrieval + generate, save the answers, report the command validator. Usage: situation_check.py <outdir>"""
import json, os, sys, time, concurrent.futures as cf
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import retrieve, generate
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
QS = [
 ("s01", "i have a shell as www-data on a linux box and sudo -l says i can run /usr/bin/vim as root with no password, how do i get root", False),
 ("s02", "i have creds svc_tgs:GPPstillStandingStrong2k18 for the domain active.htb, the dc is 10.10.10.100, how do i kerberoast", False),
 ("s03", "nmap shows port 445 open on 10.129.14.128 and i have no credentials, what do i do next", False),
 ("s04", "whoami /priv shows SeImpersonatePrivilege enabled on a windows server 2019 box, i have a shell as iis apppool, how do i get system", False),
 ("s05", "i got a reverse shell with netcat on a linux target but arrow keys and ctrl-c dont work, my ip is 10.10.14.7", False),
 ("s06", "i have an ntlm hash for administrator aad3b435b51404eeaad3b435b51404ee:32693b11e6aa90eb43d32c72a07ceea6 and winrm is open on 10.10.10.5", False),
 ("e01", "i have a shell as www-data on a linux box and sudo -l says i can run /usr/bin/vim as root with no password, how do i get root", True),
 ("e02", "nmap shows port 445 open on 10.129.14.128 and i have no credentials, what do i do next", True),
 ("t01", "how do i kerberoast with impacket", False),   # topic question: must keep the normal layout
]
def run(x):
    qid, q, explain = x; t0 = time.time()
    hits = retrieve.hybrid(q, None, False, False); nh = retrieve.note_hits(q, None, False)
    cav = retrieve.caveat_siblings(list(hits)) if hits else []
    tr = time.time() - t0; parts = []; val = {}; done = {}
    box = any(h.get('box_named') for h in nh)
    for ev in generate.stream_overview(q, hits, caveat_hits=cav, note_hits=nh, explain=explain, situation=generate.is_situation(q) and not box):
        if ev["type"] == "token": parts.append(ev["text"])
        elif ev["type"] == "validation": val = ev
        elif ev["type"] == "done": done = ev
    a = "".join(parts)
    open(os.path.join(out, qid + ".md"), "w").write(f"# Q: {q}\n# explain={explain}\n\n{a}\n")
    return qid, explain, len(a.split()), a.count("```") // 2, "For your situation" in a, len(val.get("unverified", [])), val.get("checked"), done.get("stop_reason"), round(tr, 1), val.get("unverified", [])
if __name__ == "__main__":       # situation_repeat.py imports this file for QS only
    with cf.ThreadPoolExecutor(3) as ex:
        for r in ex.map(run, QS):
            print(f"{r[0]} explain={r[1]!s:5} {r[2]:4d}w {r[3]:2d} code | situation block: {r[4]!s:5} | unverified {r[5]} of {r[6]} | {r[7]} | retrieval {r[8]}s")
            for u in r[9]: print("     UNVERIFIED:", u)
