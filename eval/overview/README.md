# Overview (answer-writing) test loop

Used on 2026-11-22 to reshape the AI Overview into the Google-style layout. No server needed.

    cd foothold
    PYTHONPATH=. ./venv/bin/python eval/overview/gen_bench.py /tmp/out all     # 22 questions, ~22 Haiku calls
    python3 eval/overview/lint.py /tmp/out                                     # structural checks, no model calls
    python3 eval/overview/dups.py /tmp/out                                     # commands repeated within an answer

- `queries.json`: q01-q12 were used while tuning the instructions; h01-h10 are held out. Judge changes on h*.
- `gen_bench.py` caches retrieval in `retr_cache.pkl` beside it, so repeated runs only cost the model call.
  Delete that file after changing retrieval or re-indexing.
- `lint.py` reports: lead length, words before the first command, sections that are not lists, repeated
  commands, Fill-in coverage, dangling Example, "Source:" lines, validator misses, cut-off answers.
- `../retrieval_battery.py`: 102 box-name and synonym-trigger cases (must stay 102/102):
  `PYTHONPATH=. ./venv/bin/python eval/retrieval_battery.py`

## Added 2026-11-23

    PYTHONPATH=. ./venv/bin/python eval/overview/gen_bench.py /tmp/out all        # now 28 questions (s01-s06 = situation)
    python3 eval/overview/voice.py /tmp/out [-v]                                   # "the sources ...", we/our, copied sentences, repeated commands
    PYTHONPATH=.:eval/overview ./venv/bin/python eval/overview/situation_repeat.py /tmp/sit 3    # each situation question 3x: is the block there?
    PYTHONPATH=. ./venv/bin/python eval/test_live_notice.py                        # web-tier notice + cache, everything stubbed
    PYTHONPATH=. ./venv/bin/python eval/test_situation_flag.py                     # when the "missing situation command" flag is raised

- `lint.py` also reports `SITUATION-BLOCK-MISSING` and `situation:has-example`, and its bold-lead check now
  catches a bolded sentence with a bold term inside it.
- Do not use generation effort `medium` to chase style: Haiku starts thinking and the first word arrives after
  17-21 s in about half the answers (measured on s01-s06), with no gain in voice.py.

## Page tests (eval/page-tests, node + playwright-core, no model calls)

    cd eval/page-tests && python3 dev_server.py &        # serves ./index.html (a symlink to static/index.html) on :8099, needs the Foothold server on :8080
    node test_unit.js; node test_render.js; node test_behaviour.js; node test_1123.js; node smoke.js
    # the whole render test over FRESH answers (any gen_bench / situation_repeat folder):
    FOOTHOLD_STREAMS=$(python3 make_fresh_streams.py /tmp/out) node test_render.js; python3 make_fresh_streams.py --clean

## Added 2026-11-23 (repeats + wording)

    PYTHONPATH=. ./venv/bin/python eval/test_polish.py /tmp/out          # wording clean-up: commands untouched, any chunking, 400 fuzz documents
    PYTHONPATH=. ./venv/bin/python eval/test_stream_order.py             # fake model stream: text complete, citations after their sentence
    cd eval/page-tests && node count_repeats.js /tmp/out                 # commands the reader SEES twice (needs dev_server.py running)
    node count_repeats.js /tmp/out old.html                              # same, on an older copy of the page placed in eval/page-tests/ (before/after)
    node export_visible.js /tmp/out /tmp/visible                         # each answer as displayed, as plain text (for judging)

- `variant_voice.py` is the record of the prompt variant that was adopted (worked example instead of forbidden
  phrases); `FOOTHOLD_VARIANT=<module>` in gen_bench.py tests a new variant without touching generate.py.
- Compare batches, not single answers: the same prompt gave 22-33 "the sources" sentences per 28 answers from run to run.

## Added 2026-11-23 (late): notes gate, My target, web sizing

    PYTHONPATH=. ./venv/bin/python eval/test_notes_gate.py                # phrase pass of the notes gate + checklist ranking (real index, no model)
    cd eval/page-tests && node test_target.js                            # "My target" panel: fill rules, privacy of the request, copy, phone width
    node count_target.js /tmp/out                                        # how many boxes of a folder of answers get the saved values
    FOOTHOLD_TARGET='{"ip":"10.10.10.5","user":"svc_sql","password":true}' ./venv/bin/python eval/overview/gen_bench.py /tmp/out all   # answers written for a target
    PYTHONPATH=. ./venv/bin/python eval/overview/web_size_ab.py eval/overview/runs/x 12 && PYTHONPATH=. ./venv/bin/python eval/overview/web_size_ab.py eval/overview/runs/x judge   # sized vs fixed web pass, blind
    cd eval/page-tests && node test_history.js                           # History panel: saved answers reopen without a model call, 24-hour expiry, clear
