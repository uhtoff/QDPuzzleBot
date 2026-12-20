# Task 6 report (docs, hand-test script, gates)

Commit: 015c1a6a on given-answers-3 (not pushed). Only AGENTS.md, docs/PLANS.md, docs/commands.md, docs/user-guide.md changed.

## Written
- docs/commands.md: `!rebuild_matching` row (where: hunt or puzzle channel; puzzle-branch replies; mini thread / no given answers falls back to the hunt tab); `!remove_sheet` refusal line; `!list_sheets` lists Matching.
- docs/user-guide.md ("Given answers"): the old last sentence ("sheet tab ... later release") replaced; new "The matching tab" bold-lead block (title, place, two tables and columns, grey rows, two totals, Notes + own columns after Notes, filter tip and warning, follows the puzzle, don't rename tables, cannot be removed, hand-deleted tab, what to do if out of date). No heading changed. `node build-guide.mjs` exit 0 ("wrote public/guide/ (15 pages ...)").
- AGENTS.md: "refreshes no sheet" corrected to "schedules the matching tab"; four bullets after the stage 2 paragraph: tab/layout/Table names/page_table_renames/MatchingLayout/header writers skip; refresh scheduling + debounce + not retried; lock rule; cost + hand-deleted/renamed Table behaviour. Live-DB list: tests/test_given_matching_sheet_store.py was already listed; 46 files before, 46 after, no duplicates (nothing added).
- docs/PLANS.md: "Given answers, stage 3: to check on test" after the stage 2 block (before Stage 2b): checks 0-17 (Part A) + 18 (Part B, files hunt) + 19 (post-check, check-2a.sh), with table states after each changing check.

## State walk (both tables after each check; C1 = Answers still needed, E1 = Unplaced)
Setup: Soup Test, minis Split Pea #1, Oxtail #2, no tab.
- 2: C1 0, E1 6. Upper: Split Pea 0, Oxtail 0 (Expected/Need blank). Lower: ARIEL BAKER CAROL DELTA EMBER FLINT, length 5, Assigned to blank.
- 3 (Oxtail ARIEL; 1 BAKER; Split Pea ARIEL): Split Pea 2, Oxtail 1; ARIEL "Split Pea, Oxtail", BAKER "Split Pea"; C1 0, E1 4.
- 4 (a-f): ends Split Pea 2; Oxtail 2, Expected 2, Need 0; ARIEL and BAKER both "Split Pea, Oxtail"; DELTA blank; C1 0, E1 4. Mid-values: 1/1, 3?/2 (C1 2), 2/1 (C1 1), 0, then -1 with C1 still 0.
- 5: CAROL "Feeds nothing"; E1 3.
- 6 (notes, Mine column, feeds_only BAKER, edit BAKER TWO (len 8), add GOLF, remove DELTA): Split Pea 1, Oxtail 2 (exp 2, need 0, note "needs stew"); rows ARIEL "Split Pea, Oxtail", BAKER TWO "Oxtail" (ask Bob, x1), CAROL "Feeds nothing" (x2), EMBER, FLINT, GOLF blank; E1 3.
- 7 (filter; EMBER to Split Pea; ARIEL taken off both): Split Pea 1 (EMBER), Oxtail 1 (need 1, C1 1); ARIEL blank; E1 3; warning "⚠ 1 unassigned hidden by a filter - reapply it" while the hidden row is unplaced.
- 8: `!given` six lines as listed in the script.
- 9: renames only; content unchanged after rename-back.
- 10 (ARIEL back on Oxtail, table renamed, rebuild): Split Pea 1, Oxtail 2 (need 0, C1 0); ARIEL "Oxtail"; E1 2.
- 11 (tab deleted, FLINT to Split Pea): notes/Mine gone; Split Pea 2 (EMBER, FLINT), Oxtail 2; E1 1 (GOLF).
- 13: Oxtail Answer STEW.
- 14: placement GOLF to Split Pea (Split Pea 3, E1 0), then removed (back to 13's state).
- 15: delete Split Pea: Oxtail only (STEW, 2, 2, 0, note "stays"); EMBER, FLINT blank; E1 3. delete_minis: upper empty; lower six rows, only CAROL "Feeds nothing"; E1 5.
- 16 (edit back to BAKER, re-add minis, ten placements): both minis Assigned 5; five answers "Split Pea, Oxtail", CAROL "Feeds nothing"; E1 0, C1 0.
- 17: tab gone with puzzle.

## Gates
- `timeout 600 $PY -m pytest tests/ -q`: 6141 passed, 2 warnings in 61.09s (no skipped reported; load 0.08).
- `$PY -m ruff check`: All checks passed!
- `basedpyright --pythonpath $PY bot/`: 0 errors, 0 warnings, 0 notes
- `npm test` (frontend/): 82 files, 985 passed (985); no skipped.
- `npm run build`: exit 0, built in 4.16s.

## bot/core/locks.py
Its docstring's list of "two DELIBERATE exceptions" (actually lists refresh_meta, share_url_with_teams, link/unlink_informs_for_evidence) does NOT mention `rollup_lock(("given_matching", id))` then `puzzle_lock(id)` inside it (refresh_given_matching_tab / _make_given_matching_tab). A later code fix should add it. AGENTS.md carries the rule meanwhile (and says the locks.py list lacks it). Not edited.

## Could not confirm from the code (script check number)
- 2: exact row numbers of the lower table / whether a blank gap separates the tables (reconcile_table whole_rows insert behaviour); script avoids lower row numbers. Position of "directly after Soup Test's tab" relative to minis' tabs is by get_puzzle_sheet_index+1.
- 2, 11: wording "about a dozen calls, may block other commands a few seconds" is from the task's facts, not measured.
- 6: how to add a column to the right of a Table's Notes in the Sheets UI, and whether that shifts the upper table; script says to observe.
- 6: edit_given keeps placements (code edits text by id; asserted, not hand-verified).
- 7: whether Sheets hides a newly matching row at once or only on reapply; whether the warning cell recalculates for a filter-hidden row (SUBTOTAL(103)). Warning wording says "unassigned" (formula text), not "unplaced".
- 10: UI for renaming a Table from its pill; exact N (page id = gid in URL); E1 value while the lower table is stale.
- 14: whether Soup Test can be solved with an unsolved mini (not checked in code); that a solved puzzle's channel accepts `!feeds` (code has no solved guard); where the matching tab sits after unsolve's move back; Tables renamed on move (code: _moved_table_renames) only visible via the pill.
- 15: whether the empty upper table keeps blank placeholder rows.
- 16: number of Sheets calls to expect (only the bound "3 reads + up to 2 writes per run, one running + one trailing"); successful calls are not logged, so the count uses the puzzbot_google_requests_total metric (test bot port 9102 per ops/monitoring/INSTALL.md; label names assumed from bot/core/metrics.py); whether a background refresh can send the "⏳ ... retrying your change" notice.
- 17: that deleting a puzzle removes its additional_sheets row and tab (stated from the task's fact 5, not read in the delete path).
- 18: tab order relative to minis' tabs in a files hunt; files-mode solve keeps the tab's gid (from the move_puzzle_to_solved_sheet docstring); poller (5 min, files changed in last 10) dropping a hand-deleted matching tab's row via plan_tab_sync.
- Whole script: written from the code, not run.
