# Sheet engine stage 0: the solve delay — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In a tabs hunt with a solved spreadsheet, a solved puzzle's tab moves to the
solved spreadsheet 15 minutes after the solve instead of at once, and the wait survives a
restart.

**Architecture:** A new table, `sheet_moves`, holds one row per tab move that is due. The
solve does everything it does today except the cross-spreadsheet move, and writes a row. A
worker cog ticks once a minute, and for each due row takes the puzzle's lock and asks the
service to carry the tabs over with the existing `move_tabs_to_side`. Unsolve cancels the
row.

**Tech Stack:** Python, discord.py `tasks.loop`, MySQL (MariaDB on the servers, MySQL 8 in
CI), pytest with `asyncio_mode = auto`.

**Spec:** `docs/superpowers/specs/2026-12-24-sheet-engine-design.md` ("The solve delay",
"The worker"). Roadmap: `2026-12-24-sheet-engine-roadmap.md`.

## Global Constraints

- The delay is **15 minutes**. It applies only where the solve changes the link: a puzzle
  whose tab is in the hunt's spreadsheet, in a hunt with `solved_sheet_id` set. A files
  hunt, a tabs hunt with no solved spreadsheet, and a mini are unchanged.
- At solve time, Discord, the board, the header and the green tab happen at once, as now.
  The tab also goes to the end of the live spreadsheet, as it does today in a tabs hunt
  with no solved spreadsheet. Its link does not change until the move.
- No stub is left by a solve move.
- An unsolve before the move cancels it. An unsolve after the move brings the tab back at
  once, as today.
- A restart loses nothing: a due row is worked on the first tick after start-up.
- A step that fails is logged and tried again later. The worker never raises out of its
  loop.
- Service methods in `bot/core/` take no locks. The worker cog holds
  `puzzle_lock(puzzle_id)` around the service call.
- Run tests as `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`,
  then `pipenv run ruff check` and `pipenv run basedpyright bot/`.
- Patch DAOs where the service looks them up (`bot.core.puzzle_service.SheetMovesDb`), not
  in `bot.store`. Use `make_hunt()` / `make_puzzle()` from `tests/conftest.py`.
- Commit each task on its own. Do not push: a push to `staging` deploys.

## Review Focus

1. **A solve, an unsolve and a second solve inside 15 minutes.** Expected: one pending row,
   due 15 minutes after the second solve. Pinned in Task 1 (store) and Task 3.
2. **The tab or the solved spreadsheet has gone by the time the move is due** (deleted by
   hand, puzzle deleted, hunt archived). Expected: no crash, no endless once-a-minute
   retry; the row is closed or backed off. Pinned in Task 4.
3. **A parent with minis.** Expected: the minis' tabs stay beside the parent during the
   wait and follow it across after the move. Pinned in Task 4.
4. **The bot restarts while a move is half done** (extras moved, main tab not). Expected:
   what moved is saved, and the next tick finishes the rest. Pinned in Task 4.
5. **A Sheets quota error on the move.** Expected: retried with a growing gap, not every
   minute. Pinned in Task 4.

## File structure

- Create `migrations/086_sheet_moves.sql`: the table.
- Modify `bot/store/mysqldb.py`: add `MySQLSheetMoveDb`.
- Modify `bot/store/__init__.py`: export `SheetMovesDb`.
- Create `bot/core/sheet_moves.py`: the delay constant and the retry gap. Pure.
- Modify `bot/cogs/puzzles_gsheet.py`: `move_puzzle_to_solved_sheet` gains `defer_move`.
- Modify `bot/core/puzzle_service.py`: `_enter_solved` defers and records; `_leave_solved`
  cancels; new `apply_due_solve_move` and `after_solve_move`.
- Create `bot/cogs/sheet_moves.py`: the worker cog.
- Modify `bot/utils/config.py`: optional `solve_move_delay_minutes`.
- Tests: `tests/test_sheet_moves_store.py` (live DB), `tests/test_solve_move_deferred.py`,
  `tests/test_solve_move_worker.py`.
- Create `docs/hand-tests/2026-12-24-solve-delay.md`. Modify `docs/user-guide.md`.

---

### Task 1: The `sheet_moves` table and its store

**Files:**
- Create: `migrations/086_sheet_moves.sql`
- Modify: `bot/store/mysqldb.py` (new class after `MySQLPuzzleActivityDb`), `bot/store/__init__.py`
- Test: `tests/test_sheet_moves_store.py` (live DB; follow `tests/test_activity_slots_live_db.py`)

**Interfaces:**
- Produces: `SheetMovesDb` with
  - `schedule(hunt_id: int, puzzle_id: int, kind: str, from_sheet_id: str, from_page_id: str, due_at: datetime) -> int` — cancels any pending row for that puzzle and kind first, then inserts; returns the new id.
  - `cancel_pending(puzzle_id: int, kind: str, at: datetime) -> int` — rows cancelled.
  - `due(now: datetime, limit: int = 20) -> list[dict]` — pending rows with `due_at <= now`, oldest first. Keys: `id, hunt_id, puzzle_id, kind, from_sheet_id, from_page_id, due_at, attempts`.
  - `mark_done(move_id: int, to_sheet_id: str, to_page_id: str, at: datetime) -> None`
  - `mark_cancelled(move_id: int, at: datetime) -> None`
  - `retry_at(move_id: int, due_at: datetime) -> None` — sets `due_at`, adds 1 to `attempts`.
  - A row is **pending** when `done_at IS NULL AND cancelled_at IS NULL`.

- [ ] **Step 1: Write the migration**

Columns: `id` INT UNSIGNED AUTO_INCREMENT PK; `hunt_id`, `puzzle_id` (match the types of
`hunts.id` and `puzzles.id`; both `ON DELETE CASCADE`); `kind` VARCHAR(20) NOT NULL;
`from_sheet_id` VARCHAR(100) NOT NULL DEFAULT ''; `from_page_id` VARCHAR(100) NOT NULL
DEFAULT ''; `to_sheet_id`, `to_page_id` the same; `due_at` DATETIME NOT NULL; `attempts`
INT NOT NULL DEFAULT 0; `done_at`, `cancelled_at` DATETIME NULL; `created_at` DATETIME NOT
NULL DEFAULT CURRENT_TIMESTAMP. Index `(done_at, cancelled_at, due_at)` and `(puzzle_id)`.
Plain `CREATE TABLE` (no `IF NOT EXISTS` tricks; MySQL 8 must accept it). Header in the
style of `migrations/084_evidence_used.sql`: what the table is for, PRE-FLIGHT
`SHOW TABLES LIKE 'sheet_moves';` expecting 0 rows, POST-CHECK `SELECT COUNT(*) FROM
sheet_moves;` expecting 0. Confirm 086 is still free: `ls migrations | tail -3` here and in
every other worktree (`git worktree list`).

- [ ] **Step 2: Apply it locally**

Run: `pipenv run python migrate.py migrate`
Expected: 086 applied, no error.

- [ ] **Step 3: Write the failing store tests**

In `tests/test_sheet_moves_store.py`, each inserting a real puzzle under `live_hunt_id()`
and cleaning up in `finally`:

```python
def test_schedule_then_due_returns_it_only_once_due():
    move_id = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111", T0 + MIN15)
    mine = lambda now: [r["id"] for r in SheetMovesDb.due(now) if r["puzzle_id"] == pid]
    assert mine(T0 + timedelta(minutes=14)) == []
    assert mine(T0 + MIN15) == [move_id]

def test_second_schedule_replaces_the_first():
    first = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111", T0 + MIN15)
    second = SheetMovesDb.schedule(hunt_id, pid, "solve", "LIVE", "111", T0 + timedelta(minutes=20))
    mine = [r["id"] for r in SheetMovesDb.due(T0 + timedelta(hours=1)) if r["puzzle_id"] == pid]
    assert mine == [second]            # first is cancelled, not due twice

def test_cancel_pending_leaves_other_puzzles_alone():   # two puzzles, cancel one
    assert SheetMovesDb.cancel_pending(pid_a, "solve", T0) == 1
    assert [r["puzzle_id"] for r in due_for(pid_a, pid_b)] == [pid_b]

def test_done_and_cancelled_rows_are_never_due()
def test_retry_at_pushes_due_at_and_counts_the_attempt()   # attempts == 1 afterwards
def test_deleting_the_puzzle_deletes_its_rows()            # FK cascade
```

- [ ] **Step 4: Run them to see them fail**

Run: `timeout 180 pipenv run python -m pytest tests/test_sheet_moves_store.py -q > /tmp/test.log 2>&1`
Expected: errors on `SheetMovesDb` not existing.

- [ ] **Step 5: Implement `MySQLSheetMoveDb` and export it**

Follow `MySQLPuzzleActivityDb`'s shape. In `bot/store/__init__.py` build it beside
`SheetActivityDb`, on the store's ordinary per-thread connection, and add it to the
exported names.

- [ ] **Step 6: Run the tests, then mutate**

Run the Step 4 command. Expected: PASS. Then remove the cancel-first line from `schedule`
and confirm `test_second_schedule_replaces_the_first` goes red; restore it by editing.

- [ ] **Step 7: Commit**

```bash
git add migrations/086_sheet_moves.sql bot/store/mysqldb.py bot/store/__init__.py tests/test_sheet_moves_store.py
git commit -m "feat(sheets): sheet_moves table and store (migration 086)"
```

---

### Task 2: The in-place half of a solve, without the move

**Files:**
- Modify: `bot/cogs/puzzles_gsheet.py` (`move_puzzle_to_solved_sheet`, about line 953)
- Create: `bot/core/sheet_moves.py`
- Modify: `bot/utils/config.py`
- Test: `tests/test_solve_move_deferred.py`

**Interfaces:**
- Produces:
  - `GoogleSheets.move_puzzle_to_solved_sheet(puzzle_data, *, hunt=None, defer_move: bool = False)`. With `defer_move=True` in a tabs hunt it runs the in-place batch (answer, "Solved", green cell, tab to the end, green tab) and returns before any tab crosses spreadsheets: `google_page_id` and `on_solved_sheet` are untouched on the puzzle and its extras. `defer_move` is ignored in a files hunt.
  - `bot.core.sheet_moves.SOLVE = "solve"`
  - `bot.core.sheet_moves.solve_move_delay() -> datetime.timedelta` — `config.solve_move_delay_minutes` if set, else 15 minutes.
  - `bot.core.sheet_moves.retry_gap(attempts: int) -> datetime.timedelta` — 5 minutes times `attempts + 1`, capped at 60 minutes.

- [ ] **Step 1: Write the failing tests**

```python
async def test_defer_move_writes_the_solve_but_moves_no_tab():
    # tabs hunt, solved spreadsheet set, puzzle with one extra sheet
    cog.move_puzzle_sheet = AsyncMock()
    await cog.move_puzzle_to_solved_sheet(puzzle, defer_move=True)
    cog.batch_update.assert_awaited_once()          # the in-place batch
    cog.move_puzzle_sheet.assert_not_awaited()
    assert (puzzle.google_page_id, puzzle.on_solved_sheet) == ("111", False)
    assert (extra.google_page_id, extra.on_solved_sheet) == ("222", False)

async def test_without_defer_move_it_still_moves_at_once():   # today's behaviour, unchanged
    await cog.move_puzzle_to_solved_sheet(puzzle)
    assert cog.move_puzzle_sheet.await_count == 2 and puzzle.on_solved_sheet is True

def test_retry_gap_grows_and_is_capped():
    assert [retry_gap(n).total_seconds() / 60 for n in (0, 1, 2, 30)] == [5, 10, 15, 60]

def test_solve_move_delay_defaults_to_15_minutes()            # and honours the config key
```

Build the cog as the existing solve tests do (see `tests/test_solve_link_order.py`).

- [ ] **Step 2: Run them to see them fail**

Run: `timeout 180 pipenv run python -m pytest tests/test_solve_move_deferred.py -q > /tmp/test.log 2>&1`
Expected: FAIL (unexpected keyword `defer_move`; no module `bot.core.sheet_moves`).

- [ ] **Step 3: Implement**

In `move_puzzle_to_solved_sheet`, return after the `if files:` block when `defer_move` is
true. Add `self.solve_move_delay_minutes = self.config.get("solve_move_delay_minutes", None)`
to `bot/utils/config.py` (an optional key, so the test site can use 1 for hand-testing).

- [ ] **Step 4: Run the tests, the neighbours, lint and types**

Run: `timeout 180 pipenv run python -m pytest tests/test_solve_move_deferred.py tests/test_solve_link_order.py tests/test_solve_equivalence.py -q > /tmp/test.log 2>&1`
Expected: PASS, with no change to the two existing files.

- [ ] **Step 5: Commit**

```bash
git commit -am "feat(sheets): a solve can write the tab without moving it"
```

---

### Task 3: Solve defers the move; unsolve cancels it

**Files:**
- Modify: `bot/core/puzzle_service.py` (`_enter_solved`, about line 3148; `_leave_solved`, about line 3385)
- Test: `tests/test_solve_move_deferred.py`

**Interfaces:**
- Consumes: Task 1 `SheetMovesDb.schedule` / `cancel_pending`; Task 2 `defer_move`, `sheet_moves.SOLVE`, `solve_move_delay()`.
- Produces: `PuzzleService._defers_solve_move(hunt, puzzle) -> bool` — true when the hunt is not a files hunt (`not self._files_hunt_kw(hunt)`), `hunt.solved_sheet_id` is set, the puzzle is not a mini, and the puzzle's tab is not already on the solved spreadsheet.

- [ ] **Step 1: Write the failing tests**

Patch `bot.core.puzzle_service.SheetMovesDb` and the other DAOs as
`tests/test_solve_link_order.py` does.

```python
async def test_solve_in_a_tabs_hunt_with_a_solved_sheet_defers_and_records():
    await svc.solve(guild, hunt, puzzle, "ANSWER")
    cog.move_puzzle_to_solved_sheet.assert_awaited_once_with(puzzle, defer_move=True)
    hunt_id, pid, kind, sheet, page, due = moves.schedule.call_args.args
    assert (hunt_id, pid, kind, sheet, page) == (hunt.id, puzzle.id, "solve", hunt.google_sheet_id, "111")
    assert due - puzzle.solve_time == timedelta(minutes=15)

async def test_no_solved_sheet_means_no_deferral():        # hunt.solved_sheet_id = ""
    cog.move_puzzle_to_solved_sheet.assert_awaited_once_with(puzzle)
    moves.schedule.assert_not_called()

async def test_a_files_hunt_is_untouched():                # called with hunt=hunt, no schedule
async def test_a_mini_is_untouched():                      # mark_solved_in_place, no schedule

async def test_a_failed_in_place_write_schedules_nothing():
    cog.move_puzzle_to_solved_sheet.side_effect = RuntimeError("quota")
    # solve raises SheetRefreshError as today; moves.schedule.assert_not_called()

async def test_unsolve_cancels_the_pending_move_before_restoring():
    order = []   # record cancel_pending and restore_puzzle_from_solved_sheet
    await svc.unsolve(guild, hunt, puzzle)
    assert order == ["cancel", "restore"]
    moves.cancel_pending.assert_called_once_with(puzzle.id, "solve", ANY)

async def test_solving_again_schedules_again():            # solve, unsolve, solve: schedule called twice
```

- [ ] **Step 2: Run them to see them fail**

Run: `timeout 180 pipenv run python -m pytest tests/test_solve_move_deferred.py -q > /tmp/test.log 2>&1`
Expected: the new tests FAIL (called without `defer_move`; `schedule` not called).

- [ ] **Step 3: Implement**

In `_enter_solved`, where it calls `move_puzzle_to_solved_sheet`: when
`_defers_solve_move` is true, pass `defer_move=True` and, only if that call did not raise,
call `SheetMovesDb.schedule(hunt.id, puzzle.id, sheet_moves.SOLVE, hunt.google_sheet_id,
str(puzzle.google_page_id), puzzle.solve_time + sheet_moves.solve_move_delay())`. Leave the
rest of `_enter_solved` as it is: with nothing moved, `_refresh_links_to_moved` already
writes nothing and the roll-ups link to the tab where it still is. In `_leave_solved`, call
`SheetMovesDb.cancel_pending` first, in every kind of hunt.

- [ ] **Step 4: Run the whole solve family**

Run: `timeout 180 pipenv run python -m pytest tests/ -q -k "solve or minis" > /tmp/test.log 2>&1`
Expected: PASS. A pre-existing test that asserted the tab crosses at solve time in a tabs
hunt with a solved spreadsheet now fails for a stated reason: the contract changed to
"crosses 15 minutes later". Re-point each such test at Task 4's `apply_due_solve_move` and
keep its assertion as strong as it was; list each one changed, with the reason, in the
commit message.

- [ ] **Step 5: Mutate**

Make `_defers_solve_move` return True for a mini; confirm `test_a_mini_is_untouched` goes
red; restore by editing.

- [ ] **Step 6: Commit**

```bash
git commit -am "feat(solve): a link-changing solve move waits 15 minutes; unsolve cancels it"
```

---

### Task 4: Doing a due move

**Files:**
- Modify: `bot/core/puzzle_service.py` (new methods beside `sync_minis_side`)
- Test: `tests/test_solve_move_worker.py`

**Interfaces:**
- Consumes: `GoogleSheets.move_tabs_to_side(puzzle, to_solved, index=None) -> bool` (existing), `SheetMovesDb`, `sheet_moves.retry_gap`.
- Produces:
  - `async PuzzleService.apply_due_solve_move(row: dict, now: datetime) -> PuzzleData | None`. The caller holds `puzzle_lock(row["puzzle_id"])`. Returns the puzzle when its tabs moved, else None. Never raises.
  - `async PuzzleService.after_solve_move(puzzle) -> None`. Called after the lock is released. Never raises.

Behaviour of `apply_due_solve_move`, in order:

1. Re-read the puzzle and its hunt. If the puzzle is gone, the hunt is gone or archived,
   the puzzle is no longer solved, or the hunt has no `solved_sheet_id`: `mark_cancelled`,
   return None.
2. If the puzzle's tab and every extra with a page id are already on the solved
   spreadsheet: `mark_done` with where it is now, return None.
3. Otherwise `self._gsheet_cog(hunt)` then `move_tabs_to_side(puzzle, True)` inside
   `try`/`finally`; the `finally` commits the puzzle and each extra, as `sync_minis_side`
   does, so a tab that landed is saved even when a later one failed.
4. On success: `mark_done(row["id"], hunt.solved_sheet_id, str(puzzle.google_page_id), now)`
   and return the puzzle.
5. On an exception: log it, `retry_at(row["id"], now + retry_gap(row["attempts"]))`, return
   None.

`after_solve_move`, each step best effort and logged on its own, as `_after_minis_moved`
does: `_schedule_own_matching_after_move`, `_schedule_minis_side_after`, `refresh_target`
for each group in `puzzle.tags`, `refresh_parent_rollup` if it has a parent,
`refresh_header_links` for `self._feeders_of(puzzle)`, `self.notifier.board_changed(hunt)`,
and `self.notifier.refresh_info(guild, hunt, puzzle)` with the guild from
`voice._guild_for_hunt`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_a_due_move_carries_the_tabs_and_closes_the_row():
    cog.move_tabs_to_side = AsyncMock(side_effect=lands_on_solved("999"))
    moved = await svc.apply_due_solve_move(ROW, NOW)
    cog.move_tabs_to_side.assert_awaited_once_with(puzzle, True)
    assert moved is puzzle
    moves.mark_done.assert_called_once_with(ROW["id"], hunt.solved_sheet_id, "999", NOW)
    pdb.commit.assert_called_with(puzzle)

@pytest.mark.parametrize("why", ["puzzle_gone", "hunt_archived", "unsolved", "no_solved_sheet"])
async def test_a_move_that_no_longer_applies_is_cancelled_without_touching_sheets(why):
    assert await svc.apply_due_solve_move(ROW, NOW) is None
    cog.move_tabs_to_side.assert_not_awaited()
    moves.mark_cancelled.assert_called_once_with(ROW["id"], NOW)

async def test_already_across_is_closed_as_done():           # on_solved_sheet True: no Sheets call

async def test_a_failed_move_saves_what_landed_and_backs_off():
    # the extra lands (page "888", on_solved_sheet True), then the main tab raises
    assert await svc.apply_due_solve_move({**ROW, "attempts": 2}, NOW) is None
    sdb.commit.assert_called_with(extra)
    moves.retry_at.assert_called_once_with(ROW["id"], NOW + timedelta(minutes=15))
    moves.mark_done.assert_not_called()

async def test_the_next_attempt_finishes_a_half_done_move():
    # extra already across, main tab not: move_tabs_to_side is called again; mark_done follows

async def test_after_a_move_the_minis_and_links_follow():
    await svc.after_solve_move(puzzle)     # a parent with two minis, feeding one target
    svc.schedule_minis_side.assert_called_once_with(hunt, puzzle.id)
    svc.refresh_target.assert_awaited_once_with(hunt, target_group)
    svc.notifier.board_changed.assert_awaited_once_with(hunt)
    svc.notifier.refresh_info.assert_awaited_once_with(guild, hunt, puzzle)

async def test_one_failing_follow_up_does_not_stop_the_others():
    svc.refresh_target = AsyncMock(side_effect=RuntimeError("quota"))
    await svc.after_solve_move(puzzle)
    svc.notifier.board_changed.assert_awaited_once()
```

- [ ] **Step 2: Run them to see them fail**

Run: `timeout 180 pipenv run python -m pytest tests/test_solve_move_worker.py -q > /tmp/test.log 2>&1`
Expected: FAIL, `apply_due_solve_move` not defined.

- [ ] **Step 3: Implement the two methods**

- [ ] **Step 4: Run, then mutate**

Run the Step 2 command. Expected: PASS. Then move the commit out of the `finally` and
confirm `test_a_failed_move_saves_what_landed_and_backs_off` goes red; restore by editing.

- [ ] **Step 5: Commit**

```bash
git commit -am "feat(sheets): carry a solved tab across when its move is due"
```

---

### Task 5: The worker cog

**Files:**
- Create: `bot/cogs/sheet_moves.py` (shape: `bot/cogs/sheet_activity.py`)
- Test: `tests/test_solve_move_worker.py`

**Interfaces:**
- Consumes: `SheetMovesDb.due`, `PuzzleService.apply_due_solve_move`, `after_solve_move`, `bot.core.locks.puzzle_lock`.
- Produces: `SheetMoves(commands.Cog)` with `async run_once(now: datetime) -> int` (how many rows it worked) and a `tasks.loop(minutes=1)` named `tick` that waits for `bot.wait_until_ready()`. The file defines `async def setup(bot)`, which is what makes `bot/__init__.py` load it. The loop's first tick after ready is the start-up run.

`run_once`: read `SheetMovesDb.due(now)` in a thread (`asyncio.to_thread`, as
`sheet_activity` does). For each row of kind `solve`: `async with puzzle_lock(puzzle_id)`
around `apply_due_solve_move`, then `after_solve_move` outside the lock when a puzzle came
back. A row of any other kind is left alone (later stages add kinds). One row raising must
not stop the rest. Does nothing when the Puzzles cog is not loaded.

- [ ] **Step 1: Write the failing tests**

```python
async def test_run_once_works_each_due_row_under_that_puzzles_lock():
    # two due rows; apply records whether puzzle_lock(row puzzle) is held when called
    assert await worker.run_once(NOW) == 2
    assert held_during_apply == [True, True]
    assert held_during_after == [False, False]

async def test_a_row_that_raises_does_not_stop_the_next():
async def test_an_unknown_kind_is_left_alone():               # apply not awaited, row not closed
async def test_nothing_due_makes_no_service_call():
async def test_no_puzzles_cog_is_a_quiet_no_op():
```

- [ ] **Step 2: Run them to see them fail**

Run: `timeout 180 pipenv run python -m pytest tests/test_solve_move_worker.py -q > /tmp/test.log 2>&1`
Expected: FAIL, no module `bot.cogs.sheet_moves`.

- [ ] **Step 3: Implement the cog**

- [ ] **Step 4: Run the full suite, lint and types**

Run: `timeout 300 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1`, then
`pipenv run ruff check` and `pipenv run basedpyright bot/`.
Expected: all green; the skipped count is the same as on `staging` before this plan.

- [ ] **Step 5: Commit**

```bash
git add bot/cogs/sheet_moves.py tests/test_solve_move_worker.py
git commit -m "feat(sheets): a worker that runs due sheet moves once a minute"
```

---

### Task 6: Words, guide and the hand test

**Files:**
- Modify: any solve reply that says the sheet has moved (find with `grep -rn -i "solved sheet\|solved spreadsheet" bot/cogs/puzzles.py bot/web frontend/src`), `docs/user-guide.md`, `docs/commands.md` (`!use_solved_sheet`), `AGENTS.md`
- Create: `docs/hand-tests/2026-12-24-solve-delay.md`

- [ ] **Step 1: Fix the wording.** Anything that tells a solver the tab has moved at solve
  time now says it moves after 15 minutes. If nothing says so, change nothing.
- [ ] **Step 2: User guide.** In the tabs-hunt and solved-spreadsheet paragraphs of
  `docs/user-guide.md`: a solved tab stays where it is for 15 minutes, then moves.
  Build-check the guide as the project's guide notes say.
- [ ] **Step 3: AGENTS.md.** One short paragraph under the sheets notes: solve moves in a
  tabs hunt are deferred through `sheet_moves`; the worker is `bot/cogs/sheet_moves.py`;
  `solve_move_delay_minutes` in `config.json` shortens it on the test site.
- [ ] **Step 4: The hand-test script**, in `docs/hand-tests/2026-12-24-solve-delay.md`.
  State at the top that the setup has not been run. Setup: on the test site set
  `"solve_move_delay_minutes": 2` in `config.json` and restart with
  `systemctl --user restart puzzbot`; make a tabs hunt "Delay Test" with a solved
  spreadsheet; `!p Kid`, `!p Plain`; make a puzzle "Plots" with minis "Plot A" and
  "Plot B"; open Kid's tab in a browser. Checks, in this order (the first three rest on
  behaviour the suite only mocks):
  1. `!solve ANSWER` in Kid's channel. Kid's tab is green and at the end of the live
     spreadsheet; the open browser tab still works; the board's sheet link opens the same
     tab.
  2. Two to three minutes later Kid's tab is in the solved spreadsheet and gone from the
     live one; the board link and the channel pin open the new tab; a target Kid feeds
     links to the new tab in its table.
  3. Solve Plain, restart the bot inside the two minutes. Plain's tab still moves within a
     minute or so of its time.
  4. Solve Plain again after unsolving it inside the two minutes: the tab never left, and
     moves two minutes after the second solve.
  5. Solve Plots. Plot A and Plot B stay beside it, and all three cross together.
  6. Unsolve Kid after it has moved: its tab comes straight back, as before.
  7. In a files hunt, solve a puzzle: its file moves to Solved at once, as before.
  Afterwards remove the config key and restart.
- [ ] **Step 5: Commit**

```bash
git add docs AGENTS.md bot frontend
git commit -m "docs: the solve delay in the guide, AGENTS.md and a hand-test script"
```

## Before pushing

- Run the PRE-FLIGHT query from migration 086 on test and on live (hand the user the
  command; agents do not SSH).
- A push to `staging` deploys to the test site and applies 086. The user pushes `main`.
