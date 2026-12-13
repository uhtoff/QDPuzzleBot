# Final fix wave report (branch subpuzzle-stage-2b)

## F1 `_after_minis_removed` surfaces Sheets failures (29be5054)
- `_after_minis_removed` now RETURNS a SheetRefreshError (failed_group_ids=[group] for a failed roll-up render; stale_target_tab_ids=[parent] for a failed demote, since the group and its roll-up row are gone). DB reads stay log-and-continue.
- `delete_puzzle` merges it with its own failed ids (`_merge_sheet_errors`), sets `channel_deleted`, raises it last; `delete_minis` merges it into its error, `.deleted` = true count; `delete_mini` goes through `delete_puzzle`.
- `!delete_mini` caught everything as "deletion failed" and skipped the parent pin refresh: now catches SheetRefreshError (pin refreshed, delete reported, warning sent). Other routes/commands (web delete_mini, DELETE .../minis, generic DELETE, `!delete_minis`, `!delete_puzzle`) already turned the error into a warning.
- Tests (tests/test_delete_minis_live_db.py, real store): single delete_mini + failing refresh; last mini of unpromoted parent + failing demote; delete_minis + failing final settle (`.deleted == 2`). Web: tests/test_delete_mini_web.py stale-tab warning; cog: tests/test_minimeta_commands.py `TestDeleteMiniSheetWarning`.
- RED (old service): `3 failed, 10 passed` (the three live-db tests; RuntimeError "sheets down" escaped/swallowed -> no SheetRefreshError). GREEN after: 127 passed in the focused set.
- Changed pre-existing test: test_minimeta_service `test_a_refresh_failure_never_fails_the_delete` -> `..._still_deletes_and_is_raised_last` (now expects SheetRefreshError; still asserts the delete).

## F2 + F7 wording (165096ce)
- `!feeders`: "{pending} more on the way". Grep: frontend MatchingPanel shows the same number as bare " +N"; sheet matching tab a bare number; docs/commands.md updated. No user-visible label calls it "puzzles" elsewhere.
- F7 strings changed as listed; `MINI_REFUSALS["is_mini"]` = "This puzzle is a mini, so it can't be a group's target." used by make_target; api.ts: "That puzzle is a mini, so it can't be a group's target." and "This puzzle has no spreadsheet of its own ...". docs/user-guide.md "Add mini"; docs/commands.md. `Add mini` placeholder/button in `MiniPuzzlePanel.tsx`.
- Changed assertions are listed in the commit message (feeders x4, Created mini, empty list now exact, make_target is_mini x2 longer match).
- Left alone as instructed: "No mini-puzzles yet." in the panel, `!delete_mini` wording, `Mini-puzzle` strings in other commands.

## F3 convert_to_type test (f9a2d7c4)
- Both new real-store tests passed against current code: NO bug found. Mutation: `tag_group.type = tag_group.type` in convert_to_type's hidden-group branch -> convert test red (`'Minimeta' == 'Metapuzzle'`), restored.

## F5 + F6 (4c0c73e8)
- `!delete_puzzle` (`_delete_puzzle_now`) and generic web DELETE refresh the parent's pin when the puzzle is a mini. RED: 2 failed.
- is_mini: `_run_convert_to_type` maps via MINI_REFUSALS; convert-to-meta route and the generic convert handler return 409 via `_mini_refusal`. RED (old code): 6 failed (3 bang, 3 web); with F5 8 failed, 18 passed. GREEN 26 / 68 passed.

## F8 (25dfb419)
- `miniBadges` computed once in HuntBoard, passed to BoardByGroupView -> BoardGroup and to PuzzleTable (PuzzleTable did not repeat per row group, but duplicated BoardGroup's work). `MiniBadges` type exported. PuzzleTable.sort.test passes `badges={new Map()}`.

## F4 + F9 (docs/tidy)
Arithmetic (from bot/core/matching.py `effective_expected` / `group_count`, frontend `effectiveExpected` / `memberBadge`; Parent's own `target` edge is not counted; M2 expects 2):
- Five minis, Y untagged: Expect = 1+2+1+1+1 = 6. Tag Y (feeds, own count 1): 7. Hand-set 8 accepted; minimum = miniTotal = 6, so 5 refused with "...below the 6 answers its minis give."
- Y solved: badge members = 5 minis + Y = 6; solved = M1, M3, M4 + Y = 4 -> 4/6 (feeders 1). Add M6: members 7, solved 4 -> 4/7. Hand-set 8 shifts by M6's one answer -> 9. Cleared: 6 minis give 7 + Y 1 = 8. After deleting M6, cleared: 7.
- Need: minis always contribute assigned+pending = their total, Y 1 either way, so cleared Need is 0 at any solve state (check 8).
- Old script was wrong: Y tagged in check 6 before "Y untagged = 6"; badge 4/6 read with six minis (really 4/7).
- Edits: check 1 says what to look for on the sheet; check 6 split into 6a/6b/6c each with a starting state, Y tagging moved into check 7; check 7 reordered; check 9 quotes the real `!list_minis` ("...has no minis. Use `!add_mini name` to add one.") and `!delete_minis` replies; pre-flight query note corrected; "Left for later" items resolved by this wave removed; cross-reference "numbers in check 7". F9: guard moved above the comment.

## Gates (final)
- Full Python: `5661 passed, 2 warnings`, 0 skipped.
- `ruff check bot tests`: All checks passed. basedpyright bot/: 0 errors, 0 warnings.
- `npm test`: 892 passed (75 files), 0 skipped. `npm run build`: ok. `node build-guide.mjs`: ok, no tracked output.

## Concerns
- `_after_minis_removed` treats any Exception from the sheet calls as a Sheets failure (as `refresh_targets` does); only the DB reads are log-and-continue.
- The hand-test script is still unrun; 6b's "note the new group's code" step is a guess about whether `!convert_to_meta` mints a new code (it generates one in the promote branch).

## Addendum: hand-test script re-walked (unsolve resets a mini's count to 1)
`record_unsolve` sets expected_answers = 1 and clears answers. Fixes: `!answers 2` added after each `!unsolve_mini 2` in 2(b) and 2(c); check 5 notes the reset; check 7 opens with the full state and `!answers 2` in M2's thread (M2 stays unsolved: 0 answers < 2); check 8 explanation corrected. No stated number changed (6, 7, 8 refused 5/min 6, 4/6, 9, 4/7, 8, 7 all stand once M2 expects 2).

State walk (M = expected count / answers; Stored = group's stored Expect):
| Step | M1 | M2 | M3 | M4 | M5 | Y | Stored | Derived |
|---|---|---|---|---|---|---|---|---|
| setup + `!answers 2` | 1/0 | 2/0 | 1/0 | 1/0 | 1/0 | untagged | - | no group |
| 2(a) ONE, TWO | 1/0 | 2/2 solved | same | same | same | - | - | - |
| 2(b) unsolve | | 1/0 | | | | | | |
| 2(b) `!answers 2`, solve ONE+TWO | | 2/2 solved | | | | | | |
| 2(c) unsolve, `!answers 2`, solve ONE+TWO | | 2/2 solved | | | | | | |
| 5 unsolve M2; solve 1,3,4 | 1/1 s | 1/0 | 1/1 s | 1/1 s | 1/0 | - | - | badge 3/5 |
| 6 promote (G) | same | | | | | untagged | none | no change |
| 7 `!answers 2` | | 2/0 | | | | | none | Expect 1+2+1+1+1 = 6 |
| 7 `!feeds G` | | | | | | tagged, unsolved | none | 6+1 = 7 |
| 7 type 8 / 5 | | | | | | | 8 / refused (min 6) | 8 |
| 7 `!solve YY` | | | | | | solved, 1 placed | 8 | badge members 5+Y=6, solved M1,M3,M4,Y = 4 -> 4/6 |
| 7 add M6 (1/0) | | | | | | | 8 -> 9 | badge 4/7 |
| 7 clear | | | | | | | none | 7 answers (minis) + 1 = 8 |
| 7 delete M6 | | | | | | | none | 6+1 = 7 |
| 8 | | | | | | | none | assigned 3+1 = 4, pending 2+1 = 3, Need 7-4-3 = 0; unsolve M1: assigned 3, pending 4, Expect 7, Need 0 |
Check 9 onward do not depend on counts. Recorded the open Expect-margin item verbatim under "Left for later". No code touched.
