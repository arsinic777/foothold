"""Deterministic wording clean-up of the answer WHILE it streams. No model call, no added latency
beyond holding back the sentence being written.

Why: the answer model keeps two habits no amount of prompt text removed (blind test 2026-11-23:
before/after prompt changes 6-6): it copies tutorial sentences in the first person ("we can use ...",
"our target") and it narrates its sources ("The sources show that ..."). Both are mechanical to fix:

  we / us / our        -> you / you / your      (English verb forms are the same for "we" and "you")
  "The sources show that X."   -> "X."
  "According to the sources, X." -> "X."
  "..., as the sources describe." -> "..."

HARD RULES
  * CODE IS NEVER TOUCHED: nothing inside a fenced block, nothing inside `inline code`. A line is only
    treated as prose once it can no longer turn out to be a fence marker.
  * Words are only swapped or a narration clause removed; no fact, command, flag or number changes.
  * Author voice is left alone ("we recommend", "our research"): swapping the pronoun there would put
    words in the reader's mouth.
  * Also left alone: indented code, a block quote's fenced code, an un-fenced line that starts with a tool
    name and looks like a command, and anything inside "double quotes" (a tool's own message).
  * The result does not depend on how the text was cut into chunks. Two exceptions, both only ever mean
    that a rule does NOT fire: flush() in the middle of a sentence, and a sentence longer than 600 characters.

Use:  p = StreamPolisher();  out = p.feed(chunk) ...;  out = p.finish()  (end of answer).
      feed_units()/finish_units() also say how much of the input has gone out, so the caller can send a
      citation right after the sentence it belongs to (generate.py). flush() forces everything out now.
      polish(text) does a whole text in one go.
"""
import re

# ---- prose rules -----------------------------------------------------------------------------------
_WORD_L = r"(?<![\w/\\\-_.=:@$<>{}\[\]#~+%&|])"      # not glued to a path, flag, option, placeholder or URL part
_WORD_R = r"(?![\w/\\\-_=:@$<>{}\[\]#~+%&|])(?!\.\w)"

# "we recommend", "we found": the AUTHOR of the source is speaking; "you recommend" would be false
_AUTHOR_VERB = (r"recommend|suggest|advise|encourage|believe|think|thought|hope|assume|assumed|wrote|discover|discovered|"
                r"found|release|released|publish|published|develop|developed|create|created|report|reported|observe|observed|"
                r"test|tested|maintain|built|build|decided|chose|plan|planned|cover|covered|discussed|discuss|mentioned|"
                r"describe|described|present|presented|introduce|introduced|show|showed|explain|explained")
_AUTHOR_NOUN = (r"research|team|tool|tools|blog|paper|article|post|writeup|write-up|lab|testing|tests|experience|opinion|"
                r"recommendation|findings|company|product|customers|clients|previous|last|earlier|book|course|module|series")
_WE = re.compile(_WORD_L + r"(we|We)" + _WORD_R + r"(?!\s+(?:\w+ly\s+)?(?:" + _AUTHOR_VERB + r")\b)")
_OUR = re.compile(_WORD_L + r"(our|Our)" + _WORD_R + r"(?!\s+(?:own\s+)?(?:" + _AUTHOR_NOUN + r")\b)")
_OURS = re.compile(_WORD_L + r"(ours|Ours|ourselves|Ourselves)" + _WORD_R)
_US = re.compile(r"(?<=[a-z,] )us(?=[ ,.;:!?)\r\n])")       # lowercase only, after a word: "lets us pivot", never "US", "us-east"

_SUBJ = r"(?:retrieved |cited |search )?(?:sources|search results|results)"
_VERB = r"(?:show|say|state|note|indicate|confirm|explain|mention|describe|report|add|point out)"
# sentence opener: "The sources (also) show that x ..." -> "X ..."
_OPEN_THAT = re.compile(r"(^|[.!?]\s+|:\*\*\s+|^\s*(?:[-*+]|\d+[.)])\s+)The " + _SUBJ + r" (?:also |further )?" + _VERB + r" that (\*{0,2})(\w)?", re.M)
# sentence opener: "According to the sources, x" / "Based on the sources, x" / "Per the sources, x" / "In the sources, x"
_OPEN_ACC = re.compile(r"(^|[.!?]\s+|:\*\*\s+|^\s*(?:[-*+]|\d+[.)])\s+)(?:According to|Based on|Per|As per|From) the " + _SUBJ + r", (\*{0,2})(\w)?", re.M)
# trailing clause: ", as the sources show." / ", as the source describes it," / ", as shown in the sources."
_TAIL = re.compile(r", (?:as|like) (?:the |your )?(?:retrieved |cited )?(?:sources?|search results) (?:also )?" + _VERB + r"(?:s|es)?(?: it| this| them)?(?=[.,;!?])")
_TAIL2 = re.compile(r", as (?:shown|described|noted|stated|documented|mentioned) (?:in|by) the (?:retrieved |cited )?(?:sources?|search results)(?=[.,;!?])")


# After an opener is removed the next word starts the sentence. It gets a capital unless it is a tool or binary name,
# which is written the way it is typed (enum4linux, ffuf, sqlmap, `x`): a word with a digit or symbol in it, a word
# followed by a flag, or one of the lowercase tool names the answers use.
_TOOLS = set("""ffuf feroxbuster sqlmap gobuster dirsearch dirb wfuzz smbclient smbmap rpcclient crackmapexec netexec nxc hashcat john
hydra medusa nmap rustscan masscan nikto wpscan curl wget nc ncat netcat socat chisel ligolo ssh scp sftp sudo su vim vi nano find awk sed
grep cat python python3 perl ruby php bash sh zsh powershell pwsh cmd certutil bitsadmin msfvenom msfconsole meterpreter responder kerbrute
bloodhound sharphound proxychains searchsploit tcpdump wireshark tshark impacket mimikatz rubeus certipy secretsdump psexec wmiexec
smbexec atexec evil-winrm winpeas linpeas pspy gdb pwndbg radare2 r2 docker kubectl git tar zip unzip base64 xxd openssl ldapsearch
dig nslookup host whois ping traceroute arp ip ifconfig netstat ss ps kill chmod chown ln mount crontab systemctl service id whoami
hostname uname env export echo printf tee xargs stty script rlwrap""".split())


def _keep_case(text, at):
    """True when the word starting at text[at] must keep its lower case (a tool name / something typed)."""
    m = re.match(r"[^\s]+", text[at:])
    if not m:
        return True
    w = m.group(0).rstrip(".,;:!?)")
    return (not w.isalpha()) or w.lower() in _TOOLS or bool(re.match(r"\s+-{1,2}\w", text[at + len(m.group(0)):]))


def _cap(m, keep):
    """Rebuild after removing an opener: prefix + optional ** + the next letter in upper case."""
    lead, stars, ch = m.group(1), m.group(2) or "", m.group(3)
    if ch is None:
        return None if not keep else lead + stars          # nothing after it in this stretch: caller decides
    return lead + stars + (ch if _keep_case(m.string, m.start(3)) else ch.upper())


_QUOTE = re.compile(r'(["“”])')


def _sentence(seg, code_follows, in_quote):
    """Rules for ONE sentence-sized stretch of prose (no backticks in it). code_follows = an inline code
    span comes right after it, so an opener that ends here is still complete. in_quote = this stretch
    starts inside "double quotes"; quoted text (a tool's own message, a prompt) is never reworded.
    Returns (text, in_quote)."""
    parts = _QUOTE.split(seg)
    for k, t in enumerate(parts):
        if k % 2:                                        # a quote character
            in_quote = (t == "“") or (t == '"' and not in_quote)
            continue
        if in_quote or not t.strip():
            continue
        last = k == len(parts) - 1
        for rx in (_OPEN_THAT, _OPEN_ACC):
            def sub(m, rx=rx, t=t, last=last):
                r = _cap(m, last and code_follows and m.end() == len(t))
                return m.group(0) if r is None else r
            t = rx.sub(sub, t)
        t = _TAIL.sub("", t)
        t = _TAIL2.sub("", t)
        t = _WE.sub(lambda m: "You" if m.group(1) == "We" else "you", t)
        t = _OURS.sub(lambda m: {"ours": "yours", "Ours": "Yours", "ourselves": "yourself", "Ourselves": "Yourself"}[m.group(1)], t)
        t = _OUR.sub(lambda m: "Your" if m.group(1) == "Our" else "your", t)
        parts[k] = _US.sub("you", t)
    return "".join(parts), in_quote


def _split_code(text, open_run):
    """Cut one line (or part of it) into [(is_code, piece)] by CommonMark code spans: a run of n backticks
    opens a span that only a run of exactly n closes (so ``a `b` c`` is ONE span). open_run = length of
    the run that is still open from the earlier part of the line. A span that never closes on its line is
    treated as code to the end of the line: when in doubt, text is left alone. Returns (pieces, open_run)."""
    out, i, n = [], 0, len(text)
    while i < n:
        if open_run:
            j, close = i, -1
            while True:
                k = text.find("`", j)
                if k < 0:
                    break
                m = k
                while m < n and text[m] == "`":
                    m += 1
                if m - k == open_run:
                    close = k
                    break
                j = m
            if close < 0:
                out.append((True, text[i:]))
                i = n
            else:
                out.append((True, text[i:close + open_run]))
                i, open_run = close + open_run, 0
        else:
            k = text.find("`", i)
            if k < 0:
                out.append((False, text[i:]))
                i = n
            else:
                if k > i:
                    out.append((False, text[i:k]))
                m = k
                while m < n and text[m] == "`":
                    m += 1
                open_run = m - k
                out.append((True, text[k:m]))
                i = m
    return out, open_run


# ---- streaming ---------------------------------------------------------------------------------------
_FENCE = re.compile(r"^[ \t]*(?:>[ \t]*)*(`{3,}|~{3,})")                 # fence marker, possibly indented or inside a quote
_MAYBE_FENCE = re.compile(r"^[ \t]*(?:>[ \t]*)*(?:`{1,2}|~{1,2})?$")     # line so far: indentation and at most two fence characters
_SENT_END = re.compile(r"[.!?:;][\"')\]*]*[ \t]+")
_HOLD_MAX = 600                                                           # never hold back more than this without a sentence end
_DONE = re.compile(r"[.!?:;][\"')\]*]*\s*$")                               # the text ends on a finished sentence
_CMD_LIKE = re.compile(r"(?:^|\s)(?:-{1,2}[\w?]|[|<>&;]|\.{0,2}/[\w.~]|[A-Za-z]:\\|\\\\|[\w.-]+@[\w.-]+|\d+\.\d+\.\d+\.\d+|\S+\.(?:txt|py|sh|exe|ps1|conf|php|zip|pl|rb|json|xml|yml|yaml|log|kirbi|ccache|pfx)\b)")


def _command_line(s):
    """A line that starts with a tool name and is a command rather than a sentence about the tool."""
    if _CMD_LIKE.search(s):
        return True
    return len(s.split()) <= 6 and not re.search(r"[.!?:]\s*$", s)


class StreamPolisher:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.pending = ""        # raw text received and not yet emitted
        self.mode = None         # how the CURRENT line is handled: None = not decided yet (line start), "raw", "prose"
        self.fence = None        # (char, length) while inside a fenced block
        self.open_run = 0        # inline code span open in the current prose line (length of its backtick run)
        self.in_quote = False    # inside "double quotes" in the current prose line
        self.skip_lead = False   # the last piece went out ending in the middle of a word: the rest of that word is not to be read as a word
        self.consumed = 0        # how many characters of the INPUT have gone out so far (in whatever form)

    # -- public
    def feed(self, text):
        return "".join(t for t, _ in self.feed_units(text))

    def feed_units(self, text):
        """Like feed(), but as [(output text, input characters consumed so far)], one entry per sentence or
        line that went out. The caller uses the count to release a citation right after the sentence that
        holds the end of the text it supports, instead of forcing half a sentence out with flush()."""
        if not self.enabled:
            self.consumed += len(text or "")
            return [(text, self.consumed)] if text else []
        self.pending += text or ""
        return self._units(force=False, final=False)

    def finish_units(self):
        if not self.enabled:
            return []
        return self._units(force=True, final=True)

    def flush(self):
        """Emit everything received (called before a citation event, so the citation lands right after its
        text). Only a line that may still turn out to be code is held back. When the text stops in the
        middle of a sentence, that unfinished part goes out exactly as written: the rules need the words
        that follow ("we" + "recommend", "us" + "e"), so there they simply do not fire."""
        if not self.enabled:
            return ""
        return self._drain(force=True, final=False)

    def finish(self):
        if not self.enabled:
            return ""
        return self._drain(force=True, final=True)

    # -- internals
    def _classify(self, line, complete):
        """Decide how the line that starts `pending` is handled: "raw", "prose", or "hold" (cannot tell yet)."""
        if self.fence is not None:
            m = _FENCE.match(line)
            if not m:
                return "hold" if (not complete and _MAYBE_FENCE.match(line)) else "raw"
            if not complete:
                return "hold"
            ch, n = m.group(1)[0], len(m.group(1))
            if ch == self.fence[0] and n >= self.fence[1] and not line[m.end():].strip():
                self.fence = None
            return "raw"
        m = _FENCE.match(line)
        if m:
            if not complete:
                return "hold"
            self.fence = (m.group(1)[0], len(m.group(1)))
            return "raw"
        if not complete and _MAYBE_FENCE.match(line):
            return "hold"
        s = line.lstrip(" \t")
        if not s.strip():
            return "raw"
        indent = len(line.replace("\t", "    ")) - len(s.replace("\t", "    "))
        if indent >= 4 and s[0] not in "-*+0123456789>|":
            return "raw"                                   # indented code block
        tok = re.match(r"\S+", s).group(0)
        tok_done = complete or len(s) > len(tok)
        if not tok_done:
            maybe = re.fullmatch(r"[a-z0-9_.$-]{1,14}", tok) and (tok == "$" or any(t.startswith(tok) for t in _TOOLS))
            return "hold" if maybe else "prose"
        if tok == "$" or tok in _TOOLS:                    # an un-fenced command line? wait for the whole line, then look at it
            if not complete:
                return "hold"
            return "raw" if (tok == "$" or _command_line(s.strip())) else "prose"
        return "prose"

    def _drain(self, force, final):
        return "".join(t for t, _ in self._units(force, final))

    def _units(self, force, final):
        out = []
        while self.pending:
            nl = self.pending.find("\n")
            if self.mode is None:
                d = self._classify(self.pending if nl < 0 else self.pending[:nl], nl >= 0 or final)
                if d == "hold":
                    break
                self.mode, self.open_run, self.in_quote, self.skip_lead = d, 0, False, False
            if nl >= 0:
                seg, self.pending = self.pending[:nl + 1], self.pending[nl + 1:]
                self.consumed += len(seg)
                out.append((seg if self.mode == "raw" else self._prose_out(seg), self.consumed))
                self.mode, self.open_run, self.in_quote, self.skip_lead = None, 0, False, False
                continue
            if self.mode == "raw":
                self.consumed += len(self.pending)
                out.append((self.pending, self.consumed))
                self.pending = ""
                break
            p = self.pending
            if final:                                     # the last line has no newline: it is complete all the same
                self.consumed += len(p)
                out.append((self._prose_out(p + "\n")[:-1], self.consumed))
                self.pending = ""
                break
            cut, safe = self._cut(force)
            if cut:
                self.consumed += cut
                out.append((self._prose_out(p[:safe]) + self._prose_out(p[safe:cut], rules=False), self.consumed))
                self.pending = p[cut:]
                if not p[cut - 1].isspace():
                    self.skip_lead = True                 # stopped inside a word ("From y" + "our notes"): see _prose_out
            break
        return out

    def _cut(self, force):
        """(cut, safe) for the unfinished prose line: pending[:safe] goes out with the rules applied,
        pending[safe:cut] goes out as it is, the rest waits. Normally cut = safe = the last sentence end
        outside code. At a flush, or when a sentence runs past _HOLD_MAX, the cut falls in mid-sentence:
        the rules are applied up to the last finished sentence only, because a rule needs the words that
        follow it ("we" + "recommend") and those have not arrived."""
        p = self.pending
        pieces, _ = _split_code(p, self.open_run)
        pos, cut, space = 0, 0, 0
        for is_code, piece in pieces:
            if not is_code:
                for m in _SENT_END.finditer(piece):
                    cut = pos + m.end()
                k = piece.rfind(" ")
                if k >= 0:
                    space = pos + k + 1
            pos += len(piece)
        if force:
            end = len(p.rstrip("`"))                      # a half-typed code delimiter waits (`` may still become ```` `` ````)
            if _DONE.search(p[:end]):
                return end, end
            return end, min(end, cut)                     # the unfinished sentence goes out as written
        if not cut and len(p) > _HOLD_MAX and space:
            return space, 0                               # a sentence this long is passed through as written
        return cut, cut

    def _prose_out(self, seg, rules=True):
        lead = ""
        if self.skip_lead and seg:
            # the previous piece ended inside a word; what completes that word is not a word of its own
            m = re.match(r"[^\s`]*", seg)
            lead, seg = seg[:m.end()], seg[m.end():]
            if seg:
                self.skip_lead = False
        pieces, self.open_run = _split_code(seg, self.open_run)
        out = [lead]
        for i, (is_code, piece) in enumerate(pieces):
            if is_code:
                out.append(piece)
                continue
            if not rules:                                 # passed through untouched; only the quote state is followed
                for q in _QUOTE.findall(piece):
                    self.in_quote = (q == "“") or (q == '"' and not self.in_quote)
                out.append(piece)
                continue
            follows = i + 1 < len(pieces)
            last = 0
            for e in [m.end() for m in _SENT_END.finditer(piece)] + [len(piece)]:
                if e <= last:
                    continue
                text, self.in_quote = _sentence(piece[last:e], follows and e == len(piece), self.in_quote)
                out.append(text)
                last = e
        return "".join(out)


def polish(text):
    """Whole text in one go (tests, offline measurement): every rule sees its full sentence."""
    p = StreamPolisher()
    p.pending = text or ""
    return p._drain(force=True, final=True)       # (_drain joins the units)
