# Hand test: typing in a sheet while it moves

> **Run `2026-12-27-combined-run.md` instead:** it holds every check still open here. Check 2 below is wrong: nothing moves a sheet back into the hunt's spreadsheet, so the combined run uses a group's file.

For commit 68e0ba93, on test. The automated tests use a stand-in for Google, so this is the first run against
real Sheets. This script has not been run: if a step misbehaves, suspect the script first.

**Setup.** On the test site, in a scratch hunt that keeps puzzles in the hunt's spreadsheet, make a puzzle
"Late Edit" and add four or five extra sheets to it, so that the move takes several seconds. Open its tab in
Google Sheets in a second window, beside the dashboard.

1. **An ordinary move.** Type "before" in an empty cell and wait for Google to save. Move the puzzle to a file of
   its own and touch nothing. *Expect:* the new file has the tab with "before" in it, and no tab named
   "... (edited during move)". The old spreadsheet has only the "Moved: Late Edit" note.
2. **An edit during the move.** Move it back to the hunt's spreadsheet. While the move runs, about two seconds
   after pressing the button, type "late" in an empty cell of the old tab. *Expect:* next to the puzzle's tab is
   "Late Edit (edited during move)" with "late" in it. Copies of the extra sheets you did not touch are not
   doubled. If there is no such tab, look for "late" in the puzzle's own tab: you typed before the copy was
   taken, so try again a little later in the move.
