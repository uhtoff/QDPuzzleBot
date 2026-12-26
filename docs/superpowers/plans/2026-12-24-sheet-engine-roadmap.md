# Sheet engine: roadmap

**Spec:** `docs/superpowers/specs/2026-12-24-sheet-engine-design.md` (approved 2026-12-24),
which builds on `docs/superpowers/specs/2026-12-13-group-files-sheet-mode-design.md`.

Seven stages. Each is working software on its own and lands separately on `staging`. Each
gets its own task plan, written when the stage before it has landed, because it builds on
names that stage settles.

| Stage | State (2026-12-24) |
|---|---|
| 0 | Built, on `staging` (0a879674). Hand test not run: `docs/hand-tests/2026-12-24-solve-delay.md`. |
| 1 | Built, on `staging` and pushed (2026-12-24); 087's counts matched on test. No hand test (nothing a user can see changes). |
| 2 | Built, on `staging` and pushed (4418d5e5), as described under stage 2 below. No hand test for the same reason; the mixed hunt is covered by `tests/test_mixed_hunt_sheets.py`. |
| 3 | On staging and pushed (3b015cc4). The fixes from its review (the old place is cleared by the worker, migration 089) are on branch `sheet-engine`, not pushed: waiting on 089's pre-flight. Hand test not run: `docs/hand-tests/2026-12-24-move-a-tab.md`. Extension 1.8.0 is in the tree, not released. |
| 4 | Built on branch `sheet-engine` (2026-12-25), not merged or pushed: waits with stage 3's fixes on the 089 pre-flight, and 090's. Hand test not run: `docs/hand-tests/2026-12-25-group-files.md`. |
| 5 | Built on branch `sheet-engine` (2026-12-25), not merged or pushed. No migration. Hand test not run: `docs/hand-tests/2026-12-25-groups-mode.md`. |
| 6 | Built on branch `sheet-engine` (2026-12-25), not merged or pushed. No migration. Hand test not run: `docs/hand-tests/2026-12-25-mode-choice.md`. The guide's pictures of the create form and the Manage view have not been regenerated. |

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

**As built (2026-12-24), without a separate task plan** (the list below was the plan):

- The seam is `bot/core/sheet_location.py`: `in_own_file`, `file_kind`, `lookup_sheet_mode`,
  `new_sheets_get_own_file`.
- Converted: solve and unsolve placement, the solve delay, minis beside their parent,
  rename, `create_mini`, reconcile's per-puzzle check, the puzzle welcome, Drive sharing,
  the sheet-edit poll, the by-sheet lookup and its reply, the board's group button.
- Five helpers renamed, one commit each (user approved 2026-12-24).
- **Not done here, and where it went:**
  - Reconcile is dispatched per puzzle but is still two checks (`_reconcile_tabs`,
    `_reconcile_own_file`), not one pass over `sheet_files`. A third check for a group's
    file arrives in stage 4; fold the three into one pass then.
  - `delete_hunt` still chooses folder or spreadsheets by the mode. It moves to "what the
    hunt has" in stage 6, with the mid-hunt switch that first makes the two differ.
  - `create_hunt_solved_sheet`'s refusal in a files hunt stays a mode rule (the design
    keeps the solved spreadsheet a tabs-hunt setting).
- Still keyed on the mode on purpose (creation defaults): `create_puzzle`,
  `create_puzzle_spreadsheet`, the hunt welcome's label, `create_hunt`, `set_sheet_mode`.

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

**As built (2026-12-24).** Plan: `2026-12-24-sheet-engine-stage-3-move-a-tab.md`; its
"Decisions made here" list is the builder's calls. What stage 4 inherits:

- `move_block` already takes a group's file (`FILE_GROUP` with the spreadsheet id). It
  refuses solved puzzles; stage 4 lifts that with the per-file solve rules.
- Into a shared file the block is appended at the end. Rule 6a's block order is stage 4's.
- No file-level lock: collecting a group moves its members one at a time.
- `!move_sheet_test` is deleted in stage 4, with its line in `tests/test_command_gating.py`.
- A stub is a `sheet_moves` row of kind `stub`, not extra columns.
- Not sent on: a subpuzzle's tab crossing with its solved parent (`sync_minis_side`).
- A browser offline during a move is sent on only when the tab is next reloaded.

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

**As built (2026-12-25).** Plan: `2026-12-25-sheet-engine-stage-4-deliberate-moves.md`; its
"Decisions made here" list is the builder's calls. What stage 5 inherits:

- `ensure_group_file` only ever uses the file the target's tab is in. A NEW file for a group
  (rule 1's "own thing" for a target that is a tab somewhere else) is not built.
- `puzzles.sheet_moved_once` is set by every deliberate move; nothing reads it yet.
- Reconcile has three per-puzzle checks (tab, own file, group's file) and a folder check per
  group's file. Folding them into one pass over `sheet_files` is still not done.
- A group's file that every tab has left and no group names loses its `sheet_files` row and
  stays in Drive (reconcile lists it as a stray file). Nothing deletes it.
- Not built: a dashboard control or command to move a tab into the HUNT's spreadsheet (the
  temporary `!move_sheet_test hunt` went with the command). Nothing in the design asks for one.
- The Fold dialog's sheets notice and its tick box were not in the approved mock-up.
- Sheet-edit activity for a group's file is the "edited … ago" text beside the Group file
  link, as in the mock-up; there is no per-group sparkline.

## Stage 5: the `groups` defaults

- The mode value `groups`, accepted wherever a mode is validated.
- 13 December rules 1 to 4, 6, 6a, 8 and the sheet half of 9, each driven by the default
  table in the design.
- Done when: a `groups` hunt on the test site follows the 13 December worked examples,
  including the Shell Game cluster in the Ditto Hunt.

**As built (2026-12-25).** Plan: `2026-12-25-sheet-engine-stage-5-groups-defaults.md`; its
"Decisions made here" list is the builder's calls. What stage 6 inherits:

- `groups` is accepted by `create_hunt`, both create routes, `!hunt ..., groups` and
  `!setup_server ..., groups`. The forms still offer two modes, and `set_sheet_mode` still
  refuses a hunt that has puzzles.
- Nobody is asked rule 1's choice when a group is formed: the file follows where the target's
  tab is. The offer of a file of its own comes after an extract, by command and in the dialog.
- "The sheet follows the channel" is hooked where a feeds tag moves the channel. A bulk change
  of a whole group's tags (a group converted to a capstone flips its feeders to informs) sends
  no sheet back.
- In a files or tabs hunt a deleted group's file stays, with its kept puzzles' tabs in it.

## Stage 6: the mode choice

- A three-way choice on the dashboard create form, the team-server setup page, `!hunt` and
  `!setup_server`.
- The mid-hunt switch replaces `set_sheet_mode`'s refusal and its folder deletion. The hunt
  folder is made on first need.
- The solved-spreadsheet option can be turned on only while the mode is `tabs`.
- User guide and `docs/commands.md`.
- Done when: design acceptance 7 passes.

**As built (2026-12-25), without a separate task plan** (the list above was the plan):

- The three-way choice is one `SheetModeSelect` on the create form, the team-server setup
  page and the Manage view; `!hunt` and `!setup_server` take a trailing `, groups`.
- The mid-hunt switch is `PuzzleService._set_mode_in_place`. One thing differs from the
  design's wording: when a hunt gets its first folder, its own spreadsheet and its solved
  spreadsheet are MOVED INTO the folder (their links do not change), so that "a hunt with a
  folder has everything in it" stays true. The design had them shared separately instead.
- An empty hunt is still tidied on a switch between tabs and a folder mode, as before.
- `delete_hunt` and Drive sharing go by whether the hunt has a folder, not by its mode.
- A group whose target is a tab of the hunt's spreadsheet (possible after a switch) still
  cannot have a file: the design's "a new file, with the offer to move the target's tab" is
  not built. `!collect_sheets` and the dialog say so.
- Not done: regenerating the guide's screenshots; reconcile as one pass over `sheet_files`.

**After the review and the user's rulings (2026-12-25):** ten review findings, all fixed
(390ea89d, 83c333bf). A puzzle stays in a group's file while it still has any tag into a
group of that file; converting a group's target back to a puzzle is treated as deleting the
group. **New, not in the design:** `hunts.shared_unassigned_sheet` (migration 091, on by
default): in a groups hunt a puzzle with no group is a tab in the hunt's Reference
spreadsheet, not a file of its own. This reverses the 13 December ruling against a shared
Unassigned file (rule 3), at the user's request, as a per-hunt setting.

**Further rulings (user, 2026-12-25), all built:** promoting a puzzle leaves its tab where
it is (a tab of the Reference spreadsheet is not moved out; a file of its own is an offer);
target puzzles are kept at the far left of a shared file; a new target's sheet can be made
in another group's spreadsheet (`sheet=`, default its own) while its category stays its own;
a plain group gets a file with a notes tab (migration 092); reconcile and a fold place
channels in one request per category.

**Gaps closed 2026-12-25:** a tab promoted in the hunt's own spreadsheet moves to sit with
the targets; a fold placing channels singly waits for the cache between moves; a group's file
made for a move that fails is taken back; the worker reads a solve row again under the lock;
the unassigned setting is on the create form; reconcile reports overdue sheet moves.
**Still open, on purpose:** reconcile's sheet checks are still per puzzle, by the kind of file
its tab is in, not one pass over `sheet_files` (the checks would be the same, and reading every
own file's tabs costs a Sheets read per puzzle); the unassigned setting is not on the
team-server setup page (that page passes no per-hunt options through, the voice setting
included); the other deferred findings of the stage 0 and stage 3 reviews (a restart between
closing a row and its follow-ups; a failed in-place solve write schedules no move; an answer
added to a solved puzzle does not restart the wait; the puzzle lock is held through a Sheets
backoff; `sheet_moves.created_at` is server-local time).

Making `groups` the default for new hunts is not in this roadmap. It is a separate decision
after a real hunt has run on it.
