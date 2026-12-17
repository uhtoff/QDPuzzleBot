# Fewer browser tabs in a tabs hunt — design

Approved by the user 2026-12-14. Extension-only; no server change.

## How this works in real life

- In a tabs hunt every puzzle is a sheet (a `#gid=`) of one shared spreadsheet. A browser tab's
  address follows whichever sheet the solver clicks at the bottom (user's screenshots,
  2026-12-14: Plain `gid=180034197`, Kid `gid=1078932931`, REFERENCE `gid=1050059266`, all in
  one browser tab). So a gid says what a tab shows **now**, not what it was opened for.
- Browser tabs pile up because every link to a puzzle — dashboard "Work on", Discord, the sheet's
  own links — opens a new tab of the same spreadsheet (user: "pile up from clicking links").
  Today the extension deliberately never folds a tabs-mode puzzle (`registry.reuseTarget` returns
  null unless `sheet_mode === "files"` or `hunt_sheet`), and Close solved ignores tabs-mode sheets
  (`closeSolved` filters registry entries to `sheet_mode === "files"`).
- Different puzzles open side by side in separate tabs must keep working (implied by the user
  choosing to stop a new tab only on a matching gid).
  Cost of a wrong fold or close: the solver loses the tab they were looking at (reopenable, but
  annoying); losing their **only** tab of the hunt spreadsheet is worse.

## Goal

Keep the number of browser tabs down in a tabs hunt, mainly by not opening duplicates, then by
letting Close solved tidy tabs sitting on solved sheets.

## Approaches

- **A. One tab of the spreadsheet per window** — any new tab folds into an existing one, which
  switches sheet. Rejected: user wants a new tab stopped only on a matching gid.
- **B. Fold exact duplicates only** — chosen (user, 2026-12-14: "I'd only want that to stop on
  matching gids").
- **C. Close solved for tabs hunts** — chosen as well, as a second part (user: "makes sense to fold
  in close solved as well").

## Part 1 — fold a new tab onto the same sheet

A new tab of the hunt spreadsheet in a tabs hunt folds into an existing tab only if that tab is
showing the **same sheet (same spreadsheet and gid) right now**.

Examples (Scratch 3):

1. A tab is on Kid; click a Kid link in Discord → the new tab closes, the Kid tab comes forward.
2. A tab is on Kid; click a Plain link → the new tab opens as today.
3. Tab 1 was opened on Plain but the solver has since clicked to Kid in it; click a Plain link →
   the new tab opens (what it shows now counts, not what it was opened on).

Rules:

- Uses the existing fold machinery (`maybeReuse` → `foldDuplicate`, the 30 s new-tab candidacy in
  `lib/tabUpdate.js`, `moveIntoGroup`, the serialised `reuseChain`). Unchanged: a window's only tab
  is never closed; a tab that moved on during the fold is left alone.
- **My call:** other windows count, as in files hunts (the matching tab is focused in its window).
- **My call:** the existing tab's gid is read from its **live** URL (`chrome.tabs.get` +
  `parseSheetUrl`), not only from the registry, which lags a sheet click; the `stillTarget`
  re-check compares the gid as well as the spreadsheet.
- A new tab with no gid in its address is never a tabs-mode fold candidate (Sheets rewrites it to
  some gid as it loads; that rewrite falls under the existing candidacy rules — the builder checks
  the new-tab lookup uses the gid the tab settles on, not a transient one).
- Unchanged: files hunts; the hunt-sheet rule (a REFERENCE / Meta Matching link folds into a tab
  on a non-puzzle sheet and switches it). A tabs-mode puzzle tab is still never the target for a
  hunt-sheet link, and a hunt-sheet link never folds into a puzzle tab.

## Part 2 — Close solved in a tabs hunt

Close solved also closes, for the pressed hunt, tabs whose **current** sheet is a solved tabs-mode
puzzle's.

Examples (Scratch 3, Plain solved):

1. Tab 1 on Plain, tab 2 on Kid → tab 1 closes.
2. Both on Plain → one closes, one stays.
3. A tab opened for Plain, since switched to Kid → stays.

Rules:

- **Always keep one tab of the hunt spreadsheet**: if every open tab of that spreadsheet (across
  windows) would close, keep one (my call: the most recently used, by `lastAccessed`, as board
  reuse already does). Counted per spreadsheet id. Existing rule still applies: a window is never
  left empty.
- Supersedes, for tabs-mode puzzle sheets, the 2026-12-09 rule pinned in `backgroundFold.test.js`
  ("never closes a tabs hunt's spreadsheet"): the spreadsheet itself is still never left without a tab.
- Re-check before closing, as for files sheets (`shouldCloseTab` / `closeVerdict`), but also on the
  gid: a tab that has moved to another sheet since the lookup is kept.
- Pressed-hunt scoping and the other-hunt skip are as today.
- **Unknown, for the hand test:** with a solved spreadsheet configured, solving moves the sheet
  there and deletes it from the live spreadsheet. What Sheets does to a tab sitting on the
  deleted sheet (error, jumps to another sheet, address keeps the old gid) is not known. Whatever
  it does, the tab is not closed unless its current address resolves to a solved puzzle.

## Not doing

- Hiding or closing the sheet tabs inside the spreadsheet (a server-side change for the whole team).
- Folding a new tab onto a different sheet (approach A).

## Delivery

Two steps, fold first. Vitest coverage in `extension/` for each; README and user-guide wording
(`docs/user-guide.md` "Close solved tabs" and the tabs-hunt paragraph) updated; extension version
bump for release (next after 1.6.1). Hand-test script tracked alongside the plan.

## Left to the builder

Helper names and where the gid comparison lives (`registry.js` vs a small `lib/` helper), and the
exact choice of which tab to keep in Part 2 if the focused-window rule is awkward to read.
