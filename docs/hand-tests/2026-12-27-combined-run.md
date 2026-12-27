# Hand test: everything outstanding on 27 December 2026

**Status: not run.** This one script replaces the open parts of these four, which stay as background:
`2026-12-26-helping-page.md`, `2026-12-27-edit-during-move.md`, `2026-12-27-matching-groups.md`,
`2026-12-27-solved-meta-low-priority.md`. It also covers four small fixes that had no script. Every earlier
script is finished. The setup here has not been run, so if a step misbehaves, suspect the script first.

All on **test** (puzzbot.com), never live. `{do}` lines are steps with nothing to judge. Parts are independent
except that MV, LP and MM share one hunt, made in ND.

If time is short, do **MV**, **LP** and **HP3** first: they rest on real Google Sheets and Discord, which the
automated tests only imitate.

The tick-list page is built from this file and saves ticks by id (ND1, MV2 …): keep the ids when editing.

**You need:** your root account; for Part HP, a server with two spare roles and a second person or account; for
HP10, a team server with a `mod` role.

## Part ND: Setup and new defaults

- [ ] **ND1** {do} Reload every open dashboard tab.
- [ ] **ND2** Dashboard, **New hunt**, Advanced: **Spreadsheets** already says "One spreadsheet per group". Make the hunt "HT Fixes" with it.
- [ ] **ND3** In HT Fixes, **New group**: **Type** already says Metapuzzle. Make "Plum", then "Olive".

## Part MV: Typing in a sheet while it moves (HT Fixes)

- [ ] **MV1** {do} In Plum make a puzzle "Late Edit" and add four extra sheets to it (`!add_sheet Extra One`, and so on, in its channel), so a move takes several seconds. Open its sheet in Google Sheets in a second window beside the dashboard.
- [ ] **MV2** Type "before" in an empty cell and wait for Google to save it. In Late Edit's drawer press **Give it its own file again…**, confirm, and touch nothing. When the toast says it is done, the new file has "before" in Late Edit's tab, all four extra sheets, and no tab named "… (edited during move)". Plum's file has a "Moved: Late Edit" note and none of the old tabs.
- [ ] **MV3** Open the new sheet. Press **Move sheet into a group's file…**, pick Plum and confirm. About two seconds later, while it is still moving, type "late" in an empty cell of the tab you have open. When it is done, Plum's file has "Late Edit (edited during move)" right after Late Edit's own tab, with "late" in it, and the extra sheets are not doubled. If there is no such tab, look in Late Edit's own tab: if "late" is there you typed before the copy was taken, so repeat MV2 and MV3, typing later. If "late" is in neither, that is a failure, unless you typed in the last second.
- [ ] **MV4** Two moves at once. Make a plain group "Round 3" (**New group**, type Group) and two ungrouped puzzles, "Twin A" and "Twin B". In Arrange drag both onto Round 3, one straight after the other. Both drawers then say the same group file, and the hunt's Drive folder has only one spreadsheet for Round 3.

## Part LP: Feeders of a solved meta go to low priority (HT Fixes)

- [ ] **LP1** {do} In Plum make One, Two and Three and set all three to High. Tag Two into Olive as well (`!feeds Olive` in Two's channel). In Three's channel: `!answers 3`. Keep the dashboard open on All puzzles.
- [ ] **LP2** Solve Plum's meta. Within a few seconds, without a reload, One shows Low, and its pinned message in Discord says Low. Two and Three still show High.
- [ ] **LP3** Solve Olive's meta: Two goes to Low.
- [ ] **LP4** Set One back to High, then change the answer of Plum's meta: One stays High.
- [ ] **LP5** Make a new puzzle "Four" in Plum: it starts at Low.
- [ ] **LP6** Make "Five" with no group, set it to High, and drag it into Plum: it goes to Low.

## Part MM: Meta Matching

MM2 to MM6 need a hunt whose Meta Matching tab was made **before** today's change, such as HT Groups from the
last run; if none is left, use HT Fixes and skip MM2. Other unassigned puzzles don't matter: the checks go by how
much a number changes.

- [ ] **MM1** {do} In that hunt have: a meta "Fire" with a feeder; a solved puzzle "Loose" in no group; at least one solved meta that is assigned nowhere and not marked as feeding nothing; and a plain group "Round 3" with a solved puzzle "Puzzle A" in it (in HT Fixes, Round 3 is there from MV4).
- [ ] **MM2** Wait for the Meta Matching tab to refresh. Under "Assigned to", the solved meta reads **Meta answer**, Puzzle A reads **Round 3** and Loose is blank. There is no tick box yet.
- [ ] **MM3** Press **Reconcile** in Manage and apply it (or `!rebuild_matching`). Row 3 now has **Count meta answers:** in D and a ticked box in E. Rows that say Meta answer are not grey; Puzzle A's row is.
- [ ] **MM4** Untick the box: "Unassigned" drops by the number of rows that say Meta answer, and those rows go grey.
- [ ] **MM5** Filter "Assigned to" by condition **Is empty**: Loose is listed, no meta is, and G1 shows no warning. Tick the box: still no warning. With the filter on, take Puzzle A out of Round 3: G1 warns that 1 unassigned row is hidden. Clear the filter.
- [ ] **MM6** Untick the box and run `!rebuild_matching`: the box is still unticked, and ticking and unticking still turn the Meta answer rows grey and back.
- [ ] **MM7** {do} Put Puzzle A back in Round 3.
- [ ] **MM8** On the dashboard open **Matching**: Round 3 is under "Groups with no meta". Tap Loose, then Round 3: Loose leaves the list and Unassigned drops by one. Undo brings it back.
- [ ] **MM9** Set **Show** to **Other puzzles**: the Unassigned number leaves out the metas.
- [ ] **MM10** In the board's **By group** view Puzzle A is under Round 3 and not under Unassigned Feeders.

## Part HP: Helping page and Change role

Already passed, so not here: Nonsense role refused, page reload, delete, and re-picking a role repairing
`#general`. The archive and unarchive buttons passed too; only their bot-channel messages are left (HP6).

- [ ] **HP1** {do} On a test server with two roles, **Right** and **Wrong**, each with a member and you in neither, make a hunt HelpTest: `!hunt HelpTest:https://example.com, Wrong`. If that adds you to Wrong, take yourself out again, leaving someone else in it. Add one group and one puzzle.
- [ ] **HP2** Menu, **Helping**, HelpTest, **Change role**, **Right**. In Discord every category of the hunt, and every channel in them (`#general` too), shows **Right** and not **Wrong** in its permissions.
- [ ] **HP3** The server's bot channel has one line saying you changed the role, and it pings nobody. If it could not be posted, the page showed a yellow message saying so. (This failed before; the fix is what is being tested.)
- [ ] **HP4** You are still not in **Right**, and HelpTest is still not on your front page.
- [ ] **HP5** Someone in **Right** sees the hunt and can open its spreadsheet. Someone only in **Wrong** can't see the channels.
- [ ] **HP6** **Archive** HelpTest from Helping: the bot channel gets a line. While it is archived, press **Change role**: a yellow message says to unarchive it first, and no dialog opens. **Unarchive** it: the bot channel gets a line.
- [ ] **HP7** {do} Join **Right** yourself, so that you are in the team.
- [ ] **HP8** In HelpTest's Manage, **Team role**, **Change role** back to **Wrong**: you are added to **Wrong**.
- [ ] **HP9** {do} Delete HelpTest from Helping.
- [ ] **HP10** On a team server, in **Change role** (Helping or Manage), `mod` is not in the list. `!set_hunt_role <hunt name>, mod` is refused, saying Join would make everyone an admin.

## Part FX: Two small dashboard fixes

- [ ] **FX1** In a hunt with a capstone (or run `!convert_to_capstone` in the channel of Fire), log a clue in Evidence and press **Assign target…**: capstones are first, then the other target puzzles, then feeders.
- [ ] **FX2** Open any jigsaw board in mark-up, choose **Move**, select a piece and turn it upside down with its rotate handle. The **Lock** bar does not cover the handle, and you can turn the piece back. Then pan so that an upright piece is at the bottom of the view and select it: still not covered. Try it on a phone too if one is handy.

## Can't be tested by hand

These need Discord, Google or the database to fail at one exact moment, or a restart in it, so they rest on the
automated tests: a sheet delete whose reply is lost, a clean-up job that can't be saved, a role change Discord
refuses partway, and reconcile after a file move that Drive refused.
