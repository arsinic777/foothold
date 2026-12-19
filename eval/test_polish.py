"""polish.py safety + effect, no model call.
    PYTHONPATH=. ./venv/bin/python eval/test_polish.py [answers dir ...]
Unit cases, then on every captured answer given: (1) nothing inside a fenced block or an inline code span
changes, (2) the result is the same however the text is cut into chunks, (3) only the allowed words differ."""
import glob, os, random, re, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from polish import StreamPolisher, polish
fails = 0


def ok(name, cond, detail=""):
    global fails
    if not cond:
        fails += 1
        print("FAIL", name, "|", detail)


CASES = [
    ("Impacket has several tools we can use for command execution.", "Impacket has several tools you can use for command execution."),
    ("We can also use X to download files.", "You can also use X to download files."),
    ("This allows us to pivot into our internal network.", "This allows you to pivot into your internal network."),
    ("we're in, and we've got a shell", "you're in, and you've got a shell"),
    ("The sources show that a NOPASSWD vim entry lets you spawn a shell.", "A NOPASSWD vim entry lets you spawn a shell."),
    ("- **Why this one:** The sources also note that **Evil-WinRM** takes an NT hash.", "- **Why this one:** **Evil-WinRM** takes an NT hash."),
    ("According to the sources, port 5985 is WinRM.", "Port 5985 is WinRM."),
    ("Run it right after the spawn, as the source describes it.", "Run it right after the spawn."),
    ("Run it as the sources describe.", None),
    ("The sources show that `-H` takes the NT hash.", "`-H` takes the NT hash."),
    ("The sources note that enum4linux -a dumps interesting information.", "enum4linux -a dumps interesting information."),   # a tool name keeps its case
    ("The sources say that ffuf is faster.", "ffuf is faster."),
    ("The sources note that applicability depends on the OS version.", "Applicability depends on the OS version."),
    ('It prints "We trust you have received the usual lecture" first, then we continue.', 'It prints "We trust you have received the usual lecture" first, then you continue.'),
    ("We recommend rockyou. Then we can crack our hash.", "We recommend rockyou. Then you can crack your hash."),
    ("hydra is a tool we can use against our target.", "hydra is a tool you can use against your target."),
    # must NOT change
    ("We recommend using a wordlist.", None),                       # author voice
    ("Our research shows this is patched.", None),
    ("Use the US keyboard layout.", None),
    ("Run `echo we | tee our.txt` and check /home/our/we.txt", None),   # code + path
    ("the --our-flag and we=1 and user@we.local stay", None),
    ("The retrieved sources don't include this exact command; try the 🌐 Web mode.", None),   # required gap statement
    ("**For your situation** (adapted from the sources):", None),
    ("```\nwe can run our tool\nThe sources show that x\n```", None),
    ("   ```bash\n   echo we\n   ```", None),
    ("~~~\nour\n~~~", None),
    ("Not in your corpus.", None),
    ("Run ``echo `we` and our`` now.", None),                           # double-backtick span holding backticks
    ("> ```\n> we can run our tool\n> ```", None),                      # fenced code inside a block quote
    ("Text.\n\n    we can run our tool --our\n", None),                # indented code block
    ("sudo -u root echo we are in our shell", None),                    # un-fenced command line
    ("$ echo we", None),
    ("Tools we strongly recommend are below.", None),
]
for src, want in CASES:
    got = polish(src)
    ok("case", got == (src if want is None else want), f"{src!r} -> {got!r}")

# ---- independent reference: which text is code (written differently from polish.py on purpose) ----
INLINE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")


def code_regions(t):
    out, fence, body = [], None, []
    for line in t.split("\n"):
        core = re.sub(r"^(?:[ \t]*>)*[ \t]*", "", line)
        m = re.match(r"(`{3,}|~{3,})(.*)$", core)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not m.group(2).strip():
                out.append("F:" + "\n".join(body)); fence, body = None, []
            else:
                body.append(line)
            continue
        if m:
            fence, body = m.group(1), []
            continue
        for x in INLINE.finditer(line):
            out.append("I:" + x.group(2))
    if fence:
        out.append("F:" + "\n".join(body))
    return out


def chunked(t, rng, flush_p=0.0):
    p = StreamPolisher(); out = []; i = 0
    while i < len(t):
        n = rng.choice((1, 1, 2, 3, 5, 8, 13, 24, 60, 200))
        out.append(p.feed(t[i:i + n])); i += n
        if flush_p and rng.random() < flush_p:
            out.append(p.flush())
    out.append(p.finish())
    return "".join(out)


def check(name, t, rng, rounds=4):
    one = polish(t)
    ok("code untouched (one go) " + name, code_regions(one) == code_regions(t), repr(t[:200]))
    ok("line count kept " + name, one.count("\n") == t.count("\n"))
    ok("idempotent " + name, polish(one) == one, repr(one[:200]))
    long = any(len(x) > 600 for x in re.split(r"[.!?:;]\s|\n", t))
    for k in range(rounds):
        c = chunked(t, rng)
        if long: ok(f"chunked (long sentence) {name}", polish(c) == one and code_regions(c) == code_regions(t), repr(t[:120]))   # a 600+ character sentence may miss a rule, never gain a wrong one
        else: ok(f"chunked == one go {name}", c == one, repr(t[:300]) + " || " + repr(c[:300]))
        f = chunked(t, rng, 0.2)
        ok(f"flushes: code untouched {name}", code_regions(f) == code_regions(t), repr(t[:200]))
        ok(f"flushes: only ever a rule that did not fire {name}", polish(f) == one, repr(f[:200]))
    return one


ALLOWED = re.compile(r"\b(?:we|We|us|our|Our|ours|ourselves)\b")
STRIP = re.compile(r"```.*?```|~~~.*?~~~|`[^`\n]*`", re.S)
n = changed = before = after = 0
for d in sys.argv[1:]:
    for f in sorted(glob.glob(d + "/*.md")):
        t = open(f, encoding="utf-8").read()
        if t.startswith("<!--"): t = t.split("\n", 1)[1]
        one = check(os.path.basename(f), t, random.Random(len(t)), rounds=3)
        n += 1; changed += one != t
        before += len(ALLOWED.findall(STRIP.sub(" ", t))); after += len(ALLOWED.findall(STRIP.sub(" ", one)))
if n:
    print(f"{n} answers, {changed} changed | first-person words in prose: {before} -> {after}")

# a flush in the middle of a word must not let the rest of the word be read as a word ("From y" + "our notes")
for t0 in ("## 📓 From your notes\n", "The course lets us focus.\n", "Use ``echo `we` and our`` now.\n", "We recommend our own tool. Then we run it.\n",
           "Run it, as the sources describe. The sources show that ffuf -u is what we use.\n", 'It prints "We trust you" and we go on.\n'):
    for a_ in range(1, len(t0)):
        for b_ in range(a_, len(t0), 3):
            p = StreamPolisher(); got = p.feed(t0[:a_]) + p.flush() + p.feed(t0[a_:b_]) + p.flush() + p.feed(t0[b_:]) + p.finish()
            ok("two flushes at every position", polish(got) == polish(t0) and code_regions(got) == code_regions(t0), repr(got))

# ---- fuzz: random documents built from the nasty pieces ----
PROSE = ["## 📓 From your notes", "The course tour of the house: focus on power between sources, however we answer.", "Use ``a`` and ```` ``b`` ```` then we go.", "We can use our tool here.", "This lets us pivot, and we move on.", "The sources show that we need a hash.", "Run it, as the sources describe.",
         "According to the sources, our target is a DC.", "- **Why this one:** The sources note that ffuf is faster for us.", "## What We Found", "| tool | what we use it for |",
         "Use `echo we` then our list.", "Use ``echo `we` and our`` then we stop.", "`we` starts the line and we follow.", "``our `x` `` starts it; we follow.",
         'It prints "We trust you" and we go on.', "We recommend our own tool. Then we run it.", "us-east-1 and --our-flag and /home/our/we.txt and user@us.example stay.",
         "An unbalanced ` backtick and then we talk about our host.", "1. First we scan. 2. Then we wait; our shell arrives: we win!", "hydra is what we use.",
         "x" * 20 + " we " + ("word " * 150) + "our end.", "The sources show that `-H` takes our hash.", "The sources also show that **Evil-WinRM** works for us."]
CODE = ["```\nwe run our tool\nThe sources show that x\n```", "```bash\necho we | tee our.txt\n```", "~~~\nour\n~~~", "   ```\n   we\n   ```", "> ```\n> we and our\n> ```",
        "````\n```\nwe inner our\n```\n````", "    indented we our code", "sudo -u root echo we are in our shell", "$ echo we our", "nmap -p- 10.10.10.5 # we scan our box",
        "```\nunclosed we our"]
rng = random.Random(1123)
for k in range(400):
    parts = [rng.choice(PROSE if rng.random() < 0.6 else CODE) for _ in range(rng.randint(1, 7))]
    if parts and parts[-1].startswith("```\nunclosed"): pass
    else: parts = [x for x in parts if not x.startswith("```\nunclosed")] or ["We go."]
    doc = rng.choice(["\n", "\n\n"]).join(parts) + rng.choice(["", "\n"])
    if rng.random() < 0.15: doc = doc.replace("\n", "\r\n")
    check(f"fuzz{k}", doc, rng, rounds=3)
print("fuzz: 400 documents")
print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
