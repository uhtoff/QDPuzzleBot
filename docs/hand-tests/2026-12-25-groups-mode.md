# Hand-test: a `groups` hunt

**Status: not run. The setup itself has not been run either**, so if a step misbehaves,
suspect the script before the code.

Spec: `docs/superpowers/specs/2026-12-13-group-files-sheet-mode-design.md` (rules 1 to 9)
and `2026-12-24-sheet-engine-design.md` (acceptance 6).
Plan: `docs/superpowers/plans/2026-12-25-sheet-engine-stage-5-groups-defaults.md`.

A hunt in `groups` mode keeps one spreadsheet per group. A group gets its file when it is
formed; a puzzle made in a group is a tab in that file; a puzzle with no group has a file of
its own and moves into its target's file the first time it is moved onto one; it goes back
to a file of its own when its last feed tag is removed or its group is deleted.

Run `2026-12-25-group-files.md` first: this script leans on what that one checks (solving
in a group's file, the "Moved" note, the browser tab being sent on).

## Where

On **test** (puzzbot.com, deployed from `staging`), never live. One person with the Admin
role. Extension 1.8.0 loaded unpacked.

## Setup

1. On the test server, `"stub_minutes": 3` in `config.json`, then
   `systemctl --user restart puzzbot`.
2. `!hunt Groups Test:https://example.com, groups`. Check the hunt has a Drive folder with a
   Solved folder in it, and a Reference spreadsheet (as a files hunt has).

The hunt's default (user, 2026-12-25) is that puzzles with no group **share the Reference
spreadsheet**. Checks 1 to 16 are written for the other setting, a file each, so that "a
file of its own" reads as written: check 0 turns it off. Checks 17 to 21 turn it back on.

## Checks, in order

0. In the hunt's Manage view, Sheets, turn **Puzzles with no group share the Reference
   spreadsheet** off (or `!update_settings shared_unassigned_sheet off` in the hunt's
   channel). The toast says sheets that already exist stay where they are.
1. **An ungrouped puzzle has its own file.** `!p Hall` and `!p Loose` in the hunt's general
   channel. Each gets a file of its own. Open Hall's sheet and keep the tab open.
2. **A group gets its file when it is formed (rule 1, "own thing").** Make a target puzzle
   "Plum Meta" (group **Plum**). On the by-group board Plum's header shows a **Group file**
   link at once, and it is Plum Meta's own sheet (same link).
3. **A puzzle made in a group is a tab there (rule 2).** `!p Kid` in Plum. Kid is a tab in
   Plum's file, after Plum Meta. Its drawer says "In Plum's file".
4. **First move (rule 3).** On the dashboard, Arrange, drag Hall from Unassigned onto Plum
   (or `!move_to_meta` in Hall's channel). Its channel moves into Plum's category, and within
   a few seconds its sheet is a tab in Plum's file: the drawer says "In Plum's file", the old
   file holds only the "Moved" note, and the open browser tab is sent on.
5. **Only the first.** Make a second target "Big Top Meta" (group **Big Top**) and tag Hall
   as feeding Big Top as well. Hall's sheet does not move again.
6. **An add moves nothing.** With Loose, use the dashboard's **Add** (tag without moving) onto
   Plum. Loose's channel and sheet both stay where they are.
7. **Informs moves nothing.** `!p Hint`, then `!informs Plum` in its channel. Its sheet stays
   a file of its own. In its drawer, **Move sheet into a group's file…** still moves it on
   purpose.
8. **A target stays put (rule 4).** Make "Final Meta" and tag Plum Meta as feeding it. Plum
   Meta's tab does not move; Final has a file of its own with only its own tab.
9. **Joining a file (rule 1, "promoted in place").** In Plum, convert Kid to a target
   (`!convert_to_meta` in Kid's channel, choosing to keep it in Plum's category). Kid's group
   has the same Group file link as Plum, and its tooltip names both groups. A puzzle made in
   Kid's group is a tab in that same file.
10. **The offer (rule 1).** In Kid's channel run `!extract_target_to_category`. After the
    category is made the bot asks whether to give it a spreadsheet of its own too. Say no:
    nothing moves. Fold it back (`!consolidate_to Plum`), extract again and say yes: Kid's tab
    is in a new file, its link has changed, and Kid's group's Group file link is the new
    one. The dashboard's **Extract to own category…** dialog offers the same as a tick box.
11. **Undoing a wrong move (rule 9).** `!p Stray`, move it onto Plum (its sheet follows),
    then remove the tag (drawer, or `!remove_from Plum`). Its channel goes back to the
    hunt's general category and its sheet back to a file of its own. Inside the three
    minutes that is the file it left, so its first link works again. Move it onto Big Top:
    it moves again (the "once" starts over).
12. **Deleting a group (rule 8).** Delete Big Top, keeping its puzzles. Big Top Meta goes
    with it. Each kept puzzle that fed only Big Top gets a file of its own and its channel
    goes to general. Big Top's file is gone from the folder once the "Moved" notes' three
    minutes are up (to Drive's bin: see check 27). Hall, which still feeds Plum, stays in
    Plum's file.
12a. **Converting a target back to a puzzle (agreed 2026-12-25).** In a group with a file
    and two feeders, run `!convert_to_puzzle` in the target's channel. The group goes; each
    feeder gets a file of its own, as in check 12; the old target's link is unchanged and
    its drawer says "In a file of its own" once the feeders have left.
12b. **Staying while still tagged (agreed 2026-12-25).** `!p Hint` in Plum, then make it
    inform Plum and also feed another group. Remove the feed tag: Hint's sheet stays in
    Plum's file. Remove the informs tag too: nothing more happens (no feed tag was
    removed). Use **Give it its own file again…** to move it out by hand.
13. **A shared file outlives one group.** Delete Kid's group from check 9 (before the
    extract, or make another joined group for this). Plum's file and its tabs stay.
14. **The Shell Game cluster.** In the Ditto Hunt's shape: make "The Shell Game" (own
    thing), then eight Shell Corporations, each promoted in place inside The Shell Game's
    category. All nine targets and their feeders are tabs of one file; the Group file
    tooltip lists all nine groups; the file moves to Solved only when all nine are solved.
    Make "Shell Run" as its own thing: it has a separate file.
15. `!reconcile` reports no drift at each point.
17. **Sharing the Reference spreadsheet (the default).** Turn the setting from check 0 back
    on. Hall, Loose and every other sheet stay exactly where they are. `!p Waiting` and
    `!p Also` in the general channel: each is a **tab in the Reference spreadsheet**, after
    REFERENCE, Meta Matching and Evidence. Their drawers say "A tab in the hunt's
    spreadsheet".
18. **First move from the Reference spreadsheet.** Move Waiting onto Plum. Its tab is now
    in Plum's file, the Reference spreadsheet shows a "Moved: Waiting" tab for three
    minutes, and an open browser tab on it is sent on.
19. **Back to the Reference spreadsheet.** Remove Waiting's tag. Its sheet is a tab in the
    Reference spreadsheet again (inside the three minutes the "Moved" tab goes at once).
20. **Promoting a tab leaves it where it is.** In Also's channel, `!convert_to_meta`.
    Also's tab is still in the Reference spreadsheet, with the same link, and Also's group
    has no Group file link. `!p Follower` in Also's group is a tab in the Reference
    spreadsheet too. Then `!extract_target_to_category` in Also's channel and accept the
    offer: Also's tab moves into a file of its own, its link changes, and the group has a
    Group file link to it. Follower stays where it is until collected.
22. **Choosing the sheet for a new target.** `!mp Big Top sheet=Plum`: Big Top's target is
    a tab in Plum's spreadsheet, directly after Plum's target at the far left, and Big Top
    has its own Discord category. The Group file tooltip on either group names both. On
    the dashboard, the new-group dialog offers **Its target puzzle's sheet** with "A
    spreadsheet of its own" (chosen) and one entry per group's file; it is not offered
    for the type "Group".
23. **Targets keep left.** In Plum's spreadsheet, convert an ordinary puzzle whose tab is
    among the others to a target (`!convert_to_meta`, keeping it in Plum's category). Its
    tab moves to sit with the other targets at the far left; its link is unchanged.
24. **A plain group's file.** `!g Loose Ends`. The by-group board shows a Group file link
    at once; the spreadsheet has one tab, "Loose Ends". `!p Odd` in Loose Ends is a tab
    after it. Remove Odd from the group: its sheet goes back to the Reference spreadsheet.
    Delete Loose Ends with nothing in it: its spreadsheet goes to Drive's bin (check 27).
25. **A promoted tab in the hunt's spreadsheet goes left.** With two or three ordinary
    tabs after the targets in the Reference spreadsheet, `!convert_to_meta` on the last of
    them: its tab moves along the tab bar to sit just after the other targets' tabs; its
    link is unchanged. The same in a tabs hunt.
26. **A refused move leaves no file behind.** In a files hunt, in a group with no file,
    solve a member that is a tab of nothing but its own file, then
    `!move_sheet_to <group>` in a SUBPUZZLE's channel: refused, and the group still has no
    Group file link.
21. **Solving a tab in the Reference spreadsheet.** `!p Quick`, solve it: its tab goes green
    and to the end of the Reference spreadsheet. A new target made with `!mp` still gets a
    file of its own straight away.
16. **A files hunt is unchanged.** In a files hunt, moving a puzzle onto a target moves its
    channel and not its sheet, and forming a group gives it no Group file link.

## Added 2026-12-25, after the review (none of these has been run; the suite only mocks them)

Do 27 first: it rests on what Google Drive does with a binned file, which no test can show.

27. **A deleted group's spreadsheet goes to the bin, not for good.** Before check 12 (or
    with a new group): type a line in a tab you add by hand to Big Top's file, and keep its
    link. Delete Big Top keeping its puzzles and wait out the notes' three minutes. The file
    is gone from the hunt's Drive folder; its old link STILL opens, with your line in it
    (Drive keeps a binned file for 30 days). `discord.log` has a line
    `trash_file: <id> is in the bin`. Repeat with check 24's empty plain group: the same,
    at once. If the link does not open, say so: the bin is then no use to solvers and the
    rule needs another look.
28. **Several sheets arriving in one file.** In a groups hunt make five ungrouped puzzles,
    one of them with an extra sheet (`!add_sheet`), then move all five onto Plum as fast as
    you can (drag them one after another in Arrange). Watch Plum's file: the tabs arrive
    one puzzle at a time, each puzzle's tabs side by side, all before the solved ones. No
    tab of one puzzle sits inside another's.
29. **A note in a file on its way out sends nobody anywhere.** With Puzzle Chat 1.8, during
    check 12's three minutes, open one of the "Moved" notes in Big Top's old file in a
    browser tab and leave it. The tab stays where it is (it used to be sent to the sheet of
    whichever puzzle had left last). A browser tab still open on a puzzle's OLD tab address
    there is sent to that puzzle's new sheet, as before.
30. **Deleting a group while its sheets are being collected.** Start Collect on a group of
    six or more from the dashboard and delete the group (keeping its puzzles) while it
    runs. The summary in the hunt's general channel lists the rest as not moved ("That
    group has gone."), and no sheet is in a file that then disappears.

