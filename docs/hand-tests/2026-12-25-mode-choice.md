# Hand-test: choosing and changing the sheet mode

**Status: not run. The setup itself has not been run either**, so if a step misbehaves,
suspect the script before the code.

Spec: `docs/superpowers/specs/2026-12-24-sheet-engine-design.md` ("Changing the mode
mid-hunt", acceptance 1 and 7). Roadmap stage 6.

A hunt's sheet mode is now one of three (tabs, files, groups), chosen when the hunt is
made and changeable at any time. Changing it moves nothing: it only decides where new
sheets go.

## Where

On **test** (puzzbot.com, deployed from `staging`), never live. One person with the Admin
role. A second, fresh Discord server made from the team-server template is needed for
check 3 only.

## Checks, in order

Do 4 to 7 first: they rest on Drive and Google Sheets, which the automated tests only mock.

1. **The create form.** Dashboard, New hunt, Advanced: **Spreadsheets** offers "One
   spreadsheet per puzzle" (chosen), "One spreadsheet per group" and "Tabs in one
   spreadsheet", with a line under it describing the one chosen. "Move solved feeders to
   their own sheet" appears only with tabs. Make one hunt of each kind ("Mode Files",
   "Mode Groups", "Mode Tabs", the last with the solved sheet ticked). The files and groups
   hunts each have a Drive folder; the tabs hunt has none.
2. **By command.** `!hunt Cmd Groups:https://example.com, groups` makes a groups hunt;
   `!sheet_mode` in its channel says **groups**.
3. **Team-server setup.** On the fresh server's setup page, Advanced offers the same three
   choices; `!setup_server … Hunt Name, groups` does the same from Discord.
4. **Tabs to files, mid-hunt.** In "Mode Tabs" make `!p Early` and solve nothing yet. Open
   Early's sheet and note its link. In Manage, Sheets, **New sheets**, pick "One spreadsheet
   per puzzle". The toast says sheets that already exist stay where they are. Then:
   - Early's link is unchanged and still opens its tab in the hunt's spreadsheet;
   - the hunt now has a Drive folder (the dashboard shows the link), with a Solved folder,
     and the hunt's spreadsheet and its solved spreadsheet are inside it, **not renamed**;
   - `!p Late` gets a file of its own in the folder;
   - solve Early: its tab goes green and, after the solve delay, moves to the solved
     spreadsheet as before; solve Late: its file moves to the Solved folder;
   - "Move solved feeders to their own sheet" is no longer offered; the line says the
     solved sheet already exists and still takes the hunt spreadsheet's tabs.
5. **Files to groups, mid-hunt.** In "Mode Files" make a target "Plum Meta" with `!p Kid`
   in Plum (each its own file). Switch to "One spreadsheet per group". Nothing moves: both
   links are unchanged, and Plum has no Group file link. Make a new target "Big Top Meta":
   Big Top has a Group file link at once. `!p Clown` in Big Top is a tab there. Move a new
   ungrouped puzzle onto Big Top: its sheet follows. Plum can be given a file with
   **Collect this group's sheets…**.
6. **Back to tabs, mid-hunt.** In "Mode Groups", with a puzzle or two made, `!sheet_mode
   tabs`. The reply says existing sheets stay where they are. Every link is unchanged, the
   folder is still there, and `!p Tabbed` is a tab in the hunt's Reference spreadsheet.
7. **An empty hunt is tidied as before.** Make a tabs hunt, add nothing, and switch it to
   files: its spreadsheet moves into a new folder and is renamed "<hunt> Reference". Switch
   it back: the spreadsheet comes back out with the hunt's name and the folder is deleted.
8. **Deleting a switched hunt.** Delete the hunt from check 4. Its folder goes, with the
   hunt's spreadsheet, the solved spreadsheet and the puzzle files in it; nothing is left
   in Drive.
9. **Sharing.** With a Google account linked, a new team member is given access to a
   switched hunt's folder and can open both a tab of the hunt's spreadsheet and a puzzle's
   own file.
10. `!reconcile` reports no drift on each hunt after its switch.
11. **Hunts that were never switched are unchanged**: a tabs hunt and a files hunt made
    before this work keep working, and `!reconcile` reports no drift on either.
