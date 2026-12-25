# Hand-test: a group's file

**Status: not run. The setup itself has not been run either**, so if a step misbehaves,
suspect the script before the code.

Spec: `docs/superpowers/specs/2026-12-24-sheet-engine-design.md` ("The deliberate moves",
acceptance 3). Plan: `docs/superpowers/plans/2026-12-25-sheet-engine-stage-4-deliberate-moves.md`.

In a files hunt, a group's puzzles can now be collected into one spreadsheet, a single
puzzle's sheet moved into it, and a puzzle given its own file again. Each has a dashboard
control and a command. This script uses a 3-minute "Moved" note, not an hour.

The old move command `!move_sheet_test` has gone: the script
`2026-12-24-move-a-tab.md` now reads `!own_file` for `!move_sheet_test own`, and its
`hunt` half has no command (a tab cannot be sent into the hunt's spreadsheet by hand).

## Where

On **test** (puzzbot.com, deployed from `staging`), never live. Migrations 089 and 090
must have been applied there (the deploy does it). One person with the Organiser role
and one without. Extension 1.8.0 loaded unpacked in one browser.

## Setup

1. On the test server, add `"stub_minutes": 3` to the top level of `config.json`, then
   restart: `systemctl --user restart puzzbot`.
2. Create a hunt "Group Files" in **files** mode.
3. Make a target puzzle "Plum Meta" (group **Plum**). In Plum make `!p Hall`, `!p Kid`,
   `!p Done`, `!p Late`. Each gets a file of its own.
4. In Hall's channel: `!add_sheet Notes`, and add two minis, "Left" and "Right".
5. Solve **Done** (`!solve DONE`). Its file moves to the Solved folder.
6. Make `!p Loose` outside any group.
7. Make a second target puzzle "Big Top Meta" (group **Big Top**) with one puzzle "Clown".
8. Open Hall's and Kid's sheets in the browser with the extension. Keep them open.

## Checks, in order

Do 1 to 6 first: they rest on Google Sheets, Drive and the browser, which the automated
tests only mock.

1. **The drawer line.** On the dashboard open Hall's drawer. Under Sheets it says "In a
   file of its own", with a button **Move sheet into a group's file…**. Done's drawer
   (solved) has the line and no button. Loose's drawer (no group) has the line and no
   button. Someone without the Organiser role sees the line and no button anywhere.
2. **Move one sheet.** In Hall's drawer press the button, then **Move sheet**. The dialog
   closes at once and a toast follows. When it finishes: the toast says Plum's own file is
   now the group's file; Hall's line reads "In Plum's file"; Plum Meta's link is
   unchanged and its spreadsheet now holds, in order, Plum Meta, Hall, Hall's Notes, Left,
   Right. Hall's link is new. The by-group board shows a green **Group file** link in
   Plum's header.
3. **The old place.** Hall's old file holds one tab, "Moved", with a working link. The
   browser tab that was open on it has been sent on to the new tab. After three minutes
   the old file is gone from the hunt folder.
4. **Collect.** In Arrange, Plum's `⋮` menu, **Collect this group's sheets…**. The dialog
   says **3 links will change** and names Kid, Done and Late. Confirm. The dialog closes;
   the board updates as each sheet lands; the hunt's general channel gets a summary
   ("Collected 3 sheets into **Plum**'s file"). In the file, Kid and Late are before
   Done; Done's tab is green and last. The open browser tab on Kid has been sent on.
5. **Solving in the file.** Solve Kid. Its tab goes green and to the end; the file stays
   in the hunt folder. Solve Left (a subpuzzle): its tab goes green and does **not**
   move. Solve Hall: Hall, Notes, Left and Right all go to the end, together.
6. **The file follows its target.** Solve Late, then Plum Meta. The file moves to the
   Solved folder; every link still works. Unsolve Plum Meta: the file comes back to the
   hunt folder and Plum Meta's tab is before the solved ones. Solve **Loose**: its own
   file moves to the Solved folder on its own solve, as before.
7. **A new puzzle.** `!p Newcomer` in Plum. It is a tab in Plum's file (before the solved
   tabs), not a file of its own. `!p Stray` outside any group still gets its own file.
8. **Own file again.** Unsolve Hall, then in Hall's drawer **Give it its own file
   again…**. Hall and its block are in a new file; Plum's file shows a "Moved: Hall" tab
   for three minutes. Hall's line reads "In a file of its own" and the button offers the
   move again. Plum Meta's drawer has neither button.
9. **Undo inside the note's time.** Press **Move sheet into a group's file…** on Hall
   again within the three minutes: the "Moved: Hall" tab in Plum's file goes at once.
10. **Commands.** In Clown's channel `!move_sheet_to Big Top`: the reply gives the new
    link and says Big Top's target's file is now the group's file. `!own_file` puts it
    back. In Big Top's category, `!collect_sheets` asks first with the number of links.
    A non-organiser is refused all three.
11. **Rename and delete.** Rename Kid (`!rename_puzzle Goat`): its tab is renamed, the
    file's name is unchanged. Delete Late: only its tab goes; the file and the other
    tabs stay.
12. **Fold.** Give Big Top its own category if it has none, then fold it into Plum
    (Arrange, Big Top's `⋮`, **Fold into another category…**, pick Plum). The dialog
    says Plum has a spreadsheet of its own and how many of Big Top's sheets become tabs
    in it (Clown, in a file of its own), and offers a tick box for the one already in
    another file (Big Top Meta, in Big Top's own group file after check 10). Tick it and
    confirm. Clown and Big Top Meta are tabs in Plum's file; the general channel gets the
    summary. The Group file tooltip on either group names both: "Plum and Big Top's
    file". Big Top's old file stays in Drive holding only its "Moved" note (`!reconcile`
    lists it as a stray file): that is expected.
13. **Two groups, one file.** With Plum Meta solved and Big Top Meta unsolved, the file is
    in the hunt folder. Solve Big Top Meta: now it moves to Solved.
14. **Edits.** Type in any tab of Plum's file and wait up to ten minutes. The by-group
    board shows "edited … ago" beside Plum's Group file link, and no puzzle's activity
    bar gains a sheet edit from it.
15. `!reconcile` at any point reports no drift, and `!reconcile apply` renames and moves
    nothing in Plum's file.
16. **A tabs hunt is unchanged.** In a tabs hunt the drawer line reads "A tab in the
    hunt's spreadsheet" with no button, and a group's `⋮` menu has no Sheets section.
