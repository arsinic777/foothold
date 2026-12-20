"""ADOPTED into generate.py on 2026-11-23 (so apply() no longer finds the old text; kept as the record of what was
tested: 56 answers each, answers that talk about "the sources" 32 -> 16, no grounding regression).
Prompt variant for the wording test of 2026-11-23: ONE worked example instead of a list of forbidden
phrases (small models imitate an example better than they obey a rule, and quoting the forbidden phrases
puts them in front of the model), and no "sources" wording in the text the model is told to print.
Used by gen_bench.py when FOOTHOLD_VARIANT=variant_voice is set; apply(generate) patches the loaded module only."""

OLD_VOICE_START = 'Voice: short, plain sentences of your own, present tense, second person ("you").'
OLD_VOICE_END = 'No closing summary and no closing question.'
NEW_VOICE = '''Voice: short, plain sentences of your own, present tense, second person ("you"). Write as someone who knows the material: state each fact directly and let the citation after the sentence carry where it came from. The reader never sees your search results as a group, so a phrase that points at them tells the reader nothing; the fact itself is the sentence. Never copy a sentence from a result: reword it (a reworded sentence keeps its citation), and speak to "you", never as "we", "us" or "our".

How one bullet is written. A result reads: "In this example we will copy our file to the server. We can use scp for this: scp report.txt bob@10.0.0.5:/tmp/ . Note that we need to put the username before the host." The bullet written from it:

    - **Copy over SSH:** scp sends a file to any host you can log in to; the account name goes before the host.

    ```
    scp report.txt bob@10.0.0.5:/tmp/
    ```

That bullet states the fact, speaks to "you", keeps the command out of the sentence (it is in its block, once), and says nothing about where the fact was found. Every sentence of the answer is written that way. Start DIRECTLY with the answer: no meta-commentary, no plan, no "Source:" line, no closing summary and no closing question.'''

SWAPS = [
    ('e.g. "The retrieved sources don\'t include this exact command; try the 🌐 Web mode."',
     'e.g. "This exact command is not in your corpus; try the 🌐 Web mode."'),
    ('**For your situation** (adapted from the sources):', '**For your situation** (built for your details):'),
]
REMINDER_OLD_START = 'Write the four bullets and every \\"Other Options\\" line as plain facts'
TASK_SWAPS = [
    ('\\"**For your situation** (adapted from the sources):\\"', '\\"**For your situation** (built for your details):\\"'),
]


def apply(generate):
    s = generate.SYSTEM
    a, b = s.index(OLD_VOICE_START), s.index(OLD_VOICE_END) + len(OLD_VOICE_END)
    s = s[:a] + NEW_VOICE + s[b:]
    for old, new in SWAPS:
        assert old in s, old[:50]
        s = s.replace(old, new)
    generate.SYSTEM = s
    # the task text is built inside stream_overview from string literals: patch them through a wrapper
    orig = generate.stream_overview
    label_old, label_new = "(adapted from the sources)", "(built for your details)"
    voice_old = ('Write the four bullets and every "Other Options" line as plain facts in your own words, addressed to "you": '
                 'say "Evil-WinRM takes the NT hash with `-H`", never "the sources show that ...", "the sources say ..." or '
                 '"another tool we can use ..." — the citation already names the source, and a sentence copied from a source '
                 '(the giveaway is "we", "our", "in this example") must be reworded before it goes in.')
    voice_new = ('Write the four bullets and every "Other Options" line the way the worked bullet in your instructions is '
                 'written: the fact itself, addressed to "you", in your own words.')

    class _Msgs:
        def __init__(self, inner): self._i = inner
        def stream(self, **kw):
            for m in kw.get("messages", []):
                for blk in m.get("content", []):
                    if isinstance(blk, dict) and blk.get("type") == "text":
                        t = blk["text"]
                        assert voice_old in t or "SITUATION" not in t, "reminder text not found"
                        blk["text"] = t.replace(label_old, label_new).replace(voice_old, voice_new)
            kw["system"] = [dict(x, text=generate.SYSTEM) for x in kw["system"]]
            return self._i.stream(**kw)

    class _Client:
        def __init__(self, inner): self.messages = _Msgs(inner.messages)

    real_client = generate.client
    generate.client = lambda: _Client(real_client())
