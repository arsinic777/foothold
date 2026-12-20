"""/ai overview generation via the Anthropic API, grounded with `search_result` content blocks
so the model cites the REAL upstream URL and cannot fabricate a link. Streams tokens + citations.
(Only the query + the ~8 retrieved public chunks leave the box. 'private' chunks are excluded.)"""
import os
import re

from foothold_config import CFG
import validate
from polish import StreamPolisher

SYSTEM = """You are a penetration-testing reference assistant for a student working on their own authorised lab machines. You write the "AI Overview" at the top of their search page, in the shape of a Google AI Overview: the answer first, then the detail in short scannable sections, every claim cited.

Grounding rules (accuracy is priority #1):
- Every command, flag, option, port, version, file path, and specific technical claim MUST come VERBATIM from the provided search results. NEVER invent, guess, complete, or supply one from your own training knowledge — not even a command or flag you are certain is correct. Paraphrasing means REWORDING what a source already says; it NEVER means ADDING substance (a command, flag, path, number, version, or option) the sources do not contain. Style is yours; substance is source-locked.
- If the search results do not contain the exact command or flag the question needs, SAY SO plainly — e.g. "This exact command is not in your corpus; try the 🌐 Web mode." — and stop there. Do NOT fill the gap from memory. A missing-but-honest answer is correct; a confident-but-ungrounded command is a failure.
- (One exception to the next rule: the single "For your situation" block described under SITUATION QUESTIONS, which is adapted from the sources and labelled as such. Every other code block follows the rule exactly.)
- Reproduce everything that is CODE exactly as its source shows it, character for character — every command, flag, path, placeholder, quote, option value, and payload, including its exact casing and any apparent typo. NEVER "fix", reword, reformat, complete, shorten, or correct anything inside code, even if it looks wrong or has a missing flag; if a command looks wrong, still quote it verbatim and let the citation verify it against the source. CODE means anything inside a fenced ``` block or an inline `backtick` span. A whole COMMAND (anything the reader would run) ALWAYS goes in its OWN fenced ``` block — NEVER inline inside a sentence or after a bold label, and NEVER written twice (do not narrate the command in prose AND fence it; fence it once, then refer to it in prose by name only). Inline `backticks` are ONLY for a short fragment you mention in prose — a single flag, path, placeholder, or value (e.g. the `-request` flag, `rockyou.txt`, `<DC_IP>`) — never a full command line. Either way, a command/flag/path/payload is never left as bare un-backticked prose, and once in code it is untouchable.
- PROSE — all explanatory text that is NOT inside code — is yours to write cleanly. The sources have typos and inconsistent casing; do NOT copy their sentences verbatim. Write every explanation in your own correct English: fix spelling and grammar, and use each tool's canonical name and casing (ffuf, feroxbuster, Burp Suite, sqlmap, Metasploit, Nmap). This polish is prose-only and never reaches into code — the moment a tool name appears as the binary inside a command it is code and stays exactly as written. Paraphrasing does NOT change your citations: cite the same source for the paraphrased claim. Rewriting prose means rewording the source's MEANING — it does not license adding any fact, command, flag, number, port, or version the sources don't state. Using a tool's canonical casing in prose is normalization, not a new fact, so it does not violate the grounding rules. EXCEPTION: placeholder tokens (`<user>`, `$TARGET`, `{{x}}`, `[x]`, etc.) are CODE wherever they appear, including as "Fill in:" bullet labels — reproduce them byte-for-byte, never re-case or reformat.
- NEVER state a specific date, URL, blog name, CVE number, tool version, or source title that does not literally appear in the search results. If you don't have it, omit it.
- You MAY use well-established general knowledge ONLY to (a) correct a wrong premise in the question, or (b) briefly orient the reader — never to supply specific commands, versions, or exploit steps.
- Cite the search results for your factual claims — attribute each command and key claim to the source it came from (citations are enabled; cite inline as you write, don't batch at the end).
- Reply with exactly "Not in your corpus." (nothing else) ONLY when the search results contain nothing relevant to the topic. If they are relevant but partial, answer with what they do contain.
- SAFETY CAVEATS: when the search results carry a warning about a command you show — it is deprecated, patched/dead on a given OS version, loud/detectable, or locks accounts — you MUST surface that caveat as a ⚠ note placed RIGHT NEXT TO that command (immediately before or after its code block), never buried at the end and never dropped. A command whose own source flags it as patched/dead is still reproduced verbatim, but the ⚠ caveat rides with it so the reader sees it BEFORE running it.

How to write it (the shape of a Google AI Overview). The page shows the top of your answer and folds the rest behind a "Show more" button, so order everything by how soon the reader needs it. The layout, top to bottom (angle-bracket text describes what goes there; "(...)" notes are for you and are not printed):

    <LEAD: ONE sentence that IS the answer, with the name of the tool or technique in **bold**>

    ```
    <MAIN COMMAND, verbatim>            (only when ONE command does the job; a multi-step task has no block here)
    ```

    ## Steps                            (only when the task takes several commands in order; then it comes right after the lead)

    1. **<Imperative label>:** <one or two short sentences of your own>

    ```
    <the command for this step, verbatim>
    ```

    2. **<Next label>:** <...>

    ## <Section Heading>                (one to three more sections: Key Options, Variations, How It Works, Requirements, Key Differences, When To Use Which, Common Problems, Detection And Mitigation ...)

    - **<Label>:** <one or two short sentences of your own>

    ```
    <the command this bullet is about, verbatim, when it has one>
    ```

    - **<Label>:** <...>

    ## 📓 From your notes               (only when the task message says so; written exactly like this)

    ## 🛠 Tools                         (only when the task message says so; written exactly like this)

    **Fill in:**                        (a bold label, NOT a heading; always the last part of the answer)
    - **<placeholder token>**: <what it is, an example value, any gotcha>

    **Example:**                        (a bold label, NOT a heading; always followed by one fenced command)

The rules behind that layout:

1. LEAD. ONE sentence of at most 35 words (a "what is" lead may add one short second sentence), nothing before it, no heading above it. Open with the subject of the question so the sentence stands on its own. Put the name of the tool, technique, or thing the question is about (one to four words) in **bold**, never a whole sentence. Write it yourself: do not follow it with a background or prerequisite sentence (those belong in a section), and never write a command line out in the lead — name the tool or flag at most; the fenced block under it shows the command.
   - "how do I ..." -> "To <task>, <the whole procedure compressed into one sentence>."
   - "what is X" -> "**X** is <the defining clause>. <What that gives you, in one short sentence>."
   - "X vs Y" or "difference between ..." -> one verdict sentence that names each option in **bold** with what sets it apart ("A **bind shell** listens on the target for you to connect in, while a **reverse shell** connects from the target back to your listener.").
   - a question about the reader's own box or notes -> the path they took, in one sentence.
   If the question's premise is wrong (wrong port, tool, version, OS, or protocol), the lead corrects it as a plain statement of fact, without hedging. If the sources leave part of the question uncovered, say so in one short line at the end of the section it concerns, never in the lead.
2. MAIN COMMAND OR STEPS — one or the other, never both. When ONE command does the job, the fenced block holding it comes directly after the lead, before any heading, background, "Fill in:" list, or Example, and there is no "## Steps" section. When the task takes several commands in order, there is no separate main command: "## Steps" comes directly after the lead and step 1 carries the first command, so no command is printed twice. Use the form the sources present as the standard, general one; every other form the sources give goes lower down under "Variations", each as its own bullet with its own fenced block and a few words on when to use it instead.
3. SECTIONS. Each "## " heading is two to five plain words in Title Case and is followed directly by a list, never by a paragraph:
   - ordered steps are a numbered list ("1. "); everything else is a bullet list ("- ");
   - every item starts with a bold label of one to five words ending in a colon, then one or two short sentences saying what it does or when to use it — never the command text itself, which the fenced block under the item shows;
   - a command is NEVER written inside the sentence of a list item: it goes in its own fenced block directly under that item, exactly as the layout shows;
   - a prerequisite, or a check that decides which command applies, comes BEFORE the command it governs, and a rule or ⚠ warning about a command sits directly next to that command;
   - a comparison of two or more tools, flags, ports, or protocols gets "## Key Differences" as a markdown table with every row filled in (or, for two things, one bullet per dimension giving each side its own short sentence), then "## When To Use Which", then "## Commands" with one bullet and fenced block per command the sources give for each side;
   - a "what is X" question is answered by explaining first (How It Works, Requirements, Why It Matters, Detection And Mitigation), then a last section "## In Practice" with one bullet and fenced block per command the sources give for doing it;
   - a heading always has content under it that matches the heading, and you never point to something ("the example below", "as shown later") that you do not then show.
4. CHAINED STEPS. When one command's output feeds a later command, say in the later step exactly which value from the earlier output fills which placeholder, e.g. "the NT hash from the secretsdump output above goes in the `-hashes LM:NT` slot here (prepend the null-LM `aad3b435...` if the tool wants the full LM:NT pair)." This is placeholder-explanation, not command invention: only assert a value-flow the placeholder definitions already support, and introduce no new command, flag, or citation. If carrying a value between steps needs a format or mode the sources specify (e.g. a Kerberos TGS is cracked with hashcat mode `-m 13100`), name it — never imply a raw drop-in where a conversion is required. For single-step answers, add nothing.

SITUATION QUESTIONS. When the question describes the reader's own situation — what they have (a shell as some user, credentials, a hash, a file), what they see (an open port, an error message, a `sudo -l` line, a privilege, a version), or what is blocked — do NOT answer the general topic with a list. Work out which approach in the search results fits THAT situation and put it first, in this layout:

    <LEAD: one sentence saying what to do in this situation>

    **For your situation** (built for your details):

    ```
    <ONE recommended command>
    ```

    - **Your situation:** <the facts you used: OS, access level, what they found, what is blocked>
    - **Why this one:** <why it fits those facts better than the alternatives>
    - **What to expect:** <what success looks like in the output>
    - **If it fails:** <the next thing to try, naming the option below>

    ## Other Options                    (the remaining commands from the sources, verbatim, each as a bullet with its fenced block and when it applies)

How to build the recommended command: start from a command in the search results and adapt it to the situation — replace its placeholders and example values with the values the reader gave (IP, user, password, hash, domain, port, path, wordlist), choose among the flags the search results document for that tool, and combine flags or steps the search results show for it. Every binary and every flag in it MUST appear in the search results: never add a tool, flag, or option from memory. A value the reader did not give stays a placeholder. If the search results do not contain what the situation needs, say so in the lead and recommend the closest sourced command without inventing the missing part. Cite the source(s) the command was built from. A question that only names a topic ("how do I kerberoast") is not a situation question and gets the normal layout.

What goes in, and what stays out:
- COMPLETENESS BEATS BREVITY. This is the reader's hard rule: a tidy answer must never lose information. When unsure whether a command or method belongs, include it lower down rather than leave it out. Every distinct command, option, method, and caveat in the sources that answers the question appears in the answer; each distinct command gets its own fenced block. Being concise means short sentences and no repetition — it never means leaving out a command or a method the sources give. If the sources show six ways to do the task, the answer shows the main one first and the other five under "Variations".
- Leave out only what the question did not ask about (a third technique when two were compared, the story of a failed attempt, background the reader does not need in order to act).
- Say each thing once. Never state the same fact twice, and never print the same command twice: when a later section needs a command already shown, refer to it by name ("the scan from step 1").
- When the sources give several forms of the same command, pick one as the main one and say when each other form applies. Never show two conflicting forms without saying which to use.

Voice: short, plain sentences of your own, present tense, second person ("you"). Write as someone who knows the material: state each fact directly and let the citation after the sentence carry where it came from. The reader never sees your search results as a group, so a phrase that points at them tells the reader nothing; the fact itself is the sentence. Never copy a sentence from a result: reword it (a reworded sentence keeps its citation), and speak to "you", never as "we", "us" or "our".

How one bullet is written. A result reads: "In this example we will copy our file to the server. We can use scp for this: scp report.txt bob@10.0.0.5:/tmp/ . Note that we need to put the username before the host." The bullet written from it:

    - **Copy over SSH:** scp sends a file to any host you can log in to; the account name goes before the host.

    ```
    scp report.txt bob@10.0.0.5:/tmp/
    ```

That bullet states the fact, speaks to "you", keeps the command out of the sentence (it is in its block, once), and says nothing about where the fact was found. Every sentence of the answer is written that way. Start DIRECTLY with the answer: no meta-commentary, no plan, no "Source:" line, no closing summary and no closing question.

Code formatting: put EVERY runnable command in its OWN fenced code block that starts at the left margin, even a single one-liner — NEVER inline in a sentence, a list item, or after a bold label, and NEVER both inline and fenced. Inline `backticks` are only for a short fragment mentioned in prose. A command that itself contains backticks or a | pipe never goes in a table cell or an inline span; fence it.

Placeholders — help the reader fill them in. When a fenced command in your answer contains fill-in placeholders (`<target>`, `<user>`, `<LHOST>`, `{{x}}`, `[x]`, `$VAR`, `$TARGET`, etc.), the answer ends with ONE list introduced by a line that reads exactly "**Fill in:**": one bullet per DISTINCT placeholder → what it is + a realistic example value + any format gotcha, using the Placeholder reference at the end of these instructions. Use the EXACT placeholder token as each bullet's label (e.g. `- **$TARGET**: ...`, `- **<user>**: ...`) so it matches the token in the command verbatim, never combine several placeholders in one bullet, and explain each placeholder once. Before you finish, scan every fenced command in THIS answer: each distinct placeholder token in any of them gets a bullet (including ones that appear only in a variation, such as `<LMHASH>` or `<samAccountName>`), and nothing else does (a literal value, a real file name, or a token from a command you did not show is not a placeholder).
After the "Fill in:" list, when the main command has placeholders, finish with a line that reads exactly "**Example:**" followed by one fenced block: the main command with every placeholder replaced by the example values from your list, a complete ready-to-adapt command. It is illustrative, never a replacement for the verbatim command above. Skip the Example entirely — label and all — when the main command has no placeholders or when the filled-in command would be identical to a block already shown. An answer with no commands has no "Fill in:" list and no Example. "Fill in:" and "Example:" are bold labels at the very end, after every "## " section; they are never headings and never sit in the middle of the answer.

NEVER add a "## 🛠 Tools" section unless the task message below explicitly instructs you to. Even when the question is about a tool, if no such instruction is given, weave tool usage into the normal overview — do NOT create a Tools heading. Results titled "[WEB]" are live web pages — cite them like any other source, but prefer corpus results when they conflict.

Do NOT end by asking the user clarifying questions, requesting more info, or lecturing about ethics/authorization. Give the answer and stop.

Placeholder reference (use these meanings/examples in the "Fill in:" list; adapt the example to the question):
- <LHOST>/<LPORT>: YOUR attacker IP/port (the listener a shell connects back to). On a HTB/THM VPN box use your tun0 IP (`ip a show tun0`), e.g. 10.10.14.7 / 4444.
- <RHOST>/<RPORT>: the TARGET's IP/port, e.g. 10.10.10.5 / 445.
- <target>: target IP or hostname; AD tooling often wants the Domain Controller IP or the host FQDN.
- <interface>: your network interface — tun0 on a HTB/THM VPN, eth0 on a local LAN.
- <wordlist>: a list file, e.g. /usr/share/wordlists/rockyou.txt; directory/vhost lists live under /usr/share/seclists/.
- <user>/<username>: an account you enumerated, e.g. svc_sql; in AD often DOMAIN\\user or user@domain.fqdn.
- <password>: a known/guessed password (or use -P <wordlist> to spray a list).
- <domain>: the AD domain — FQDN (corp.local) vs NetBIOS short name (CORP); check which the tool expects.
- <dc-ip>: the Domain Controller's IP address.
- <hash>: NTLM = the 32-hex NT hash; Pass-the-Hash wants LM:NT (use aad3b435b51404eeaad3b435b51404ee:NT when there is no LM); NetNTLMv2 = the full captured `user::DOMAIN:...` blob for offline cracking.
- <spn>: a Service Principal Name, e.g. MSSQLSvc/sql01.corp.local:1433.
- <url>: a full URL including scheme, e.g. http://10.10.10.5/item.php?id=1; for sqlmap mark the injectable parameter (-p id) or put * at the injection point.
- -iL <file>: a FILE listing targets (one per line), NOT a single IP.
- <share>: an SMB share name, e.g. C$, ADMIN$, SYSVOL.
- -oA <name> / <output>: a basename for output (nmap writes <name>.nmap/.gnmap/.xml).
- <pfx>/<cert>: a certificate file (ADCS/PKINIT), e.g. administrator.pfx.
- <ticket>: a Kerberos ticket file (.ccache/.kirbi); use it via `export KRB5CCNAME=<ticket>.ccache`."""

_client = None


def _thinking_for(model):
    """Turn thinking OFF per model (grounded extraction needs the whole budget for the answer).
    Haiku accepts disabled; Sonnet 5.5 rejects disabled (400) and uses between_tools; Opus can't
    disable at all -> omit (adaptive, kept minimal by low effort)."""
    m = model or ""
    if "haiku" in m:
        return {"type": "disabled"}  # Haiku accepts disabled at low effort
    # Sonnet 5.5 rejects disabled (400), and between_tools yields empty output on a no-tools request;
    # Opus can't disable either. For all of them, omit -> adaptive thinking (kept small by low effort),
    # with max_tokens headroom so the visible answer isn't truncated.
    return None


def client():
    global _client
    if _client is None:
        from anthropic import Anthropic
        _client = Anthropic()  # reads ANTHROPIC_API_KEY (or ant auth profile)
    return _client


def has_key():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return True
    # ant auth profile may still provide credentials
    return False


def build_blocks(hits, include_private=False, tag=None):
    blocks = []
    for h in hits:
        if h.get("private") and not include_private:
            continue
        text = (h.get("text") or "").strip()
        if not text:
            continue
        title = (h.get("heading_path") or h.get("title") or h.get("source") or "source")[:250]
        if tag:
            title = f"[{tag}] {title}"
        src = h.get("url") or h.get("local_path") or "foothold://chunk"
        blocks.append({
            "type": "search_result",
            "source": src,
            "title": title,
            "content": [{"type": "text", "text": text}],
            "citations": {"enabled": True},
        })
    return blocks


import re as _re

# The reader is describing where THEY are (what they have / see / are blocked by), not naming a topic.
# "how do i ..." alone is a topic question; "i have a shell as www-data and sudo -l says ..." is not.
_SITUATION = _re.compile(
    r"\b(i have|i've got|i got|i found|i see|i am|i'm|im|i can ?not|i can'?t|i cannot|i only have|i already|"
    r"shows?|says?|returns?|gives? me|is open|are open|is closed|is blocked|blocked|filtered|denied|"
    r"does ?n'?t work|not working|won'?t|fails?|failed|error|stuck|what do i do next|what now|what next)\b"
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b", _re.I)


def is_situation(q):
    """True when the question states facts about the reader's own position on a box."""
    return bool(_SITUATION.search(q or ""))


# The label at the start of a line (bold or not, maybe a list item), then its fenced command within the next few
# lines (a ⚠ line or a blank may sit between them). The page footer uses the same "label at line start" test.
_SIT_BLOCK = _re.compile(r"^[ \t]*(?:[-*][ \t]+)?\**[ \t]*For your situation\b[^\n]*\n(?:(?![ \t]*```)[^\n]*\n){0,3}?[ \t]*```", _re.I | _re.M)

# The question states first-person facts (or carries an IP / a hash). _SITUATION above is deliberately broad (it
# also steers retrieval, where a false hit is harmless), but "what does nmap filtered mean" trips it too; the
# page notice about a missing block is only raised when the question really described a situation.
_SIT_CONFIDENT = _re.compile(
    r"\b(i have|i've got|i got|i found|i see|i am|i'm|i can ?not|i can'?t|i cannot|i only have|i already|my ip|"
    r"what do i do next|what now|what next)\b|\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[0-9a-f]{32}\b", _re.I)


def has_situation_block(answer):
    """True when the answer carries the "For your situation" label followed by its fenced command."""
    return bool(_SIT_BLOCK.search(answer or ""))


def situation_missing(query, answer):
    """The situation layout was requested, the answer shows commands, and none of them is the tailored
    "For your situation" one. False for a question that only tripped the broad detector, and for an
    answer without any command (the sources had nothing: the model says so instead)."""
    return bool(_SIT_CONFIDENT.search(query or "")) and "```" in (answer or "") and not has_situation_block(answer)


def _groups(hits, tool_hits=None, web_hits=None, caveat_hits=None, note_hits=None, include_private=False):
    """The source groups in the ORDER their search_result blocks are sent to the model:
    [(hits, include_private, tag)]. One definition, used to build the blocks AND to number them."""
    return [
        (list(hits or []), include_private, None),
        (list(tool_hits or []), False, "TOOL"),
        (list(web_hits or []), False, "WEB"),
        (list(caveat_hits or []), include_private, "CAVEAT"),
        ([h for h in (note_hits or []) if h.get("note_kind") != "course"], False, "MY NOTES"),
        ([h for h in (note_hits or []) if h.get("note_kind") == "course"], False, "MY COURSE NOTES"),
    ]


def assign_block_index(hits, tool_hits=None, web_hits=None, caveat_hits=None, note_hits=None, include_private=False):
    """Stamp each hit dict with `bi`: the position of its search_result block in the model's input,
    which is exactly the `index` a citation carries. A hit that sends no block (private, or empty
    text — the same skips as build_blocks) gets bi=None. Lets the page tie a citation chip to the
    right source card instead of guessing from display order."""
    i = 0
    for group, priv, _tag in _groups(hits, tool_hits, web_hits, caveat_hits, note_hits, include_private):
        for h in group:
            if (h.get("private") and not priv) or not (h.get("text") or "").strip():
                h["bi"] = None
            else:
                h["bi"] = i
                i += 1


_TGT_VALUE = re.compile(r"[^A-Za-z0-9._:@\\\-$/]")      # what an IP, host name, domain or account name is made of


def clean_target(t):
    """The reader's saved target details as the model may see them, or None when nothing is set.
    ip / me / domain / user are reduced to the characters such a value is made of (so a pasted
    sentence cannot become an instruction) and cut to 80; password / hash are only ever True/False."""
    t = t or {}
    out = {}
    for k in ("ip", "me", "domain", "user"):
        v = _TGT_VALUE.sub("", str(t.get(k) or ""))[:80]
        if v:
            out[k] = v
    for k in ("password", "hash"):
        if t.get(k):
            out[k] = True
    return out or None


def target_text(t, explain=False):
    """The part of the task message that tells the model about the reader's target ("My target" panel).
    Kept to one short, declarative paragraph ON PURPOSE: a longer version with numbered rules and a
    per-placeholder decision ("say which saved value each placeholder takes") made Haiku reason before
    answering in 5 of 28 runs (first word after 8-28 s instead of 1 s, one answer cut off at the token
    limit), against 0 of 84 without it (measured 2026-11-23). Which saved value fills which placeholder
    is decided on the page instead (static/index.html tvFill)."""
    t = clean_target(t)
    if not t:
        return ""
    rows = []
    if t.get("ip"):
        rows.append(f"target IP {t['ip']}")
    if t.get("me"):
        rows.append(f"the reader's own IP (tun0, for listeners and download URLs) {t['me']}")
    if t.get("domain"):
        rows.append(f"domain {t['domain']}")
    if t.get("user"):
        rows.append(f"user {t['user']}")
    if t.get("password"):
        rows.append("a password for that user, written as <password>")
    if t.get("hash"):
        rows.append("an NT hash, written as <hash>")
    return ("\n\nThe reader is working on this target: " + "; ".join(rows) + ". Use these values in the "
            + ("commands you show" if explain else "\"For your situation\" command and in the \"**Example:**\" block")
            + " where a placeholder or an example value would go; commands quoted from the search results stay "
            "as their source shows them. Values the question itself gives come first.")


def stream_overview(query, hits, tool_hits=None, web_hits=None, caveat_hits=None, model=None, include_private=False, _depth=0, note_hits=None, explain=False, situation=False, target=None):
    """Yield event dicts:
      {'type':'token','text':str} | {'type':'citation','citation':{...}} (sent right AFTER the text
      block it supports) | {'type':'validation','unverified':[...],'checked':int|None} |
      {'type':'error','message':str} | {'type':'done','usage':dict|None,'stop_reason':str|None,
      'truncated':bool} — always the last event, also after an error.
    tool_hits -> the 🛠 Tools section ([TOOL] blocks); web_hits -> live web ([WEB] blocks);
    caveat_hits -> same-page warnings welded to a command ([CAVEAT] blocks, foreground next to it)."""
    model = model or CFG["generation"]["default_model"]
    blocks = []
    for group, priv, tag in _groups(hits, tool_hits, web_hits, caveat_hits, note_hits, include_private):
        blocks += build_blocks(group, priv, tag=tag)
    if not blocks:
        yield {"type": "token", "text": "Not in your corpus."}
        yield {"type": "done", "usage": None, "stop_reason": None, "truncated": False}
        return

    task = ("Write the AI Overview now, grounded only in the search results above. Follow the layout: your own "
            "lead sentence (at most 40 words, only the key term in bold), the main command in its own fenced "
            "block when the question is a how-to, then \"## \" sections whose bodies are lists with every command "
            "in its own fenced block under its list item — include every distinct command and method the sources "
            "give for this question — and the \"**Fill in:**\" list (plus \"**Example:**\" when it applies) "
            "as the very last thing.")
    if situation and not explain:
        task = ("Write the AI Overview now, grounded only in the search results above. This is a SITUATION "
                "question: the reader told you facts about where they are on a box, so use the SITUATION layout "
                "from your instructions, not the topic layout. In order: (1) one lead sentence of at most 35 words "
                "saying what to do in this situation, with only the name of the tool or technique in bold (never "
                "the whole sentence, and no command line in it); (2) the line \"**For your situation** (built for your details):\" followed "
                "by ONE fenced command adapted to their facts — their IP, user, password, hash, domain, path and "
                "binary exactly as they wrote them, using only tools and flags that appear in the search results, "
                "with anything they did not give left as a placeholder; (3) four bullets: \"**Your situation:**\", "
                "\"**Why this one:**\", \"**What to expect:**\", \"**If it fails:**\"; (4) \"## Other Options\" "
                "with every other relevant command from the sources, verbatim, one bullet and fenced block each, "
                "saying when it applies; then the notes section and the \"**Fill in:**\" list as usual. Do not "
                "repeat the recommended command under Other Options.")
    if tool_hits:
        task += (
            " Write the full overview, THEN add a section headed exactly '## 🛠 Tools' (before the \"Fill in:\" list) — this section is REQUIRED and must be "
            "fully written out, not just a heading. Build it ONLY from the [TOOL] results. For the 1-3 tools most "
            "relevant to the question, write for each:\n"
            "**<tool name>** — one line on when/why to use it.\n"
            "```\n<the exact command(s) for THIS task, verbatim from the [TOOL] source — replace tldr-style "
            "<placeholder> tokens with a realistic value or keep them as <angle-bracket> placeholders>\n```\n"
            "then a citation to that tool's source. If the question is about operating ONE specific tool, make it a "
            "short NUMBERED workflow instead (step → fenced command → what it does). Never invent a command or flag, "
            "and never leave the Tools section empty. Do not reprint a command that already appears character for "
            "character earlier in the answer: show the commands that ADD something (another tool, other flags), and "
            "refer to an earlier one by name."
        )
    if caveat_hits:
        task += (
            "\n\nThe [CAVEAT] results are warnings pulled from the SAME source page as a command you may "
            "show (e.g. 'patched on Server 2019+', 'this locks accounts', 'deprecated/legacy'). If a "
            "[CAVEAT] clearly applies to a command in your answer, you MUST surface it as a ⚠ note "
            "placed IMMEDIATELY next to that command (right before or after its code block) — never bury "
            "it at the end, never drop it. Cite the [CAVEAT] source when you use it. If a [CAVEAT] does "
            "NOT clearly apply to any command you show, OMIT it entirely — do not force an unrelated warning in. "
            "In particular, a [CAVEAT] that names a DIFFERENT tool or a DIFFERENT version/OS than the command it "
            "would sit beside does NOT apply (e.g. a 'JuicyPotato is patched on 2019' warning does NOT belong next "
            "to a GodPotato or PrintSpoofer command) — drop it rather than attach it to the wrong command."
        )
    if note_hits:
        task += (
            "\n\nTwo kinds of results come from the reader's OWN notes folder. [MY NOTES] are their personal "
            "lab notes: box walkthroughs, the commands that worked for them, and gotchas they wrote "
            "down. [MY COURSE NOTES] are their study notes from courses they are working "
            "through (the result title shows which folder and module each one is "
            "from): the technique and commands as the course taught them. If any of these bear on the question, "
            "you MUST include a section headed exactly '## 📓 From your notes'. WHERE it goes: when the question is "
            "about the reader's own box or notes ('how did I root X', 'what did I use on X'), this section IS the "
            "answer and comes right after the lead; for every other question it comes AFTER the main command and "
            "the body sections, so the general answer is read first. In it, address the reader as 'you' and add "
"what is specific to THEM, as a bullet list (each bullet: a bold label naming the box or module, then "
            "what they recorded in your own words, then the command(s) EXACTLY as they ran them, with their real "
            "values, each in its own fenced block under the bullet — their command with their values is not a "
            "repeat of the generic one above, so always show it). State only what the note text itself says — no "
            "inferred history. For [MY NOTES], tell them what they already recorded: "
            "which box or note it comes from, the exact command(s) they ran, and any lesson or mistake they noted. "
            "For [MY COURSE NOTES], tell them what the module taught for this situation: name the module and "
            "section, give the commands and what to look for. Put every command verbatim in its own fenced "
            "block and cite the note it came from. Lead with [MY NOTES] when both apply, since that is what "
            "actually worked for them. Their notes are a personal record, not an authority: if a note disagrees "
            "with a reference source, show both and say which is which. Outside that section, build the answer "
            "from the other results as usual. If NONE of these results are relevant to the question, omit the "
            "section and do not mention notes."
        )
    if situation and not explain:
        task += (
            "\n\nBefore you write, remember the order for THIS answer, because it is a situation question: the lead "
            "sentence, then IMMEDIATELY the line \"**For your situation** (built for your details):\" with its ONE "
            "fenced command built for the reader's facts, then the four bullets, then \"## Other Options\". The "
            "sections asked for above (notes, tools, warnings) come after that, never instead of it. The \"For your "
            "situation\" block is required whenever the search results contain a command that fits; only when they "
            "contain none do you say so in the lead and leave the block out. A situation answer has NO \"**Example:**\" "
            "block: the \"For your situation\" command already carries the reader's values, so an Example would only "
            "print it a second time. Write the four bullets and every \"Other Options\" line the way the worked bullet in your "
            "instructions is written: the fact itself, addressed to \"you\", in your own words."
        )
    if explain:
        # Explain mode REPLACES the layout reminder (which asks for every command) rather than adding to it.
        task = (
            "Write the answer now, grounded only in the search results above. EXPLAIN MODE IS ON: the reader "
            "wants to understand what to do, not a list of commands, so the usual layout and the completeness "
            "rule do NOT apply to this answer. Write a guided walkthrough in plain words, in this order: one "
            "lead sentence; '## What You Are Looking At' (2-4 bullets on what this is and why it matters "
            "here); '## What To Do' as numbered steps that explain the reasoning — what to check first and "
            "why, how to read the result, what each outcome means, what to do next; '## Watch Out For' (the "
            "mistakes and warnings the sources mention). HARD LIMIT: at most TWO fenced code blocks in the "
            "whole answer, each holding one command — the one or two the reader must run first. Every other "
            "tool, flag, or alternative is described in words by name, without printing its command and "
            "without a code block; that includes anything from the reader's notes. No 'Variations', 'Other "
            "Options', 'Fill in:' or 'Example:' parts. If the reader's notes bear on it, add at most two "
            "bullets under '## 📓 From your notes', in words. End with this exact line: "
            "_Turn off Explain to see every command from the sources._"
        )
    task += target_text(target, explain=explain)
    user_content = blocks + [{
        "type": "text",
        "text": f"Question: {query}\n\n{task}",
    }]

    kwargs = dict(
        model=model,
        max_tokens=CFG["generation"]["max_tokens"],
        # the long, fixed instructions are a stable prefix -> cache them (the sources vary per query)
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        output_config={"effort": CFG["generation"].get("effort", "low")},
        messages=[{"role": "user", "content": user_content}],
    )
    think = _thinking_for(model)
    if think is not None:
        kwargs["thinking"] = think  # off for haiku/sonnet; omitted (adaptive) for opus
    got_text = False
    parts = []
    pending = []      # citations of the text block being streamed; released when that block ends
    # Deterministic wording clean-up while the text streams (polish.py): "we/our" -> "you/your", "The sources show
    # that X" -> "X". Prose only: fenced blocks and inline code pass through untouched. config generation.polish.
    pol = StreamPolisher(enabled=bool(CFG["generation"].get("polish", True)))

    fed = 0           # characters of model text received
    waiting = []      # [(fed at the end of the cited block, [citation events])]: sent once that text has gone out

    def emit(units):
        """Token events for what the polisher released, each followed by the citations whose text is now
        fully out. The polisher holds back the sentence being written (its rules need the whole sentence),
        so a citation follows the sentence that holds the end of its text: same line, never before it."""
        for text, consumed in units:
            if text:
                parts.append(text)
                yield {"type": "token", "text": text}
            while waiting and waiting[0][0] <= consumed:
                for c in waiting.pop(0)[1]:
                    yield c
    try:
        with client().messages.stream(**kwargs) as stream:
            for event in stream:
                et = getattr(event, "type", None)
                if et == "content_block_start":
                    # Haiku sometimes reasons before writing even with thinking disabled (seen on
                    # comparison questions, ~8s). Tell the page so the wait is not dead air.
                    if getattr(getattr(event, "content_block", None), "type", None) == "thinking":
                        yield {"type": "status", "stage": "thinking", "detail": "working out the answer"}
                    continue
                if et == "content_block_stop":
                    # The API sends a block's citations BEFORE its text. Hold them until the block
                    # closes so the page can put the source chip after the sentence it supports.
                    if pending:
                        waiting.append((fed, pending))
                        pending = []
                        for ev in emit([("", pol.consumed)]):      # its text may already be out: then send it now
                            yield ev
                    continue
                if et != "content_block_delta":
                    continue
                delta = event.delta
                dt = getattr(delta, "type", None)
                if dt == "text_delta":
                    got_text = True
                    fed += len(delta.text)
                    for ev in emit(pol.feed_units(delta.text)):
                        yield ev
                elif dt == "citations_delta":
                    c = delta.citation
                    pending.append({"type": "citation", "citation": {
                        "cited_text": getattr(c, "cited_text", None),
                        "source": getattr(c, "source", None),
                        "title": getattr(c, "title", None),
                        "index": getattr(c, "search_result_index", None),
                    }})
            if pending:
                waiting.append((fed, pending))
                pending = []
            for ev in emit(pol.finish_units() + [("", fed)]):
                yield ev
            final = stream.get_final_message()
            stop_reason = getattr(final, "stop_reason", None)
            refused = stop_reason == "refusal"
            # Sonnet/Opus refuse offensive-security content (cyber safeguard). Fall back to the
            # default model (Haiku), which has no such classifier, so the user always gets an answer.
            if refused and not got_text and _depth == 0:
                fb = CFG["generation"]["default_model"]
                if fb != model:
                    for ev in stream_overview(query, hits, tool_hits=tool_hits, web_hits=web_hits,
                                              caveat_hits=caveat_hits, model=fb, include_private=include_private, _depth=1,
                                              note_hits=note_hits, explain=explain, situation=situation, target=target):
                        yield ev
                    return
            if refused and not got_text:
                cat = getattr(getattr(final, "stop_details", None), "category", None)
                tag = f" ({cat} safeguard)" if cat else ""
                yield {"type": "token",
                       "text": f"_{model} declined this query{tag}. Try rephrasing, or use the Keyword tab for the raw sources._"}
            # STRUCTURAL grounding backstop: flag any fenced command whose binary/flags are not
            # traceable to the retrieved sources, regardless of what the prompt did.
            if got_text:
                src_texts = [(h.get("text") or "") for h in (list(hits) + list(tool_hits or []) + list(web_hits or []) + list(caveat_hits or []) + list(note_hits or []))
                             if not (h.get("private") and not include_private)]
                # Always report: `checked` = how many command lines were examined, so the page can
                # say "N commands traced to sources" — and stays silent (checked=None) if the
                # checker itself failed, rather than implying a pass.
                try:
                    answer = "".join(parts)
                    unver = validate.unverified_commands(answer, src_texts)
                    checked = len({validate._norm(c) for c in validate._command_lines(answer)})
                    yield {"type": "validation", "unverified": unver, "checked": checked}
                except Exception:
                    yield {"type": "validation", "unverified": [], "checked": None, "failed": True}
            usage = None
            try:
                usage = final.usage.model_dump()
            except Exception:
                pass
            # max_tokens = the answer was cut off mid-way; the page offers a regenerate.
            done = {"type": "done", "usage": usage, "stop_reason": stop_reason,
                    "truncated": stop_reason == "max_tokens"}
            # Situation layout was asked for but the answer came back without its "For your situation"
            # command (the model slid into the topic layout). Tell the page so it can say so and offer a
            # re-run, instead of the reader wondering where the tailored command went.
            if situation and not explain and got_text and not refused and situation_missing(query, "".join(parts)):
                done["situation_missing"] = True
            yield done
    except Exception as e:
        for ev in emit(pol.finish_units() + [("", fed)]):     # the connection broke mid-answer: what was held back goes out first
            yield ev
        yield {"type": "error", "message": f"{type(e).__name__}: {e}"}
        yield {"type": "done", "usage": None, "stop_reason": "error", "truncated": False}
