"""Post-generation command grounding validator — the STRUCTURAL guarantee that the answer never
presents a command/flag the retrieved sources don't contain (the prompt is the first line of
defence; this is the backstop). Extracts every fenced-code command, and checks its binary and
flag NAMES against the retrieved source texts (whitespace-normalized). Anything whose binary/flags
are absent from all sources is returned as 'unverified' so generate.py can mark it — it is NOT
proof the command is wrong, only that it is not traceable to the sources the answer was built on."""
import re

_FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)
_INLINE = re.compile(r"`([^`\n]+)`")
# a flag NAME: one or two dashes then letters (single-dash-joined letter groups for long flags),
# WITHOUT any attached value — so -T4 -> -T, -p1-65535 -> -p, -p- -> -p, --max-rate -> --max-rate.
_FLAG = re.compile(r"(?<![\w-])(--?[A-Za-z]+(?:-[A-Za-z]+)*)")
# shell builtins / interpreters / common UNIX utilities the model may legitimately add — never
# treated as an "invented binary" (pentest TOOLS are NOT listed here: they must be grounded).
_SHELL = {"sudo", "sh", "bash", "zsh", "env", "python", "python2", "python3", "perl", "ruby", "php",
          "node", "cd", "export", "echo", "printf", "cat", "for", "while", "if", "then", "do", "done",
          "fi", "case", "esac", "grep", "egrep", "awk", "sed", "cut", "tr", "sort", "uniq", "head",
          "tail", "tee", "xargs", "curl", "wget", "nc", "ncat", "ssh", "scp", "sftp", "cp", "mv", "rm",
          "mkdir", "rmdir", "chmod", "chown", "set", "unset", "source", "eval", "time", "watch",
          "proxychains", "proxychains4", "git", "pip", "pip3", "sleep", "kill", "ls", "ps", "find",
          "which", "whereis", "test", "wc", "tar", "gzip", "gunzip", "zip", "unzip", "base64", "xxd",
          "od", "strings", "file", "jq", "dig", "nslookup", "host", "ip", "ifconfig", "ss", "netstat",
          "ping", "mount", "umount", "df", "du", "date", "id", "whoami", "uname", "hostname", "pwd",
          "touch", "ln", "read", "openssl", "md5sum", "sha1sum", "sha256sum", "tcpdump", "comm",
          "paste", "seq", "yes", "nohup", "true", "false", "exit", "column", "tmux", "screen"}
# leading wrappers to skip over when locating the real binary of a command
_PREFIX = {"sudo", "env", "time", "watch", "proxychains", "proxychains4", "xargs", "nohup",
           "timeout", "stdbuf", "nice", "ionice", "command"}
# pipeline / command separators — a line is split into segments, each with its own binary
_SEP = re.compile(r"\s*(?:\|\||&&|[|;&])\s*")


def _norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def _present(token, blob):
    """token present as a whole token (not a substring of a longer word)."""
    return re.search(r"(?<![\w-])" + re.escape(token) + r"(?![\w-])", blob) is not None


def _flag_present(flag, blob):
    """flag NAME present, not immediately followed by another LETTER — so -p matches -p-, -p 80,
    -p1; -T matches -T4; but -p does NOT match -port and -T does NOT match -Table."""
    return re.search(r"(?<![\w-])" + re.escape(flag) + r"(?![A-Za-z])", blob) is not None


def _flag_ok(flag, blob):
    if _flag_present(flag, blob):
        return True
    # clustered short flags (e.g. -sVC) are grounded if each letter appears inside some short flag
    if not flag.startswith("--") and len(flag) > 2:
        return all(re.search(r"-[A-Za-z]*" + re.escape(ch), blob) for ch in flag[1:])
    return False


def _command_lines(answer):
    """Candidate command lines: each non-empty, non-comment line inside a fenced block (backslash
    continuations joined so a continuation isn't read as a new command), plus inline-code spans
    that look like a mini-command."""
    lines = []
    for block in _FENCE.findall(answer):
        joined, acc = [], ""
        for ln in block.splitlines():
            acc = (acc + " " + ln.strip()) if acc else ln
            if acc.rstrip().endswith("\\"):
                acc = acc.rstrip()[:-1].rstrip()
            else:
                joined.append(acc)
                acc = ""
        if acc:
            joined.append(acc)
        for ln in joined:
            ln = ln.strip()
            if ln and not ln.startswith("#"):
                lines.append(ln)
    for span in _INLINE.findall(answer):
        s = span.strip()
        if _binary(s) and _FLAG.search(s):   # a full inline command (binary + flag), NOT a bare
            lines.append(s)                  # flag/fragment like `-hashes` or `-m 13100` (chaining notes)
    return lines


def _binary(ln):
    """The command's binary: the first bareword token that isn't a leading wrapper (sudo/env/...)
    or a flag/path/value. Returns None if none qualifies (so we don't check a flag as a binary)."""
    toks = ln.split()
    i = 0
    while i < len(toks):
        t = toks[i].strip("`$()")
        if t.lower() in _PREFIX:
            i += 1
            continue
        if t.startswith("-") or "=" in t or "/" in t or not re.match(r"[A-Za-z]", t):
            return None
        return t
    return None


def unverified_commands(answer, source_texts):
    """Return [{command, missing}] for command lines whose binary/flags are not traceable to any
    source. If there are NO sources but the answer still shows commands, EVERY command is marked
    unverified — the backstop must not silently pass when nothing grounds the answer."""
    blob = _norm(" \n ".join(t or "" for t in source_texts))
    cmds = _command_lines(answer)
    if not blob:
        uniq, seen = [], set()
        for c in cmds:
            k = _norm(c)
            if k and k not in seen:
                seen.add(k)
                uniq.append({"command": c, "missing": ["(no sources retrieved)"]})
        return uniq
    out, seen = [], set()
    for ln in cmds:
        key = _norm(ln)
        if key in seen:
            continue
        seen.add(key)
        missing = []
        for seg in _SEP.split(ln):     # process each pipeline segment against its own binary
            seg = seg.strip()
            if not seg:
                continue
            b = _binary(seg)
            if b is not None and b.lower() in _SHELL:
                continue               # shell/coreutil plumbing: its flags are standard, not pentest substance
            if b and re.fullmatch(r"[A-Za-z][\w.-]*", b):
                if not _present(b, blob) and not _present(b.lower(), blob):
                    missing.append(b)
            for flag in _FLAG.findall(seg):
                if not _flag_ok(flag, blob):
                    missing.append(flag)
        if missing:
            out.append({"command": ln, "missing": sorted(set(missing))})
    return out
