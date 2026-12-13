# Task 5 report: Expect, Assigned and Need count minis (Python)

## Implemented
- `bot/core/matching.py`: `mini_total`, `effective_expected`; `group_count` counts a group's minis (all answers assigned; unsolved mini adds `max(own - answers, 0)` pending) and uses `effective_expected`. Own count read as `expected_answers or 1` (the field is a plain int, default 1; no accessor exists).
- `bot/core/refusals.py`: `below_minis_message(n)` (not in `MINI_REFUSALS`, per ruling).
- `bot/core/puzzle_service.py`: `group_mini_total`, `_shift_hand_set_expected(group, delta)`; `set_expected_feeding_answers` raises `ValueError("below_minis")`; shift calls at: `create_mini` (+count), `delete_puzzle` of a mini (the one place every mini delete passes: `delete_mini`, `delete_minis`, `!delete_puzzle`; group and count captured before the row goes; `delete_minis` therefore ends at stored - total once, no double count), `set_expected_answers` on a mini (delta), `_rehome_minis` (aggregated per group: - from the group left, + to the group joined; covers promote, target swap, demote, delete-group paths). Helper is a no-op when stored is None or group type is Minimeta; never stores below `mini_total`. The helper does not refetch the group: every caller passes a group it just read from the store.
- `!feeders N` below the floor: ":x: " + sentence; `!feeders clear` on a group with minis: "... is cleared. It now follows its minis: 7?." ; web route 409 `{"error":"below_minis","message":...}`. Web payload shape unchanged (stored value, None = not hand-set).
- Callers of `group_count` (`matching.metas_rows` for the matching tab, `feeding_counts` for `!feeders`/over-fill warnings) all pass `PuzzleJsonDb.get_all_from_hunt(hunt.id)`, i.e. the whole hunt including minis. Nothing to report. Board/web payloads read the stored column only, not `group_count`.

## TDD evidence
- RED step 1: `pytest tests/test_matching.py` -> 10 failed, 31 passed (example_c, default_expect x4 incl. mini_total, stored_expect_wins, mini_expecting_three, outstanding_pending, solved_mini_no_pending, other_group). Log kept at /tmp/t5-red1.log. GREEN: 41 passed.
- Mutation: replacing the mini pending term with `pass` -> 5 failed (example_c, stored_expect_wins, mini_expecting_three, all_outstanding_pending, other_group); restored.
- RED step 3: 6 failed, 3 passed before implementation (floor refusal, +1/-1 on create/delete, own-count shift, delete_minis, example D, example E; the 3 that passed are the set-above-floor/None, unset-stays-unset, convert-back cases, which assert no-change behaviour). Log /tmp/t5-red3.log. GREEN: 9 passed.
- Mutations: no shift in `delete_puzzle` and no shift in `_rehome_minis` -> 4 failed (create/delete, delete_minis, D, E); restored.
- Step 5 tests (feeders below floor, feeders clear with minis, web 409) were written after the implementation, not red-first; not mutation-checked.

## Numbers asserted (Task 6 mirrors)
Step 1 (`tests/test_matching.py`), (assigned, pending, expected, need):
| test | numbers |
|---|---|
| no minis, nothing stored, Y placed | (1, 0, None, None), confirmed True |
| example C: 5 minis (3 solved, 1 answer each), Y solved placed | (4, 2, 6, 0) |
| 5 minis, one expecting 2, none solved | expected 6, mini_total 6 |
| same + feeder Y (expects 1) | expected 7 |
| one mini a guess / all confirmed | confirmed False / True |
| feeder a guess (2 minis) | confirmed False |
| stored 8, 5 unsolved minis | expected 8, need 8-0-5 = 3; stored 8 guess -> (8, False) |
| mini expecting 3 with 1 answer, unsolved | (1, 2, 3, 0) |
| minis a (exp 1, none) + b (exp 3, 1 in) | (1, 3, 4, 0) |
| solved mini expecting 3 with 1 answer | assigned 1, pending 0 |
| group X: 2 minis (1 solved); group O: 3 minis all solved | X (1, 1, 2); O (3, 0, 3); mini_total X 2 |

Step 3 (`tests/test_expected_feeding_answers_service.py`, minis expecting 1,1,1,1,2 = floor 6):
| test | numbers |
|---|---|
| set 5 | ValueError below_minis, stored stays None |
| set 8 / 6 / None | stored 8 / 6 / None |
| at 8, create_mini (exp 1) -> 9; delete it -> 8 | 9, 8 |
| nothing stored, create_mini | None |
| at 8, mini exp 1 -> 3 -> 1 | 10, 8 |
| at 8, delete_minis (5 minis, total 6) | 2 |
| example D: R stored 4, 3 minis (exp 1) join | 7; hidden group gone |
| example E: G 8, swap to Z keep X | G 2; X's hidden group None |
| convert back to plain puzzle | hidden group None |

## Files
bot/core/matching.py, bot/core/refusals.py, bot/core/puzzle_service.py, bot/cogs/puzzles.py, bot/web/actions.py; tests: new tests/test_expected_feeding_answers_service.py; changed tests/test_matching.py (+ `_pz` gains `mini_group`, `confirmed` kwargs, additive), test_feeders_command.py, test_web_feeding_answers.py.

## Pre-existing tests changed (no assertion weakened)
- tests/test_feeders_command.py::test_clear: its mocked `feeding_counts` now returns a MetaCount with expected None (the cog now reads it after a clear); same assertions.
- tests/test_minimeta_service.py (2 create_mini tests), tests/test_compact_header.py::test_create_mini_copies_the_hunt_style, tests/test_sheet_location.py::_mini_welcome, tests/test_header_links.py (2 create_mini tests): their all-mock store returned a MagicMock group whose stored Expect now gets read; each sets `expected_feeding_answers = None` on that mock ("nothing hand-set"). Assertions untouched.

## Checks
Matching/new/minimeta/follow/delete_minis set passes; `ruff check bot tests` clean; basedpyright 0 errors; full suite 5644 passed, 0 skipped.

## Concerns
- A mini deleted through `delete_puzzle` of its parent (parent not a target) shifts a group that is hidden anyway: no-op. Fine.
- Stored value of a hand-set group is clamped up to `mini_total` if a shift would drop it below.

## Fix round 1
Finding: `set_expected_answers` skipped the group shift when `_finish_answer_write` raised SheetRefreshError after committing the count.
- Change: the count's commit point is inside `_finish_answer_write`, so it is wrapped: `except SheetRefreshError` shifts (via new `_shift_for_new_count`) and re-raises; the normal path shifts after. Any other error (or a ValueError from `record_set_expected`, which is before the try) does not shift.
- Tests (tests/test_expected_feeding_answers_service.py): `test_a_failed_sheet_refresh_after_the_count_committed_still_moves_the_value` (G 8, mini 1->3, write commits then raises SheetRefreshError: error surfaces, count 3, stored 10) and mirror `test_a_refusal_before_any_write_leaves_the_value_alone` (stored stays 8).
- RED before fix: `assert 8 == 10` (1 failed, 10 passed).
- GREEN: `timeout 180 python -m pytest tests/test_expected_feeding_answers_service.py tests/test_matching.py tests/test_minimeta_service.py -q` -> see below; ruff clean; basedpyright 0 errors.
93 passed in 0.73s
