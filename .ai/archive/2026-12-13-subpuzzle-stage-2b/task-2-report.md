# Task 2 report: !delete_minis; make minimeta goes

Status: DONE_WITH_CONCERNS (see Concerns)

## Commits (on subpuzzle-stage-2b)
1. refactor: remove_minimeta -> delete_minis (rename only; 22 attribute call sites: 2 bot, 20 tests in 6 files)
2. refactor: make_minimeta -> _mark_has_minis (rename only; 14 call sites: 3 bot, 11 tests in 7 files)
3. feat: delete_minis guards on minis only; a mini's parent is settled once, in delete_puzzle (Steps 2-4)
4. feat: is_minimeta means has minis; the type marker is no longer read (Step 5)
5. feat: !delete_minis (alias !remove_minimeta); !make_minimeta only replies (Step 6)
6. feat: DELETE /api/puzzles/<id>/minis replaces the make-minimeta and remove-minimeta routes (Step 7)

## Design points
- `delete_puzzle(guild, hunt, puzzle, *, refresh_parent=True)`: for a mini it now calls `_after_minis_removed(hunt, parent)` (last mini of a parent no visible group targets -> demote tab if promoted; else `refresh_parent_rollup` once), after the row is deleted. `delete_mini` just deletes and returns the parent. `delete_minis`, the parent's own delete_puzzle recursion, and `_teardown_group_target` pass `refresh_parent=False`; delete_minis settles once after the loop.
- `_after_minis_removed` is best-effort (exceptions logged). delete_mini's refresh used to propagate raw Sheets errors after the mini was gone (cog then said "deletion failed"). Behaviour change, deliberate.
- `delete_minis` does not clear `puzzle_type` (brief: leave as deleting last mini one at a time would). `_mark_has_minis` lost `@pushes_board` (create_mini pushes).
- `no_minis` added to MINI_REFUSALS; used by bang and route. Bang pre-checks `get_minis` before prompting, and also handles the service raising it.
- Route: old `make-minimeta` and `remove-minimeta` both deleted; new route is `DELETE /puzzles/<id>/minis`. A non-`no_minis` RuntimeError is re-raised (500), old route mapped any to 400.

## Tests
- Focused set (146) passed; ruff clean; basedpyright 0 errors.
- Full suite: `pytest tests/ -q -x` (no xdist installed): 5598 passed, 0 skipped, 2 pre-existing deprecation warnings.
- New: tests/test_delete_minis_live_db.py (delete_minis == delete_mini x2 on real rows; hidden group gone with 3 minis), TestDeleteMinis, TestMiniParentRefresh, web tests, command tests.
- Mutation checks (restored by editing back): (a) unconditional demote -> live-db equality test, promoted-parent test and last-mini test all red; (b) restoring `or puzzle_type == "Minimeta"` in derive_is_minimeta -> test_type_flag_only_is_not_minimeta red. Both restored.
- Changed pre-existing tests are itemised in each commit message (no assertion weakened; `_mark_has_minis` push test inverted by design).
- ops/subpuzzle/check-2a.sh not run (no migration, no DB-writing code beyond existing paths).

## Concerns / for later tasks
- Other readers of `puzzle_type == "Minimeta"` in bot/: only `make_group_target`'s refusal (puzzle_service ~2407, Task 3). Because delete_minis leaves the marker, a puzzle whose minis were all deleted still trips that refusal until Task 3 removes the read (same as deleting the last mini one at a time today). No other readers (grep of `puzzle_type` + mini in bot/).
- Frontend (`frontend/src/api.ts`) still calls the two removed routes (expected until Task 7).
- Left stale names untouched: test_subpuzzle_dual_write `test_remove_minimeta_and_parent_delete_drop_the_group` and a few docstrings/comments in other tests mentioning remove_minimeta; docs untouched (Task 8). Settings-hint text for is_minimeta changed per brief.

## Fix round 1 (review: SheetRefreshError swallowed in delete_minis loop)
Changed: `delete_minis` catches SheetRefreshError separately (mini counts as deleted, ids merged via `_merge_sheet_errors`), runs `_after_minis_removed`, then raises one SheetRefreshError with `.deleted` = true count (new attribute on the error class). Bang catches it, reports "Deleted N minis" then `_warn_stale_sheets`, refreshes the pin. Route's warning response now includes `deleted`.
Tests (red first, then green): service `test_a_stale_sheet_still_counts_the_mini_and_surfaces_once` (3 minis, 2nd and 3rd raise: count 3, union ids, parent settled), `test_a_plain_failure_is_not_counted_and_raises_nothing` (count 2); command `test_a_stale_sheet_reports_the_true_count_and_the_warning`; web stale-sheet test now asserts deleted.
Command: `pytest tests/test_minimeta_service.py tests/test_minimeta_commands.py tests/test_delete_minis_web.py tests/test_delete_minis_live_db.py -q` -> 88 passed. ruff clean, basedpyright 0 errors, full suite 5601 passed, 0 skipped.
