# Task 4 report: making, refreshing and scheduling

Status: DONE_WITH_CONCERNS. Commit `2a65525d` on `given-answers-3`, not pushed.

## What was built (bot/core/puzzle_service.py)

- `__init__` (486-487): `_given_matching_refresh` (per-puzzle `{"running","queued"}`), `_given_matching_tasks` (strong refs to scheduled tasks, discarded on done, as `_rename_tasks` does).
- `_wants_given_matching` / `_has_matching_extra` (7004-7016): in-memory trigger check. A loaded puzzle hydrates both `given_answers` and `additional_sheets`, so it needs no query (ruling 9 allowed one small read; none is needed). `isinstance` guards keep MagicMock parents in older tests from scheduling.
- `refresh_given_matching_tab` (7018): `_gsheet_cog(hunt)`, then under `rollup_lock(("given_matching", id))`: re-read the parent (gone or a mini: `[]`), then `get_given_matching`. No given answers and no extra: `[]` with no Sheets call. Then one `sheet_list` of `spreadsheet_of(extra or parent)`. Missing tab: make it. Tab with no Tables at all: `ensure_matching_tab` again. Otherwise the tables are healed by name. `rewrite_header_rows` calls `write_matching_header_rows(..., layout=GIVEN_LAYOUT)`, skipped when the tab was just prepared. Reconcile lower (4 cols, `(2,)`), then upper (6 cols, `(3, 5)`), with `whole_rows=True`, the sheet-list snapshot, `spreadsheet_id`, and `skip_unchanged=not rewrite_header_rows`. A False return becomes a problem line.
- `_make_given_matching_tab` (7105): runs under `puzzle_lock(parent.id)` and **decides again under the lock**. It re-reads the parent and the extra. If the extra's page is present (a lock-holding solve or unsolve moved the tab after our first read), it returns that page and makes nothing. Otherwise it calls `get_puzzle_sheet_index`+1, then `get_unique_tab_name(_extra_tab_title("Matching", name))`, `create_blank_tab` and `ensure_matching_tab`. If preparing fails, it deletes the blank tab (best effort) and re-raises. The row is committed only after that. The row used is, in order: a `solver_tab` row for the new page (taken over), else the existing extra (updated), else a new `AdditionalSheetData`. The stale extra is deleted if a take-over happened. Fields set: `puzzle_name="Matching"`, `google_page_id=str(page)`, `google_sheet_id=parent.google_sheet_id or ""`, `on_solved_sheet=parent.on_solved_sheet`, `tab_title`, `solver_tab=False`, `given_matching=True`.
- `_heal_given_table_names` (7159): a missing Table of the same kind named for another page id is renamed with a name-only `updateTable` (in one batch), and the snapshot is updated in place. Otherwise the problem line is `the <name> table is missing from the matching tab` and that Table is not written.
- `refresh_given_matching_safe` (7184): shaped like the hunt tab's version: queued/trailing re-run after `MATCHING_RERUN_DELAY`. Each run reloads the puzzle (gone: stop) and **the hunt** (`HuntJsonDb.get_by_attr(id) or hunt`, as the hunt-tab wrapper does). It logs problem lines with `logger.error` and failures with `logger.exception` (hunt id and puzzle id in each). `running` is reset in `finally`, and the entry is dropped when it ends idle.
- `schedule_given_matching` (7223): does nothing for a `None` id or hunt, or when no loop is running. Otherwise it calls `loop.create_task` and keeps a reference to the task. It never raises or awaits.
- `remove_sheet` (5490): `RuntimeError("matching_sheet")` before anything is deleted. `remove_sheet_by_index` delegates to it, so the numbering is unchanged. `delete_puzzle` and `_delete_additional_sheet` are untouched.

Untouched: `refresh_matching_tab`, `refresh_matching_tab_safe`, `refreshes_matching`, `pushes_board`, `_matching_refresh`. No cog, web or frontend change.

## Sheets calls

- **Steady state** (tab and both Tables present, nothing changed): 3 calls. That is 1 `sheet_list`, plus 1 values read per reconcile, which writes nothing when the rows are unchanged. Each changed Table adds its write batch.
- **Creation** (no extra): 9 calls before the reconciles:
  - `sheet_list` (1)
  - `get_puzzle_sheet_index` (1 read)
  - `get_unique_tab_name` (1 read)
  - `create_blank_tab` (1)
  - `ensure_matching_tab`: batch (1) and header rows (1 read and 1 values write)
  - `sheet_list` again (1)
  
  Then the two reconciles: each reads (1) and writes its new rows (an insert and write batch, about 2 more each). A tab deleted by hand adds 1 more read: the re-check under the lock.
- "One read at the start" is not literally true on creation: `get_puzzle_sheet_index` and `get_unique_tab_name` read for themselves. I used them because ruling 4 and the brief's creation assertion name them.

## Triggers

| Trigger | Site | Notes |
|---|---|---|
| add_given_answers | 4286 | only when something was added |
| edit_given_answer | 4302 | |
| remove_given_answer | 4315 | |
| place_given_answer | 4362 | only when it returned True |
| unplace_given_answer | 4377 | |
| clear_given_placements | 4385 | |
| set_given_feeds_nothing | 4395 | |
| set_given_expected | 4421 | parent = `mini.mini_of` |
| refresh_parent_rollup | 1361 | when `_wants_given_matching(parent)` |
| mini created | create_mini → refresh_parent_rollup at 5444 | through refresh_parent_rollup |
| mini solved | `_enter_solved` → 3172 | through refresh_parent_rollup |
| mini unsolved | `_leave_solved` → 3257 | through refresh_parent_rollup |
| mini answer written | `_finish_answer_write` → 4080 | through refresh_parent_rollup |
| mini renamed | rename_puzzle → 5164 | through refresh_parent_rollup |
| mini deleted, some left (delete_mini / !delete_puzzle) | `_after_minis_removed` → 3733 | through refresh_parent_rollup |
| **last** mini deleted; **delete_minis** | `_after_minis_removed` 3728 | **explicit**: this branch demotes the tab and does not call refresh_parent_rollup. delete_minis always reaches here. |
| parent renamed with a matching extra | rename_puzzle 5147 | after the existing extra-tab retitle |
| demote target / convert_to_puzzle | `_refresh_parent_rollup_safe` 5322 | also through refresh_parent_rollup |

- Deleting the parent itself deletes its minis with `refresh_parent=False`, so nothing is scheduled for a puzzle that is going.
- If a refresh were already running then, re-reading the parent under the lock stops it from making a tab: `delete_puzzle` runs under the parent's lock.

## Ruling 12 (strangers scans)

- **`plan_tab_sync`**: a committed `given_matching` extra is "known", so it is never adopted. If the tab is deleted by hand, the poller drops the row; the next refresh then makes the tab and row again.
- **The window between `create_blank_tab` and the commit**: the poller's `sync_tabs` holds `puzzles_lock([owner, *minis])` while it lists the file and re-reads the owner. The file's owner is the parent, so creation holding `puzzle_lock(parent.id)` closes the window. The refresh runs only in the background, and Task 5's `!rebuild_matching` takes no puzzle lock, so this cannot deadlock. The docstring says callers must not hold the puzzle's lock.
- The take-over of a `solver_tab` row for the new page is also implemented, as a defence. It is tested by `test_a_solver_tab_row_the_poller_made_for_the_new_page_is_taken_over`.
- **Lock test**: `test_making_the_tab_holds_the_puzzles_lock` checks the lock is held at both `create_blank_tab` and the commit.
- **`_collect_orphan_tabs`**: every `additional_sheets` page counts as valid, so a committed matching tab is never an orphan. It reads the hunt's live spreadsheet only. In a tabs hunt, a `!reconcile` scan that ran inside the (seconds-long) creation window would list the new tab as an orphan. I left that alone: it is narrow, and only `apply` would act on it.

## RED / GREEN

- **RED**: HEAD's `puzzle_service.py` copied in temporarily; the new tests run; my file copied back. Command: `timeout 180 $PY -m pytest tests/test_given_matching_tab_service.py tests/test_given_matching_tab_triggers.py -q`. Result: `41 failed, 4 passed`. The 4 that passed are "schedules none" tests, which a missing trigger satisfies. This was run on the first 45 tests, before 2 more were added.
- **GREEN**:
  - the same two files: `47 passed`
  - Step 5 set (both new files, `tests/test_matching_*.py`, `test_given_*.py`, `test_service_given_*.py`, `test_files_mode_lifecycle.py`, `test_minimeta_service.py`): `429 passed`
  - full suite: `timeout 600 $PY -m pytest tests/ -q`: **6128 passed, 2 warnings** (baseline 6081 passed, 2 warnings, 0 skipped)
  - `ruff check`: all passed
  - `basedpyright bot/`: 0 errors

## Mutations (each restored by editing back)

- (a) Upper reconciled before lower (loop reversed): 5 tests red, including `test_lower_table_is_reconciled_before_the_upper_with_the_right_shapes`.
- (b) Trigger removed from `place_given_answer`: `test_each_given_seam_schedules_one_refresh_for_the_parent[place_given_answer]` red.
- (c) `remove_sheet` no longer refuses: `test_remove_sheet_refuses_the_matching_extra` red.
- (d) Debounce disabled (`if False and st["running"]`): `test_a_burst_of_45_runs_at_most_two_refreshes` red (`[1, 1, 1, …] != [1, 1]`, 45 runs).

## Warnings

- Full suite: 2 before and 2 after; both are the discord `DeprecationWarning`.
- "never awaited" / "Task was destroyed": 0 before and 0 after.
- With `--log-cli-level=ERROR`, the only `refresh_given_matching` errors in the full run come from my own tests, which provoke them on purpose.

## Pre-existing tests touched

`tests/test_given_mini_group_lifecycle.py::test_a_mini_with_a_given_group_solves_exactly_as_one_without` (live DB):

- **Why it failed.** It compares two setups' cog calls and requires them to be equal. Only the setup holding a given answer now schedules the parent's matching tab. That background run used the test's recording `AsyncMock` cog, added `sheet_list` / `spreadsheet_of` calls to one side, and also tried a real `SheetsJsonDb.commit` (it failed on mock values).
- **What I changed.** Right after `svc = _service()` I stubbed `svc.schedule_given_matching = MagicMock()`, the same thing the test already does for `refresh_matching_tab_safe`. Before each solve the stub is reset, and its calls are recorded. A new assertion requires `given_runs == [[with_group["p"]], []]`.
- **Assertions.** None is weaker: `a == b` is unchanged, and the new one is extra. This is a stub for a newly called method, not a DAO stub, so it is a little outside the letter of the rule.

`tests/test_board_push_service.py::test_remove_sheet_emits_board_changed` uses a `MagicMock` sheet, so the guard is written `isinstance(sheet, AdditionalSheetData) and sheet.given_matching`. The test was not edited.

## Files changed

- `bot/core/puzzle_service.py`
- `tests/test_given_matching_tab_service.py` (new, 23 tests)
- `tests/test_given_matching_tab_triggers.py` (new, 24 tests)
- `tests/test_given_mini_group_lifecycle.py` (above)

## Adapted brief assertions (ruling 13)

- `create_blank_tab` is asserted positionally `("SS", "Matching (Soup Test)", 5)`, as the brief wrote it, which matches the real signature.
- `ensure_matching_tab(42, "SS", layout=..., upper_name=..., lower_name=...)` as in the brief.
- The brief's "burst of 45" test schedules 1, lets it start, then schedules 44 more, and asserts exactly 2 runs.

## Concerns

1. **Real DB reads from mocked tests.** A seam called from a mocked test now starts a background task. If the task runs after the test's `patch` has ended, it calls the real `PuzzleJsonDb.get_by_attr` / `HuntJsonDb`. The errors are caught and logged, and the hunt tab's `create_task` already behaves this way. In live-DB tests with an AsyncMock cog, a refresh could in principle commit a junk `additional_sheets` row into `puzzlebot_test` (seen once, failing, before the lifecycle stub).
2. **Re-check under the lock.** This is beyond the brief: a solve that moves the tab between our first read and its own commit would otherwise make a duplicate tab. It costs 1 extra read, only on the creation path.
3. **Reloading the hunt each run.** This is also beyond the brief, copying the hunt wrapper, so a stale hunt object cannot point `spreadsheet_of` at the wrong spreadsheet.
4. **Two schedules in one seam give a trailing re-run.** For example, `_after_minis_removed` when the parent is also a visible group's target still goes through refresh_parent_rollup only, so it is not doubled. Where two schedules do happen in one seam, they cost one trailing re-run (3 s later), not a wrong result.
