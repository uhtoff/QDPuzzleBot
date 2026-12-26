# Hand-test: split reconcile, renamed tables, backsolve

**Status: not run. The setup itself has not been run either**, so if a step misbehaves,
suspect the script before the code. Written from the three build reports and the diffs, not
from a real server.

Three features built on 2026-12-26 and merged to staging together:

- Reconcile can run only its Discord half or only its Sheets half (`docs/PLANS.md`, row
  "Split reconcile").
- A bot table renamed by a solver is recognised and renamed back (`docs/PLANS.md`, row
  "Survive a renamed roll-up Table").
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
- [ ] **RC7** After a one-sided report that lists orphans, the hint names the half ("`!reconcile apply orphans discord`").

## Part TB: Renamed tables

Use a hunt with a compact-header meta that has two solved feeders, a puzzle with given
answers and a mini with an answer placed on it, and at least one evidence item. Do TB1 first.

- [ ] **TB1** On the meta's tab add a column of your own to the right of the roll-up's last column and type a note in it. Rename the roll-up table to "My feeders" from its toolbar menu. Solve another feeder. The table is named `Contributions <number>` again, the new feeder's row is there, your note is still beside its row, no columns were added at the left, and there is no second table.
- [ ] **TB2** On the mini's tab, rename its table, then place or take off a given answer on the dashboard: it is renamed back, the row change is applied and the Notes column is untouched.
- [ ] **TB3** On the Evidence tab, rename the table, then add an evidence item: the table is named `Evidence` again and the new row is there.
- [ ] **TB4** Rename a meta's roll-up, then convert that meta back to a plain puzzle: the bot's columns are removed and the header is back in column A.
- [ ] **TB5** A table of your own is left alone: on a meta whose roll-up is intact, add a table of your own elsewhere on the tab, then solve a feeder. Your table is not renamed and nothing is written in it.
- [ ] **TB6** On a throwaway meta: rename the roll-up AND change its "Source" heading to "From", then solve a feeder. It is NOT renamed back (the bot no longer recognises it). Note what the tab looks like afterwards; on a compact tab the old damage (four extra columns) is expected.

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
- The extension's desktop notification shows the text `:backsolved:` where the chat panel
  shows the emoji's picture. Left for the next extension release.
- A backsolved puzzle that is reopened and solved again by an added answer comes back as
  "solved", not "backsolved".
