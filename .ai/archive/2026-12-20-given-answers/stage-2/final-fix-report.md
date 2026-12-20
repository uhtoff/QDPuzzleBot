# Final-fix report, given answers stage 2

All 7 items done, one commit on given-answers-2 (not pushed).

1. tests/test_given_hunt_matching_unchanged.py (new, live DB, own hunt, torn down in finally); added to AGENTS.md Live-DB list (columns re-aligned, each file once).
   Snapshot before/after: TagGroupJsonDb.get_all ids+names, listed_metas ids, group_count per listed group, per old puzzle (is_unassigned_puzzle via eligible_targets, is_target, is_minimeta, tag edges), real get_hunt_puzzles / get_all_tag_groups / get_rollups_by_tag_group / build_board. Board compared with the new parent taken out of its (Unassigned) bucket and the count adjusted; asserts parent is in Unassigned only, answers == [], given_answers placed_on == {ARIEL: both minis, BAKER: mini 2, CAROL: []}, no hidden group id or Minimeta in any group view.
   Mutation (a) drop Minimeta filter in MySQLTagGroupJsonDb.get_all: red at `assert after[key] == before[key], key` (key "groups": 3 extra groups).
   Mutation (b) drop `a.given = 0` (data.py:687): red at the board comparison (`_board_without`; a "Feeds Nothing" bucket appears from the parent's given feeds-nothing answer, because the given answers land in `answers`). Both restored with git checkout (no other edits in those files).
2. puzzle_service.py place_given_answer / set_given_expected re-read the mini (get_by_attr(id=mini.id)) before _hidden_group_for; ValueError("not a mini") if gone or mini_of mismatched. Cog `_feeders_given` now replies ":x: That mini is no longer there. Nothing changed." for "not a mini" (previously fell into the "no given answers" line). Web route already maps it. Tests: test_service_given_placements.py (deleted / not-a-mini-any-more for both seams: no group made, nothing written; fixture get_by_attr now serves the minis; test_place_reloads... now asserts only the mini is re-read), test_given_placement_commands.py (new reply).
3. given.py split_mini_and_given and cog `_feeders_given`: `isascii() and isdigit()`. Tests: test_given_rules.py (["²","ariel"] -> None, no raise); test_given_placement_commands.py usage line for "²" and "²?".
4. test_given_mini_group_lifecycle.py::test_group_checks_still_report_a_parents_group_with_no_subpuzzle_tag. Mutation: the script's `AND NOT EXISTS (... mt ...)` exclusion replaced by `AND 1=0`: red (`assert [] == ['no subpuzzle tag']`). Script restored (no diff in ops/).
5. AGENTS.md: group made under mini's lock or parent's+all minis'; deleted under mini's lock or parent's (delete_round / _teardown_group_target); "no members other than its own target row".
6. PLANS.md checks 6c and 7: `!answers` replaced by `!remove_answer NOSUCH`, verified in code: find_answer raises LookupError -> ":x: No answer matches `NOSUCH`." + "The answers are:\n1. `PLUM`"; removes nothing (returns before any change).
7. PLANS.md: (a) ":white_check_mark: " added to the quoted replies in checks 2 (both), 4, 5f, 5h, 6b, 6d (both), 10 (all read from code lines 3297, 6101, 6149, 6317, 6344). (b) 11 and 12 describe the embed "Confirm deletion" with the quoted sentence then "**Google sheets will be permanently deleted (not recoverable).**", buttons Confirm delete / Cancel (_confirm_destructive). (c) orphan-placement SQL dropped; one clause says the foreign key cascades; hidden-group-gone query kept.

Re-walk of state, checks 6 to 12 (Split Pea / Oxtail placements):
- 6 end: BAKER / ARIEL, BAKER (PLUM given, feeds something)
- 7, 8, 9: unchanged
- 10 end: BAKER, DELTA, EMBER / ARIEL, BAKER
- 11 (Split Pea deleted): Oxtail only: ARIEL, BAKER; BAKER arrow Oxtail only; DELTA, EMBER no arrow
- 12 (all minis deleted): nothing placed
Every stated reply and state still follows.

Gates: focused 6 files 131 passed (before the final doc edit; unaffected); full `pytest tests/` 6053 passed, 0 skipped; ruff: All checks passed; basedpyright: 0 errors.

Concern: AGENTS.md still says "36 store-layer files" (already stale, not touched).
