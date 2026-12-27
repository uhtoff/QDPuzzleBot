# Hand test: everything outstanding on 27 December 2026

**Status, 2026-12-27 (user, on test): ND, MV, LP, MM and FX all pass.** MM4 and MM6 failed at first (an old tab's
grey rule was not updated; fixed in d60680db) and pass as MM11. **Part HP is still to run**: it needs a second
account. The user chose to ship to live first and run it later.

This one script replaces the open parts of these four, which stay as background:
`2026-12-26-helping-page.md`, `2026-12-27-edit-during-move.md`, `2026-12-27-matching-groups.md`,
`2026-12-27-solved-meta-low-priority.md`. It also covers four small fixes that had no script. Every earlier
script is finished. The setup of Part HP has not been run, so if a step there misbehaves, suspect the script first.

All on **test** (puzzbot.com), never live. `{do}` lines are steps with nothing to judge. Part ND
makes the hunt "HT Fixes", which MV, LP and FX use, in that order. Part MM uses the one old hunt you kept. Part HP
makes its own hunt. MM and HP can be done at any time.

If time is short, do **ND**, **MV**, **LP** and **HP1 to HP3** first: they rest on real Google Sheets and Discord, which the
automated tests only imitate.

The tick-list page is built from this file and saves ticks by id (ND1, MV2 …): keep the ids when editing.

**You need:** your root account. For Part HP, a server with two roles, Right and Wrong, each held by somebody other
than you (a second account will do).

## Part ND: Setup and new defaults

- [ ] **ND1** {do} Reload every open dashboard tab.
- [ ] **ND2** Dashboard, **New hunt**, Advanced: **Spreadsheets** already says "One spreadsheet per group". Make the hunt "HT Fixes" with it.
- [ ] **ND3** In HT Fixes, **New group**: **Type** already says Metapuzzle. Make "Plum".
- [ ] **ND4** {do} In HT Fixes's main channel, one at a time (say yes when the bot shows a list back): `!mp Olive` then `!cs Finale` then `!g Round 3` then `!p Twin A, Twin B, Five, Loose`
- [ ] **ND5** {do} In Plum's channel: `!p Late Edit, One, Two, Three`
- [ ] **ND6** {do} In Late Edit's channel, one at a time: `!add_sheet Extra One` then `!add_sheet Extra Two` then `!add_sheet Extra Three` then `!add_sheet Extra Four`
- [ ] **ND7** {do} Set the priorities: `!priority high` in the channels of One, Two, Three and Five. In Two's channel also `!feeds Olive`. In Three's channel also `!answers 3`. In Loose's channel `!solve LOOSE`

## Part MV: Typing in a sheet while it moves (HT Fixes)

Written for a **tabs** hunt switched to groups, which is how the user ran it. Round 3 must have no file yet, or
MV4 proves nothing: a plain group made in a groups hunt gets its file at once.

- [ ] **MV1** {do} If the hunt is a tabs hunt: Manage, Sheets, **New sheets**, "One spreadsheet per group". Then `!mp Quince` in the main channel and `!feeds Quince` in Late Edit's channel. If Late Edit's drawer already says "In Quince's file", do MV2 before MV3. Open its sheet in a second window beside the dashboard.
- [ ] **MV2** Type "before" in an empty cell and wait for Google to save it. In Late Edit's drawer press **Give it its own file again…**, confirm, and touch nothing. When the toast says it is done, the new file has "before" in Late Edit's tab, all four extra sheets, and no new tab named "… (edited during move)". Quince's file has a "Moved: Late Edit" note and none of the old tabs.
- [ ] **MV3** Open the new sheet. Press **Move sheet into a group's file…**, pick Quince and confirm. About two seconds later, while it is still moving, type "late" in an empty cell of the tab you have open. When it is done, Quince's file has "Late Edit (edited during move)" right after Late Edit's own tab, with "late" in it, and the extra sheets are not doubled. If there is no such tab, look in Late Edit's own tab: if "late" is there you typed before the copy was taken, so repeat MV2 and MV3, typing later. If "late" is in neither, that is a failure, unless you typed in the last second.
- [ ] **MV4** Two moves at once. In Arrange drag Twin A and Twin B onto Round 3, one straight after the other. Both drawers then say the same group file, and the hunt's Drive folder has only one spreadsheet for Round 3.

## Part LP: Feeders of a solved meta go to low priority (HT Fixes)

- [ ] **LP1** {do} Open the dashboard on All puzzles and check that One, Two, Three and Five show High.
- [ ] **LP2** `!solve PLUM` in the channel of Plum's own puzzle. Within a few seconds, without a reload, One shows Low, and its pinned message in Discord says Low. Two and Three still show High. (Late Edit goes to Low as well.)
- [ ] **LP3** `!solve OLIVE` in the channel of Olive's own puzzle: Two goes to Low.
- [ ] **LP4** Set One back to High, then `!change_solution DAMSON` in the channel of Plum's own puzzle: One stays High.
- [ ] **LP5** `!p Four` in Plum's channel: it starts at Low.
- [ ] **LP6** Drag Five, which has no group and is High, into Plum: it goes to Low.

## Part MM: Meta Matching

This part uses the **old hunt** you kept, because its Meta Matching tab was made before the change. **Don't press
Reconcile or run `!rebuild_matching` in it before MM3:** that adds the tick box. The checks go by how much a number
changes, so whatever else is in the hunt doesn't matter.

- [ ] **MM1** {do} In the old hunt's main channel, one at a time: `!mp MM Meta` then `!g MM Round` then `!p MM Loose`. In MM Round's channel `!p MM Puzzle`. Then `!solve MARS` in MM Meta's own channel, `!solve LOOSE` in MM Loose's and `!solve APPLE` in MM Puzzle's. Open the hunt's Meta Matching tab in Google Sheets.
- [ ] **MM2** Wait for the tab to refresh. Under "Assigned to", MM Meta reads **Meta answer**, MM Puzzle reads **MM Round** and MM Loose is blank. There is no tick box in row 3 yet. (If there is one, the tab has already been brought up to date: skip this and MM3.)
- [ ] **MM3** Run `!rebuild_matching` in the hunt's main channel. Row 3 now has **Count meta answers:** in D and a ticked box in E. Rows that say Meta answer are not grey; MM Puzzle's row is.
- [ ] **MM4** Untick the box: "Unassigned" drops by the number of rows that say Meta answer, and those rows go grey.
- [ ] **MM5** Filter "Assigned to" by condition **Is empty**: MM Loose is listed, no meta is, and G1 shows no warning. Tick the box: still no warning. With the filter on, take MM Puzzle out of MM Round: G1 warns that 1 unassigned row is hidden. Clear the filter.
- [ ] **MM6** Untick the box and run `!rebuild_matching`: the box is still unticked, and ticking and unticking still turn the Meta answer rows grey and back.
- [ ] **MM7** {do} Clear any filter and put MM Puzzle back in MM Round (drag it there in Arrange).
- [ ] **MM8** On the dashboard open **Matching**: MM Round is under "Groups with no meta". Tap MM Loose, then MM Round: MM Loose leaves the list and Unassigned drops by one. Undo brings it back.
- [ ] **MM9** Set **Show** to **Other puzzles**: the Unassigned number leaves out the metas.
- [ ] **MM10** In the board's **By group** view MM Puzzle is under MM Round and not under Unassigned Feeders.
- [ ] **MM11** Re-check of MM4 and MM6, which failed on 27 December: the old tab's grey rule was never updated. Once the fix is on test, run `!rebuild_matching` in the old hunt's main channel. With the box ticked the Meta answer rows are not grey; untick it and they go grey; tick it again and they come back.

## Part HP: Helping page and Change role

Already passed, so not here: Nonsense role refused, page reload, delete, and re-picking a role repairing
`#general`. The archive and unarchive buttons passed too; only their bot-channel messages are left (HP6).

- [ ] **HP1** {do} On a test server with two roles, **Right** and **Wrong**, each held by somebody else, run in the bot channel: `!hunt HelpTest:https://example.com, Wrong` (say yes to using the existing role). If you now have **Wrong**, take it off yourself. Then in the hunt's channel `!mp Group One` and in that group's channel `!p Puzzle One`
- [ ] **HP2** Menu, **Helping**, HelpTest, **Change role**, **Right**. In Discord every category of the hunt, and every channel in them (`#general` too), shows **Right** and not **Wrong** in its permissions.
- [ ] **HP3** The server's bot channel has one line saying you changed the role, and it pings nobody. If it could not be posted, the page showed a yellow message saying so. (This failed before; the fix is what is being tested.)
- [ ] **HP4** You are still not in **Right**, and HelpTest is still not on your front page.
- [ ] **HP5** Someone in **Right** sees the hunt and can open its spreadsheet. Someone only in **Wrong** can't see the channels.
- [ ] **HP6** **Archive** HelpTest from Helping: the bot channel gets a line. While it is archived, press **Change role**: a yellow message says to unarchive it first, and no dialog opens. **Unarchive** it: the bot channel gets a line.
- [ ] **HP7** {do} Join **Right** yourself, so that you are in the team.
- [ ] **HP8** In HelpTest's Manage, **Team role**, **Change role** back to **Wrong**: you are added to **Wrong**.
- [ ] **HP9** {do} Delete HelpTest from Helping.
- [ ] **HP10** On a team server that has a hunt, in **Change role** (Helping or Manage), `mod` is not in the list. `!set_hunt_role <hunt name>, mod` in its bot channel is refused, saying Join would make everyone an admin. If you have no team server left, skip this: it is not worth making one for, and the automated tests cover the refusal.

## Part FX: Small dashboard changes

- [ ] **FX1** In HT Fixes log a clue in Evidence and press **Assign target…**: Finale (the capstone) is first, then Plum and Olive, then the ordinary puzzles.
- [ ] **FX2** Add any two or three pictures to a puzzle in HT Fixes, press **New jigsaw** beside them, **Select all**, **Create**. In mark-up choose **Move**, select a piece and turn it upside down with its rotate handle. The **Lock** bar does not cover the handle, and you can turn the piece back. Then pan so that an upright piece is at the bottom of the view and select it: still not covered. Try it on a phone too if one is handy.
- [ ] **FX3** Once it is on test, reload the dashboard and open a hunt: **All puzzles** is the leftmost tab and the one it opens on. Switch to **By group**, leave the hunt and open it again: it opens on By group. A different hunt still opens on All puzzles. Look at All puzzles on a phone too, since that is what phones now open on.

## Can't be tested by hand

These need Discord, Google or the database to fail at one exact moment, or a restart in it, so they rest on the
automated tests: a sheet delete whose reply is lost, a clean-up job that can't be saved, a role change Discord
refuses partway, and reconcile after a file move that Drive refused.
