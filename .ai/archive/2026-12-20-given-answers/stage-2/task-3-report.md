# Task 3 report: service seams and deleting a mini

Status: DONE_WITH_CONCERNS (concerns are minor, listed at the end)
Commit: 35d8af65 on `given-answers-2` (not pushed)

## What was built

`bot/core/puzzle_service.py`, beside the stage 1 given seams (after `remove_given_answer`):

- `place_given_answer(hunt, parent, mini, answer_id, *, only) -> bool`: checks, then
  `_hidden_group_for(hunt, mini)` (finds or makes the mini's group, adds its `target`
  tag), then `PuzzleJsonDb.place_given(parent.id, answer_id, group.id, only=only)`.
  Returns the store's bool.
- `unplace_given_answer(hunt, parent, mini, answer_id)`: reads the group with
  `get_minimeta_group(mini.id)` and never makes one. `ValueError("not placed")` when
  there is no group or the answer in hand is not on it. It is also raised when the store
  removes nothing (the copy in hand was stale).
- `clear_given_placements(hunt, parent, answer_id)`, `set_given_feeds_nothing(hunt, parent,
  answer_id, on)`: write through the store. LookupError if the store says the answer is
  not one of the parent's.
- `set_given_expected(hunt, mini, count, *, confirmed)`: refuses in this order: `not a
  mini`, then `no given answers` (the parent is loaded by `mini.mini_of`), then `bad count`
  (outside 1..200). `count=None` clears the count and forces confirmed=True. **If the mini
  has no group, `None` does nothing and makes no group**: clearing is not "setting" one,
  and the spec makes a group only on a placement or a count.
- `given_counts(hunt, parent)`: one `(mini, matching.given_count(...))` per mini, in
  `self.get_minis(parent.id)` order.
- `given_placed_on(parent)`: `{answer id: [mini ids in mini order]}`. A placement on a
  group that is not one of this parent's minis' groups is left out.
- Private helpers: `_given_of` (GivenOnMini if `parent` is a mini; LookupError otherwise),
  `_check_mini_of` (`mini.mini_of != parent.id` gives `ValueError("not a mini")`), and
  `_reload_given`.
- Every refusal is raised before any write. The five writers carry `@pushes_board()` only.
  None of them calls `refreshes_matching`, a sheet, an announcement or `commit`.
- **Reload deviation:** after each write, `parent.given_answers` is re-read with
  `PuzzleJsonDb.get_by_attr(id=parent.id).given_answers`, not `get_given_answers`, because
  `get_given_answers` returns the answers WITHOUT placements (its docstring says so). With
  it, `given_counts` and `given_placed_on` would read every answer as unplaced straight
  after a placement.
- `_drop_given_group(mini_id)`, a staticmethod beside `_drop_empty_minimeta_group`: deletes
  the `Minimeta` group targeting the mini, if there is one. Its placements go by cascade.

## Ruling 5: every route that deletes a mini's row

"Before" is what happened with the helper call reverted (each one reverted on its own, live
lifecycle test run, then restored).

| Route | Site | Group already went before my change? | Added |
|---|---|---|---|
| `delete_mini`, `delete_minis`, deleting the parent, `make_group_target(old_target="delete")`, `_teardown_group_target` (its per-mini `delete_puzzle`) | `delete_puzzle`, after `PuzzleJsonDb.delete(puzzle.id)` in the `if puzzle.mini_of:` block | **No.** Reverted, three tests go red: `test_deleting_one_mini_drops_its_group_and_keeps_the_given_answers`, `test_deleting_all_minis_drops_every_group`, `test_deleting_the_parent_leaves_no_hidden_group` (the group row survives; `[M1, M2]` still targeted) | `self._drop_given_group(puzzle.id)`, before the hand-set Expect shift, so it runs before any refresh that can raise |
| `delete_round` (direct row deletes) | the loop after the per-puzzle deletes (`if not puzzle.mini_of: ... _drop_empty_minimeta_group`) | **No.** Reverted, `test_deleting_a_group_that_takes_the_parent` goes red | `else: self._drop_given_group(puzzle.id)` |
| `_drop_mini_row` (the `_teardown_group_target` fallback) | after `PuzzleJsonDb.delete(mini.id)` | **No.** Reverted, `test_a_mini_row_dropped_after_a_failed_delete_takes_its_group` goes red | the call after the delete, and also on the early return "row already gone" (delete_puzzle can raise after its row delete). Covered by `test_dropping_a_mini_whose_row_already_went_still_takes_its_group` |
| `delete_hunt` | after the parents' hidden-group loop | **Yes, by cascade:** `HuntJsonDb.delete(hunt.id)` at the end cascades `tag_group.hunt_id`. Reverted, the test stays green | a loop calling `_drop_given_group` for each mini, for consistency with the parents' loop (the groups would otherwise stay until the hunt row goes) |
| `_cleanup_orphan_puzzle` (`create_mini`/`create_puzzle` failure) | `PuzzleJsonDb.delete(puzzle.id)` | not applicable: the row was created in the same call and no placement can exist yet | nothing |
| `_teardown_group_target` target delete (`PuzzleJsonDb.delete(target.id)`) | a group's target is never a mini (`check_group_target` / `convert_to_type` refuse `is_mini`) | not applicable | nothing |

No other `PuzzleJsonDb.delete` call or `DELETE FROM puzzles` exists in `bot/`. I grepped
for both.

## Foreign keys (read from `information_schema` on puzzlebot_test, matching migrations 022 and 070)

- `tag_group.hunt_id` references `hunts` ON DELETE CASCADE (constraint `HuntID`), so
  deleting a hunt row takes every group of the hunt, hidden ones included.
- `tag_group.target_puzzle_id` has **no** foreign key (migration 029 added only an
  index). Deleting a puzzle row leaves any group targeting it behind. Only its `target`
  tag goes, by `tags.puzzle_id` CASCADE.
- `answer_placements.tag_group_id` and `answer_placements.answer_id` are ON DELETE CASCADE
  (070). Deleting the group takes its placements, and deleting the parent takes its given
  answers and their placements.
- `puzzles.hunt_id` has no foreign key, so the tests delete puzzles explicitly.

## Ruling 6: callers of `_drop_empty_minimeta_group(x)`

| Caller | x | Can x be a mini that survives? |
|---|---|---|
| `convert_to_type` (reused member with minis, line ~2446) | `puzzle.id` | No: `convert_to_type` raises `RuntimeError("is_mini")` at its first line |
| `_attach_target` (line ~2802) | `puzzle.id` | No: its callers are `convert_to_type` (refuses a mini) and `make_group_target` (`check_group_target` raises `is_mini` in step 1). Also guarded by `if minis:`, and a mini has none |
| `delete_puzzle` after deleting its minis (~3589) | `puzzle.id` | No: guarded by `if not puzzle.mini_of` |
| `delete_puzzle` after a mini's row delete (~3617) | `puzzle.mini_of` | No: the parent; a mini cannot have minis (`create_mini` raises `mini_of_a_mini`) |
| `delete_round` (~3827) | `puzzle.id` | No: guarded by `if not puzzle.mini_of` |
| `create_mini` failure undo (~5391) | `minimeta.id` | No: `create_mini` raises `mini_of_a_mini` before anything when `minimeta.mini_of` is set |

None needed a guard, so `_drop_empty_minimeta_group` is unchanged.

## Ruling 7: the 12 `get_minimeta_group` call sites, with a mini that has a given group

| Line (now) | Site | With such a mini |
|---|---|---|
| 1355 | `refresh_parent_rollup(hunt, parent)` | Never handed a mini. Its eight callers pass `PuzzleJsonDb.get_by_attr(id=puzzle.mini_of)` (the parent), or filter on `p.is_minimeta` (`refresh_parent_rollups`), or go through `_refresh_parent_rollup_safe` (which returns early unless `get_minis(parent.id)` is non-empty, and a mini has none) |
| 2243 | `convert_to_type` promote | Refused first: `raise RuntimeError("is_mini")` (line 2225) is the method's first statement, before line 2243 |
| 2549 | `make_group_target` step 2 | Refused first: step 1 `check_group_target` raises `is_mini` (line 2480). Also `hidden` is only read `if minis`, and a mini has none |
| 2630 | `make_group_target` after attach | Same refusal, and `hidden` is None for a mini |
| 3121 | `_enter_solved` (solve) | Sets the mini's group to solved with the mini's `solve_time`. Wanted: CHECK_079 "hidden group out of step" demands it, and the test shows it |
| 3270 | `_leave_solved` (unsolve) | Sets it active, `solve_time` None. Wanted, and tested |
| 3714 | `_after_minis_removed(hunt, parent)` | Called with the parent (`puzzle.mini_of`), never the mini |
| 4044 | answer write restamp | Keeps the mini's group's `solve_time` in step. Wanted |
| 5070 | `rename_puzzle` | Renames the mini's group. Wanted, and tested (`test_renaming_a_mini_renames_its_group`, which also checks that the parent's group keeps its name) |
| 5231 | `_hidden_group_for` | Used for the mini on purpose |
| 5298 | `_drop_empty_minimeta_group` | Never handed a surviving mini (ruling 6) |
| 7411 | `delete_hunt` parents' loop | Parent ids only (`p.mini_of`) |

New call sites are `unplace_given_answer`, `set_given_expected(None)` and
`_drop_given_group`, all with the mini.

## The script change (`ops/subpuzzle/check-2a.sh`)

The "no subpuzzle tag" rule in `GROUP_CHECK_078` gains:

    AND NOT EXISTS (SELECT 1 FROM tags mt WHERE mt.puzzle_id = g.target_puzzle_id AND mt.edge_type = 'subpuzzle')

A header comment says why. The other three GROUP CHECK rules and CHECK_079 are untouched.
`bash -n` passes. The test `_script_query(name)` reads `NAME="...;"` out of the script with a
regex: it extracts the text rather than copying it, so the test and the script cannot drift.
It then runs CHECK_078, GROUP_CHECK_078 and CHECK_079 (the post-mode must-be-empty queries)
read-only, and keeps the rows that touch the fixture's puzzles or groups, because the shared
database holds other hunts. Against the whole local `puzzlebot_test` the three queries return
0, 0 and 0 rows (run read-only through the driver; the script itself was not run anywhere).

- The test with the amendment reverted goes red:
  `{'GROUP_CHECK_078': [('no subpuzzle tag', 35387, 107128), ('no subpuzzle tag', 35388, 107129)]} != {'GROUP_CHECK_078': []}`.
- `test_group_checks_still_report_a_bad_mini_group` shows the checks still catch "more than
  one Minimeta group" and "hidden group out of step" for a mini's group.

## Tests

- `tests/test_service_given_placements.py` (new, mocked, 33 tests). It covers each seam's
  writes and its refusals, the parent-is-a-mini and stranger refusals, reload with
  placements, set_expected bounds 0/1/200/201/-3 and None, the counts and the map in mini
  order (two orders, so the order cannot be a sort by group id), and one board push per seam
  (none when refused).
- `tests/test_given_mini_group_lifecycle.py` (new, LIVE DB, 14 tests, a throwaway hunt per
  test). Teardown in `finally`: tag_group, then puzzles, then the hunt.
- Ruling 9 (`test_a_mini_with_a_given_group_solves_exactly_as_one_without`): two identical
  setups, one mini with a given group and one without. It runs the same solve with a mocked
  guild, Sheets cog (AsyncMock) and notifier (AsyncMock). It compares the normalised
  `mock_calls` of all three, the background Meta Matching refresh count, and the
  announcement text, built with `bot.core.notifier.build_feeder_announcement` from the
  recorded `feeder_answer_changed` call: `✅ <#M_CHANNEL> solved: \`STEW\``.
  - The recorded calls are: Discord `get_channel_or_thread` and `.edit` (archive); Sheets
    `move_puzzle_to_solved_sheet` and `render_contribution`; notifier
    `feeder_answer_changed` and `board_changed`.
  - `refresh_matching_tab_safe` is stubbed. It runs as a background task that reads
    `_gsheet_cog` when it runs, so it would land in the other setup's mocks.
- Ruling 10, adapted assertion: the brief's `db.tag_puzzle_with_edge.assert_called_once_with(oxtail.id, g.id, "target")`
  fits as written (`_hidden_group_for` calls `PuzzleJsonDb.tag_puzzle_with_edge`). I added
  `move_subpuzzle_tag` not called and `commit` not called.

### Pre-existing tests changed, with reasons

- `tests/test_board_push_service.py`: added the five new seams to `EXPECTED_PUSH_METHODS`.
  The registry requires it ("Add a method here when it mutates board-visible state").
- `tests/test_subpuzzle_dual_write.py` (6 tests). Its mocks used
  `get_minimeta_group.return_value = make_round(id=70)` for ANY id, so the new lookup of the
  mini's own group returned the parent's group and deleted it a second time ("delete called
  2 times: 70, 70"). That is a mock artifact: the real store answers by target id.
  - The mocks now answer by id (`70 if pid == 3 else None`).
  - The lookup-list assertions now include the mini's own lookup:
    `assert_called_once_with(3)` became `== [(9,), (3,)]`; `[(3,), (4,)]` became
    `[(3,), (4,), (9,), (10,)]`; `[1, 2]` became `[1, 2, 3]`.
  - The lists are still exact, so they keep their falsifying power. I checked one: with
    `delete_round` changed to look a mini up as a parent as well, the adapted
    `test_full_round_delete_drops_a_deleted_parents_hidden_group` goes red (`[1, 2, 3, 3]`).
    The `gdb.delete` assertions are unchanged.

### RED

`timeout 180 $PY -m pytest tests/test_service_given_placements.py tests/test_given_mini_group_lifecycle.py -q`
gives `46 failed in 0.58s`, all `AttributeError: 'PuzzleService' object has no attribute
'place_given_answer'` (the live fixture places through the seam). The lifecycle file then
had 13 tests; the 14th, the `_drop_mini_row` early-return test, was added after GREEN.

### GREEN

- Focused (both files, `-W error::RuntimeWarning`): `46 passed in 0.73s`. Then with the 14th
  lifecycle test, plus `test_minimeta_parent_deletion.py`, `test_minimeta_service.py` and
  `test_service_placements.py`: `177 passed in 1.75s`.
- Full suite: `timeout 600 $PY -m pytest tests/ -q` gives **5983 passed, 0 skipped, 2
  warnings in 58.12s**. The warnings are discord.py's `DeprecationWarning` in
  `discord/utils.py`, not from this change. Load average was 0.22.
- `$PY -m ruff check` gives `All checks passed!`.
- `basedpyright --pythonpath $PY bot/` gives `0 errors, 0 warnings, 0 notes`.
- No fixture rows were left in `puzzlebot_test` (checked by name and hunt).

## Mutation results

- **(a)** Removed `_drop_given_group(puzzle.id)` from `delete_puzzle` (the single-mini path).
  Red: `test_deleting_one_mini_drops_its_group_and_keeps_the_given_answers` (`assert
  TagGroupData(name='Split Pea', ... target_puzzle_id=106971 ...) is None`), and also
  `test_deleting_all_minis_drops_every_group` and
  `test_deleting_the_parent_leaves_no_hidden_group`. Restored by editing back.
- **(b)** Changed `_check_mini_of` to `if mini.mini_of is None:` (dropped the same-parent
  check). Red: `test_place_refuses_a_mini_of_another_puzzle_and_an_unknown_answer` (`DID NOT
  RAISE ValueError`) and `test_unplace_refuses_a_stranger_and_an_unknown_answer` (it got
  "not placed" instead of "not a mini"). Restored by editing back.
- The per-route reverts are in the ruling 5 table, and the script revert is under "The script
  change". `grep -c MUTATION` gives 0, and the tree was clean before the commit.

## Files changed

- `bot/core/puzzle_service.py` (+131: the seams, the helpers, 5 call lines)
- `ops/subpuzzle/check-2a.sh` (+4)
- `tests/test_service_given_placements.py` (new)
- `tests/test_given_mini_group_lifecycle.py` (new)
- `tests/test_board_push_service.py` (+2)
- `tests/test_subpuzzle_dual_write.py` (mocks answer by id; 4 assertion lists)

## Concerns

1. `_reload_given` uses `get_by_attr`, a full puzzle hydrate (about 7 queries), per write.
   I did this because `get_given_answers` carries no placements. A narrow store reader of
   given answers with placements would be cheaper, but the store is Task 1's.
2. `set_given_expected(mini, None)` on a mini with no group writes nothing and makes no
   group. It still pushes the board once.
3. `check-2a.sh pre` query "(d) empty hidden groups the migration will remove" (a note-only,
   not must-be-empty, stage 2a pre-flight for migration 078) would now list minis' given
   groups too. It is historical, so I left it alone. Task 7 may want a word in its docs.
4. `bot/web/data.py:734` reads roll-up records joined to `Minimeta` groups. A mini's group
   never gets a `rollups` row (nothing calls `refresh_target` on it: ruling 7 shows
   `refresh_parent_rollup` is never handed a mini), so I made no change. Noted for the
   reviewer.
5. AGENTS.md lists the live-DB files. The new `test_given_mini_group_lifecycle.py` is not
   yet in that list, which Task 7 edits.
