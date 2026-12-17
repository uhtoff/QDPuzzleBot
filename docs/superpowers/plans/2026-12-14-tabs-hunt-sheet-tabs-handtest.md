# Hand test: fewer browser tabs in a tabs hunt

Spec: `docs/superpowers/specs/2026-12-14-tabs-hunt-sheet-tabs-design.md`.
Plan: `docs/superpowers/plans/2026-12-14-tabs-hunt-sheet-tabs.md`.

**Run 2026-12-17 on fedora (Chrome, unpacked build from staging 5fee25ce): all 7 checks passed.**
Check 7: when a solve moved the sheet to the solved spreadsheet, the extension saw that the open tab
now showed another puzzle. One puzzle page once failed to close and then closed on a retry; cause
unknown (probably opened before the build was reloaded). Ruled the same day: the "keep the last tab"
rule stays for the hunt's live spreadsheet, but the solved spreadsheet's last tab may close
(follow-up commit, not in the build tested).

## Setup

1. On the build host, from this branch: `cd extension && bash package.sh` (builds
   `dist/puzzle-chat-<version>.zip`). Copy it to your machine and expand it, then load it
   unpacked over your usual folder (stetson `$HOME\puzzbot-ext`; fedora
   `C:\Users\russh\Puzzle Chat Chrome`). Do not use a new folder for each version. Reload any open
   dashboard tabs.
2. On test (puzzbot.com), use a hunt whose sheets are tabs of **one spreadsheet** (e.g. Scratch 3)
   with two unsolved puzzles, **Plain** and **Kid**. For checks 1–6 the hunt should have **no
   solved spreadsheet** set.
3. Open that hunt's board in one tab. Close every other tab of the hunt spreadsheet.

## Checks

Do the folding checks first: they depend on how Sheets really rewrites its addresses, which the
automated tests can only mock.

1. Open Kid's sheet (dashboard "Work on this puzzle"). Then click Kid's sheet link in Discord.
   **Expect:** no second tab. Your Kid tab comes forward.
2. With only the Kid tab open, click Plain's sheet link in Discord.
   **Expect:** a new tab opens on Plain. The Kid tab is unchanged.
3. In the Plain tab, click the **Kid** sheet tab at the bottom (the tab now shows Kid). Click
   Plain's link in Discord.
   **Expect:** a new tab opens on Plain, because no tab was showing Plain any more. You now
   have two tabs on Kid and one on Plain.
4. Click Kid's REFERENCE link (or any REFERENCE link) while a tab shows Kid.
   **Expect:** it is not folded into the Kid tab. If a tab is already on REFERENCE, you are
   switched to that one.
5. Solve Plain. Make sure one tab shows Plain and another shows Kid. Press **Close solved tabs**
   on the board.
   **Expect:** the Plain tab closes and the Kid tab stays.
6. Open Plain in two tabs (unsolve and re-solve Plain first if it moved). Click Kid's sheet tab
   in neither, so **every** tab of the spreadsheet is on Plain. Press **Close solved tabs**.
   **Expect:** one Plain tab closes and one stays (the one you used last).
7. Set a solved spreadsheet for the hunt. Open Kid in a tab, solve Kid, and **watch that tab**:
   note what Sheets shows and what its address becomes. Then press **Close solved tabs** and
   note what happened.
   **Expect:** unknown. This check is the point: record what Sheets did. The tab may stay,
   because its address no longer names a solved puzzle's sheet.

If anything surprises you, the extension's debug log (`fold.*`, `close.item`, `close.closed`)
says why it folded, kept or closed each tab.
