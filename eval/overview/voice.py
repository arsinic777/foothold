"""Voice + repetition check of captured answers (no model calls). Counts, per answer:
  narr   sentences that talk ABOUT the sources ("the sources show/use/warn ...", "the source's example",
         "based on the sources", "the search results ...") instead of stating the fact
  gap    sentences saying the sources do NOT hold something: the instructions REQUIRE these, so they are
         counted apart and are not a fault
  we     "we / us / our" in the prose, any casing (the answer must speak as "you")
  lifted prose sentences sharing 8+ consecutive words with a retrieved source (copied, not reworded);
         inline `code` is required to be verbatim, so words inside it never count
  dupblk fenced blocks identical to an earlier block
  dupcmd command lines that appear in two or more fenced blocks
Usage: python3 eval/overview/voice.py <answers dir> [retrieval pickle] [-v]
The pickle is gen_bench's retr_cache.pkl (default) or situation_repeat's <outdir>/retr.pkl; without
one that covers an answer, `lifted` is reported as "-"."""
import glob, os, pickle, re, sys
args = [a for a in sys.argv[1:] if a != "-v"]; verbose = "-v" in sys.argv
d = args[0]
S = os.path.dirname(os.path.abspath(__file__))
cp = args[1] if len(args) > 1 else (os.path.join(d, "retr.pkl") if os.path.exists(os.path.join(d, "retr.pkl")) else os.path.join(S, "retr_cache.pkl"))
cache = pickle.load(open(cp, "rb")) if os.path.exists(cp) else {}
# Any mention of the sources as such. A fixed verb list (the first version) missed "the sources use/warn/suggest",
# "the source's example", "based on the sources", "the results don't give" - a third of the real cases.
MENTION = re.compile(
    r"(?<!data )(?<!log )(?<!event )(?<!open )\bsources\b(?!-)"                       # plural: "the sources ...", "GTFOBins sources give"
    r"|\b(?:the|this|that|same|cited|one|another|each|its) (?:[\w-]+ ){0,3}(?<!page )(?<!data )(?<!open )source(?:'s)?"
    r" (?:show|say|state|list|describe|cover|mention|include|give|note|indicate|document|present|recommend|demonstrate|confirm|explain|contain|provide|use|warn|suggest|ha[sv]e?|example|command|form|page|version)s?\b"
    r"|\bsource's\b|\bsearch results\b|\bthe results (?:show|say|give|list|do not|don't|also)\b", re.I)
GAPNEG = re.compile(r"\b(?:can'?t find|cannot find|do not|don't|does not|doesn't|did not|didn't|lacks?|nothing|not (?:include|contain|cover|show|describe|mention|give|list|document|explicitly)"
                    r"|no (?:\w+ ){0,2}(?:command|example|mention|coverage|path|step|detail)s?)\b", re.I)
FIXED = re.compile(r"\(adapted from the sources\)|_Turn off Explain to see every command from the sources\._", re.I)   # labels the instructions dictate
WE = re.compile(r"(?i:\b(?:we|our|ours)\b)|\bus\b")
N = 8
def words(s):
    """One normalisation for BOTH sides (answer sentence and source text): markup characters go, tokens lose
    trailing punctuation. `¤` stands for an inline code span and matches nothing in a source."""
    return [w.rstrip(".,;:!?'") for w in re.findall(r"¤|[a-z0-9][a-z0-9'./:-]*", re.sub(r"[*_`]", "", s.lower()))]


def src_grams(entry):
    hs = []
    if isinstance(entry, dict):
        for k in ("hits", "thits", "nhits", "cav"): hs += entry.get(k) or []
    else:
        for g in entry: hs += g or []
    grams = set()
    for h in hs:
        w = words(h.get("text") or "")
        grams.update(tuple(w[i:i + N]) for i in range(len(w) - N + 1))
    return grams


rows = []
for f in sorted(glob.glob(d + "/*.md")):
    t = open(f).read()
    body = t.split("\n# Q:", 1)[-1].split("\n", 1)[1] if "# Q:" in t else t
    blocks = [b.strip() for b in re.findall(r"```[^\n]*\n(.*?)```", body, re.S)]
    prose = FIXED.sub(" ", re.sub(r"```[^\n]*\n.*?```", "\n", body, flags=re.S))
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", prose) if len(s.split()) >= 4]
    about = [s for s in sents if MENTION.search(s)]
    gap = [s for s in about if GAPNEG.search(s)]
    narr = [s for s in about if not GAPNEG.search(s)]
    we = [s for s in sents if WE.search(re.sub(r"`[^`]*`", "", s))]
    qid = os.path.basename(f)[:3]
    lifted = None
    if qid in cache:
        g = src_grams(cache[qid]); lifted = []
        for s in sents:
            w = words(re.sub(r"`[^`]*`", " ¤ ", s))
            if any(tuple(w[i:i + N]) in g for i in range(len(w) - N + 1)): lifted.append(s)
    seen, dupblk = set(), 0
    for b in blocks:
        dupblk += b in seen; seen.add(b)
    count = {}
    for b in blocks:
        for ln in {l.strip() for l in b.split("\n") if l.strip() and not l.strip().startswith("#") and len(l.strip()) > 6}:
            count[ln] = count.get(ln, 0) + 1
    dupcmd = [k for k, v in count.items() if v > 1]
    rows.append((os.path.basename(f)[:-3], len(body.split()), narr, we, lifted, dupblk, dupcmd, gap))
    lf = "-" if lifted is None else len(lifted)
    print(f"{rows[-1][0]:8s} {rows[-1][1]:4d}w | narr {len(narr)} (+{len(gap)} gap) | we {len(we)} | lifted {lf} | dupblk {dupblk} | dupcmd {len(dupcmd)}")
    if verbose:
        for tag, xs in (("narr", narr), ("gap", gap), ("we", we), ("lifted", lifted or []), ("dupcmd", dupcmd)):
            for x in xs: print(f"      {tag}: {x[:150]}")
n = len(rows) or 1
L = [r for r in rows if r[4] is not None]
print(f"--- {os.path.basename(d.rstrip('/'))}: {len(rows)} answers | avg {sum(r[1] for r in rows)//n}w | narr {sum(len(r[2]) for r in rows)} "
      f"(in {sum(1 for r in rows if r[2])} answers; {sum(len(r[7]) for r in rows)} required gap statements not counted) | we {sum(len(r[3]) for r in rows)} | lifted {sum(len(r[4]) for r in L)} (in {sum(1 for r in L if r[4])} of {len(L)}) "
      f"| dupblk {sum(r[5] for r in rows)} | dupcmd {sum(len(r[6]) for r in rows)} (in {sum(1 for r in rows if r[6])} answers)")
