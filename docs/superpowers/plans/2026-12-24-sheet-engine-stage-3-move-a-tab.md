# Sheet engine stage 3: moving a tab. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One primitive that moves a puzzle's tab, with its block, from any spreadsheet to any other, leaving a stub for an hour, with old addresses answered by the lookup and open browser tabs sent on by the extension.

**Architecture:** `PuzzlesGsheet.copy_tab` is the Sheets step (copy, rename, table renames) that today's `move_puzzle_sheet` is rebuilt on. `PuzzleService.move_block` copies every tab of the block, re-points the database, then removes the originals and leaves the stub. Each move is a done `sheet_moves` row; each stub is a pending `sheet_moves` row the existing worker deletes when due. `/api/puzzles/by-sheet` reads the done rows for an address nothing lives at any more. A new `sheet_moved` push tells the extension which open tabs to look up again.

**Tech Stack:** Python 3.12, discord.py, Quart, MariaDB/MySQL, Google Sheets and Drive APIs, pytest. Extension: plain JS (MV3), vitest.

**As built (2026-12-24), where it differs from the tasks below:** into a shared file the block is appended at the end, not placed at the new-puzzle index; the lookup reply carries `moved_to` (the tab of the puzzle asked about, a subpuzzle's own tab included) beside `moved`; reconcile also leaves a standing stub tab out of its orphan list; there is no lookup of every tab on reconnect.

**After the review (2026-12-24, migration 089):** the task text below for the old place is superseded. The rule, agreed with the user: the stub row records the original tab ids; clearing the old place is a job the worker finishes on its next tick, not at the hour; a file is only deleted once its old tabs are known to be gone. One routine (`_clear_old_place`) does it for `move_block` and the worker. Also from the review: a `sheet_moves` row outlives its puzzle; only tabs that were copied are re-pointed; a save that fails puts the old ids back (reason `not_saved`); a 400 from a tab delete is no longer read as "already gone"; `after_block_move` refreshes the puzzle's matching tab.

**Spec:** `docs/superpowers/specs/2026-12-24-sheet-engine-design.md`, sections "Moving a tab", "The stub", "Sending on", "The worker" and the edge cases "Unsolving after the tab has moved" and "Undoing a move inside the stub's hour". Roadmap: `docs/superpowers/plans/2026-12-24-sheet-engine-roadmap.md`, stage 3.

## Global Constraints

- Tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`. Lint: `pipenv run ruff check`. Types: `pipenv run basedpyright bot/` (CI gates on it). Extension: `cd extension && timeout 120 npm test > /tmp/ext-test.log 2>&1`.
- The migration is **088**. Check `ls migrations/ | tail` in every worktree before merging. CI runs MySQL 8: no MariaDB-only syntax.
- Service methods in `bot/core/` take no locks; the edge (cog, worker) does.
- Say group, target puzzle and tag, never round or meta. Dashboard copy says "tag".
- No control uses the primitive in this stage. The only way in is the admin-only command `!move_sheet_test`, which stage 4 deletes.
- Anything that waits is saved in `sheet_moves`, never held in memory (every push restarts the bot).
- A tabs or files hunt nobody runs the test command in behaves exactly as before, apart from tabs being sent on after a solve move.
- A push to `staging` deploys and restarts the test bot. Agents cannot push `main`.

## Decisions made here (the spec's "left to the builder")

1. **Where a tab can go in this stage:** the hunt's own spreadsheet (`hunt`), or a file of the puzzle's own (`own`). A group's file is stage 4. `move_block` takes the destination as a spreadsheet id plus its kind, so stage 4 adds no new primitive.
2. **The block:** the puzzle's main tab, its extra sheets, each of its subpuzzles' main tabs and their extra sheets. Leaving an `own` file, every tab in the file goes (solver-added ones included).
3. **Refused in this stage** (by `move_block`, with these reasons): `mini` (a subpuzzle moves with its parent), `solved` (the per-file solve rules are stage 4), `on_solved_sheet`, `no_folder` (to `own` in a hunt with no Drive folder), `already_there`, `no_sheet`.
4. **A stub is its own `sheet_moves` row** (kind `stub`, pending, due in an hour), not extra columns on the move's row. It reuses the worker's due list, retry gaps and give-up count.
5. **The stub's wording:** tab title `Moved` in an old `own` file, `Moved: <puzzle name>` in a shared file. A1: `<puzzle name> has moved.` A2: a link, text `Open it in its new place`. A3: `This tab will be removed at <HH:MM> UTC.`
6. **The stub's hour** is `sheet_moves.STUB_LIFE` (60 minutes). `stub_minutes` in `config.json` overrides it, as `solve_move_delay_minutes` does the solve delay.
7. **Undo** is a move back: moving to `own` while the puzzle has a pending stub in its old own file reuses that file; moving into a shared file that holds the puzzle's pending stub removes that stub tab. Either way the stub row is cancelled. The place just left gets its own stub.
8. **The "moved" answer is opt-in** (`&moved=1`), as `hunt_sheets=1` is, so older extensions keep getting what they get now.
9. **How the extension knows to look again:** a `sheet_moved` push naming the puzzles. It navigates only if the browser tab is still on the address the lookup was made for. (As built: no fresh lookup of every tab on reconnect. Every push restarts the bot, so every browser would look up every sheet tab at once; a browser offline during a move is sent on when the tab is next reloaded.)
10. **No file-level lock.** The edge holds the puzzle's lock and its subpuzzles' (`with_minis_lock_ids`, `puzzles_lock`). Two moves into one file at once can only clash on a tab name, which fails the rename, undoes the copy and is retried by hand.
11. **Not sent on:** a subpuzzle's tab that crosses to the solved spreadsheet with its solved parent (`sync_minis_side`) is not recorded. Its browser tab stays where it is.
12. **Extension version 1.8.0.**

## File Structure

| File | Responsibility |
|---|---|
| `migrations/088_sheet_moves_from_kind.sql` | `from_kind` column and the address index |
| `bot/store/mysqldb.py` (`MySQLSheetMoveDb`) | `record_done`, `pending_stub`, `from_kind` on `schedule` |
| `bot/core/sheet_moves.py` | kinds `MOVE`, `UNSOLVE`, `STUB`; `stub_life()` |
| `bot/cogs/puzzles_gsheet.py` | `copy_tab`, `new_empty_file`, `write_stub_tab`; `move_puzzle_sheet` rebuilt on `copy_tab` |
| `bot/core/puzzle_service.py` | `move_block`, `after_block_move`, `apply_due_stub`; solve and unsolve record and push |
| `bot/core/notifier.py`, `bot/web/notifier.py`, `bot/web/api.py` | the `sheet_moved` push and its hunt gate |
| `bot/cogs/sheet_moves.py` | works `stub` rows |
| `bot/cogs/puzzles.py` | `!move_sheet_test` |
| `bot/web/data.py`, `bot/web/api.py` | `find_moved_sheet`, the `moved` reply |
| `extension/src/lib/origin.js`, `extension/src/lib/movedTab.js` (new), `extension/src/background.js` | ask for moved answers, decide whether to navigate, act on `sheet_moved` |
| `docs/hand-tests/2026-12-24-move-a-tab.md` | the hand test |

## Review Focus

1. **A formula in one tab of the block that names another tab of the block** (a subpuzzle tab reading its parent's): after the move it should still resolve. Tabs are copied one at a time and may be renamed `(2)`. Hand test check 4; `move_block` copies the main tab first so names are taken in a stable order (Task 4 test `test_move_block_copies_main_tab_first`).
2. **A copy fails halfway through the block:** nothing is re-pointed and no copy is left. Task 4 `test_move_block_failure_leaves_everything_as_it_was`.
3. **The bot restarts between the re-point and the stub:** the database names the new tabs; the originals are still in the old place with no stub row. Task 4 `test_move_block_records_the_stub_before_removing_originals` pins the order (stub row first), and Task 5's worker then clears the old place.
4. **`!reconcile` during the stub's hour** must report no drift for the old own file. Task 5 `test_reconcile_expects_a_pending_stub_file`.
5. **The same address asked twice after two moves** (A to B, B to A, A to B): the answer is the puzzle's current place, never a stub. Task 6 `test_moved_lookup_answers_current_place_after_several_moves`.

---

### Task 1: Migration 088 and the store

**Files:**
- Create: `migrations/088_sheet_moves_from_kind.sql`
- Modify: `bot/store/mysqldb.py` (`MySQLSheetMoveDb`), `bot/core/sheet_moves.py`, `bot/utils/config.py`
- Test: `tests/test_sheet_moves_store.py`, `tests/test_solve_move_deferred.py` (where stage 0 put the tests of `bot/core/sheet_moves.py`)

**Interfaces:**
- Produces: `sheet_moves.MOVE = "move"`, `UNSOLVE = "unsolve"`, `STUB = "stub"`, `ADDRESS_KINDS = (SOLVE, UNSOLVE, MOVE)`, `stub_life() -> timedelta`.
- Produces: `SheetMovesDb.record_done(hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, from_kind, to_sheet_id, to_page_id, at) -> int`; `SheetMovesDb.schedule(..., due_at, *, from_kind="", replace=True) -> int` (`replace=False` for a stub: a puzzle moved twice inside the hour has two); `SheetMovesDb.pending_stubs(puzzle_id) -> list[dict]` (rows of kind `stub`, neither done nor cancelled, newest first); `SheetMovesDb.set_from_page(move_id, page_id) -> None` (the stub tab's id, known only once the tab is written).

- [ ] **Step 1: Write the migration.**

```sql
ALTER TABLE `sheet_moves`
  ADD COLUMN `from_kind` VARCHAR(10) NOT NULL DEFAULT '' AFTER `from_page_id`,
  ADD KEY `SheetMovesFrom` (`from_sheet_id`, `from_page_id`);
```

Header comment: `from_kind` is the sheet_files kind of the spreadsheet the tab left; `'own'` means the old address is matched on the spreadsheet alone, anything else on spreadsheet and tab. `''` is right for every row stage 0 wrote (all left the hunt's spreadsheet). PRE-FLIGHT (test): `SELECT kind, COUNT(*) FROM sheet_moves GROUP BY kind;` expects only `solve`. Live has no `sheet_moves` yet. Not re-runnable.

- [ ] **Step 2: Failing store tests** in `tests/test_sheet_moves_store.py`, following that file's existing fixtures:
  - `test_record_done_is_never_due`: a `record_done` row is not returned by `due(now + 1 day)`.
  - `test_record_done_keeps_from_kind_and_addresses`: read the row back; all eight values match, `done_at == at`.
  - `test_pending_stubs_lists_only_live_stub_rows`: two stubs for puzzle A (one cancelled), one solve row for A, one stub for puzzle B; `pending_stubs(A)` returns exactly the uncancelled stub.
  - `test_schedule_stores_from_kind`: `schedule(..., from_kind="own")` reads back `own`; without it, `""`.
  - `test_set_from_page_changes_only_that_row`: two stub rows; after `set_from_page(first, "77")` the first reads `77` and the second is unchanged.
- [ ] **Step 3: Failing tests for the numbers:** `stub_life()` is 60 minutes; with `config.stub_minutes = 2` it is 2 minutes; with `True`, `-1` or `"x"` it is 60.
- [ ] **Step 4: Run both files; expect failures on the missing names.**
- [ ] **Step 5: Implement.** `stub_life()` mirrors `solve_move_delay()`. `config.stub_minutes` is read beside `solve_move_delay_minutes`.
- [ ] **Step 6: Run both files, ruff, basedpyright. Commit** `feat(sheets): sheet_moves records where a tab left from (migration 088)`.

### Task 2: `copy_tab`, and `move_puzzle_sheet` rebuilt on it

A restructure. Behaviour of solve and unsolve moves must not change.

**Files:**
- Modify: `bot/cogs/puzzles_gsheet.py`
- Test: the existing tests of `move_puzzle_sheet` (find with `grep -rln move_puzzle_sheet tests/`), plus new ones beside them

**Interfaces:**
- Produces: `async PuzzlesGsheet.copy_tab(page, tab_name, from_id: str, to_id: str, *, index: int | None = None, keep_copy_on_failure: bool = False) -> int`. Copies the tab, gives it a free name in the destination, renames its page-derived Tables, places it at `index` when given. On a failure after the copy it deletes the copy (best effort) and re-raises, unless `keep_copy_on_failure`. Never touches the original.
- `move_puzzle_sheet(to_solved, page, tab_name, *, undo_copy_on_failure=False)` keeps its signature and docstring contract: `copy_tab(..., keep_copy_on_failure=not undo_copy_on_failure)` then `delete_sheet(page, from)`; a failed delete with `undo_copy_on_failure` still removes the copy, as now.

- [ ] **Step 1:** Run the existing `move_puzzle_sheet` tests and save the pass count.
- [ ] **Step 2: Failing tests for `copy_tab`:**
  - `test_copy_tab_leaves_the_original`: no `deleteSheet` on `from_id`.
  - `test_copy_tab_picks_a_free_name`: destination already holds `Kid`; the rename is to `Kid (2)` (whatever `_unique_name` gives).
  - `test_copy_tab_renames_page_tables`: destination read shows `Contributions <old page>` on the copy; the batch renames it to the new page's name.
  - `test_copy_tab_removes_its_copy_when_the_rename_fails`, and `..._keeps_it_when_asked`.
  - `test_copy_tab_places_at_index`: the batch carries `move_sheet_to_index(new, 3)`.
- [ ] **Step 3:** Implement `copy_tab`; rebuild `move_puzzle_sheet` on it.
- [ ] **Step 4:** The existing tests pass **unchanged**, same count as step 1. If one must change, stop: the seam is wrong.
- [ ] **Step 5: Commit** `refactor(sheets): copy_tab, the step every tab move is built on`.

### Task 3: An empty file and the stub tab

**Files:**
- Modify: `bot/cogs/puzzles_gsheet.py`
- Test: `tests/test_stub_tab.py` (new)

**Interfaces:**
- Produces: `async new_empty_file(name: str, folder_id: str) -> tuple[str, list[int]]`: a template copy and the ids of its template tabs (from `template_tabs()`), which the caller deletes once a real tab is in (a spreadsheet cannot be empty). Deletes the copy if anything after it fails.
- Produces: `async write_stub_tab(spreadsheet_id: str, title: str, puzzle_name: str, new_url: str, gone_at: datetime, *, index: int | None = None) -> int`: adds the tab (free name from `_unique_name`), writes decision 5's three cells, returns its page id.
- Produces: `async delete_tabs(spreadsheet_id: str, page_ids: list) -> None`: one batch of `deleteSheet`.

- [ ] **Step 1: Failing tests:** the three cells exactly (`"Hall of Mirrors has moved."`; A2 a hyperlink whose text is `Open it in its new place` and whose target is the URL given; `"This tab will be removed at 15:00 UTC."` for `gone_at` 15:00); the title is made unique; `new_empty_file` returns the template tab ids and deletes the copy when reading them fails; `delete_tabs` sends one batch.
- [ ] **Step 2: Run; fail. Step 3: Implement. Step 4: Run; pass. Step 5: Commit** `feat(sheets): the stub tab and an empty puzzle file`.

### Task 4: `move_block`

**Files:**
- Modify: `bot/core/puzzle_service.py`, `bot/core/notifier.py`, `bot/web/notifier.py`, `bot/web/api.py` (the push gate, beside `"board"` near line 1427)
- Test: `tests/test_move_block.py` (new)

**Interfaces:**
- Consumes: Task 1's store methods and kinds; Task 2's `copy_tab`; Task 3's three methods; `sheet_location.FILE_HUNT`, `FILE_OWN`, `FILE_GROUP`.
- Produces: `async PuzzleService.move_block(hunt, puzzle, to_kind: str, to_sheet_id: str | None = None) -> dict`. `to_kind` is `FILE_HUNT`, `FILE_OWN` or `FILE_GROUP`; `to_sheet_id` is required for `FILE_GROUP`, ignored for `FILE_HUNT`, and for `FILE_OWN` is `None` (reuse the pending stub's own file, else make one). Returns `{"ok": True, "moved": [puzzle ids], "url": new_url}` or `{"ok": False, "reason": <decision 3>}`. Raises nothing the caller must undo. The caller holds the locks of `with_minis_lock_ids(puzzle.id)`.
- Produces: `async PuzzleService.after_block_move(hunt, puzzle) -> None`, run by the caller after releasing the locks.
- Produces: `Notifier.sheet_moved(hunt, puzzle_ids: list[int]) -> None` on all four classes (`Notifier`, `NullNotifier`, `DiscordNotifier` as a no-op, `CompositeNotifier`) and on the web notifier, which sends `{"type": "sheet_moved", "uid": hunt.uid, "puzzles": [ids]}` through the same hunt gate as `"board"`.

The order inside `move_block`, which the tests pin:

1. Decide, from the puzzle as it is now. A refusal makes no Sheets call.
2. List the block's tabs: main tab first, then its extras, then each subpuzzle's main tab and extras. Leaving an `own` file, add every other tab `sheet_list` shows.
3. Get the destination: the hunt's spreadsheet; or the pending stub's own file; or `new_empty_file(puzzle.name, hunt.drive_folder_id)`.
4. `copy_tab` each tab. Into `hunt`, the main tab goes to the index a new tabs-hunt puzzle gets (`INITIAL_OFFSET` through the same helper `create_puzzle_spreadsheet` uses) and the rest after it in order. Into `own`, in order from index 0. If one fails: delete the copies already made (and a file made in step 3), return `{"ok": False, "reason": "sheets_error"}`.
5. Re-point: set `google_sheet_id` (`""` for `hunt`, the file id otherwise) and `google_page_id` on the puzzle, each subpuzzle and each extra sheet, and commit them all. Then `_sync_sheet_files(hunt)`.
6. Record: one done row per puzzle in the block (`MOVE`, its old main tab's address, `from_kind`), then one pending `STUB` row for the puzzle (`from_sheet_id` the old spreadsheet, `from_page_id` `""` until step 7 fills it, `from_kind`, due `now + stub_life()`).
7. Clear the old place: `write_stub_tab`, save its page id on the stub row, then `delete_tabs` the originals. In a reused or new own file, delete the template tabs or the old stub tab, and cancel the stub row that file belonged to. A failure here is logged and left for the worker; the move has happened.

`after_block_move`: refresh the roll-up of every group the puzzle and its subpuzzles are tagged into, the parent roll-up, the puzzle's pinned info (`notifier.refresh_info`), `board_changed`, then `sheet_moved` with the block's puzzle ids. Each step on its own, logged, never raising (the shape of `after_solve_move`).

- [ ] **Step 1: Failing tests** (Sheets cog mocked with `AsyncMock`; set `additional_sheets = []`, `.id`, `.name` explicitly):
  - one per refusal in decision 3, each asserting `copy_tab.assert_not_awaited()`;
  - `test_own_to_hunt_repoints_puzzle_minis_and_extras`: afterwards every `google_sheet_id == ""` and page ids are the copies';
  - `test_hunt_to_own_makes_a_file_and_removes_template_tabs`;
  - `test_leaving_an_own_file_takes_solver_added_tabs`: `sheet_list` shows a tab no row names; it is copied too;
  - `test_move_block_copies_main_tab_first`;
  - `test_move_block_failure_leaves_everything_as_it_was`: the third `copy_tab` raises; the two copies are deleted, nothing committed, no rows recorded, the new file deleted;
  - `test_move_block_records_the_stub_before_removing_originals`: a call-order assertion across `SheetMovesDb.schedule` and `delete_tabs`;
  - `test_one_move_row_per_puzzle_in_the_block`: puzzle with two subpuzzles gives three `record_done` calls, each with its own old page id;
  - `test_undo_to_own_reuses_the_stub_file`: `pending_stubs` returns an `own` stub; no `new_empty_file`; the stub tab is deleted and `mark_cancelled` called with that row's id;
  - `test_moving_back_into_a_shared_file_removes_its_stub_tab`;
  - `test_after_block_move_pushes_sheet_moved_with_every_puzzle_id`;
  - web notifier: `sheet_moved` reaches a socket whose user can see the hunt and not one who cannot (beside the existing `"board"` gate tests).
- [ ] **Step 2: Run; fail. Step 3: Implement. Step 4: Run the file, then the whole suite, ruff, basedpyright.**
- [ ] **Step 5: Mutation check:** swap steps 6 and 7; `test_move_block_records_the_stub_before_removing_originals` must go red. Restore.
- [ ] **Step 6: Commit** `feat(sheets): move a puzzle's tab and its block between spreadsheets`.

### Task 5: The worker removes stubs; reconcile expects them

**Files:**
- Modify: `bot/core/puzzle_service.py`, `bot/cogs/sheet_moves.py`
- Test: `tests/test_stub_expiry.py` (new), the worker's existing test file

**Interfaces:**
- Produces: `async PuzzleService.apply_due_stub(row, now) -> None`. Caller holds `puzzle_lock(row["puzzle_id"])`. Never raises.
  - `from_kind == "own"`: delete the file, unless any puzzle now names it or it is the hunt's own or solved spreadsheet, in which case cancel the row.
  - otherwise: `delete_sheet_tab(from_page_id, from_sheet_id)`; no page id recorded means nothing to delete, mark done.
  - Google answers "not found": mark done. Any other failure: `retry_at(now + retry_gap(attempts))`, cancelled after `MAX_ATTEMPTS`.
- The worker's loop dispatches by kind: `SOLVE` as now, `STUB` to `apply_due_stub`, others skipped.

- [ ] **Step 1: Failing tests:** one per bullet above; `test_worker_works_stub_rows` (a due stub row is counted and `apply_due_stub` awaited under the puzzle's lock); `test_worker_still_skips_unknown_kinds`; `test_reconcile_expects_a_pending_stub_file` (a files hunt whose folder holds a file named only by a pending stub row: `reconcile` lists no stray file for it; without the row it does).
- [ ] **Step 2: Run; fail. Step 3: Implement** (reconcile reads pending stub rows for the hunt once and drops their `own` files from its stray list, near the "records the stray files" docstring at `puzzle_service.py:949`).
- [ ] **Step 4: Run; pass. Mutation check:** drop the "any puzzle now names it" guard; its test goes red. Restore.
- [ ] **Step 5: Commit** `feat(sheets): a stub is removed when its hour is up`.

### Task 6: The lookup answers an old address; solve and unsolve are recorded

**Files:**
- Modify: `bot/web/data.py`, `bot/web/api.py`, `bot/core/puzzle_service.py`
- Test: `tests/test_moved_lookup.py` (new), `tests/test_mixed_hunt_sheets.py` (live-DB cases)

**Interfaces:**
- Produces: `async data.find_moved_sheet(spreadsheet_id, gid) -> dict | None`, in `find_puzzle_by_sheet`'s return shape. Rows of `ADDRESS_KINDS` with `done_at` set and `from_sheet_id` the spreadsheet, where `from_page_id` equals the gid or `from_kind = 'own'`; an exact tab match wins, then the newest. The puzzle is then read by id (`find_puzzle_by_id`), so the answer is its current place.
- `/api/puzzles/by-sheet`: when `find_puzzle_by_sheet` finds nothing and `moved=1` was sent, try `find_moved_sheet` **before** the `hunt_sheets` fallback. A hit replies as `_puzzle_chat_reply` does, plus `"moved": true` at the top level. No current `sheet_url` means the 404.
- An unsolve that brings tabs back from the solved spreadsheet records a done `UNSOLVE` row for the puzzle (from the solved spreadsheet and its old page). `after_solve_move` and the unsolve path call `notifier.sheet_moved(hunt, [puzzle.id])`.

- [ ] **Step 1: Failing tests:**
  - `test_old_own_file_is_matched_on_the_spreadsheet_alone` (any gid, and none);
  - `test_old_tab_in_a_shared_file_needs_its_gid` (right gid hits; another gid and no gid miss);
  - `test_moved_lookup_answers_current_place_after_several_moves`;
  - `test_pending_and_cancelled_rows_and_stub_rows_are_not_addresses`;
  - `test_no_moved_flag_keeps_the_old_reply`: without `moved=1` the same request gets what it gets today (404, or the hunt's chat with `hunt_sheets=1`);
  - `test_moved_reply_is_hidden_from_someone_who_cannot_see_the_hunt` (404);
  - `test_a_solve_moved_tab_is_answered` (a stage 0 row, `from_kind` `""`);
  - `test_unsolve_after_the_move_records_where_the_tab_was`, and that both paths push `sheet_moved`.
- [ ] **Step 2: Run; fail. Step 3: Implement. Step 4: Run the files and the suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** `feat(lookup): an old sheet address is answered with where the tab went`.

### Task 7: `!move_sheet_test`

**Files:**
- Modify: `bot/cogs/puzzles.py`, `docs/commands.md` only if it lists admin test commands (it should not gain an entry otherwise)
- Test: the cog's existing command test file

**Interfaces:**
- `!move_sheet_test hunt|own`, `@is_admin()`, run in a puzzle's channel. Takes `puzzles_lock(with_minis_lock_ids(puzzle.id))`, calls `move_block`, releases, calls `after_block_move`, replies with the new link or the refusal reason in plain words. Docstring says it is temporary and stage 4 removes it. No dashboard control: it is a test hook, not a feature, and stage 4's commands bring their controls.

- [ ] **Step 1: Failing tests:** the locks taken are the puzzle's and its subpuzzles'; `after_block_move` is awaited after the lock is released; a refusal is reported and `after_block_move` is not awaited; a non-admin is refused.
- [ ] **Step 2 to 4: Run; implement; run. Step 5: Commit** `feat(sheets): temporary admin command to drive a tab move`.

### Task 8: The extension sends open tabs on (1.8.0)

**Files:**
- Create: `extension/src/lib/movedTab.js`, `extension/test/movedTab.test.js`
- Modify: `extension/src/lib/origin.js`, `extension/src/background.js`, `extension/manifest.json`, and whatever `extension/test/versionsFile.test.js` and `firefoxManifest.test.js` require for a version bump (read them first)
- Test: `extension/test/origin.test.js`, `extension/test/movedTab.test.js`

**Interfaces:**
- `bySheetPath({spreadsheetId, gid}, {moved = false} = {})` appends `&moved=1` when asked. Only `lookup()` asks; Close solved and the page lookups keep the plain path.
- `movedTarget({res, asked, currentUrl}) -> string | null`: the URL to navigate to, or null. Non-null only when `res.moved === true`, `res.puzzle.sheet_url` parses as a sheet URL, `currentUrl` still parses to `asked` (same spreadsheet; same gid when `asked.gid` is not null), and the target is not the address the tab is already on.
- `tabsOfPuzzles(entries, puzzleIds) -> number[]`: tab ids whose registry entry is a sheet tab (not `page`, not `drawer`, not `hunt_sheet`) with `id` in the list.
- In `lookup()`: on a moved answer, do not register the tab; read `chrome.tabs.get(tabId)`, and if `movedTarget` gives a URL, `chrome.tabs.update(tabId, {url})`. The tab's own update event then looks the new address up.
- `ws.onmessage`: `sheet_moved` with a `puzzles` array drops the registry entries of `tabsOfPuzzles` and calls `refreshTab` on each. `ws.onopen`: the same for every sheet tab in the registry (one lookup each, once per connect).

- [ ] **Step 1: Failing tests:**
  - `bySheetPath` with and without the flag, exact strings;
  - `movedTarget`: navigates when the tab is still on the old own file on any gid; not when the tab has moved to another spreadsheet; not when `asked.gid` was 5 and the tab now shows gid 7; not when `moved` is absent; not when `sheet_url` is null or not a sheet URL; not when the target equals the current address;
  - `tabsOfPuzzles`: picks sheet tabs of the named puzzles only, and none of the three excluded kinds.
- [ ] **Step 2: Run; fail. Step 3: Implement. Step 4: `npm test`, and compare the skipped count with the last run.**
- [ ] **Step 5:** Bump to 1.8.0. **Commit** `feat(extension): send a tab on when its sheet has moved (1.8.0)`.

### Task 9: Hand test and docs

- [ ] Write `docs/hand-tests/2026-12-24-move-a-tab.md`: setup in a files hunt on the test site with `stub_minutes` set to 3 (a puzzle with one extra sheet and two subpuzzles, one cell in a subpuzzle's tab reading the parent's tab); then numbered checks: (1) `!move_sheet_test hunt` and the old file shows only the stub with a working link; (2) a browser tab on the old file is sent on, with extension 1.8.0, and stays put with 1.7.0; (3) the board, pin and roll-up links point at the new tab; (4) the cross-tab formula still resolves; (5) `!move_sheet_test own` inside the three minutes returns to the same file and the original link works; (6) wait: the stub tab left in the hunt's spreadsheet is gone, and the file is not deleted; (7) move out again, wait: the old file is deleted; (8) an old bookmark is still sent on; (9) `!reconcile` reports no drift at each point; (10) in a tabs hunt with a solved spreadsheet, a tab open on a solved puzzle is sent on when the solve move happens, and back on unsolve. State that the setup has not been run.
- [ ] `AGENTS.md`: a paragraph beside the solve delay's, naming `move_block`, the stub row, `find_moved_sheet`, `sheet_moved` and `stub_minutes`. Roadmap: stage 3's row and an "as built" note.
- [ ] Full suite, ruff, basedpyright, frontend untouched (confirm with `git diff --stat`). **Commit** `docs: stage 3 hand test, AGENTS.md and the roadmap`.
