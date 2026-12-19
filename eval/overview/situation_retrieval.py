"""What does retrieval return for situation questions? Prints the focus query and top-8 headings.
Each question has marker words; PASS = any marker appears in the top-8 text/headings."""
import sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import retrieve as r
QS = [
 ("sudo -l shows i can run /usr/bin/find as root on 10.10.10.5, how do i get root", ["gtfobins > find", "find . -exec"]),
 ("i have a shell as www-data on a linux box and sudo -l says i can run /usr/bin/vim as root with no password, how do i get root", ["gtfobins > vim", "vim -c"]),
 ("i have creds svc_tgs:GPPstillStandingStrong2k18 for the domain active.htb, the dc is 10.10.10.100, how do i kerberoast", ["getuserspns"]),
 ("nmap shows port 445 open on 10.129.14.128 and i have no credentials, what do i do next", ["smbclient", "null session", "enum4linux"]),
 ("whoami /priv shows SeImpersonatePrivilege enabled on a windows server 2019 box, i have a shell as iis apppool, how do i get system", ["printspoofer", "godpotato", "roguepotato"]),
 ("i got a reverse shell with netcat on a linux target but arrow keys and ctrl-c dont work, my ip is 10.10.14.7", ["stty raw", "pty.spawn"]),
 ("i have an ntlm hash for administrator aad3b435b51404eeaad3b435b51404ee:32693b11e6aa90eb43d32c72a07ceea6 and winrm is open on 10.10.10.5", ["evil-winrm"]),
 ("i found a suid binary /usr/bin/pkexec on the box, im www-data, what now", ["pkexec", "pwnkit", "cve-2021-4034"]),
 ("getcap shows /usr/bin/python3.8 has cap_setuid+ep, i am a low priv user", ["cap_setuid", "os.setuid"]),
 ("i can write to /etc/passwd on 10.10.10.7 as user bob, how do i become root", ["/etc/passwd", "openssl passwd"]),
 ("port 2049 is open on 10.129.2.4 and showmount shows /home exported to everyone", ["no_root_squash", "mount -t nfs", "showmount"]),
 ("i have a mssql login sa:Password123 on 10.10.10.50, how do i get a shell", ["xp_cmdshell", "mssqlclient"]),
]
ok = 0
for q, marks in QS:
    hits = r.hybrid(q)
    blob = " ".join(((h.get("heading_path") or "") + " " + (h.get("text") or "")) for h in hits).lower()
    good = any(m in blob for m in marks); ok += good
    f = getattr(r, "_focus", lambda x: None)(q)
    print(("PASS" if good else "FAIL"), "|", q[:95]); print("     focus:", f)
    if "-v" in sys.argv or not good:
        for h in hits: print("       -", (h.get("heading_path") or "")[:90])
print(f"situation retrieval: {ok}/{len(QS)}")
