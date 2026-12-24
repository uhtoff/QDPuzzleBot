# Sheet engine stage 1: the table of files — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every spreadsheet the bot manages for a hunt has a row in a new `sheet_files`
table saying what kind of file it is, kept in step with no change in behaviour.

**Architecture:** In this stage the rows for the kinds `hunt`, `solved` and `own` are
*derived* from columns that already exist (`hunts.google_sheet_id`,
`hunts.solved_sheet_id`, `puzzles.google_sheet_id`). One idempotent store method,
`SheetFilesDb.sync_hunt`, makes a hunt's rows match those columns. The service calls it
after anything that creates or removes a spreadsheet, and once for every live hunt when
the bot starts. Rows of kind `group` (stage 4) are never touched by the sync. Nothing
reads the table for behaviour yet.

**Tech Stack:** Python, MySQL (MariaDB on the servers, MySQL 8 in CI), pytest.

**Spec:** `docs/superpowers/specs/2026-12-24-sheet-engine-design.md` ("Files").
Roadmap: `2026-12-24-sheet-engine-roadmap.md`.

## Global Constraints

- No behaviour change. The existing suite passes with no test edited, apart from the
  `tests/conftest.py` guard gaining `SheetFilesDb`.
- Kinds are exactly `hunt`, `solved`, `own`, `group`.
- A sync failure is logged and never fails the action that triggered it.
- Migration 087. Plain MySQL 8 syntax. Its backfill is pre-flighted on test and live
  before the push (the query is in the migration's header).
- Two columns the roadmap listed for this stage are deferred to stage 4, where their first
  reader is: the file's forming group, and whether it sits in the Solved folder. Both would
  be dead, unverifiable columns until then. (Builder's call; the roadmap is updated.)
- Service methods take no locks. Patch DAOs at `bot.core.puzzle_service`.

## Review Focus

1. **Two hunts recorded with the same spreadsheet id** (old or test data). Expected: both
   get their row; the migration does not fail. Pinned in Task 1 (unique per hunt, not global).
2. **A hunt whose solved spreadsheet id equals its main one.** Expected: one row, kind
   `hunt`. Pinned in Task 1.
3. **Minis share their parent's file.** Expected: one `own` row per file, not per puzzle.
   Pinned in Task 1.
4. **A `group` row must survive a sync**, and its spreadsheet must not gain an `own` row.
   Pinned in Task 1.
5. **NULL or empty spreadsheet ids.** Expected: no row. Pinned in Task 1.

---

### Task 1: `sheet_files` and `SheetFilesDb`

**Files:**
- Create: `migrations/087_sheet_files.sql`, `tests/test_sheet_files_store.py` (live DB)
- Modify: `bot/store/mysqldb.py`, `bot/store/__init__.py`

**Interfaces:**
- Produces: `SheetFilesDb` with
  - `sync_hunt(hunt_id: int) -> tuple[int, int]` — (rows added, rows removed).
  - `kind_of(hunt_id: int, spreadsheet_id: str) -> str | None`
  - `for_hunt(hunt_id: int) -> list[dict]` — keys `spreadsheet_id`, `kind`; ordered by id.
  - `live_hunt_ids() -> list[int]` — hunts with `archived = 0`.

- [ ] **Step 1: Migration.** Table `sheet_files`: `id` INT UNSIGNED AUTO_INCREMENT PK;
  `hunt_id` INT(11) NOT NULL, FK `hunts(id)` ON DELETE CASCADE; `spreadsheet_id`
  VARCHAR(100) NOT NULL; `kind` VARCHAR(10) NOT NULL; `created_at` DATETIME NOT NULL
  DEFAULT CURRENT_TIMESTAMP; UNIQUE (`hunt_id`, `spreadsheet_id`); KEY (`spreadsheet_id`).
  Then three `INSERT IGNORE ... SELECT` statements, in this order: `hunt` from
  `hunts.google_sheet_id <> ''`; `solved` from `hunts.solved_sheet_id <> ''`; `own` from
  `SELECT DISTINCT hunt_id, google_sheet_id FROM puzzles WHERE google_sheet_id <> ''`.
  The order plus `IGNORE` gives Review Focus 2. Header: PRE-FLIGHT and POST-CHECK queries
  that predict and then confirm the three counts.
- [ ] **Step 2: Apply locally** with `pipenv run python migrate.py migrate`; run the
  POST-CHECK against `puzzlebot_test` and confirm the counts agree.
- [ ] **Step 3: Failing tests**, each making its own hunt and puzzles and removing them in
  `finally`:
  - `test_sync_adds_the_hunt_solved_and_own_rows` — a hunt with main "H", solved "S", two
    puzzles with files "A" and "B", one puzzle with no file: `for_hunt` kinds are
    `{"H": "hunt", "S": "solved", "A": "own", "B": "own"}`, and `sync_hunt` returned `(4, 0)`.
  - `test_sync_is_idempotent` — a second call returns `(0, 0)`.
  - `test_minis_sharing_a_file_give_one_row` — three puzzles with file "A": one row.
  - `test_sync_removes_the_row_of_a_file_that_has_gone` — clear a puzzle's file: `(0, 1)`.
  - `test_a_solved_sheet_equal_to_the_main_one_is_one_hunt_row`.
  - `test_two_hunts_may_record_the_same_spreadsheet` — both have their row.
  - `test_a_group_row_survives_and_blocks_an_own_row` — insert a `group` row for "G", give
    a puzzle file "G", sync: still one row for "G", kind `group`.
  - `test_empty_and_null_ids_make_no_rows`.
  - `test_kind_of_unknown_is_none`.
  - `test_deleting_the_hunt_deletes_its_rows`.
- [ ] **Step 4:** run them, expect failure on the missing `SheetFilesDb`.
- [ ] **Step 5: Implement** `MySQLSheetFileDb` beside `MySQLSheetMoveDb`; export
  `SheetFilesDb`. `sync_hunt` reads the desired pairs and the existing rows, deletes
  non-`group` rows that are not desired, inserts the missing ones.
- [ ] **Step 6:** run the tests; mutate (drop the `kind <> 'group'` guard) and see
  `test_a_group_row_survives...` go red; restore by editing.
- [ ] **Step 7: Commit** `feat(sheets): sheet_files table and store (migration 087)`.

### Task 2: Keeping it in step

**Files:**
- Modify: `bot/core/puzzle_service.py`, `bot/cogs/puzzles.py` (`on_ready`), `tests/conftest.py`
- Test: `tests/test_sheet_files_sync.py`

**Interfaces:**
- Consumes: `SheetFilesDb.sync_hunt`, `live_hunt_ids`.
- Produces:
  - `syncs_sheet_files()` — a decorator for service coroutines that take `hunt`; after the
    call returns, or raises `SheetRefreshError`, it runs `SheetFilesDb.sync_hunt(hunt.id)`
    in `try`/`except` with a log. Any other exception propagates with no sync.
  - `async PuzzleService.sync_all_sheet_files() -> int` — every live hunt, one at a time;
    never raises; returns hunts synced.

- [ ] **Step 1: Failing tests:**
  - the decorator syncs after success, after `SheetRefreshError`, not after another
    exception, and swallows a sync failure;
  - each of `create_puzzle`, `delete_puzzle`, `set_sheet_mode`, `reconcile` and the
    solved-sheet seam (the method that calls `gsheet_cog.create_solved_sheet`) carries the
    decorator (assert on a marker attribute the decorator sets, `__syncs_sheet_files__`);
  - `create_hunt` calls `SheetFilesDb.sync_hunt(new_hunt.id)` after its commit;
  - `sync_all_sheet_files` syncs each live hunt and keeps going past one that raises.
- [ ] **Step 2:** run, expect failures.
- [ ] **Step 3: Implement.** Add `SheetFilesDb` to the service's store import and to the
  `tests/conftest.py` guard. Schedule `sync_all_sheet_files` in `on_ready` beside
  `sync_stranded_minis`, once per process.
- [ ] **Step 4:** full suite, `ruff check`, `basedpyright bot/`. Expected: green, same
  skipped count.
- [ ] **Step 5: Commit** `feat(sheets): keep sheet_files in step with a hunt's spreadsheets`.

### Task 3: Notes

- [ ] `AGENTS.md`: a short paragraph on `sheet_files` (derived for three kinds, `group`
  rows authoritative from stage 4, where the sync is called).
- [ ] Roadmap: mark stage 0 and stage 1 built; record the two deferred columns under stage 4.
- [ ] No hand test: nothing a user can see changes. Say so in the roadmap.
- [ ] **Commit** `docs: sheet_files in AGENTS.md; roadmap up to date`.
