# Task 5 report: docs, hand-test script, gates

## What was written
- docs/user-guide.md "Given answers": restructured, dashboard first (bold lead-ins "Keeping the list." and "Sorting them onto the minis."; no #### headings, as neighbouring sections use none; no heading renamed). Button rules, the window, tap-then-tap rules, fill mode, Also on, Feeds nothing / Back to unplaced, Expect, over-fill, phone sheet, Escape, instant-save/red-message/flicker, load note, Open matching tab / Rebuild tab, then *From Discord:* lines (all commands kept). "Rebuild tab" also named in the matching-tab section's last paragraph.
- docs/commands.md: dashboard pointers on `!rebuild_matching`, `!feeds`, `!feeds_only`, `!remove_from`, `!feeds_nothing`, `!feeds_something`, `!feeders`.
- AGENTS.md: four bullets after the stage 3 "Cost" bullet (panel decisions in givenMatching.ts, optimistic hooks + in-flight counter, rebuild route with no puzzle lock, load/tests facts).
- docs/PLANS.md: "Given answers, stage 4: to check on test" (20 numbered checks) before "Stage 2b"; records the guide screenshots as owed.

## "Later release" sentences changed in the guide
Only one: "For now you sort from Discord and the sheet shows the result; a dashboard panel for sorting arrives in a later release." replaced by "The dashboard window and the Discord commands do the same thing and can be mixed freely." (grep for later release/still to come/arrives/coming found no other given-answers wording.) The screenshots in ops/guide-screenshots do not yet include the panel (owed, in PLANS).

## State walked through (answers: ARIEL, BAKER, CAROL, DELTA, EMBER, FLINT, GOLF, MOCK TURTLE SOUP; minis SP=Split Pea, OX=Oxtail, MT=Mock Turtle)
- setup/1/2: all unplaced; Unplaced 8, Still needed 0
- 3: ARIEL SP; BAKER OX; Unplaced 6
- 4: BAKER moved to MT
- 5: ARIEL ends on MT (SP+OX moves); ARIEL MT, BAKER MT
- 6: DELTA SP; CAROL added then taken off; Unplaced 5
- 7: CAROL feeds nothing (final); ARIEL cleared and restored; Unplaced 4
- 8: OX Expect 2, SP `2?` then cleared, MT Expect 2; Still needed 2
- 9: EMBER on MT (MT 3, Need `1 over`); FLINT, GOLF on SP; SP Expect `1?`, Need `2 over?`; Unplaced 1
- 10: GOLF removed and re-added unplaced; SP 2 (`1 over?`); Unplaced 2
- 11, 12, 13: unchanged
- 14: GOLF on OX (Need 1); MOCK TURTLE SOUP removed/re-added unplaced; Still needed 1, Unplaced 1
- 15: Spare mini added and deleted; unchanged
- 16: MTS on OX; Still needed 0, Unplaced 0
- 17: unchanged; 18: sheet/`!given` agreement list
- 19: Spare Two filled (EMBER, FLINT, GOLF, MTS on it), then deleted; back to the state after 16
- 20: unchanged

## Gates
- `timeout 600 $PY -m pytest tests/ -q`: 6173 passed, 2 warnings in 61.00s (uptime load 0.33 before)
- `$PY -m ruff check`: All checks passed!
- `basedpyright --pythonpath $PY bot/`: 0 errors, 0 warnings, 0 notes
- `npm test` (frontend): 84 files, 1066 passed (0 failed; no skipped reported)
- `npm run build`: exit 0, built in 4.03s
- `node build-guide.mjs`: wrote 15 pages + search index, guide.html, commands.html and 30 images; no throw; no tracked file changed by it.

## Not confirmable from the code (by check)
- 1c: whether the button appears without a reload after `!add_mini`.
- 2: whether **Open matching tab** is present depends on the sheet's matching row having a url.
- 8c: that blur (clicking away) saves; Escape in the box cancels (stopPropagation of the React event; whether the window listener still sees it is browser behaviour).
- 9a: which of X / Escape / outside click close the over-fill window (Mantine).
- 10: that the Edit window's first Change on a duplicate asks (planEdit not read); that Remove has no question (read: none); the order of the re-added answers.
- 11 (all): nested Modal / Drawer Escape handling, whether the drawer also closes (b), focus.
- 12: focus order and Space/scroll behaviour.
- 13: the wording of the red message when the server is down (network error vs gateway); the unit name `puzzbot` is from ops/monitoring/INSTALL.md and README (earlier PLANS blocks do not name it).
- 14: timing of the other tab's update; the network-tab check for "nothing is sent".
- 16: the 768 px breakpoint behaviour on resize; sheet height.
- 17b: exact yellow-toast wording (problems joined with "; "; the strings come from refresh_given_matching_tab).
- 18: how the sheet writes a guess's Need (`-1` or `-1?`); `!given` mini-name order for multi-mini rows.
- 19: exact label names on puzzbot_web_requests_total and how many board GETs per placement.
- 20: the setup for making Plain Test a feeder is by reference to the earlier script.
