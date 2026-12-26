# Hand-test: one combined run (sheet engine, mode choice, board design)

**RUN FINISHED 2026-12-26 on test (staging d5776112).** Everything passed or was fixed and
re-checked, with nothing outstanding. All thirteen re-checks passed, including the browser tab following
(R9, R10) and the fold after the one-parent-per-request fix (R12, reported by the user, not
ticked). The Shell Game (D37 to D39) was not run at full size: the user ran its one untested
corner in HT Groups instead (promoted-in-place groups sharing a file; the file moved to
Solved only after the last target was solved) and it worked.

**Parts F, G, H and J ticked 2026-12-26:** all passed (F17 on a second try, once the tester knew the
dashboard follows the system's dark setting: "all legible"). Part J's eight lines were ticked together: the
user had run those jigsaw checks before this run (said 2026-12-26), so they count as passed.

**Parts D and E run 2026-12-25/26:** D7 was a script error (corrected below); D8 passes (the user re-ran it 2026-12-26: with `!informs` neither the channel nor the sheet
moved; the first try had used a feed tag); D12, D13 and D25 fixed (R11, R12, R13;
`d5776112`); D37 to D39 (the Shell Game) skipped.

**Status: Parts 0, A, B and C run on test on 2026-12-25** (B6, B7, B11, B14, B15, B22, C11,
C31 and C36 failed; see Part R for what was fixed and what to re-run; B9 was not ticked, and
B10 passing implies it). **Parts D to Z and Part R have not been run**, and their order and
setup have not been run either, so if a step there misbehaves, suspect this script first.

This folds six scripts into one pass with one config change, one extension load and five
hunts. The originals stay as the reference for what each check is for:

- `2026-12-24-solve-delay.md` (Part B)
- `2026-12-24-move-a-tab.md` (Parts B and C; its `!move_sheet_test` checks are done here
  through a group's file)
- `2026-12-25-group-files.md` (Part C)
- `2026-12-25-groups-mode.md` (Part D)
- `2026-12-25-mode-choice.md` (Parts A, B, C, E)
- `2026-12-24-board-design.md` (Parts F and G)
- `2026-12-20-jigsaw-boards.md`, its checks never run on the real server (Part J, optional:
  that work is already live)

Everything is on **test** (puzzbot.com, from `staging`), never live. Lines marked `{do}` are
steps with nothing to judge; the rest are checks. Parts B, C and D have waits of two or three
minutes: Part F needs no setup from the others and fits in those waits.

The tick-list page reads this file's ids (A1, B3 …). Keep the ids when editing.

## Part 0: Before you start

- [ ] **0.1** {do} On the test server add `"stub_minutes": 3` and `"solve_move_delay_minutes": 2` to the top level of `config.json`, then `systemctl --user restart puzzbot`.
- [ ] **0.2** {do} Load extension 1.8.0 unpacked from staging's `extension/` folder over the usual test folder, then reload any open dashboard tabs.
- [ ] **0.3** {do} Have a second account without the Organiser role to hand (Part H), and a phone (Part G).

## Part A: Making the hunts

- [ ] **A1** Dashboard, New hunt, Advanced: **Spreadsheets** offers "One spreadsheet per puzzle" (chosen), "One spreadsheet per group" and "Tabs in one spreadsheet", with a line under it describing the one chosen. "Move solved feeders to their own sheet" appears only with tabs.
- [ ] **A2** Make "HT Tabs" as tabs with the solved sheet ticked: it has no Drive folder.
- [ ] **A3** Make "HT Files" as one spreadsheet per puzzle: it has a Drive folder.
- [ ] **A4** Make "HT Groups" as one spreadsheet per group: it has a Drive folder with a Solved folder in it, and a Reference spreadsheet.
- [ ] **A5** `!hunt HT Cmd:https://example.com, groups` makes a groups hunt, and `!sheet_mode` in its channel says **groups**.

## Part B: HT Tabs (the solve delay, a tab that follows, tabs to files)

- [ ] **B1** {do} In HT Tabs: `!p Kid, Plain, Third, Early, Plots`. In Plots's channel add minis "Plot A" and "Plot B". Make a target puzzle "Delay Meta" and tag Kid as feeding it.
- [ ] **B2** {do} Open Kid's sheet from its dashboard drawer in the browser with the extension. Keep that tab open.
- [ ] **B3** `!solve ANSWER` in Kid's channel. Straight away:
  - Kid's tab is green and is the last tab of the main spreadsheet
  - the open browser tab still shows Kid's sheet
  - the drawer's sheet link opens that same tab
  - Delay Meta's table shows Kid's answer, and Kid's name there opens that same tab
- [ ] **B4** {do} Inside the same minute: `!solve X` in Plots's channel; `!solve X` then `!unsolve` in Third's channel.
- [ ] **B5** Two to three minutes after B3: Kid's tab is in the solved spreadsheet and gone from the main one. The drawer link, the pinned message in Kid's channel and Kid's name in Delay Meta's table all open the new tab.
- [ ] **B6** The browser tab left open on Kid went to the new tab by itself.
- [ ] **B7** Plots, Plot A and Plot B stayed side by side in the main spreadsheet for two minutes, then all three went to the solved spreadsheet together.
- [ ] **B8** `!solve X` in Plain's channel, then restart the bot inside a minute (`systemctl --user restart puzzbot`). Plain's tab still moves, about two minutes after the solve.
- [ ] **B9** Third (unsolved in B4) lost its green and is still in the main spreadsheet, five minutes on.
- [ ] **B10** `!solve X` in Third's channel again: it moves two minutes after this second solve.
- [ ] **B11** `!unsolve` in Kid's channel: Kid's tab comes back to the main spreadsheet at once, and the open browser tab follows it back.
- [ ] **B12** On the dashboard make "Fourth" and solve it from its drawer: green and last at once, in the solved spreadsheet two minutes later.
- [ ] **B13** Any drawer's Sheets line reads "A tab in the hunt's spreadsheet" with no button, and a group's `⋮` menu in Arrange has no Sheets section.
- [ ] **B14** `!p Riser`, then `!convert_to_meta` in Riser's channel: its tab moves along the tab bar to sit just after the other targets' tabs, and its link is unchanged.
- [ ] **B15** `!reconcile` in the hunt channel reports no drift.
- [ ] **B16** {do} Note Early's sheet link. In Manage, Sheets, **New sheets**, pick "One spreadsheet per puzzle".
- [ ] **B17** The toast says sheets that already exist stay where they are. Early's link is unchanged and still opens its tab.
- [ ] **B18** The hunt now has a Drive folder (the dashboard shows the link) with a Solved folder; the hunt's spreadsheet and its solved spreadsheet are inside it, **not renamed**.
- [ ] **B19** `!p Late` gets a file of its own in the folder.
- [ ] **B20** Solve Early: its tab goes green and moves to the solved spreadsheet two minutes later. Solve Late: its file moves to the Solved folder.
- [ ] **B21** "Move solved feeders to their own sheet" is no longer offered; the line says the solved sheet already exists and still takes the hunt spreadsheet's tabs.
- [ ] **B22** `!reconcile` reports no drift.

## Part C: HT Files (a group's file, then files to groups)

- [ ] **C1** {do} Make a target puzzle "Plum Meta" (group **Plum**). In Plum: `!p Hall, Kid, Done, Late, Gone`. In Hall's channel `!add_sheet Notes` and add minis "Left" and "Right".
- [ ] **C2** {do} In Hall's file: in Left's tab type `='Hall'!A1` into an empty cell well away from the header and note what it shows; add a tab by hand called "Scratch" and type something in it. Bookmark Hall's sheet.
- [ ] **C3** {do} Outside any group: `!p Loose, Mover`. Make a second target "Big Top Meta" (group **Big Top**) with one puzzle "Clown". Make a third, "Pear Meta" (group **Pear**), with `!p P1, P2, P3, P4, P5, P6` in it. Open Hall's and Kid's sheets in the browser with the extension and keep them open.
- [ ] **C4** `!solve DONE` in Done's channel: its file is in the Solved folder at once and its link still works.
- [ ] **C5** Move Mover onto Plum: its channel moves and its sheet does not, and Plum has no Group file link. Then delete Mover.
- [ ] **C6** In Left's channel `!move_sheet_to Plum` is refused (a subpuzzle moves with its parent), and Plum still has no Group file link.
- [ ] **C7** Hall's drawer, under Sheets, says "In a file of its own" with a button **Move sheet into a group's file…**. Done's drawer (solved) and Loose's (no group) have the line and no button.
- [ ] **C8** In Hall's drawer press the button, then **Move sheet**. The dialog closes at once and a toast follows. When it finishes:
  - the toast says Plum's own file is now the group's file
  - Hall's line reads "In Plum's file" and Hall's link is new
  - Plum Meta's link is unchanged; its spreadsheet holds, in order, Plum Meta, Hall, Notes, Left, Right, and Scratch came too
  - the by-group board shows a green **Group file** link in Plum's header
- [ ] **C9** The cell from C2 in Left's tab still shows what it showed. Hall's pinned message in Discord and Plum Meta's roll-up link to the new tab.
- [ ] **C10** Hall's old file holds one tab, "Moved", with a working link and a removal time about three minutes ahead. The browser tab that was open on it was sent on to the new tab.
- [ ] **C11** Straight away, in Gone's drawer **Move sheet into a group's file…**, and as soon as it lands delete Gone. Inside two minutes Gone's old file has left the Drive folder (it does not wait the three minutes).
- [ ] **C12** After three minutes Hall's old file is gone from the hunt folder.
- [ ] **C13** Open the bookmark from C2 in the browser with the extension: the tab is sent on to Hall's tab in Plum's file. If Google redirects the dead address first and it is not sent on, note which happened.
- [ ] **C14** Logged in to puzzbot.com, `https://puzzbot.com/api/puzzles/by-sheet?spreadsheet=<old file id>&moved=1` shows Hall with `"moved": true` and a `moved_to` link to its current tab.
- [ ] **C15** Arrange, Plum's `⋮`, **Collect this group's sheets…**: the dialog says **3 links will change** and names Kid, Done and Late. Confirm. The dialog closes, the board updates as each sheet lands, and the hunt's general channel gets "Collected 3 sheets into **Plum**'s file".
- [ ] **C16** In the file Kid and Late are before Done; Done's tab is green and last. The open browser tab on Kid was sent on.
- [ ] **C17** Solve Kid: its tab goes green and to the end, and the file stays in the hunt folder. Solve Left: green, and it does **not** move. Solve Hall: Hall, Notes, Left and Right all go to the end together.
- [ ] **C18** Solve Late, then Plum Meta: the file moves to the Solved folder and every link still works. Unsolve Plum Meta: the file comes back and Plum Meta's tab is before the solved ones.
- [ ] **C19** Solve Loose: its own file moves to the Solved folder on its own solve.
- [ ] **C20** `!p Newcomer` in Plum is a tab in Plum's file, before the solved tabs. `!p Stray` outside any group gets its own file.
- [ ] **C21** Unsolve Hall, then in its drawer **Give it its own file again…**. Hall is in a **new** file holding Hall, Notes, Left, Right and Scratch in that order and no template tabs. Plum's file shows a "Moved: Hall" tab. Hall's line reads "In a file of its own" and the button offers the move again. Plum Meta's drawer has neither button.
- [ ] **C22** `!own_file` in Hall's channel says its sheet is already there.
- [ ] **C23** Inside the three minutes press **Move sheet into a group's file…** on Hall again: the "Moved: Hall" tab in Plum's file goes at once.
- [ ] **C24** In Clown's channel `!move_sheet_to Big Top`: the reply gives the new link and says Big Top's target's file is now the group's file. `!own_file` puts it back. In Big Top's category `!collect_sheets` asks first, with the number of links (answer yes).
- [ ] **C25** `!rename_puzzle Goat` in Kid's channel: its tab is renamed and the file's name is unchanged. Delete Late: only its tab goes.
- [ ] **C26** {do} Type something in any tab of Plum's file now (checked in C30).
- [ ] **C27** Fold Big Top into Plum (Arrange, Big Top's `⋮`, **Fold into another category…**, pick Plum; give Big Top its own category first if it has none). The dialog says Plum has a spreadsheet of its own, says how many of Big Top's sheets become tabs in it, and offers a tick box for any already in another file. Tick it and confirm.
- [ ] **C28** Clown and Big Top Meta are tabs in Plum's file, the general channel gets the summary, and the Group file tooltip on either group reads "Plum and Big Top's file". Big Top's old file stays in Drive holding only its "Moved" note.
- [ ] **C29** Solve Plum Meta: the file stays in the hunt folder. Solve Big Top Meta: now it moves to Solved.
- [ ] **C30** Up to ten minutes after C26 the by-group board shows "edited … ago" beside Plum's Group file link, and no puzzle's activity bar gained a sheet edit from it.
- [ ] **C31** `!reconcile` reports no drift apart from Big Top's old file as a stray (expected), and `!reconcile apply` renames and moves nothing in Plum's file.
- [ ] **C32** {do} Note P1's sheet link. In Manage, Sheets, **New sheets**, pick "One spreadsheet per group".
- [ ] **C33** Nothing moves: P1's and Pear Meta's links are unchanged and Pear has no Group file link.
- [ ] **C34** Make a new target "Fig Meta": Fig has a Group file link at once. `!p Seed` in Fig is a tab there. Make a new ungrouped puzzle and move it onto Fig: its sheet follows.
- [ ] **C35** Start **Collect this group's sheets…** on Pear and delete Pear (keeping its puzzles) while it runs. The summary in the general channel lists the rest as not moved ("That group has gone."), and no sheet is in a file that then disappears.
- [ ] **C36** `!reconcile` reports no new drift.

## Part R: Re-checks after the first run's fixes

Parts A to C were run on 2026-12-25. Nine checks failed; seven were bugs, fixed in
`923cfc96`, `729ef06c` and `35e32aa5` (on test). These lines re-run them. R9 and R10 check
the extension fix (`d1660c22`: the browser tab following a tab that leaves a shared
spreadsheet), which needs both the push and the rebuilt extension.

- [ ] **R1** In HT Tabs, `!reconcile`: no `round_category_broken` and no stray "HT Tabs Archive". (was B15, B22)
- [ ] **R2** In HT Files, `!reconcile`: no `round_category_broken`; the only stray file is "Big Top Meta" (expected). If `channel_reorder` shows again, note which puzzles are solved in that category. (was C31, C36)
- [ ] **R3** In HT Groups, after D2: `!p Gone`, move it onto Plum (its sheet follows and its old file holds the "Moved" note), then delete Gone straight away. Its old file has left the Drive folder inside about a minute, not three. (was C11)
- [ ] **R4** {do} Make a tabs hunt "HT Tabs 2" with the solved sheet ticked. `!p One, Two, Three, Four, Plots, Pair`. Add minis "Plot A" and "Plot B" to Plots and "Pair A" to Pair. Open Two's sheet in the browser with the extension.
- [ ] **R5** Make a target puzzle "Left Meta": its tab is before One's, not among the puzzles. `!convert_to_meta` in Four's channel: Four's tab moves to just after Left Meta's. (was B14)
- [ ] **R6** `!solve X` in Plots's channel: Plots, Plot A and Plot B all go to the end of the main spreadsheet together. Two minutes later all three are in the solved spreadsheet. (was B7)
- [ ] **R7** `!solve X` in Pair's channel, then `!unsolve` inside two minutes: Pair and Pair A come back together, before the solved tabs.
- [ ] **R8** `!reconcile` in HT Tabs 2 reports no drift.
- [ ] **R8.1** {do} Once `d1660c22` is on test: fetch and unpack the rebuilt 1.8.0 extension over the test folder, reload it on `chrome://extensions`, and reload the browser tab open on Two's sheet.
- [ ] **R9** `!solve X` in Two's channel: two minutes later the browser tab open on Two follows it to the solved spreadsheet. (was B6)
- [ ] **R10** `!unsolve` in Two's channel: the tab comes back at once and the browser tab follows it back. (was B11)
- [ ] **R11** After `!extract_target_to_category` on a target whose sheet shares a file, the offer's two buttons read "Give it its own spreadsheet" and "Leave its sheet where it is" (not "Cancel"). (was D12)
- [ ] **R12** In a groups hunt, extract a target that has at least two other channels in its group to its own category, then fold it back (`!consolidate_to` or the dashboard): every channel lands in the destination, unsolved above the solved line, and the emptied category is deleted. (was D13: Discord refused the fold with "Only one channel can have a parent_id modified at a time")
- [ ] **R13** `!g Spare` in a groups hunt: the welcome message in its channel has a **Group spreadsheet** link that opens its file. (was D25)

## Part D: HT Groups (a groups hunt)

- [ ] **D1** {do} In Manage, Sheets, turn **Puzzles with no group share the Reference spreadsheet** off (the toast says existing sheets stay where they are).
- [ ] **D2** `!p Hall, Loose` in the general channel: each gets a file of its own. Open Hall's sheet and keep the tab open.
- [ ] **D3** Make a target puzzle "Plum Meta" (group **Plum**): Plum's header shows a **Group file** link at once, and it is Plum Meta's own sheet.
- [ ] **D4** `!p Kid` in Plum is a tab in Plum's file, after Plum Meta. Its drawer says "In Plum's file".
- [ ] **D5** Arrange, drag Hall from Unassigned onto Plum. Its channel moves into Plum's category and within a few seconds its sheet is a tab in Plum's file: the drawer says so, the old file holds only the "Moved" note, and the open browser tab is sent on.
- [ ] **D6** Make a second target "Big Top Meta" (group **Big Top**) and tag Hall as feeding it as well: Hall's sheet does not move again.
- [ ] **D7** SCRIPT WAS WRONG (run 2026-12-25: both moved, and the user agrees they should). An **Add** that is an ungrouped puzzle's FIRST feed homes it: its channel moves into the group's category and its sheet follows, as a move does. To see an add that moves nothing, use a puzzle that already feeds another group: Add it onto Plum and its channel and sheet both stay.
- [ ] **D8** `!p Hint`, then `!informs Plum` in its channel: its sheet stays a file of its own. **Move sheet into a group's file…** in its drawer still moves it on purpose.
- [ ] **D9** Make "Final Meta" and tag Plum Meta as feeding it: Plum Meta's tab does not move, and Final has a file of its own with only its own tab.
- [ ] **D10** `!convert_to_meta` in Kid's channel, keeping it in Plum's category: Kid's group has the same Group file link as Plum and the tooltip names both. A puzzle made in Kid's group is a tab in that same file.
- [ ] **D11** `!p Twin` in Plum, `!convert_to_meta` keeping it in Plum's category, then delete Twin's group: Plum's file and its tabs stay.
- [ ] **D12** `!extract_target_to_category` in Kid's channel: the bot asks whether to give it a spreadsheet of its own. Say no: nothing moves.
- [ ] **D13** `!consolidate_to Plum`, extract again and say yes: Kid's tab is in a new file, its link has changed, and Kid's group's Group file link is the new one. The dashboard's **Extract to own category…** dialog offers the same as a tick box.
- [ ] **D14** `!p Stray`, move it onto Plum (its sheet follows), then remove the tag: its channel goes back to general and its sheet back to a file of its own. Inside the three minutes that is the file it left, so its first link works again.
- [ ] **D15** Move Stray onto Big Top: its sheet moves again.
- [ ] **D16** {do} Add a tab by hand to Big Top's file, type a line in it and keep that tab's link.
- [ ] **D17** Delete Big Top, keeping its puzzles. Big Top Meta goes with it. Stray (fed only Big Top) gets a file of its own and its channel goes to general. Hall, which still feeds Plum, stays in Plum's file.
- [ ] **D18** During the three minutes, open one of the "Moved" notes in Big Top's old file in a browser tab with the extension and leave it: the tab stays where it is.
- [ ] **D19** After the three minutes Big Top's file is gone from the hunt's Drive folder, and the link kept in D16 **still opens** with your line in it. `discord.log` has `trash_file: <id> is in the bin`. If the link does not open, say so.
- [ ] **D20** In Kid's group (its own file since D13) make two feeders, then `!convert_to_puzzle` in Kid's channel: the group goes, each feeder gets a file of its own, Kid's link is unchanged and its drawer says "In a file of its own".
- [ ] **D21** `!p Clue` in Plum, then make it inform Plum and also feed Final. Remove the feed tag: Clue's sheet stays in Plum's file. Remove the informs tag too: nothing more happens. **Give it its own file again…** moves it out by hand.
- [ ] **D22** `!mp Big Top sheet=Plum`: Big Top's target is a tab in Plum's spreadsheet, directly after Plum's target at the far left, and Big Top has its own Discord category. The Group file tooltip on either names both.
- [ ] **D23** The dashboard's new-group dialog offers **Its target puzzle's sheet** with "A spreadsheet of its own" (chosen) and one entry per group's file. It is not offered for the type "Group".
- [ ] **D24** In Plum, `!convert_to_meta` on an ordinary puzzle whose tab is among the others (keeping Plum's category): its tab moves to sit with the other targets at the far left, link unchanged.
- [ ] **D25** `!g Loose Ends`: the by-group board shows a Group file link at once and the spreadsheet has one tab, "Loose Ends". `!p Odd` in Loose Ends is a tab after it.
- [ ] **D26** Make five ungrouped puzzles, one with an extra sheet (`!add_sheet`), and drag all five onto Plum one after another as fast as you can. The tabs arrive one puzzle at a time, each puzzle's tabs side by side, all before the solved ones.
- [ ] **D27** `!reconcile` reports no drift.
- [ ] **D28** {do} Turn **Puzzles with no group share the Reference spreadsheet** back on.
- [ ] **D29** Every existing sheet stays where it is. `!p Waiting, Also` in general: each is a tab in the Reference spreadsheet, after REFERENCE, Meta Matching and Evidence, and their drawers say "A tab in the hunt's spreadsheet".
- [ ] **D30** Move Waiting onto Plum: its tab is in Plum's file, the Reference spreadsheet shows a "Moved: Waiting" tab, and an open browser tab on it is sent on.
- [ ] **D31** Remove Waiting's tag: its sheet is a tab in the Reference spreadsheet again (inside the three minutes the "Moved" tab goes at once).
- [ ] **D32** `!convert_to_meta` in Also's channel: Also's tab is still in the Reference spreadsheet with the same link, and Also's group has no Group file link. `!p Follower` in Also's group is a tab in the Reference spreadsheet too.
- [ ] **D33** `!extract_target_to_category` in Also's channel and accept the offer: Also's tab moves into a file of its own, its link changes, and the group has a Group file link to it. Follower stays where it is.
- [ ] **D34** With two or three ordinary tabs after the targets in the Reference spreadsheet, `!convert_to_meta` on the last: its tab moves to sit just after the other targets' tabs, link unchanged.
- [ ] **D35** `!p Quick` and solve it: its tab goes green and to the end of the Reference spreadsheet. A new target made with `!mp` still gets a file of its own straight away.
- [ ] **D36** Remove Odd (D25) from Loose Ends: its sheet goes to the Reference spreadsheet. Delete Loose Ends with nothing in it: its spreadsheet leaves the folder at once and its old link still opens (Drive's bin).
- [ ] **D37** The Shell Game: make "The Shell Game" as its own thing, then Shell Corporations promoted in place inside its category (eight is the real hunt's shape; three shows the rule), each with a feeder. Every target and feeder is a tab of one file and the Group file tooltip lists every group. Make "Shell Run" as its own thing: it has a separate file.
- [ ] **D38** Solve the Shell targets one by one: the file moves to Solved only when the last is solved.
- [ ] **D39** `!reconcile` reports no drift.

## Part E: Switching back, an empty hunt, old hunts

- [ ] **E1** In HT Cmd: `!p One, Two`, then `!sheet_mode tabs`. The reply says existing sheets stay where they are; both links are unchanged and the folder is still there. `!p Tabbed` is a tab in the hunt's Reference spreadsheet. `!reconcile` reports no drift.
- [ ] **E2** Make a tabs hunt "HT Empty", add nothing, and switch it to one spreadsheet per puzzle: its spreadsheet moves into a new folder and is renamed "HT Empty Reference". Switch it back: the spreadsheet comes back out with the hunt's name and the folder is deleted.
- [ ] **E3** A tabs hunt and a files hunt made before this work: `!p` makes a puzzle as before and `!reconcile` reports no drift on either.

## Part F: The board's design (desktop; fits in the waits)

Use a test hunt with a website, a shared username and password, an end time in the future, a
working sheet, and puzzles that are solved, Stuck or In Progress, and Unstarted, one with a
note and a second sheet.

- [ ] **F1** Click the copy button beside the username and paste somewhere: the username is pasted and the button shows a tick for a moment. The same for the password, although it is shown as dots.
- [ ] **F2** The eye shows the password; again, dots.
- [ ] **F3** Hover the clock ("Ends …"): the tip gives the start and the end in full, in your own time zone. Left open two minutes, the "(in …)" part has counted down without a reload.
- [ ] **F4** **Hunt working sheets** opens a list under the button with the Add box. Add a sheet: it appears and the count on the button goes up by one. Escape closes the list.
- [ ] **F5** Pick a Status filter and a Sort: **Reset filters**, the direction button and **Reset sort** appear, and each reset removes its own button again.
- [ ] **F6** Narrow the window to about half the screen: the hunt info and filters wrap, nothing is cut off and the page does not scroll sideways.
- [ ] **F7** On **By group** the row icons are grey; the play button (**Work on this puzzle**) is the only one in blue.
- [ ] **F8** Point at **Mark solved**: green. **Mark unsolved** on a solved row and a group's bin: red. Tabbing to them with the keyboard shows the same colours with the focus ring.
- [ ] **F9** A solved row has no background; its name is grey and its answer bold. Unsolved rows are light blue and still highlight when pointed at.
- [ ] **F10** Status reads "In Progress", "Needs Extraction", "Stuck", "Solved" in pills and "Unstarted" as plain grey text; clicking "Unstarted" still opens the status menu.
- [ ] **F11** On **All puzzles** "Medium" priority is plain grey text and still opens its menu; High and Low keep their dots.
- [ ] **F12** Text is in the new face (a slashed zero in "10/21") and answers in its mono. Reload with the network tab open: the font files come from the dashboard's own address.
- [ ] **F13** With someone in a puzzle's voice channel, that row is a stronger, more violet blue and easy to pick out.
- [ ] **F14** On **Arrange** unsolved cards are light blue; solved cards are plain with a grey name and a bold answer.
- [ ] **F15** Links are underlined and not blue. **New puzzle**, **Add** and the drawer's **Work on this puzzle** are blue; **New hunt** on the hunt list is dark grey.
- [ ] **F16** Open a picture in mark-up, add a text mark and export: the export's text matches the screen, in the new face. A picture that already had text marks shows them where they were.
- [ ] **F17** Switch to dark (the dashboard has no switch of its own: it follows the system, so set Windows to dark under Settings, Personalisation, Colours, or in Chrome DevTools use Rendering, "Emulate CSS media feature prefers-color-scheme"): the count chips on the sheet and notes icons and the grey icons are readable; F9, F13 and F15 still hold.
- [ ] **F18** Front page: a running hunt's card shows "n/m solved" with a green bar and the same numbers as its board. Solve a puzzle on the board in another tab: the card's count goes up without a reload.
- [ ] **F19** The card's "Ends …" line matches the board's; a running hunt with no end time has no such line. The server's name is the heading above the cards and not on them; a team name shows under the hunt's name.
- [ ] **F20** Running hunts are light blue. **Old hunts**: plain cards with a grey name, the final count and the month held, no bar and no "Archived" label.

## Part G: On a real phone

- [ ] **G1** The hunt's name is followed by one row of links ending in **Login**, then **Hunt working sheets**, then the "Ends …" line with "n/m solved" at its end. No green bar, no voice badge beside the name.
- [ ] **G2** Tap **Login**: the username and password open under it, each copy button pastes the right text, and tapping outside closes it. **Hunt working sheets** opens within the screen's width.
- [ ] **G3** Beside the view picker tap **New**: Puzzle and Group are offered, and Puzzle opens the New puzzle window.
- [ ] **G4** Tap **Filter and sort**: Status, Priority, Type, Hide solved and Sort open, two pickers to a line. Set a status and a sort: the button reads "Filter and sort (2)". Tap again: they fold away and the count stays.
- [ ] **G5** Every row button is visible without pointing at anything.
- [ ] **G6** Turn the phone sideways: nothing is cut off and the page does not scroll sideways.

## Part H: Second account, other people

- [ ] **H1** Without the Organiser role, in HT Files: a drawer where you see a Sheets button shows them the line and no button.
- [ ] **H2** Without the Organiser role, `!move_sheet_to`, `!own_file` and `!collect_sheets` are each refused.
- [ ] **H3** On a phone, signed in as someone who cannot make groups: a plain **New puzzle** button, not **New**.
- [ ] **H4** With a Google account linked, a new team member is given access to HT Tabs's folder (a switched hunt) and can open both a tab of the hunt's spreadsheet and a puzzle's own file.
- [ ] **H5** On a fresh server made from the team-server template, the setup page's Advanced offers the same three Spreadsheets choices, and `!setup_server … Hunt Name, groups` does the same from Discord.

## Part J: Jigsaw leftovers (optional; already live)

Full wording in `2026-12-20-jigsaw-boards.md`. Two browsers, A and B, on one board.

- [ ] **J1** Add pieces while zoomed in, with pictures 400 and 800 px wide: both land on screen, not overlapping, the larger twice the smaller's width.
- [ ] **J2** Overlay, **Add images**: the four screenshots listed with a **Layer** tick and no **Background** choice; **Choose a folder…** lists only the pieces; the button counts what is ticked; a second open starts with nothing ticked; a dropped zip lists the same ten; **Cancel** adds nothing.
- [ ] **J3** A mostly see-through piece moves when dragged from a gap between its lines; laid over a solid piece, a press on a gap moves the solid one beneath.
- [ ] **J4** Stacking: **Forward**, **Backward** and **To back** do as named, grey out on a locked piece, show in a second window without a reload, survive a reload, and **Post to Discord** shows the same order.
- [ ] **J5** **Same width for all** with six flags of different sizes: all the same width on the board. Adding the same six with **Keep their sizes**: at the board's scale, larger flags clearly bigger.
- [ ] **J6** Several pieces: Shift+click and a dragged box select; the group moves together and B sees it; a piece B locked stays behind with no error; **Lock all**, **Unlock all** and **Remove** act on the group; about 20 pieces move with none left behind for B.
- [ ] **J7** The board grows when a piece is dropped past its edge, same colour and no line, and B sees it; a piece low on the grown part can be picked up; reopening, the thumbnail and **Post to Discord** show the whole grown board; moving every piece back shrinks it.
- [ ] **J8** Marks with pieces: a box round a piece with a line and a text reads "1 piece, 2 marks" and they move as one; marks work on the grown part; two lines selected read "2 marks" with **Remove**; a text left on the grown part keeps it grown; an older picture with margin notes looks as it did.

## Part Z: Afterwards

- [ ] **Z1** Delete HT Tabs: its folder goes with the hunt's spreadsheet, the solved spreadsheet and the puzzle files in it; nothing is left in Drive.
- [ ] **Z2** {do} Delete HT Files, HT Groups, HT Cmd, HT Empty and HT Tabs 2.
- [ ] **Z3** {do} Remove `stub_minutes` and `solve_move_delay_minutes` from `config.json` on test and restart the bot.

## If something is wrong

The bot's `discord.log` has a line starting `solve move` for each move that failed. This
shows what is waiting:

    SELECT id, puzzle_id, due_at, attempts, done_at, cancelled_at FROM sheet_moves ORDER BY id DESC LIMIT 20;

## Left out, and why

- The released 1.7.0 extension staying on the "Moved" note (move-a-tab check 2): needs a
  second browser profile for one line.
- A move interrupted half-way, and the other "Known gaps" in `2026-12-24-move-a-tab.md`:
  they cannot be staged by hand.
