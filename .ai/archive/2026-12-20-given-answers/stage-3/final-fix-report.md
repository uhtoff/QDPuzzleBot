# Given answers stage 3: final-review fixes, report

Branch `given-answers-3`, worktree `/home/russ/projects/puzzbot/.claude/worktrees/given-answers-1`.
Commits (not pushed, not merged):
- `b5f3226e` fix(answers): given answers stage 3 final-review fixes: the new tab is announced to the pin and board, lock nesting documented, refresh after the puzzle's own solve, stricter table names
- `4a49c129` docs(plans): given answers stage 3 hand-test corrections

Status: DONE_WITH_CONCERNS (concerns at the end; all ten items done, none open).

TDD note: for items 1, 3, 4, 5, 6 and 7 the code was written before the tests in this session, so
there is no recorded first-RED run for every new test. Instead the four required mutations (and one
extra, for 6b) were run for real and each went red on its intended assertion (below).

## Per item

### 1. The new tab is announced to the pin and the board
- `bot/core/puzzle_service.py:7039` `refresh_given_matching_tab` now wraps the old body, moved
  unchanged into `_refresh_given_matching_locked` (`:7080`, still under
  `rollup_lock(("given_matching", id))`). That body adds the puzzle's id to an `announce` list
  when `_make_given_matching_tab` returns `prepared=True` (first creation, a tab remade after a
  hand delete, a solver-tab row taken over; NOT when the re-check under the lock finds the moved
  tab, `False`).
- In a `finally` after the locked body returns (both locks released, the reconciles done, or a
  later step raised), `_announce_given_matching_tab` (`:7064`) runs: `self.notifier.board_changed(hunt)`,
  then reloads the parent (`PuzzleJsonDb.get_by_attr`), resolves the guild with
  `voice._guild_for_hunt(self.bot, hunt)` and awaits `self.notifier.refresh_info(guild, hunt, parent)`.
  Each call is in its own try/except, logged, never raised.
- How the pin is refreshed, and under which locks: the same context-free call
  `share_url_with_teams` already uses (`voice._guild_for_hunt` + `notifier.refresh_info`;
  `sync_file_tabs` uses `notifier.refresh_info` with the guild its caller in
  `bot/cogs/sheet_activity.py` resolves via `bot.get_guild`). `DiscordNotifier.refresh_info`
  re-renders the pinned welcome through the cog's `send_initial_*_channel_messages(None, channel,
  update=True, ...)`; it takes no lock (checked `bot/core/notifier.py`, `bot/web/notifier.py`).
  It runs holding NO lock: after both the puzzle lock and the rollup lock are released (a test
  asserts both are unlocked while the pin refresh runs).
- Tests (`tests/test_given_matching_tab_service.py`):
  `test_a_tab_made_pushes_the_board_once_and_refreshes_the_parents_pin_after_the_locks` (board once,
  pin once for puzzle 1 = the parent, guild from `_guild_for_hunt(bot, hunt)`, both after the two
  reconciles, neither lock held), `test_a_tab_remade_after_a_hand_delete_is_announced`,
  `test_a_steady_refresh_announces_nothing`, `test_a_tab_a_solve_moved_meanwhile_announces_nothing`,
  `test_a_notifier_failure_never_fails_the_refresh` (both notifier calls raise; the problems list is
  still returned, both failures logged), `test_a_tab_made_is_announced_even_when_a_reconcile_then_raises`,
  `test_no_guild_found_pushes_the_board_and_skips_the_pin`.

### 2. Lock nesting documented
- `bot/core/locks.py:23-47`: "two DELIBERATE exceptions" became "DELIBERATE exceptions" (the list
  already had three) and a new entry names `refresh_given_matching_tab`: `puzzle_lock(parent.id)`
  inside `rollup_lock(("given_matching", parent.id))`, only while making the tab; never awaited by a
  holder of that puzzle's lock or a `puzzles_lock` containing it; awaiters = the background task
  from `schedule_given_matching` (`refresh_given_matching_safe`) and `!rebuild_matching`; a web route
  must call it after its `async with puzzle_lock(...)` or schedule it.
- `rollup_lock` docstring (`locks.py:285`): a paragraph saying this holder does not fit the
  "one rollup lock per task, disjoint key space" argument (the key is still disjoint, a tuple never
  equals an int) and is safe only because no puzzle-lock holder awaits it or takes a
  `("given_matching", ...)` key. Verified by grep: the only taker of that key is the refresh.
- `AGENTS.md` (Lock rule paragraph): "does not yet name this one" replaced by "It is listed among
  the deliberate lock-order exceptions in the `bot/core/locks.py` docstring."

### 3. A refresh after the puzzle's own solve / unsolve
- `puzzle_service.py:3181` `_schedule_own_matching_after_move(hunt, puzzle)`: when
  `puzzle.mini_of is None and self._wants_given_matching(puzzle)`, `schedule_given_matching(hunt, puzzle.id)`.
  Called at `:3154` (`_enter_solved`) and `:3240` (`_leave_solved`), each directly after the
  `for sheet in puzzle.additional_sheets: SheetsJsonDb.commit(sheet)` loop (in unsolve, before
  `after_commit`).
- Tests (`tests/test_given_matching_tab_triggers.py`, parametrised solve/unsolve):
  `test_the_parents_own_solve_or_unsolve_schedules_one_refresh_after_the_extras_commits` (shared log
  `[commit 77, commit 78, schedule 1]`, exactly one schedule; the parent has only the matching extra,
  no given answers), `test_a_parent_with_given_answers_and_no_tab_yet_schedules_one`,
  `test_a_puzzle_with_neither_given_answers_nor_a_matching_tab_schedules_none`,
  `test_a_minis_solve_or_unsolve_does_not_schedule_for_the_mini`.

### 4. One sheet-list read under the puzzle lock
- `bot/cogs/puzzles_gsheet.py:207` new pure `@classmethod _sheet_index_of(name, sheets)`;
  `get_puzzle_sheet_index` now returns `self._sheet_index_of(puzzle.name, <its own read>)`, the
  identical rule (title equality, else `max(0, min(INITIAL_OFFSET, len(sheets) - 1))`), so its
  behaviour for existing callers is unchanged. `get_unique_tab_name` is untouched; its rule is the
  existing static `_unique_name(title, titles)`.
- `_make_given_matching_tab` (`puzzle_service.py:≈7175-7200`): under the lock one `sheet_list` read
  (of the extra's spreadsheet when there is an extra page to re-check; reused when it is the
  puzzle's spreadsheet, else one read of the puzzle's spreadsheet), then
  `index = gsheet_cog._sheet_index_of(current.name, sheets)` and
  `title = gsheet_cog._unique_name(_extra_tab_title(...), [titles])`.
- Sheets calls of a creation (tabs hunt, the extra on the puzzle's spreadsheet):
  - before: sheet_list reads 4 (outer read, `get_puzzle_sheet_index`, `get_unique_tab_name`, read after
    making) on a first creation, 5 after a hand delete (+ the re-check). Of those, under the puzzle
    lock: 2 reads (first creation) / 3 (hand delete), plus create + prepare batch.
  - after: 3 reads in all, in both cases; under the puzzle lock exactly 1 read (plus `create_blank_tab`
    and the `ensure_matching_tab` batch, unchanged). Total Sheets calls of a creation fall by 1
    (first creation: 4 reads to 3) / 2 (hand delete: 5 reads to 3).
- Tests updated (pinned the old calls; see "Pre-existing tests edited"). New:
  `test_making_the_tab_reads_the_sheet_list_three_times_in_all` (both no-extra and hand-deleted
  extra: 3 reads, `get_puzzle_sheet_index` / `get_unique_tab_name` never awaited — in the fake they
  now raise if called), `test_a_title_clash_gets_the_same_suffix_the_cog_gives` (an existing
  `matching (soup test)` → `Matching (Soup Test) (2)`, the casefolded rule of `_unique_name`),
  `test_no_tab_titled_like_the_puzzle_falls_back_as_the_cog_does` (one tab: index 0, new tab at 1).
  The index is pinned as main tab's index (5 in the fixture) + 1 = 6.

### 5. A failed commit of the extra's row
- `_make_given_matching_tab` (`puzzle_service.py:≈7222-7234`): `SheetsJsonDb.commit(sheet)` in
  try/except; on an exception the tab just made is deleted (`delete_sheet(page, spreadsheet)`, its own
  failure logged "could not delete the unrecorded tab") and the original error re-raised.
- Tests: `test_a_failed_commit_of_the_row_deletes_the_tab_just_made_and_raises`,
  `test_a_failed_delete_after_a_failed_commit_is_logged_and_the_commit_error_raised`.

### 6. Stricter Table-name matching
- (a) `puzzles_gsheet.py:54` `_is_clash_suffixed(name, base)` (base + `_` + ASCII digits only);
  `_moved_table_renames` (`:753`) matches `name == old_name or _is_clash_suffixed(name, old_name)`;
  "one rename per old name" kept; docstring updated. The contribution-Table tests
  (`Contributions 41`, `Contributions 41_2`, and `Contributions 410` left alone) pass unedited; none
  relies on a non-numeric suffix. New test in `tests/test_move_puzzle_sheet_ordering.py`:
  `test_a_solvers_table_sharing_the_prefix_with_a_non_numeric_suffix_is_left_alone` (`GivenMinis
  900_notes` listed before the bot's `GivenMinis 900`, plus `GivenAnswers 900_2b` before
  `GivenAnswers 900`: only T1 and T2 renamed).
- (b) `puzzle_service.py:7013` `_GIVEN_TABLE_NAME = r"^(GivenMinis|GivenAnswers) (\d+)(?:_\d+)?$"`.
  New test `test_a_table_named_for_another_page_with_a_clash_suffix_is_renamed` (`GivenAnswers 900_2`
  on page 777 → `GivenAnswers 777`).

### 7. No re-prepare over leftovers
- `_refresh_given_matching_locked`, the no-Tables branch: `_given_tab_is_empty` (`:7152`) does one
  `_values_get(spreadsheet, "'<tab title>'!A4:H60")` (`_GIVEN_LEFTOVER_RANGE`; quotes doubled as the
  other values reads do); only if every value is blank is the tab prepared again; otherwise it writes
  nothing and returns `["the matching tab has lost its tables"]`.
- Tests: `test_an_existing_tab_with_no_tables_at_all_is_prepared_again_without_a_new_tab` (gained an
  assertion of the values read and its range), new
  `test_a_tab_whose_tables_are_gone_but_whose_cells_remain_is_left_alone` (one problem line; no
  prepare, header write, reconcile, batch update, create or commit), new
  `test_a_tab_with_tables_is_never_read_for_leftovers`.

### 8. `!rebuild_matching`'s second line
- `bot/cogs/puzzles.py:1563-1567`: first line unchanged, then `"\n"` and "If a table was deleted,
  delete the tab and it will be made again (notes typed on it are lost)."
- Test `tests/test_given_matching_tab_commands.py::test_puzzle_branch_reports_problems` updated to the
  two-line reply (exact match, as before).
- `docs/user-guide.md:1077` (Given answers, after "If it ever looks out of date ...") and
  `docs/commands.md:317` (`!rebuild_matching` row) gain the same sentence.

### 9. Small corrections
- `puzzle_service.py:4329-4332` comment: "adds no tag to anything and announces nothing; it schedules
  the puzzle's matching tab (stage 3)".
- `tests/test_given_matching_tab_untouched_by_headers.py` `_assert_header_only_on_plain`: `assert None not in got`.
- `frontend/src/components/PuzzleDrawer.sheets.test.tsx:61` comment now "How many remove controls the
  whole sheets list renders." No other frontend change.

### 10. docs/PLANS.md, "Given answers, stage 3: to check on test"
- Header: a restart while a tab is being made can leave a blank "Matching (…)" tab with no record;
  delete it by hand.
- "How the tab is built": the "not something the code settles" sentence replaced by the two-blank-row
  fact (it contradicted the new check 2 text).
- Check 0 and check 20 (was 19): the counts hold only if no other puzzle on test holds given answers;
  per-hunt form given (`additional_sheets s JOIN puzzles p ON p.id = s.puzzle_id ... AND p.hunt_id =
  <hunt id>`, the id from `hunts.name`).
- Check 2: the gap rows (N minis: data 5..4+N, blank 5+N and 6+N, lower header 7+N, data from 8+N;
  worked for N = 2), "note anything different"; the pin's "Extra sheets" and the drawer's Sheets show
  the tab within a few seconds.
- Check 10a: the second reply line. New 10d: delete the lower Table outright, `!rebuild_matching`
  (still "only partly reconciled" with the hint), delete the tab, `!feeds Split Pea GOLF` (made
  again), then `!remove_from Split Pea GOLF` and re-type the two notes so the following state tables
  and check 11 still hold (a note under 10 says the tables are the state after 10c; after 10d, the same
  without the "Mine" column). Check 11's wording: the "Mine" column already went in 10d.
- New check 12 (both Tables made ranges, cells left; `!feeds Split Pea GOLF`: nothing overwritten, log
  line `the matching tab has lost its tables`, `!rebuild_matching` says so; delete the tab and
  `!remove_from Split Pea GOLF`: made again; state as after 11). Marked Do first.
- Old 12-19 renumbered 13-20; cross-references re-walked: Do-first list (2, 6, 10, 11, 12 and 15),
  setup "for check 15", "Part B (check 19)", "as in checks 11 and 12", "State after 15: as check 14",
  "the same as check 18", Part B "f. (15)".
- Check 15a (was 14a): extras copied BEFORE the main tab on the solved spreadsheet, so the matching tab
  may sit just before the puzzle's tab there: note which. 15c: expected directly after the puzzle's
  own tab after `!unsolve`, note if not.
- Check 17 (was 16): "at most one running and one trailing at any moment", keeping "single digits to
  low tens of calls, not about fifty".

## Mutations (run for real, each restored by editing the line back)
- (a) `_announce_given_matching_tab`: `await self.notifier.board_changed(hunt)` → `pass`. Red: 4 tests,
  e.g. `test_a_tab_made_pushes_the_board_once_and_refreshes_the_parents_pin_after_the_locks`,
  `test_a_tab_remade_after_a_hand_delete_is_announced`, `test_a_notifier_failure_never_fails_the_refresh`,
  `test_no_guild_found_pushes_the_board_and_skips_the_pin` — "Expected board_changed to have been
  awaited once. Awaited 0 times."
- (b) `_enter_solved`: the schedule moved above the extras' commit loop. Red:
  `test_the_parents_own_solve_or_unsolve_schedules_one_refresh_after_the_extras_commits[solve]` —
  `assert [('schedule', 1), ('commit', 77), ...] == [('commit', 77), ('commit', 78), ('schedule', 1)]`.
- (c) `_moved_table_renames`: back to `name.startswith(old_name + "_")`. Red:
  `test_a_solvers_table_sharing_the_prefix_with_a_non_numeric_suffix_is_left_alone` — S1 (the solver's
  `GivenMinis 900_notes`) renamed instead of T1.
- (d) the no-Tables branch: `if not await self._given_tab_is_empty(...)` → `if False:` (always
  re-prepare). Red: `test_a_tab_whose_tables_are_gone_but_whose_cells_remain_is_left_alone`
  (`assert [] == ['the matching tab has lost its tables']`; its fake was given a second sheet list so a
  wrong re-prepare runs on to the assertion rather than exhausting the fake) and
  `test_an_existing_tab_with_no_tables_at_all_is_prepared_again_without_a_new_tab` ("Expected
  _values_get to have been awaited once").
- (extra, 6b) `_GIVEN_TABLE_NAME` without `(?:_\d+)?`. Red:
  `test_a_table_named_for_another_page_with_a_clash_suffix_is_renamed`.
- After the mutations: `grep -rn MUTATION bot/ tests/` found only the unrelated H5 docstring heading;
  `git diff --stat` showed only the 14 intended files.

## Pre-existing tests edited, and why no assertion is weaker
- `tests/test_given_matching_tab_service.py` `_gsheet` fake: `get_puzzle_sheet_index` (was
  return 4) and `get_unique_tab_name` (was identity) now raise if called; `_sheet_index_of` and
  `_unique_name` are the cog's real ones; `_values_get` added (empty). Stricter: the old helpers may no
  longer be used.
- `test_first_refresh_makes_the_tab_after_the_puzzles_own_and_records_the_extra`: one more sheet list
  supplied (the read under the lock); `create_blank_tab` index 5 → 6 (now computed: main tab index 5 + 1,
  instead of a mocked 4 + 1); `sheet_list.await_count` 2 → 3 (the old 2 hid the two reads inside the
  mocked helpers; the real count falls from 4 to 3). Every other assertion unchanged.
- `test_the_row_is_committed_only_after_the_tab_is_prepared_and_a_failure_deletes_the_tab`: one more
  sheet list supplied. Assertions unchanged.
- `test_a_tab_deleted_by_hand_is_made_again_and_the_extra_updated_not_duplicated`: index 5 → 6
  (computed). Its three sheet lists now mean outer / under lock (re-check and index) / after.
- `test_a_solver_tab_row_the_poller_made_for_the_new_page_is_taken_over`,
  `test_making_the_tab_holds_the_puzzles_lock`, `test_a_files_hunt_puzzle_gets_the_tab_in_its_own_file`:
  one more sheet list supplied; files test index 5 → 6. Assertions otherwise unchanged.
- `test_a_new_tab_for_a_puzzle_on_the_solved_spreadsheet_goes_there`: index 5 → 6;
  `get_puzzle_sheet_index.assert_awaited_once_with(soup.parent, "SOLVED")` replaced by
  `[c.args for c in sheet_list.await_args_list] == [("SOLVED",)] * 3` — every read, including the one
  that gives the index, is pinned to the solved spreadsheet, and the index itself is pinned by the
  `create_blank_tab` assertion.
- `test_an_existing_tab_with_no_tables_at_all_is_prepared_again_without_a_new_tab`: gained one
  assertion (the values read and its range); nothing removed.
- `tests/test_given_matching_tab_commands.py::test_puzzle_branch_reports_problems`: expected reply
  gains the second line; still an exact equality.
- `tests/test_given_matching_tab_untouched_by_headers.py`: gained `assert None not in got`.
- `tests/test_given_matching_tab_requests.py` (hunt-tab snapshot) and every other pre-existing test:
  unedited.

## Gates (after the last code edit)
- Focused: `timeout 240 $PY -m pytest tests/test_given_matching_tab_service.py tests/test_given_matching_tab_triggers.py tests/test_given_matching_tab_requests.py tests/test_given_matching_tab_untouched_by_headers.py tests/test_given_matching_tab_commands.py tests/test_move_puzzle_sheet_ordering.py tests/test_lock_ordering.py -q` → `113 passed in 0.94s`
- Full: `timeout 600 $PY -m pytest tests/ -q` → `6165 passed, 2 warnings in 60.62s` (was 6141; +24 new);
  no "never awaited" / "Task was destroyed" in the log (grep count 0).
- `$PY -m ruff check` → `All checks passed!`
- `basedpyright --pythonpath $PY bot/` → `0 errors, 0 warnings, 0 notes`
- `npm test` (frontend/) → `Test Files 82 passed (82)`, `Tests 985 passed (985)`, no skips
- `npm run build` → `✓ built in 4.39s`
- `node build-guide.mjs` → `wrote public/guide/ (15 pages + search index), guide.html, commands.html and 30 images`
  (generated output is gitignored; nothing to commit).
The frontend gates ran before the last Python edit (the announce moved into a `finally`); no frontend
file changed after them.

## Concerns
1. The announce runs in a `finally`, so a tab made and recorded is announced even when a later
   reconcile raised (a test pins it). The brief said "after the reconciles are done"; I read that as
   "not before them, and never under the locks". If the intent was "only on success", it is one line
   to drop the `finally`.
2. Check 2's two-blank-rows geometry and check 15's tab positions in PLANS.md are taken from the brief;
   I did not re-derive them from `reconcile_table` / `move_puzzle_to_solved_sheet` in this session.
3. New check 12 relies on Sheets offering "convert to range" (or a delete that keeps cells); the step
   says to skip and report if it does not. Check 10d's "delete the lower table outright" may or may not
   remove its cells in Sheets; either way the code reports the missing Table (the upper one remains).
4. AGENTS.md "Cost" still says making the tab is "about a dozen calls": it is now two fewer, still
   roughly a dozen; left as is.
5. In `_make_given_matching_tab`, when a solver-tab row is taken over, the old extra's row is deleted
   before the commit; if that commit then fails, the tab is deleted (item 5) but the old row is already
   gone. The next refresh makes a fresh tab and row, so nothing is left unrecorded; noted only.
