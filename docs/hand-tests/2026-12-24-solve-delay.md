# Hand-test: the solve delay

**Status: not run. The setup itself has not been run either**, so if a step misbehaves,
suspect the script before the code.

Spec: `docs/superpowers/specs/2026-12-24-sheet-engine-design.md` ("The solve delay").
Plan: `docs/superpowers/plans/2026-12-24-sheet-engine-stage-0-solve-delay.md`.

In a tabs hunt with a solved spreadsheet, a solved puzzle's tab now moves to the solved
spreadsheet 15 minutes after the solve, not at once. This script uses a 2-minute wait.

## Where

On **test** (puzzbot.com, deployed from `staging`), never live. Migration 086 must have been
applied there (the deploy does it). One person is enough.

## Setup

1. On the test server, add `"solve_move_delay_minutes": 2` to the top level of
   `config.json`, then restart: `systemctl --user restart puzzbot`.
2. Create a hunt "Delay Test" in **tabs** mode. In its hunt channel run
   `!use_solved_sheet`.
3. In the hunt channel: `!p Kid` and `!p Plain`.
4. Make a puzzle "Plots", and in its channel add two minis, "Plot A" and "Plot B".
5. Make a target puzzle "Delay Meta" and tag Kid as feeding it.
6. Open Kid's sheet in a browser tab from its dashboard drawer. Keep the tab open.
7. Create a second hunt "Delay Files" in **files** mode with one puzzle, "Solo".

## Checks, in order

The first three rest on behaviour the automated tests only mock: the real Sheets move, the
real timer and a real restart. Do those first.

1. **At the solve.** In Kid's channel: `!solve ANSWER`. Straight away:
   - Kid's tab is green and is the last tab of the main spreadsheet;
   - the browser tab you left open still shows Kid's sheet;
   - the sheet link in Kid's dashboard drawer opens that same tab;
   - Delay Meta's table shows Kid's answer, and Kid's name there opens that same tab.
2. **After the wait.** Two to three minutes later:
   - Kid's tab is in the solved-puzzles spreadsheet and gone from the main one;
   - the drawer's sheet link and the pinned message in Kid's channel open the new tab;
   - Kid's name in Delay Meta's table opens the new tab;
   - the browser tab left open is now on a sheet that no longer exists (expected for now:
     sending it on comes with a later stage).
3. **A restart during the wait.** `!solve X` in Plain's channel, then within a minute
   restart the bot (`systemctl --user restart puzzbot`). Plain's tab still moves, within
   about a minute of two minutes after the solve.
4. **Unsolve during the wait.** Make a puzzle "Third", `!solve X` in its channel, and
   within a minute `!unsolve`. Its tab loses the green and never leaves the main
   spreadsheet, even after five minutes. Then `!solve X` again: it moves two minutes after
   this second solve.
5. **A puzzle with minis.** `!solve X` in Plots's channel. For two minutes Plots, Plot A and
   Plot B stay side by side in the main spreadsheet. Then all three are in the
   solved-puzzles spreadsheet, together.
6. **Unsolve after the move.** `!unsolve` in Kid's channel. Kid's tab comes back to the
   main spreadsheet at once, as it did before this change.
7. **A files hunt is unchanged.** In "Delay Files", `!solve X` in Solo's channel. Its file
   is in the Solved folder at once, and its link still works.
8. **From the dashboard.** In "Delay Test" make a puzzle "Fourth" and solve it from its
   drawer, not Discord. Same as checks 1 and 2.

## Afterwards

Remove `"solve_move_delay_minutes"` from `config.json` on test and restart the bot, so
test waits the real 15 minutes. Delete the two hunts.

If something is wrong, the bot's `discord.log` has a line starting `solve move` for each
move that failed, and this shows what is waiting:

    SELECT id, puzzle_id, due_at, attempts, done_at, cancelled_at FROM sheet_moves ORDER BY id DESC LIMIT 20;
