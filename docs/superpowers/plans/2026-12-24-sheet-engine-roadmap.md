# Sheet engine: roadmap

**Spec:** `docs/superpowers/specs/2026-12-24-sheet-engine-design.md` (approved 2026-12-24),
which builds on `docs/superpowers/specs/2026-12-13-group-files-sheet-mode-design.md`.

Seven stages. Each is working software on its own and lands separately on `staging`. Each
gets its own task plan, written when the stage before it has landed, because it builds on
names that stage settles.

| Stage | State (2026-12-24) |
|---|---|
| 0 | Built, on `staging` (0a879674). Hand test not run: `docs/hand-tests/2026-12-24-solve-delay.md`. |
| 1 | Built on branch `sheet-engine`. Nothing a user can see changes, so it has no hand test. |
| 2 to 6 | Not started. |

Say group, target puzzle and tag in every plan, never round or meta.

## Rules for every stage

- Tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`. Lint:
  `pipenv run ruff check`. Types: `pipenv run basedpyright bot/` (CI gates on it).
- A new migration takes the next free number (086 at the time of writing). Check for a
  collision with other worktrees before merging. CI runs MySQL 8: no MariaDB-only syntax.
- A migration whose effect does not prove itself by applying (a backfill, a defaulted
  column) is pre-flighted against a dump of test and of live before the push.
- Every bang command has a dashboard control, and both take the same puzzle locks.
- Service methods in `bot/core/` take no locks; the edge (cog, web route, worker) does.
- A push to `staging` deploys and restarts the test bot. Agents cannot push `main`.
- Each stage ends with a hand-test script in a tracked file, and says whether the script's
  setup has itself been run.
- Dashboard copy says "tag". A layout change is shown to the user as a mock-up first.

## Stage 0: the solve delay

Plan: `2026-12-24-sheet-engine-stage-0-solve-delay.md`.

Delivers `sheet_moves` (migration 086), the worker cog, and the 15-minute delay for a tabs
hunt with a solved spreadsheet.

Leaves for later stages: `SheetMovesDb`, the worker loop in `bot/cogs/sheet_moves.py`, and a
record of where each solve-moved tab was and went.

## Stage 1: the table of files

Plan: `2026-12-24-sheet-engine-stage-1-sheet-files.md`. As built, the rows for `hunt`,
`solved` and `own` are derived from existing columns by `SheetFilesDb.sync_hunt`, not
written at each call site. The forming group, the folder state and the group's file column
moved to stage 4, where their first reader is.

- Migration: `sheet_files` (hunt, spreadsheet id, kind `hunt`/`solved`/`own`/`group`,
  forming group, folder state), plus the group's file column on `tag_group`.
- Backfill from `hunts.google_sheet_id`, `hunts.solved_sheet_id` and each distinct
  `puzzles.google_sheet_id` (minis share their parent's, so one `own` row per file).
- Every place that creates, deletes or moves a spreadsheet keeps the table in step: hunt
  create, puzzle file create, solved-sheet create, solve/unsolve folder moves, puzzle
  delete, hunt delete, reconcile's file_create.
- No behaviour change. Nothing reads the table yet except a consistency test.
- Done when: a live-DB test proves the backfill on a dump of test and of live, and the
  suite is green with the tests unchanged.

## Stage 2: mode checks become file questions

- One seam (extend `bot/core/sheet_location.py` or a sibling) answering, for a puzzle: its
  file, the file's kind, how a browser tab is matched, what solving does, where a new tab
  goes. The design's "What a file's kind decides" table is its contract.
- Replace each `sheet_mode == "files"` check outside hunt creation with a question to the
  seam. The list at the time of writing: `bot/cogs/puzzles_gsheet.py` (2),
  `bot/core/puzzle_service.py` (10), `bot/cogs/puzzles.py` (2), `bot/core/drive_sharing.py`
  (1), `bot/store/mysqldb.py` (1), `bot/web/api.py` (2 replies),
  `frontend/src/components/BoardGroup.tsx` (1). Recount before starting.
- `find_puzzle_by_sheet` (`bot/web/data.py`) matches the tab whenever the file is shared.
- The lookup replies carry a per-puzzle `sheet_mode`: `files` for an `own` file, `tabs`
  otherwise.
- Reconcile becomes one pass over files.
- Renames: helpers whose names say "files" but will mean "own file". Count the call sites
  of each, clear each with the user, and make each its own commit.
- Each existing test is mapped one for one: what it asserted before, it still asserts.
- Done when: tabs and files hunts behave as before, and a hunt made by hand in the test DB
  with both kinds of file resolves every tab to the right puzzle.

## Stage 3: moving a tab

- The primitive: one puzzle's tab, with its block, from any file to any file. Copy, rename,
  re-point, delete last.
- The stub (a tab, or the old `own` file trimmed to one tab), its one-hour expiry through
  the worker, and undo inside the hour returning to the old file.
- `/api/puzzles/by-sheet` answers an old address with the puzzle's current place.
- The extension navigates a tab that is still on the old address. An extension release.
- No control uses the primitive yet; tests and a temporary admin-only command drive it.
- Done when: the hand test moves a tab both ways on the test site, with and without the
  new extension.

## Stage 4: the deliberate moves

- "Move sheet into <group>", "Collect this group's sheets", Fold carrying sheets, "Give
  this puzzle its own file again". Drawer and group-menu controls, and bang commands.
- Migration: `sheet_files` gains the forming group and whether the file sits in the Solved
  folder; `tag_group` gains its file. (Deferred from stage 1.)
- An `own` file becomes a `group` file when a group is collected into it.
- A new puzzle made in a group that has a file goes into that file, in every mode.
- The per-file solve rules for a `group` file, and the rule 6a block order.
- The "moved once" flag on the puzzle.
- Sheet-edit activity for a group's file, after a mock-up.
- Done when: design acceptance 3 passes in a files hunt on the test site.

## Stage 5: the `groups` defaults

- The mode value `groups`, accepted wherever a mode is validated.
- 13 December rules 1 to 4, 6, 6a, 8 and the sheet half of 9, each driven by the default
  table in the design.
- Done when: a `groups` hunt on the test site follows the 13 December worked examples,
  including the Shell Game cluster in the Ditto Hunt.

## Stage 6: the mode choice

- A three-way choice on the dashboard create form, the team-server setup page, `!hunt` and
  `!setup_server`.
- The mid-hunt switch replaces `set_sheet_mode`'s refusal and its folder deletion. The hunt
  folder is made on first need.
- The solved-spreadsheet option can be turned on only while the mode is `tabs`.
- User guide and `docs/commands.md`.
- Done when: design acceptance 7 passes.

Making `groups` the default for new hunts is not in this roadmap. It is a separate decision
after a real hunt has run on it.
