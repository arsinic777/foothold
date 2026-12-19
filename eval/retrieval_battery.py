import sys, retrieve as r
BOX = [  # (query, expected box or None)
 # F1 distinctive names, any phrasing
 ("oopsie privesc path","oopsie"),("archetype foothold","archetype"),("archetype privesc","archetype"),
 ("htb vaccine privesc","vaccine"),("HTB: Oopsie","oopsie"),("HTB - Vaccine","vaccine"),
 ("walkthrough of oopsie","oopsie"),("writeup of vaccine","vaccine"),("sqlmap command from vaccine","vaccine"),
 ("what i learned from vaccine","vaccine"),("in oopsie how do you escalate","oopsie"),
 ("how was oopsie rooted","oopsie"),("oopsie root flag","oopsie"),("oopsie commands","oopsie"),
 ("vaccine ftp password","vaccine"),("summarize archetype","archetype"),("oopsie's privesc","oopsie"),
 ("how do i pwn oopsie again","oopsie"),("how did i get root on vaccine","vaccine"),("vaccine","vaccine"),
 # ambiguous names WITH evidence
 ("on included, how was the lfi exploited","included"),("the box called included","included"),
 ("how do i root active","active"),("notes on unified","unified"),("active box","active"),
 ("how did i get root on active","active"),("what did i do on included to get the flag","included"),
 ("HTB: Active","active"),("active","active"),("unified walkthrough","unified"),("my notes on active","active"),
 ("i ran linpeas on included and found what","included"),("active machine","active"),
 ("how did i get root on vaccine, was sudo included","vaccine"),
 # ambiguous names, ordinary usage -> None
 ("enumerate active directory",None),("how do i enumerate active directory users",None),
 ("find files that are included by a php page",None),
 ("I found a hash in active directory how do i crack it",None),
 ("i found an smb share on a domain controller, how do i enumerate active directory",None),
 ("i cracked the hash, how do i log in to active directory with it",None),
 ("i ran nmap and no hosts are active",None),("i got a low priv shell, which linpeas checks are included",None),
 ("i found a tftp server, what files are usually included",None),
 ("have i got the right syntax for an active ftp connection",None),
 ("my notes on kerberoasting in active directory",None),
 ("how do i check my active htb vpn connection",None),("how do i find the active machine on a subnet",None),
 ("active machine accounts quota",None),("what is active",None),("what is unified",None),
 ("how do i use included",None),("is root active",None),("unified logging in macos",None),
 ("what is the CIA triad",None),("",None),
]
SYN = [  # (query, substring that must be in terms or None for 'that row must not fire', row key)
 # shell row
 ("interactive shell stty raw -echo","psexec",False),("get a fully interactive shell with socat","psexec",False),
 ("get a shell with netcat","psexec",False),("get a shell from sql injection","psexec",False),
 ("upgrade to a fully interactive shell","psexec",False),("get a reverse shell on windows","psexec",False),
 ("get a shell on windows from my linux attack box with creds","psexec",True),
 ("get a shell with valid creds when reverse connections are blocked","psexec",True),
 ("get a shell on a windows host with credentials","psexec",True),("i have creds how do i get a shell","psexec",True),
 # linux privesc row
 ("privilege escalation via unquoted service path","gtfobins",False),("SeBackupPrivilege privilege escalation","gtfobins",False),
 ("privilege escalation alwaysinstallelevated","gtfobins",False),("privesc via dll hijacking","gtfobins",False),
 ("token impersonation privilege escalation","gtfobins",False),("privilege escalation printnightmare","gtfobins",False),
 ("sedebugprivilege privesc","gtfobins",False),("windows privilege escalation checklist","gtfobins",False),
 ("i have admin on the web app how do i get a root shell on the linux server","gtfobins",True),
 ("linux privilege escalation","gtfobins",True),("how do i get root","gtfobins",True),("escalate to root with sudo","gtfobins",True),
 # file transfer row
 ("transfer a file to a restricted windows host without powershell","certutil",True),
 ("transfer files when outbound http is filtered","certutil",True),("exfiltrate data over dns to bypass the firewall","certutil",True),
 ("transfer a file with smb when the .exe extension is blocked","certutil",True),
 ("file transfer with certutil blocked by applocker restrictions","certutil",True),
 ("transfer files through a restricted firewall using base64","certutil",True),
 ("how do i transfer files to a windows target","certutil",True),
 ("bypass file upload filter php webshell","certutil",False),("unrestricted file upload vulnerability","certutil",False),
 ("upload a php web shell through an image upload form","certutil",False),
 # web enum row
 ("find directories writable by my user","gobuster",False),("find directory with world-writable permissions","gobuster",False),
 ("find hidden files on linux","gobuster",False),("use ldapsearch against active directory to list users","gobuster",False),
 ("active directory find kerberoastable users","gobuster",False),("active directory brute force","gobuster",False),
 ("directory enumeration","gobuster",True),("directory fuzzing","gobuster",True),("fuzz endpoints","gobuster",True),
 ("find hidden directories on a web server","gobuster",True),("fuzz a website for hidden directories","gobuster",True),
 ("directory brute force with gobuster","gobuster",True),("web enumeration","gobuster",True),
 # crack row
 ("enumerate smb shares with crackmapexec","hashcat",False),("how do i kerberoast then crack the hash","hashcat",True),
]
bad=0
for q,exp in BOX:
    got=r._named_box(q)
    ok=(got==exp); bad+=not ok
    if not ok or '-v' in sys.argv: print(('ok  ' if ok else 'FAIL'),'BOX',repr(q),'->',got,'(want',exp,')')
for q,key,want in SYN:
    got=any(key in t for t in r._syn_terms(q))
    ok=(got==want); bad+=not ok
    if not ok or '-v' in sys.argv: print(('ok  ' if ok else 'FAIL'),'SYN',repr(q),key,'fires' if got else 'silent','(want','fires)' if want else 'silent)')
print(f"battery: {len(BOX)+len(SYN)-bad}/{len(BOX)+len(SYN)} pass")
