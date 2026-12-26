# Hand-test: split reconcile, renamed tables, backsolve, emoji for team servers

**Status: run on test by the user on 2026-12-26; everything ticked passed.** Passed: RC1 to
RC6, TB1 to TB6, BS1 to BS10, EM1 to EM8. RC7, TB7 and DK1 to DK3 passed
later the same day, on staging 7ba7ef45. Still to do: BS11 only (a person's own lines; hard
to see at one chance in eleven, so the tester was told to list the line ten times). Found during the run and
fixed: the minis panel and the Matching panels unreadable in dark mode (78be8c6b,
ee3663ea), and Google's raw error as the warning text when a table is not recognised
(e90efbe0).

Four features built on 2026-12-26 and merged to staging together:

- Reconcile can run only its Discord half or only its Sheets half (`docs/PLANS.md`, row
  "Split reconcile").
- A bot table renamed by a solver is recognised and renamed back (`docs/PLANS.md`, row
  "Survive a renamed roll-up Table").
- A new team server gets the hub's pinned emoji, then its newest, up to 40 (migration 093).
- `!backsolve`, solve messages that vary, and a toast on every dashboard when a puzzle is
  solved (`.ai/plans/2026-12-08-backsolve-and-solve-messages.md`).

Everything is on **test** (puzzbot.com, from `staging`), never live. Lines marked `{do}` are
steps with nothing to judge. The tick-list page reads the ids (RC1, TB3 …): keep them when
editing.

## Part RC: Reconcile, one half at a time

Use a test hunt with a few puzzles. Do RC2 to RC4 first: they rest on real Discord and real
Google Sheets, which the suite only mocks.

- [ ] **RC1** {do} Break one thing on each side: in Google Sheets delete one puzzle's tab by hand, and in Discord drag a different puzzle's channel into the wrong category.
- [ ] **RC2** `!reconcile discord` in the hunt channel: the reply is headed "Reconcile (Discord only)", reports the misplaced channel and says nothing about the missing tab. `!reconcile sheets`: headed "Reconcile (Sheets only)", reports the missing tab and nothing about the channel.
- [ ] **RC3** `!reconcile apply discord`: the channel is back in its category and the tab is still missing. `!reconcile apply sheets`: the tab is made again.
- [ ] **RC4** On the dashboard, Manage, Reconcile: a picker offers Both, Discord only and Sheets only, with Both chosen. A Discord-only report shows a line above its results saying Google Sheets were not checked. Changing the picker clears the report on screen.
- [ ] **RC5** `!reconcile` with no word still does both halves, with the reply worded as it always was.
- [ ] **RC6** `!reconcile discord sheets` is refused, with a line saying to leave the word out to do both.
- [ ] **RC7** Make an orphan: in Discord create a text channel by hand inside one of the hunt's categories (call it `stray-test`); no puzzle owns it. `!reconcile discord` reports 1 orphan channel, and the hint under it reads "`!reconcile apply orphans discord`", naming the half. Running that command deletes `stray-test` and nothing else.

## Part TB: Renamed tables

Use a hunt with a compact-header meta that has two solved feeders, a puzzle with given
answers and a mini with an answer placed on it, and at least one evidence item. Do TB1 first.

- [ ] **TB1** On the meta's tab add a column of your own to the right of the roll-up's last column and type a note in it. Rename the roll-up table to "My feeders" from its toolbar menu. Solve another feeder. The table is named `Contributions <number>` again, the new feeder's row is there, your note is still beside its row, no columns were added at the left, and there is no second table.
- [ ] **TB2** On the mini's tab, rename its table, then place or take off a given answer on the dashboard: it is renamed back, the row change is applied and the Notes column is untouched.
- [ ] **TB3** On the Evidence tab, rename the table, then add an evidence item: the table is named `Evidence` again and the new row is there.
- [ ] **TB4** Rename a meta's roll-up, then convert that meta back to a plain puzzle: the bot's columns are removed and the header is back in column A.
- [ ] **TB5** A table of your own is left alone: on a meta whose roll-up is intact, add a table of your own elsewhere on the tab, then solve a feeder. Your table is not renamed and nothing is written in it.
- [ ] **TB6** RUN 2026-12-26 on a tab with minis: the table renamed ("Contributi") AND "Source" changed to "From", then a mini solved. Result: not renamed back, the solved mini's answer did not arrive, no extra columns and no second table, and the dashboard's warning showed Google's raw error ("You cannot add alternating background colors…"). That raw error is fixed in the commit after 78be8c6b; TB7 re-checks it.
- [ ] **TB7** In the same state as TB6 (table renamed and a heading changed), solve or unsolve a mini: the warning icon on the puzzle's row now says in plain words that the bot can't recognise its table and names the headings to put back (Source, Type, Content). Then change "From" back to "Source" and solve or unsolve a mini again: the table is renamed back to `Contributions <number>`, the missing answer arrives, and the warning goes. (The recovery half was seen working by the user on 2026-12-26, on the build before the plain message: putting "Source" back fixed the table.)

## Part BS: Backsolve and solve messages

Use a tabs hunt with a solved-puzzles spreadsheet, unsolved puzzles A and B, a puzzle C set
to expect three answers, and a puzzle that feeds a meta. Open the hunt's board in two
browsers signed in as two different people, P1 and P2. The server needs a custom emoji named
`backsolved`. Do BS2 and BS4 first: the toast rests on a real live connection and real
logins.

- [ ] **BS1** In A's channel `!backsolve BLUE WHALE`: an embed titled "PUZZLE BACKSOLVED!" with the bot's emoji, the server's `backsolved` emoji and a teasing line, then the answer and "Marked backsolved by" you. The channel moves below the solved line and the tab goes green.
- [ ] **BS2** Both dashboards show a green toast, `"A" backsolved by <you>`, with the same line as the embed. A's row is solved, with status Backsolved, and counts in "n/m solved".
- [ ] **BS3** After the solve delay (15 minutes, or what `solve_move_delay_minutes` is set to), A's tab has moved to the solved spreadsheet.
- [ ] **BS4** On P1's dashboard open B's solve window, switch **Backsolved** on, type an answer and press Solve. P1's "Solving…" toast ends with the line and P1 gets no second toast; P2 gets one toast with the same line; B's channel shows the BACKSOLVED embed with the same line.
- [ ] **BS5** `!unsolve` in B's channel inside the delay: the tab stays in the main spreadsheet and does not move later.
- [ ] **BS6** In C's channel `!backsolve ONE`: the "expecting 3 answers" prompt appears. "Solve with 1 answer" gives the BACKSOLVED embed.
- [ ] **BS7** `!solve` three or four different puzzles: the opening line varies, and the title stays "PUZZLE SOLVED!".
- [ ] **BS8** A partial answer, a changed answer and an added answer on a solved puzzle are worded exactly as before.
- [ ] **BS9** Solve the puzzle that feeds a meta: the meta's channel shows the plain "solved:" line, as before.
- [ ] **BS10** Remove the `backsolved` emoji from the server and backsolve again: the embed shows ⏪ in its place.
- [ ] **BS11** Add `"solve_lines_by_user": {"<your Discord id>": ["Test line."]}` to the top level of `config.json` on test, restart, and solve several puzzles: "Test line." turns up now and then (about one solve in eleven). Remove it afterwards.

## Part EM: Emoji for team servers

Needs migration 093 on test. On the test hub, and on a fresh team server made from the
template. Do EM4 to EM6 first: they rest on real Discord, which the suite only mocks.

- [ ] **EM1** On the hub, in its bot channel, `!show_setup_emoji`: lists the seventeen pinned names in order, marks any the hub does not have, and says "up to 40 in all".
- [ ] **EM2** `!set_setup_emoji solved, qd` (wrong capitals): the bot says the hub has no emoji named `qd` and that nothing was saved, and `!show_setup_emoji` is unchanged.
- [ ] **EM3** `!set_setup_emoji_fill 51` is refused and `!set_setup_emoji_fill 40` is accepted. On the dashboard's Server settings, the Team servers card shows the same list and number; change the order there, save, and `!show_setup_emoji` agrees.
- [ ] **EM4** On the fresh team server run `!setup_server …` in `#bot-commands`. The usual summary comes promptly and says emoji are being copied and where the result will be posted. A minute or two later a second message says how many pinned were copied, how many more were filled in, and that the server now has 40 emoji. The server's emoji list has the pinned ones plus the hub's most recently added.
- [ ] **EM5** Add one emoji by hand, then `!copy_emoji`: it reports 0 pinned copied, the pinned ones as already here, and that the server already has 41 so none were added. Nothing is removed.
- [ ] **EM6** `!copy_emoji` on the hub itself, or on a server with no team hunt: it explains the server is not linked to a hub.
- [ ] **EM7** From the dashboard's setup page on another fresh server: the same line appears in the result and the summary is posted in that server's `#bot-commands`.
- [ ] **EM8** On the dashboard, open Server settings for the team server (as a mod there): the Team servers card has **Copy emoji from the hub**; the hub's own Server settings does not. Press it: a toast says at once that emoji are being copied from the hub and that the result will be posted in `#bot-commands`, and a minute or two later the summary appears there. Press it twice quickly: the second press says emoji are already being copied, and only one summary is posted.

## Part DK: Dark mode (found during the run)

Set the system to dark, so the dashboard follows.

- [ ] **DK1** On the board, open a puzzle that has minis so the list of minis shows under its row: the panel is dark, the mini names and numbers are easy to read, and the "New mini name" box and its link are clear.
- [ ] **DK2** Open Matching and press a meta's name to start filling it: the "Filling …" banner, the green rows, the selected row and a red "take off" row are all dark tints with readable text. The same in a puzzle's given-answers matching.
- [ ] **DK3** Switch back to light: both look exactly as they did before.

## Known gaps, not bugs

- A Sheets-only reconcile that has to make a puzzle's missing matching tab also refreshes
  that puzzle's pinned message in Discord (one message, so the pin lists the new tab).
- A puzzle's matching tab (its two tables) is not covered by the rename healing: a renamed
  one is reported, as before.
- A table that was renamed AND moved, or had one of the bot's column headings changed, is
  not recognised (TB6).
- A puzzle that becomes solved by a partial or added answer meeting its count gets a line
  from the general pool, never a person's own, and the person who did it from the dashboard
  sees both "Marked solved" and the toast.
- If Discord limits how fast emoji can be made, the copy stops and says to run
  `!copy_emoji` later; a bot restart mid-copy stops it silently.
- The extension's desktop notification shows the text `:backsolved:` where the chat panel
  shows the emoji's picture. Left for the next extension release.
- A backsolved puzzle that is reopened and solved again by an added answer comes back as
  "solved", not "backsolved".
