# One sheet engine: tabs, files and groups as defaults

**Date:** 2026-12-24
**Status:** Approved by the user 2026-12-24.
**Builds on:** `2026-12-13-group-files-sheet-mode-design.md`. Its rules 1 to 9 are settled and
are not repeated here; this document says how they are built, and what changes around them.
Where the two disagree, this one wins.

Say **group**, **target puzzle** and **tag** throughout, never round or meta.

## Intent

Today a hunt is a tabs hunt or a files hunt, and the code asks which in about 25 places.
The 13 December design added a third kind, one spreadsheet per group.

The user's point (2026-12-24): these are not three kinds of hunt. In all of them a puzzle's
tab lives in some spreadsheet. A **mode is only a set of defaults** for a hunt: where a new
puzzle's tab goes, whether a first move pulls its sheet along, and what solving does. Built
that way, things outside a hunt's defaults become possible without changing its mode, such
as collecting one group's sheets into a single file in a files hunt.

## How this works in real life

- One team works one hunt at a time. Several people have the same sheet open at once.
- Teammates are in the US and the server is in Manchester, so anything waiting on a round
  trip feels slow to them.
- **A link changing** costs whoever has that tab open, or bookmarked, a dead sheet. That is
  the cost every rule here is weighed against. A tab moves as rarely as possible, and never
  without someone choosing it, except the one automatic move (13 December rule 3).
- **Work typed into a sheet that is about to be thrown away is lost work.** That is the worse
  mistake, so a sheet that has moved must not stay editable in its old place.
- People are often still in a puzzle's sheet for some minutes after it is solved.
- Not everyone has the extension. Discord pins and the dashboard always carry the current
  link; a person's own bookmark does not.
- Every push restarts the bot, so anything that waits (a delay, a stub's hour) has to be
  saved, not held in memory.
- Each team's hunt is separate in a multi-team hunt, so everything here applies per team.
- **One file often holds several groups** (user, 2026-12-24: "will not be uncommon"). A
  group's file is not one group's alone. Anything that names a file by a single group, or
  assumes every tab in a file belongs to one group, is wrong for the ordinary case.
  A shared file is named after all its groups (user, 2026-12-24). Examples: two groups,
  "In Sideshow Alley and Big Top's file"; five groups, in the drawer "In Sideshow Alley,
  Big Top and 3 more's file" (the user chose this over listing all five), with the full
  list in the file's own panel.

## Goals

1. One engine. Nothing asks the hunt which mode it is in order to decide how a puzzle's
   sheet behaves; it asks the puzzle's file.
2. Three modes, each a set of defaults: `tabs`, `files`, `groups`.
3. The deliberate moves work in every mode.
4. The mode can be changed in the middle of a hunt. Nothing moves when it is.
5. A link-changing solve move is delayed by 15 minutes.
6. A tab that moves leaves a stub for an hour, and the extension sends open tabs on.

## Non-goals

- Making `groups` the default for new hunts. That is a separate decision, taken after a
  real hunt has run on it.
- In a tabs hunt, giving a group a file of its own. The engine allows it; no control is
  built for it in this project. (My call.)
- Moving existing sheets when the mode changes.
- A file every N puzzles, working out clusters from tags, files following Discord
  categories exactly (all rejected on 13 December).

## Anti-goals

- **A tabs or files hunt behaving differently after the engine lands**, other than the solve
  delay. Hunts already running must keep working with no manual step.
- **A third branch beside the other two.** If a change adds "or groups" to a mode check, the
  check is in the wrong place.
- **A mode that rots.** Every shared path runs through one seam with tests for each kind of
  file.
- **Losing typed work**, or a tab moving that nobody chose.

## Approaches

- **A. Engine first, then the new defaults. Chosen (user, 2026-12-24).** A table of the
  spreadsheets the bot manages; the mode checks become questions asked of a puzzle's file;
  one move-a-tab primitive; then the group defaults and the moves on top.
- **B. Add `groups` as a third branch.** Quickest to a working group hunt, but every mode
  check gains a third case and a mixed hunt is still impossible. Rejected.
- **C. As A without the table**, counting puzzles per file. Rejected: the first group of a
  shared file, who owns a hand-added tab, "move to Solved once every target in it is solved"
  and the stub's hour all belong to the file and would have nowhere to live.

## The engine

### Files

A new table, `sheet_files`: one row per spreadsheet the bot manages for a hunt. Each row
has the hunt, the spreadsheet id, a **kind**, the group that formed it (for a group's file),
and whether it currently sits in the hunt folder or the Solved folder.

The kinds:

| Kind | What it is | Exists today as |
|---|---|---|
| `hunt` | The hunt's own spreadsheet: Reference, Meta Matching, Evidence, loose hunt sheets. In a tabs hunt it also holds the puzzles. | `hunts.google_sheet_id` |
| `solved` | A tabs hunt's solved spreadsheet. | `hunts.solved_sheet_id` |
| `own` | One puzzle's file, with its extra sheets and its subpuzzles' tabs. | a files hunt's puzzle file |
| `group` | A group's file, holding several puzzles. | new |

The kind is stored, not worked out by counting. A group's file with one tab in it today
gains more tomorrow, and must behave as a shared file from the start.

An `own` file becomes a `group` file when its puzzle is promoted to a target as its own
thing (13 December rule 1), or when a group is collected into it (below). Its link does not
change.

A puzzle keeps recording its spreadsheet and tab as it does now
(`puzzles.google_sheet_id`, `google_page_id`). A group records its file.

Reference and Evidence stay in the hunt's own spreadsheet in every mode.

### What a file's kind decides

| Question | `hunt` | `own` | `group` |
|---|---|---|---|
| How is a browser tab matched to a puzzle? | spreadsheet and tab | spreadsheet alone | spreadsheet and tab |
| What does solving a puzzle here do? | tab moves to the solved spreadsheet if the hunt has one (after 15 minutes), else goes green and to the end | the file moves to the Solved folder | the tab goes green and to the end; the file moves to Solved once **every** target in it is solved |
| Where does a new tab go? | the existing tabs-hunt order | first | by its block (13 December rule 6a) |

Unsolving reverses each of these.

### What a mode decides

| Default | `tabs` | `files` | `groups` |
|---|---|---|---|
| A new puzzle with no group | a tab in the hunt's spreadsheet | its own file | its own file |
| A new puzzle made in a group | a tab in the hunt's spreadsheet | its own file | a tab in the group's file, if the group has one |
| A newly formed group | no file | no file | the choice in 13 December rule 1 |
| A first move-tag | moves no sheet | moves no sheet | moves the sheet into the target's file, once |
| Removing the last feed tag, deleting a group | moves no sheet | moves no sheet | the sheet returns to a file of its own |

In every mode a new puzzle made in a group that **has** a file goes into that file. So in a
files hunt, once Plum's sheets have been collected, the next puzzle made in Plum is a tab
there too. (My call: otherwise the collected file starts going stale the moment it is made.)

### Changing the mode mid-hunt

Allowed at any time (user, 2026-12-24). It changes the defaults for what happens next.
Every existing sheet stays where it is.

- A files hunt with 30 puzzles is switched to `groups`. Nothing moves. The next group formed
  gets the rule 1 choice; the next first move-tag pulls its sheet along.
- A tabs hunt switched to `files` keeps its puzzles as tabs of the hunt's spreadsheet, and
  they keep going to the solved spreadsheet when solved. New puzzles get files.

A tabs hunt has no Drive folder. The folder and its Solved subfolder are made the first time
something needs one (the switch away from `tabs`). (My call.)

The solved-spreadsheet option stays a tabs-hunt setting: it can be turned on only while the
mode is `tabs`, and once set it keeps applying to the hunt spreadsheet's tabs whatever the
mode becomes.

## Moving a tab

One primitive moves a puzzle's tab, with its block (extra sheets, subpuzzles), from one
spreadsheet to another: copy, rename, re-point, then delete the original last, as
`move_puzzle_sheet` does today. Tables named from the page id are renamed as they are on a
solved-spreadsheet move.

Every move is recorded in a second new table, `sheet_moves`: the puzzle, where the tab was,
where it went, when, and what is still due.

### The stub

For every move that is **not** a solve move (user, 2026-12-24):

- At 14:00 "Hall of Mirrors" moves from its own file into Plum's file.
- The old file keeps one tab: "Moved to Plum's file", with a link. The working grid is gone
  from it at once, so nobody can keep typing there.
- At 15:00 the old file is deleted.
- A tab leaving a `group` or `hunt` file leaves a stub **tab** there for an hour instead.
- Solver-added tabs in an `own` file go with the puzzle, as its extra sheets do. (My call.)

### Sending on

- The sheet lookup the extension already makes (`/api/puzzles/by-sheet`) answers for an old
  address with where the tab went.
- The extension navigates that browser tab to the new address, if it is still on the old one.
- This works for solve moves too. They have no stub, but they are recorded.
- The records are kept for the life of the hunt, so an old bookmark is still sent on after
  the stub has gone. (My call.)
- Needs an extension release. Older copies ignore the new answer.

### The solve delay

Only where solving changes the link: a tab in the hunt's spreadsheet, in a hunt with a
solved spreadsheet.

- At 14:00 someone solves Kid. Discord, the board, the header and the green tab happen at
  once. The tab stays where it is.
- At 14:15 it moves to the solved spreadsheet. No stub (user, 2026-12-24). An open browser
  tab is sent on.
- An unsolve at 14:05 cancels the move. Nothing changed link.
- A restart at 14:10 loses nothing: the move happens at 14:15, or as soon as the bot is back.
- Roll-up links to Kid are rewritten after the move, as they are today.
- A subpuzzle's tab waits with its parent's, under the rule it already follows.

A file moving to the Solved folder keeps its link, so that stays immediate.

### The worker

One background loop, about once a minute, works through what is due in `sheet_moves`:
delayed solve moves and stubs to delete. It also runs once at start-up. Each step is safe to
repeat. A step that fails is logged and tried again on the next pass.

## The deliberate moves, in every mode

- **Move sheet into <group>** (drawer, and a bang command): one puzzle's sheet into the
  group's file. In a `groups` hunt this is 13 December rule 5.
- **Collect this group's sheets** (group menu, and a bang command): every member's sheet
  into the group's file. The warning says how many links will change. This is the files-hunt
  case the user asked for.
- **Fold into another category… / `!consolidate_to`:** carries sheets along as rule 5 says,
  wherever the destination group has a file.
- **Give this puzzle its own file again:** the override that undoes a move.

If the group has no file when one of these is used, its target puzzle's own file becomes the
group's file. Nothing moves for the target and its link is unchanged. In a tabs hunt the
target has no own file, so these controls are not shown there (the non-goal above).

Every one of these has a dashboard control and a bang command, and both take the same
puzzle locks.

## Edge cases settled

All my calls, from the reviewer's questions.

- **Controls follow the file, never the mode.** After a switch away from `tabs`, a tab still
  in the hunt's spreadsheet can be moved into a group's file, by a deliberate move or by its
  first move-tag in a `groups` hunt, and "a file of its own" applies to it. A group whose
  target is such a tab gets a new file, with the offer to move the target's tab into it
  (rule 1's offer). The moves are hidden only where the hunt has no Drive folder, which is a
  hunt that has always been `tabs`.
- **Forming a group when nobody can be asked.** The file follows the category choice the
  command already makes. Promoting in place joins the file of the group it is promoted in.
  `!extract_target_to_category`, run by a person, is "own thing": a new file, with the offer
  to move the tab. A target made outside any group is its own thing. The bot's automatic
  extract on overflow still moves no sheet.
- **Unsolving after the tab has moved** to the solved spreadsheet brings it back at once, as
  today, with no stub. Whoever unsolves wants to work on it now. Open tabs are sent on.
- **Undoing a move inside the stub's hour** puts the tab back in the old file and cancels its
  deletion, so the original link works again. After the hour a new file is made. The
  "moved" answer is always the puzzle's current place, so there are no chains to follow.
- **"Moves once" is a saved flag on the puzzle**, not read from the file it is in. The
  automatic move sets it, and so does any deliberate move. Removing the last feed tag (rule
  9) clears it, so the puzzle moves again when it is tagged onto the right target. "Give
  this puzzle its own file again" does not clear it: a later move-tag leaves that sheet
  alone.
- **Collecting into a group whose target is solved.** The file is in Solved and stays there,
  as rule 6 says for any group whose target is solved. Solved members are collected too, and
  go green at the end.
- **Subpuzzles in a `group` file follow rule 6a in every mode**, a collected file in a files
  hunt included. The file decides. A files hunt nobody collects in behaves as today.

## Around the sheets

These were left to the agent on 13 December. All are my calls.

- **The extension.** The lookup reply's `sheet_mode` becomes a per-puzzle answer: `files` for
  an `own` file, `tabs` for anything shared. Extension 1.7.0 already picks its fold and
  Close solved rule from that field, so it handles a mixed hunt with no release. The lookup
  itself must match the tab whenever the file is shared; today it finds a puzzle by its file
  first and ignores the tab.
- **The board's "open the group's sheets" button** decides per group, not per hunt.
- **Reconcile** becomes one pass over files instead of two code paths: each file exists, is
  in the right folder and has the right name; each puzzle's tab is present in its file;
  anything overdue in `sheet_moves` is reported. It still never deletes. A tab nobody
  recorded in a group's file is listed as the group's tab (rule 7).
- **Drive sharing.** A hunt's share targets are its folder, if it has one, and its hunt and
  solved spreadsheets where they are not inside that folder.
- **Sheet-edit activity.** Drive reports edits per file. An `own` file marks its puzzle, as
  now. A `group` file's edits are shown against the group, not against each puzzle. How that
  looks on the board gets a mock-up before it is built.
- **Hand-added tabs** in a group's file belong to the group (rule 7), and in a file shared
  by several groups to the group that formed it.
- **Deleting a hunt** deletes every file in `sheet_files` for it.

## Stages

Each lands separately on `staging`, with its own hand-test script in a tracked file.

0. **The solve delay.** `sheet_moves`, the worker, and the delayed move for tabs hunts with a
   solved spreadsheet. Small, and it proves the saved list before anything else leans on it.
1. **`sheet_files`**, with a migration that fills it for every existing hunt. No behaviour
   change.
2. **Mode checks become file questions.** No behaviour change for tabs and files hunts. The
   lookup matches by tab in a shared file, replies carry the per-puzzle `sheet_mode`, the
   board button decides per group.
3. **Move a tab:** the primitive, the stub, the "moved" answer, and the extension sending on
   (an extension release).
4. **The deliberate moves**, in files hunts. Collecting a group works from here.
5. **The `groups` defaults:** 13 December rules 1 to 4, 6, 6a, 8 and the sheet half of 9.
6. **The mode choice:** three-way on every surface that creates a hunt, the mid-hunt switch,
   the user guide.

Stages 1 and 2 are the structure change. They move existing behaviour behind the seam
unchanged, in their own commits, with each existing test mapped one for one: what it
asserted before, it still asserts.

## Constraints

- The next migration is 086. Check for a number collision before merging. CI runs MySQL 8,
  so no MariaDB-only syntax.
- The backfill in stage 1 cannot prove itself by applying. Pre-flight it against a dump of
  test and of live before pushing.
- A push to `staging` deploys and restarts the test bot. Agents cannot push `main`.
- Google Sheets cannot move a tab between spreadsheets. A move is a copy and a delete, so
  the tab's id always changes.
- Stage 2 renames helpers whose names say "files" but will mean "own file"
  (`_files_placement`, `_files_hunt_kw`, `_files_snapshot` and similar). Each rename is
  counted and cleared with the user before it is made, in its own commit.

## Left to the builder

- Column names and types for the two tables, and the names of the seam's functions.
- Whether the worker shares the reminders loop.
- The stub's exact wording and layout.
- Bang command names for the moves.
- How the extension checks the tab is still on the old address before navigating.
- The lock a file-level operation needs when two puzzles in one file change at once; check
  what `hunt_sheet_lock` already covers first.

## Acceptance

1. A tabs hunt and a files hunt running before each stage deploys keep working, and
   `!reconcile` reports no drift on either.
2. In a tabs hunt with a solved spreadsheet, a solved tab stays put for 15 minutes, then
   moves; an unsolve inside that time cancels it; a restart inside that time does not lose it.
3. In a files hunt, collecting Plum's sheets puts every member in one file. Solving a feeder
   there turns its tab green and sends it to the end; the file moves to Solved when Plum
   Meta is solved. An ungrouped puzzle in the same hunt still moves to Solved on its own
   solve.
4. After any non-solve move, the old place shows a stub with a working link for an hour and
   is then gone. A browser tab open on the old address is sent on by the new extension.
5. In a mixed hunt, extension 1.7.0 folds and closes tabs correctly, and the chat panel
   shows the right puzzle for each tab of a shared file.
6. A `groups` hunt follows the 13 December rules, checked against its worked examples.
7. The mode can be changed with puzzles in the hunt, from the dashboard and by command, and
   no sheet moves when it is.
