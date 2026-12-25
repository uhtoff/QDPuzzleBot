# Sheet engine stage 5: the `groups` defaults. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A hunt whose sheet mode is `groups` follows the 13 December rules: a group gets a file when it is formed, a puzzle made in a group is a tab in its file, an ungrouped puzzle has a file of its own and moves into its target's file once, and leaves again when its last feed tag goes or its group is deleted.

**Architecture:** The mode is a set of defaults, asked through `bot/core/sheet_location.py` (`new_sheets_get_own_file`, and the new `groups_get_files`). Everything else is stage 4's engine: `ensure_group_file`, `move_block`, `sheet_ops`. The automatic moves are scheduled as background runs of `sheet_ops`, never awaited under a puzzle lock, and each decides again from the puzzle as it is once it holds the locks.

**Tech Stack:** Python 3.12, discord.py, Quart, MariaDB/MySQL, pytest.

**Spec:** `docs/superpowers/specs/2026-12-13-group-files-sheet-mode-design.md` rules 1 to 4, 6, 6a, 8 and 9; `docs/superpowers/specs/2026-12-24-sheet-engine-design.md` ("What a mode decides", "Edge cases settled"). Roadmap stage 5.

## Global Constraints

- Tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`. Lint: `pipenv run ruff check`. Types: `pipenv run basedpyright bot/`.
- No migration: `hunts.sheet_mode` is `VARCHAR(10)`.
- No third branch beside the other two: a check that reads `mode == "groups"` anywhere but `sheet_location.py` is in the wrong place.
- A tabs or files hunt behaves exactly as before.
- Service methods take no locks; `sheet_ops` does.
- Say group, target puzzle and tag.

## Decisions made here

1. **`groups` is accepted wherever a mode is validated** (hunt creation by command, by dashboard and by server setup). Choosing it on the forms, and switching to it mid-hunt, are stage 6. Wherever the code asked "is this a files hunt" to decide about the Drive folder, it now asks "is this not a tabs hunt".
2. **A group gets its file when it gains its target** (rule 1), in a `groups` hunt, with nobody asked: `ensure_group_file` at each of the four places a group's target is set. The target's own file becomes the group's file ("own thing"), or the group joins the file its target is already in ("promoted in place"). A group with no target has no file.
3. **Rule 1's offer** (a target promoted as its own thing while its tab is in another group's file): `!extract_target_to_category` and the Extract dialog offer to give the group a file of its own. Accepting moves the target's tab into a new file, which becomes the group's file; its link changes. Not accepting changes nothing. The bot's automatic extract on overflow never offers and never moves a sheet.
4. **The sheet follows the channel** (rule 3). Wherever a feeds tag moves a puzzle's channel into the group's category (the "move" kind of tag, and a first feed tag), a `groups` hunt also moves its sheet into that group's file: once, automatically. Not for a target puzzle (rule 4), a subpuzzle, a puzzle already in a group's file, a puzzle whose "moved once" flag is set, or a solved puzzle. An add-only tag and an informs tag move nothing.
5. **A puzzle made in a group's file is marked as moved once** (rule 2: "its tab is created there and doesn't move on its own").
6. **Removing the last feed tag** (rule 9) sends the sheet back to a file of its own and clears the flag, in a `groups` hunt, for a puzzle that is in a group's file and is not a target. Decided from the puzzle's tags as they are once the locks are held, so every untag path gets it from one hook.
7. **Deleting a group and keeping its puzzles** (rule 8): each kept puzzle left with no feed tag goes back to a file of its own. The deleted group's file, once no group names it: its notes' rows are re-kinded so the worker deletes the whole file when the last note's hour is up; with no note pending it is deleted at once. A file another group still names stays, and that group becomes the one that formed it.
8. **Rules 6 and 6a** are stage 4's and apply as built.

## Review Focus

1. **A puzzle tagged twice quickly** (two feeds tags before the first move lands): it moves once. `test_a_second_follow_finds_it_moved_and_does_nothing`.
2. **An add-only tag in a `groups` hunt:** no sheet moves. `test_an_add_only_tag_schedules_no_move`.
3. **A files hunt:** none of the automatic moves is ever scheduled. `test_a_files_hunt_schedules_nothing`.
4. **The last feed tag removed from a solved puzzle:** it stays (a solved puzzle's sheet does not move). `test_a_solved_puzzle_is_not_sent_back`.
5. **Deleting a group whose file another group shares:** the file and the other group's tabs stay. `test_a_shared_file_survives_one_groups_deletion`.

---

### Task 1: the mode value and the two questions
### Task 2: a group gets its file when it gains its target
### Task 3: the sheet follows the channel; the last feed tag sends it back
### Task 4: deleting a group; rule 1's offer
### Task 5: hand test, AGENTS.md, the roadmap
