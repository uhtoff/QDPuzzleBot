# Registering a hand-added tab: design

2026-12-27. Asked for and approved by the user the same day ("yes include The hunt, go ahead
and build it"). Allowed during the pre-MIT freeze as the user's own request.

## How this works in real life

- Solvers add tabs to a spreadsheet by hand. In a puzzle's OWN file the bot lists such a tab under
  the puzzle within about five minutes. In a shared spreadsheet (the hunt's, the solved one, a
  group's file) it cannot know whose tab it is, so it lists nothing (13 December rule 7).
- Someone who knows whose tab it is should be able to say so, in Discord or on the dashboard.
- The cost of a wrong match is a wrongly named tab in the wrong list. It must be easy to undo. The
  cost that matters is losing what someone typed: nothing here may do that.

## What it does

- `!register_sheet Grid copy` in a puzzle's channel makes that tab one of the puzzle's sheets and
  renames it `Grid copy (Puzzle Name)`. Anywhere else in the hunt it becomes a hunt working sheet and
  keeps its name. With no name, or one that fits no tab or several, it offers the tabs as buttons.
  Anyone can use it, like `!add_sheet`.
- Manage has **Unregistered tabs** (organisers): **Find tabs**, then one row per tab with a link,
  which file it is in, and a puzzle chooser. A puzzle whose name is in the tab's name is filled in
  already. The hunt is a choice too. **Register** does every chosen row, one after another.
- From then on it is like any tab a solver made (`solver_tab`): listed in the drawer and the pin,
  green when solved, moved with its puzzle; the bot never writes its cells.
- Solved puzzles can have tabs registered as well.

## Rules

1. **A tab ends up in its puzzle's spreadsheet.** A solve writes to the puzzle's tab and all its
   extra sheets in one request to one spreadsheet, so a sheet elsewhere would make solving fail.
   In the right spreadsheet already: renamed where it is, link unchanged. In another one: copied
   beside the puzzle's tab, the row saved, then the original deleted. **Its link changes**, and the
   reply, the announcement and the dashboard say so. A hunt working sheet goes to the hunt's main
   spreadsheet in the same way. (A copy's formulas that name OTHER tabs of the old spreadsheet
   break, as in every move between spreadsheets.)
2. **Nothing typed is lost.** The tab's contents are fingerprinted before and after the copy. If
   they differ, the copy is removed and the request refused: try again in a moment.
3. **What counts as unregistered** is worked out per spreadsheet, because tab ids are only unique
   within one: not any puzzle's tab, extra sheet, hunt working sheet, bot tab, "Moved" note, group
   notes tab, hidden tab or template title. Unreadable records list nothing. Reconcile's orphan
   scan uses the same lists.
4. **A name is not repeated.** A trailing "(Puzzle)" naming any puzzle of the hunt is replaced, so
   putting a wrong match right leaves one name, not two.
5. **Undo** is unlinking, and it is separate from deleting (user, 2026-12-27, replacing "the bin
   only unlists a registered tab"). Every listed sheet, whoever made its tab, a puzzle's or
   the hunt's, has both for organisers: **unlink** (`!unlink_sheet`) takes it off the list, the tab
   stays and Find tabs offers it again; the **bin** (`!remove_sheet`) deletes the tab. The bin asks
   first on the dashboard. That includes a tab listed only because it is in the
   puzzle's own file, which had no buttons under the 2026-12-09 ruling (reversed by the user on
   2026-12-27). Only the matching tab has neither. Deleting a PUZZLE is unchanged: tabs
   people made stay. For that reason the search also reads a puzzle's own file when a
   tab was once taken off its list.
6. **Renaming the puzzle renames the tab**, as for sheets the bot made. A registered tab is told
   from one a solver made in the puzzle's own file by its stored title differing from its name.
7. Spreadsheets are read only when someone asks. No background work, no migration.
8. **Locks**: `register_lock(hunt)` first, then the puzzle's lock (or the hunt's sheet lock), so the
   same tab cannot be given to two puzzles. Both edges go through `bot/core/sheet_ops.py`.

## Approaches considered

- *Refuse a tab in another spreadsheet.* Simplest, but the likely case in a groups hunt is exactly
  a stray tab left in the hunt's spreadsheet after its puzzle moved out.
- *Let a sheet live in a different spreadsheet from its puzzle.* Every solve, unsolve and move would
  need to handle it. Too much to change just before MIT.
- **Bring the tab to its puzzle** (chosen): the same copy every other sheet move uses.
