### Task 6: Docs, hand-test script, gates

**Files:**
- Modify: `docs/commands.md`, `docs/user-guide.md`, `AGENTS.md`, `docs/PLANS.md`

- [ ] **Step 1: `docs/commands.md`**: `!rebuild_matching` in a puzzle's channel; `!remove_sheet` and the matching tab.
- [ ] **Step 2: `docs/user-guide.md`**: in "Given answers": the matching tab (where it is, the two tables, grey rows, the Notes column and adding your own columns after it, the filter tip, that it follows the puzzle and stays when everything is placed, not renaming its tables). Build-check the guide.
- [ ] **Step 3: `AGENTS.md`**: the matching tab is an `additional_sheets` row with `given_matching = 1`; its Tables are named from the page id and found by name; `MatchingLayout`; the refresh is scheduled, never awaited, from the given seams and `refresh_parent_rollup`; header writers skip it.
- [ ] **Step 4: `docs/PLANS.md`**: "Given answers, stage 3: to check on test", written from the code and marked as not run, continuing after the stage 2 script. It needs a real spreadsheet, so every check is first-hand: the tab appears beside the puzzle's own after `!add_given` (tabs hunt and files hunt); the two tables' rows after placing, moving, `!feeders`, `!feeds_nothing`; a typed note stays with its row through a move and an edit; a solver-added column after Notes survives; grey rows; row 1 totals; the filter and the hidden-row warning; renaming a Table from its pill and `!rebuild_matching`; deleting the tab by hand, then any placement; renaming the puzzle and a mini; solving the puzzle in a tabs hunt with a solved spreadsheet (tab moves, still refreshes) and unsolving; `!remove_sheet` refused; deleting a mini; deleting the puzzle; the pre-flight and post-check for migration 082; and a count of Sheets calls from the log for 10 quick placements.
- [ ] **Step 5: Final gates**: full pytest, ruff, basedpyright, `npm test`, `npm run build`; report each result line and the skipped counts.
- [ ] **Step 6: Commit** (`docs(answers): given answers stage 3: the matching tab, hand-test script`)
- [ ] **Step 7: Stop.** Report what was built, the gate results and the commit ids.
