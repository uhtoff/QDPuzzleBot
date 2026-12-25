# Sheet engine stage 4: the deliberate moves. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A group can have a file. A puzzle's sheet can be moved into it, a whole group collected into it, and a puzzle given its own file again, from the dashboard and by command, in any hunt that has a Drive folder.

**Architecture:** A group records its file (`tag_group.google_sheet_id`); the file's `sheet_files` row is kind `group`, with the group that formed it. A puzzle whose spreadsheet is a group's file carries a transient `shared_file` flag, and every place that today reads "names a file and is not a subpuzzle" as "owns the file" asks `sheet_location.has_own_file` instead. The moves are `move_block` (stage 3) behind three service methods; the locked loops both edges share live in `bot/core/sheet_ops.py`.

**Tech Stack:** Python 3.12, discord.py, Quart, MariaDB/MySQL, Google Sheets and Drive APIs, pytest. Frontend: React, Mantine, vitest.

**Spec:** `docs/superpowers/specs/2026-12-24-sheet-engine-design.md` ("Files", "What a file's kind decides", "The deliberate moves", "Edge cases settled", "Around the sheets"), and rules 5, 6, 6a, 7 of `2026-12-13-group-files-sheet-mode-design.md`. Roadmap stage 4.

## Global Constraints

- Tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`. Lint: `pipenv run ruff check`. Types: `pipenv run basedpyright bot/`. Frontend: `cd frontend && timeout 170 npm test > /tmp/fe-test.log 2>&1` and `npx tsc --noEmit`.
- The migration is **090**. CI runs MySQL 8: no MariaDB-only syntax.
- Service methods in `bot/core/puzzle_service.py` take no locks. `bot/core/sheet_ops.py` is an edge: it takes them.
- Every bang command has a dashboard control, and both take the same puzzle locks.
- Say group, target puzzle and tag. Dashboard copy says "tag".
- One file often holds several groups. Nothing names a file by one group or assumes its tabs share a group.
- A tabs or files hunt nobody uses a move in behaves exactly as before.
- Nothing is pushed by an agent without the user's leave. Agents cannot push `main`.

## Decisions made here (the spec's "left to the builder")

1. **Columns (090).** `tag_group.google_sheet_id` (the group's file, `''` for none); `sheet_files.forming_group_id`, `sheet_files.in_solved_folder`, `sheet_files.last_edit_at`; `puzzles.sheet_moved_once`. The group's file and the moved-once flag are written only by narrow setters, never by a whole-object commit (a stale copy must not clear them).
2. **`PuzzleData.shared_file`** is transient, read at load: its spreadsheet has a `group` row. `sheet_location.has_own_file(puzzle)`: it names a file, is not a subpuzzle, and the file is not shared.
3. **A group's file is the file its target puzzle's tab is in.** If that is the target's own file it becomes a `group` file, formed by this group (link unchanged, nothing moves). If it is already a group's file (the target was promoted inside another group's file), this group joins it. No target, or a target whose tab is in the hunt's spreadsheet: refused (`group_no_target`, `target_not_in_a_file`). A new file for such a group is stage 6's, with the mode switch that first makes it possible.
4. **Becoming a group's file re-kinds its old addresses.** `sheet_moves` rows from that spreadsheet with `from_kind = 'own'` become `'group'`, so an old address is matched on spreadsheet and tab from then on, and no stub row can delete the file (review finding F11). `_work_stub` also refuses to delete a spreadsheet that has a `group` row.
5. **Solved puzzles.** `move_block` takes a solved puzzle only into a group's file (collecting); its tabs go to the end. Out of a group's file, or anywhere else, a solved puzzle is still refused (`solved`); the drawer hides those buttons, as in the mock-up.
6. **Where a tab goes in a group's file.** An unsolved block: before the first tab of a solved top-level puzzle, else the end. A solved block: the end. Block order: main tab, its extras, then each subpuzzle's tab and extras.
7. **Solving in a group's file.** The puzzle's tab and extras go green and to the end, then its subpuzzles' tabs follow (the block stays together). A subpuzzle's solve turns its tab green and does not move it. Unsolving reverses each. The file moves to the Solved folder when every group whose file it is has a solved target, and back when one is unsolved; `in_solved_folder` records which.
8. **A new puzzle made in a group that has a file** is a tab there, in every mode.
9. **Hand-added tabs in a group's file** are not recorded as anyone's extra sheet (rule 7). The sheet-edit poll marks the file edited, not a puzzle.
10. **Commands:** `!move_sheet_to <group>` and `!own_file` in a puzzle's channel; `!collect_sheets [group]`. Organisers. Each replies with what changed and how many links did. `!move_sheet_test` is deleted.
11. **Fold / `!consolidate_to`:** when the destination group has a file, the folded group's puzzles that are in files of their own move into it after the channels have. Tabs already in a group's file stay, unless asked (`!consolidate_to <group> sheets`; a tick box on the dashboard dialog). If the folded group's target ends up in the destination's file, the folded group's file is that file.
12. **A group's file nobody names any more** (every tab moved out, no group pointing at it) loses its `sheet_files` row and stays in Drive; reconcile lists it as a stray file. Not deleted automatically.
13. **Reconcile** gains a check for a puzzle in a group's file (the file exists, the tab is in it), beside the two it has. Folding the three into one pass over `sheet_files` is not done here; it is recorded in the roadmap.
14. **Locks.** Making or joining a group's file is done under the target puzzle's lock. Each puzzle's move holds that puzzle's and its subpuzzles' locks, one puzzle at a time; `after_block_move` runs after release.

## File Structure

| File | Responsibility |
|---|---|
| `migrations/090_group_files.sql` | the five columns |
| `bot/store/tag_group_data.py`, `bot/store/puzzle_data.py`, `bot/store/mysqldb.py` | the fields, `shared_file` hydration, `set_file`, `mark_sheet_moved_once`, `SheetFilesDb` group methods, `SheetMovesDb.rekind_from` |
| `bot/core/sheet_location.py` | `has_own_file`, `file_kind` reading `shared_file`, `group_file_label` |
| `bot/cogs/puzzles_gsheet.py` | `shared=` on the solve/unsolve placement; a named file gets a tab on create; `move_tabs_to_index` |
| `bot/core/puzzle_service.py` | `ensure_group_file`, `move_sheet_into_group`, `give_own_file`, `collect_candidates`, `fold_sheet_candidates`, `_settle_group_file_folder`, the solve rules, create, delete, rename, reconcile |
| `bot/core/sheet_ops.py` (new) | the locked runs: `move_into_group`, `own_file_again`, `collect_group`, `fold_sheets` |
| `bot/cogs/puzzles.py`, `bot/web/actions.py` | the commands and routes |
| `bot/cogs/sheet_activity.py` | a group's file is marked edited as a file |
| `bot/web/data.py`, `bot/web/api.py` | `sheet_file` on a puzzle, `file_url` / `file_edit_at` / `file_groups` on a group |
| `frontend/src/components/GroupFile.tsx` and its callers | the mock-up, wired |
| `docs/hand-tests/2026-12-25-group-files.md` | the hand test |

## Review Focus

1. **A puzzle in a group's file is deleted:** only its tabs go, never the file. Task 2 `test_delete_in_a_group_file_removes_only_the_tab`.
2. **A puzzle in a group's file is renamed:** the Drive file keeps its name. Task 2 `test_rename_in_a_group_file_leaves_the_file_name`.
3. **Two groups share a file and one target is solved:** the file stays in the hunt folder. Task 4 `test_shared_file_waits_for_every_target`.
4. **A browser on the old address of a file that became a group's file:** it is answered by tab, not by spreadsheet alone. Task 3 `test_becoming_a_group_file_rekinds_old_addresses`.
5. **Collecting when one member's move fails:** the others still move, and the reply names the one that did not. Task 6 `test_collect_carries_on_past_a_failure`.

---

### Task 1: Migration 090 and the store

- [ ] Migration; `TagGroupData.google_sheet_id`; `PuzzleData.shared_file`, `sheet_moved_once`; `TagGroupJsonDb.set_file(group_id, sheet_id)`, `groups_of_file(hunt_id, sheet_id) -> list[TagGroupData]`; `PuzzleJsonDb.mark_sheet_moved_once(puzzle_id, value=True)`; `SheetFilesDb.make_group(hunt_id, sheet_id, forming_group_id, in_solved_folder)`, `row_of(hunt_id, sheet_id)`, `set_in_solved_folder`, `set_forming_group`, `drop_group`, `mark_edited(sheet_id, at) -> bool`; `SheetMovesDb.rekind_from(hunt_id, sheet_id, old, new)`.
- [ ] Live-DB tests for each, beside `tests/test_sheet_moves_store.py`. Commit.

### Task 2: `has_own_file`, and the places that assumed a named file is the puzzle's own

- [ ] `sheet_location.has_own_file`; `file_kind` reads `shared_file` when no recorded kind is passed.
- [ ] Convert: `delete_puzzle_spreadsheet`, `delete_puzzle`, `delete_round`, `rename_puzzle`, `_own_file_placement` (`shared=`), `_own_file_kw`, `_mini_marks_in_place`, `sync_tabs` (skip a shared file), `_work_stub`'s guard, reconcile's dispatch.
- [ ] Tests: the two in Review Focus, and one per converted site with a puzzle in a group's file. Existing tests unchanged. Commit.

### Task 3: A group's file

- [ ] `ensure_group_file(hunt, group) -> dict` (`{"ok", "file_id", "made"}` or a reason), decisions 3 and 4. `move_block`: decision 5 and 6. Tests incl. Review Focus 4. Commit.

### Task 4: Solving, unsolving and creating in a group's file

- [ ] Decisions 6, 7, 8. Tests incl. Review Focus 3. Commit.

### Task 5: The three moves in the service, and `sheet_ops`

- [ ] `move_sheet_into_group`, `give_own_file`, `collect_candidates`; `sheet_ops.move_into_group`, `own_file_again`, `collect_group`. Tests incl. the locks held and Review Focus 5. Commit.

### Task 6: Commands and routes; `!move_sheet_test` goes

- [ ] The three commands, three routes (`POST /puzzles/<id>/sheet/move`, `/puzzles/<id>/sheet/own`, `/tag_groups/<id>/collect-sheets`), command gating, `docs/commands.md`. Commit.

### Task 7: Fold carries sheets

- [ ] Decision 11. Commit.

### Task 8: The board and the drawer

- [ ] API fields; sheet-edit poll; rebase the mock-up, wire it, shared-file wording. Frontend tests. Commit.

### Task 9: Hand test and docs

- [ ] `docs/hand-tests/2026-12-25-group-files.md` (design acceptance 3), `AGENTS.md`, the roadmap, the user guide. Full suite, ruff, basedpyright, frontend. Commit.
