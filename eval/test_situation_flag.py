"""When does the server tell the page "the situation command is missing"? Pure checks of
generate.has_situation_block / situation_missing (no model call).
    PYTHONPATH=. ./venv/bin/python eval/test_situation_flag.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import generate as g
F = "```"
fails = 0


def ok(name, cond):
    global fails
    fails += not cond
    print(("ok   " if cond else "FAIL ") + name)


block = [
    ("standard label + fence", f"Lead.\n\n**For your situation** (adapted from the sources):\n\n{F}\ncmd\n{F}", True),
    ("label not bold, language tag on the fence", f"Lead.\n\nFor your situation (adapted):\n{F}bash\ncmd\n{F}", True),
    ("warning line between label and fence", f"Lead.\n\n**For your situation** (adapted from the sources):\n\n⚠ noisy on the network\n\n{F}\ncmd\n{F}", True),
    ("label as a list item", f"- **For your situation:** run this\n{F}\ncmd\n{F}", True),
    ("phrase only inside a sentence", f"Lead that says for your situation nothing fits.\n\n## Other Options\n\n- **a:** b\n\n{F}\ncmd\n{F}", False),
    ("topic layout", f"Lead.\n\n{F}\ncmd\n{F}\n\n## Variations\n\n- **a:** b", False),
    ("label but the command is far below the bullets", f"**For your situation** (adapted):\n\n- **Your situation:** a\n- **Why this one:** b\n- **What to expect:** c\n- **If it fails:** d\n\n{F}\ncmd\n{F}", False),
]
for name, a, want in block:
    ok("block: " + name, g.has_situation_block(a) is want)

topic = f"Lead.\n\n{F}\ncmd\n{F}\n\n## Variations\n\n- **a:** b"
good = block[0][1]
SIT = "i have a shell as www-data and sudo -l lists vim, how do i get root"
ok("flag: first-person situation answered in the topic layout", g.situation_missing(SIT, topic))
ok("flag: not raised when the block is there", not g.situation_missing(SIT, good))
ok("flag: not raised when the answer has no command at all (sources had nothing)", not g.situation_missing(SIT, "The sources hold nothing that fits this."))
ok("flag: a question with an IP counts as a situation", g.situation_missing("port 445 is open on 10.10.10.5 what next", topic))
for q in ("what does nmap filtered mean", "what is error based sql injection", "difference between access denied and logon failure in smb"):
    ok(f"flag: topic question that only trips the broad detector is NOT flagged ({q})", g.is_situation(q) and not g.situation_missing(q, topic))
print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
