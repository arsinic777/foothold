"""generate.stream_overview with a FAKE model stream (no API call): the wording clean-up holds back the sentence
being written, so check that nothing is lost and that every citation still arrives after its text, on the
line of the text it supports.     PYTHONPATH=. ./venv/bin/python eval/test_stream_order.py"""
import os, random, sys
from types import SimpleNamespace as NS
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import generate
from foothold_config import CFG
from polish import polish
fails = 0


def ok(name, cond, detail=""):
    global fails
    fails += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))


def fake(blocks, rng, fail_after=None, stop="end_turn"):
    """blocks = [(text, cited?)] -> the event sequence the SDK yields (a block's citation comes BEFORE its text)."""
    evs = []
    for bi, (text, cited) in enumerate(blocks):
        evs.append(NS(type="content_block_start", content_block=NS(type="text")))
        if cited:
            evs.append(NS(type="content_block_delta", delta=NS(type="citations_delta", citation=NS(cited_text="x", source=f"src{bi}", title="t", search_result_index=bi))))
        i = 0
        while i < len(text):
            n = rng.choice((1, 2, 4, 7, 15, 40))
            evs.append(NS(type="content_block_delta", delta=NS(type="text_delta", text=text[i:i + n]))); i += n
        evs.append(NS(type="content_block_stop"))

    class Stream:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self):
            for k, e in enumerate(evs):
                if fail_after is not None and k == fail_after: raise RuntimeError("connection dropped")
                yield e
        def get_final_message(self): return NS(stop_reason=stop, usage=NS(model_dump=lambda: {"input_tokens": 1, "output_tokens": 1}))
    return NS(messages=NS(stream=lambda **kw: Stream()))


def run(blocks, rng, **kw):
    generate.client = lambda: fake(blocks, rng, **kw)
    acc, cites, types = "", [], []
    for ev in generate.stream_overview("how do i list shares", [{"text": "smbclient -L //host -N lists shares", "url": "u", "title": "t"}]):
        types.append(ev["type"])
        if ev["type"] == "token": acc += ev["text"]
        elif ev["type"] == "citation": cites.append((ev["citation"]["source"], len(acc)))
    return acc, cites, types


line_of = lambda text, off: text[:off].rstrip("\n").count("\n")
BLOCKS = [
    ("To list the shares we can use **smbclient**. ", False),
    ("The sources show that a null session often works, ", False), ("and we connect without a password.", True),
    ("\n\n```\nsmbclient -L //10.10.10.5 -N\n```\n\n", False),
    ("## Other Options\n\n- **Guest:** ", False), ("Our guest login may list more, as the sources describe.", True),
    ("\n\n```\nsmbclient -L //10.10.10.5 -U guest%\n```\n\n- **Map permissions:** ", False), ("smbmap shows us what we can read", True), (" and write.", True),
    ("\n\n```\nsmbmap -H 10.10.10.5\n```\n", False),
]
raw = "".join(t for t, _ in BLOCKS)
ends, pos = {}, 0
for bi, (t, c) in enumerate(BLOCKS):
    pos += len(t)
    if c: ends[f"src{bi}"] = pos
for polish_on in (True, False):
    CFG["generation"]["polish"] = polish_on
    for seed in range(40):
        acc, cites, types = run(BLOCKS, random.Random(seed))
        want = polish(raw) if polish_on else raw
        if acc != want: ok(f"text complete and as polished (polish={polish_on}, seed {seed})", False, repr(acc[:160])); break
        bad = [(s, o) for s, o in cites if line_of(acc, o) != line_of(raw, ends[s])]
        if bad or len(cites) != len(ends): ok(f"citations on the line of their text (polish={polish_on}, seed {seed})", False, (bad, len(cites))); break
        if [s for s, _ in cites] != sorted(ends, key=ends.get): ok(f"citations in order (seed {seed})", False, cites); break
        if types[-1] != "done" or "validation" not in types: ok("validation + done still sent", False, types[-4:]); break
    else:
        ok(f"40 random chunkings, polish={polish_on}: text complete, {len(ends)} citations each on the line of its text, in order", True)
CFG["generation"]["polish"] = True
acc, cites, types = run(BLOCKS, random.Random(1))
ok("the clean-up really ran in the stream", "you can use" in acc and "The sources show that" not in acc and "smbclient -L //10.10.10.5 -N" in acc, acc[:200])
# connection drops mid-answer: what was held back still goes out, then error + done
for cut in (5, 12, 20, 31):
    acc, cites, types = run(BLOCKS, random.Random(3), fail_after=cut)
    if not (types[-2:] == ["error", "done"] and raw.replace("we can", "you can").startswith(acc[:20]) and len(acc) > 0): ok(f"stream error at event {cut}", False, (types[-3:], acc[-60:])); break
else:
    ok("a dropped connection still delivers the text received so far, then error + done", True)
acc, _, types = run([("Not in your corpus.", False)], random.Random(0))
ok('"Not in your corpus." passes through exactly', acc == "Not in your corpus.", acc)
print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
