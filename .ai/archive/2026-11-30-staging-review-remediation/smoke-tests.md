# Smoke tests on test (staging 1c560c05) before main

Tick as you go. ★ = highest risk. Everything below is mocked in the suite.

## 0. Basics
- [x] Test bot came back after the deploy; `discord.log` has no startup tracebacks or "Lost connection"
- [x] Migration 072 applied on test (`migrate.py status`), dashboard board loads

## 1. Discord — answers and solving ★ (PASSED 2026-11-30; remove_answer prompt not seen — only appears when the take-back reopens)
- [x] `!solve` in a puzzle channel → embed, channel moves to solved, pin updated, "Sheets all tidied away."
- [x] `!solve` in a MINI thread → thread ends ARCHIVED; the minimeta's pin updates
- [x] `!partial`, `!change_solution`, `!answers N` (raise so it reopens), `!remove_answer`, `!unsolve` (embed now posts AFTER the write)
- [x] `/solve` as a slash command → the embed is the interaction reply
- [x] `!solve` with >250 characters → refused, puzzle untouched
- [x] While a `!remove_answer` / cut-short `!solve` prompt is open, edit that puzzle on the dashboard → goes through at once; confirming the prompt afterwards → "answers changed"
- [x] Note: "Channel moved to solved…" lines no longer follow a solve (intended — say if you want them back)

## 2. Discord — groups, targets, converts ★
- [x] `!make_target` swap from the dashboard and from Discord; pin edited once
- [x] `/make_target` slash: options are `type` / `group_code`
- [x] `!delete_round keep` and `all`, on a meta and on an empty bare Group
- [x] `!delete_round` while a make-target swap runs → "changed while you were confirming"
- [x] Hand-made puzzle → `!convert_to_meta` → `!convert_to_group`: NO prompt, sheet KEPT
- [x] `!r Alpha` round → `!convert_to_group` in the meta channel: confirm prompt; Cancel changes nothing; Confirm deletes meta + sheet (+ its minis)
- [x] Two quick `!convert_to_group` in a target channel → second refused

## 3. Discord — tagging and placements
- [x] Unquoted multi-word: `!feeds Ocarina Temple GREY WHALE` → tags that group with that answer
- [x] With groups "Act" and "Act 2": `!remove_from Act 2` → asks for quotes
- [x] `!feeds Red` (two groups contain "Red") → "be more specific" list
- [x] Puzzle feeding two metas, partial on one, `!mark_as_complete` → other tag drops
- [x] Convert a meta with two placed answers to Capstone, place one back → the other doesn't reappear
- [x] `!feeds GRP` (targetless Group) on a solved puzzle, then promote GRP → answer assigned, row on the meta table
- [x] Glyphs: ordinary feeders + one sub-meta → 🧩; self-feed only → 🧩; informs-only Metapuzzle → 👑; adding/removing a feeder re-glyphs the host; `!backfill_glyphs`

## 4. Discord — pins
- [x] Puzzle with 10+ extra sheets → "…and N more"; `!list_sheets` lists them all
- [x] Hunt with no sheet/URL/voice → no empty Hunt/Links field
- [x] `!refresh_pins` on a hunt with a chatless bare Group → not counted as failed; `!partial` during the run isn't "busy"

## 5. Sheets — Meta Matching tab ★
- [x] Refresh with nothing changed → no write in sheet activity; change one assignment → only that row
- [x] Several quick panel taps → one trailing refresh ~3 s later
- [x] Rename the MatchingFeeders Table → next refresh renames it back
- [x] Type notes (Feeders incl. a two-answer puzzle, and one Metas note), delete the Feeders Table, `!rebuild_matching` → 🔧 reply, "Meta Matching (old)" kept, fresh tab, notes carried
- [x] `!rebuild_matching` again → reconciled, nothing new
- [x] Delete the Metas Table → rebuild → "(old 2)"; `!reconcile` doesn't list "(old)" tabs as orphans
- [x] Blank rows 1–2 by hand → dashboard Reconcile apply restores them
- [x] New hunt: both Evidence and Matching tabs' ids persist (hunts row), Evidence tab not cleared later

## 6. Dashboard
- [x] Matching panel: Undo keeps an existing informs tag; Back to unassigned keeps informs; Undo leaves an earlier targetless group
- [x] Two quick moves of the same answer → the older Undo toast disappears
- [x] Rows reachable by Tab, Enter/Space works
- [x] Throttle network after a tap → warning, placement stays shown
- [x] Delete-group dialog: in-place meta doesn't mention a category; delete racing a swap → "target changed"
- [x] Change type → Group on an in-place meta → dialog says kept, and it is
- [x] Solve with a 251-char answer → friendly error
- [x] Overlay: too-large save drops to 1×; other failures don't
- [x] Google modal after a failed revoke → "Retry unlink"

## 7. Extension 1.3.1 (load unpacked over the same folder)
- [x] Duplicate sheet link folds into the open tab (with and without `#gid`)
- [x] Reference + Meta Matching tabs, fail a lookup (stop test bot / sign out), sign in, click a sheet tab inside → tab stays open
- [x] Board link folds into an open board; browser restart closes nothing

## 8. Server
- [x] Busy spell: `SELECT user, COUNT(*) FROM information_schema.processlist GROUP BY user;` → test bot ≲17

## 2b. Added 2026-11-30 (92bf70ca, f9eaf1b3)
- [x] `!help` lists new_group / delete_group / archive_group; `!help delete_round` shows no round names
- [x] `!delete_round` still works (hidden alias)
- [x] `!new_group Test` → plain group, no meta; `!r Test2` → "Test2 - meta"
- [x] `!r Alpha` → `!convert_to_group` in "Alpha - meta" asks to confirm, then deletes the meta

- 67d0dbb1: Matching repair frees old Table names (spreadsheet-wide unique) — re-run `!rebuild_matching` on the stuck test hunt
- 21687d96: `!remove_from X` says when not in X
- 95a65442 delete-group labels count only real deletes (metameta → single keep option) · 72f88acd dashboard/extension wording: group
- 2026-11-30: test db 13 conns, live 41 (old code), both as puzzbot_new; 1.3.1 fold fixed a616ef36 and verified; delete dialog reworded d5f19da2
