"""Notes gate + checklist ranking checks against the real index (no network, no model).
    PYTHONPATH=. ./venv/bin/python eval/test_notes_gate.py
2026-11-23: a question whose term is written in the notes word for word gets those notes even when
the meaning gate says no ("what is the CIA triad"); off-topic questions still get none; a question
asking for a checklist is ranked against the question, so the checklist page comes back."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import retrieve

fails = 0


def ok(name, cond, detail=""):
    global fails
    fails += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))


for q in ("what is the CIA triad", "cia triad", "explain the cia triad and why it matters"):
    nh = retrieve.note_hits(q)
    ok(f"phrase in the notes -> notes shown: {q}", nh and all(h.get("phrase_match") for h in nh)
       and all("cia triad" in (h.get("text") or "").lower().replace("-", " ") for h in nh), [h.get("local_path") for h in nh])
for q in ("how to make pancakes with maple syrup", "best gaming mouse", "what is the capital city of france",
          "who won the world cup", "what is photosynthesis", "how do i fix my car engine"):
    ok(f"off-topic -> no notes: {q}", retrieve.note_hits(q) == [])
nh = retrieve.note_hits("how do i kerberoast with impacket")
ok("a normal how-to still goes through the meaning gate", nh and not any(h.get("phrase_match") for h in nh))
ok("term runs: stop words split, definition words dropped",
   retrieve._term_runs("what is the CIA triad") == [["CIA", "triad"]] and retrieve._term_runs("non-repudiation meaning") == [["non-repudiation"]]
   and retrieve._term_runs("what is defense in depth") == [] and retrieve._term_runs("nmap") == [], retrieve._term_runs("what is defense in depth"))

for q, want in (("windows privilege escalation checklist", "Checklist - Local Windows Privilege Escalation"),
                ("linux privilege escalation checklist", "Checklist - Linux Privilege Escalation")):
    heads = [(h.get("heading_path") or "") for h in retrieve.hybrid(q)]
    ok(f"checklist page in the top 3: {q}", any(want in h for h in heads[:3]), heads)
ok("checklist question: no synonym goal; ordinary privesc question keeps it",
   retrieve._rerank_goal("windows privilege escalation checklist") is None
   and "juicypotato" in (retrieve._rerank_goal("how do i escalate privileges on windows") or ""))
print(f"\n{'ALL PASS' if not fails else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
