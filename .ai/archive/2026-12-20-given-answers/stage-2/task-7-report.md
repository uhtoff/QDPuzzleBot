# Task 7 report

Commit 3771beb1 on given-answers-2 (not pushed). Docs only.

## Written
- docs/commands.md: mini forms added to the rows of !feeds, !feeds_only, !remove_from, !feeds_nothing, !feeds_something, !feeders (in a mini's thread), !given (shows placements); !add_given row's "later release" text now points at !feeds MINI ANSWER. One example each.
- docs/user-guide.md "Given answers": what sorting is for, a *Sorting them onto minis, from Discord* list, closing line that the sheet tab and dashboard panel come later. No headings renamed. `node build-guide.mjs` finished (15 pages).
- AGENTS.md: hidden-Minimeta-group paragraph after the stage 1 paragraph. Live-DB list: added test_given_mini_group_lifecycle.py. Count before 43 files (all unique), after 44 (all unique), two columns re-paired. test_web_given_placements.py NOT added: it is a mostly-mocked file with one live test, and the list is by convention not exhaustive (23 other files that touch mydb/live_hunt_id are unlisted, e.g. test_delete_minis_live_db.py); test_web_mini_reads_live_db.py is listed because it is wholly live.
- docs/PLANS.md: "Given answers, stage 2: to check on test" after the stage 1 block; the check-2a (d) one-line note in the "Where things are run" paragraph (stage 2a block).

## Hand-test state (S = Split Pea, O = Oxtail)
| after | S | O |
|---|---|---|
| setup | - | - |
| 1 | BAKER | ARIEL |
| 2a / 2b / 2c | ARIEL,BAKER / ARIEL,BAKER / BAKER | ARIEL / - / ARIEL |
| 3 | BAKER | ARIEL |
| 4 | BAKER | ARIEL,BAKER |
| 5g / 5h | BAKER | ARIEL,BAKER,DELTA / ARIEL,BAKER (O expects 2, confirmed) |
| 6b | BAKER | BAKER, then ARIEL,BAKER |
| 6c, 6d, 7 | BAKER | ARIEL,BAKER |
| 8 (DELTA placed then removed) | BAKER | ARIEL,BAKER |
| 9 | BAKER | ARIEL,BAKER |
| 10 | BAKER,DELTA,EMBER | ARIEL,BAKER |
| 11 (Oxtail becomes mini 1) | gone | ARIEL,BAKER |
| 12 | gone | gone, none placed |

## Gates
- pytest: `timeout 590 $PY -m pytest tests/ -q` -> 6045 passed, 2 warnings (no skipped), 59.92s (load 0.19)
- ruff check: All checks passed!
- basedpyright: 0 errors, 0 warnings, 0 notes
- npm test: 81 files, 982 passed (982), 0 skipped
- npm run build: built in 3.98s

## Not confirmed from the code
- 6c: that `!partial PLUM` leaves Soup Test unsolved with expected raised to "2?" (read from record_partial; the reply text comes from the Notifier, not stated). The own-answer branches of the 6d question ("PLUM feeds nothing, so it's out of ..." / "back in ...") are existing code paths, run on a puzzle with minis; not seen in a test.
- 8: `!feeders` in the solved mini's archived thread: the code has no solved-check, but whether Discord/the bot can run it in an archived thread is unknown (script says to skip if not).
- 10: whether the second command waits for the lock or is answered at once (wait=True on !feeds); both should land either way.
- 11/12 SQL (hidden group gone, cascade count 0) written from the schema, not run. The step 1 note: a misspelled answer after a mini name is not read as a given answer and falls to the old group-code path; its reply is not documented.
- Check 13 mid-run use of check-2a post (at the end of 10) is my addition.
