### Task 5: Commands, routes, payload, drawer

**Files:**
- Modify: `bot/cogs/puzzles.py` (`rebuild_matching` near 1535, `remove_sheet` near 2187), `bot/web/actions.py` (the sheet delete route near 500), `bot/web/data.py` (the extra-sheets query near 664), `frontend/src/types.ts`, `frontend/src/components/PuzzleDrawer.tsx`
- Test: `tests/test_given_matching_tab_commands.py` (new), `tests/test_web_given_matching_tab.py` (new), the payload test files, a drawer test beside the existing ones

**Behaviour and exact copy:**

| Case | Result |
|---|---|
| `!rebuild_matching` in the channel of a puzzle that holds given answers (organiser, as today) | awaits `refresh_given_matching_tab(hunt, puzzle, rewrite_header_rows=True)`; replies `:white_check_mark: Matching tab for Soup Test reconciled.`; with problems `:warning: Matching tab for Soup Test only partly reconciled: <problems joined with "; ">`; on an exception `:warning: Failed to reconcile the matching tab for Soup Test. Run \`!rebuild_matching\` again to finish.` |
| `!rebuild_matching` anywhere else, or in a mini's thread | today's behaviour, unchanged (the hunt's tab) |
| `!remove_sheet` naming the matching tab | `:x: The matching tab belongs to this puzzle's given answers and can't be removed.` |
| `DELETE /api/puzzles/<id>/sheets/<sheet_id>` for it | 400 `{"error": "matching_sheet"}` |
| Board payload, each item of a puzzle's `sheets` | gains `"matching": bool` |
| Drawer | no remove control on a sheet whose `matching` is true (as for `manual`); nothing else changes |
| `friendlyError` | `matching_sheet`: "The matching tab belongs to this puzzle's given answers and can't be removed." |

- [ ] **Step 1: Failing tests** for each row, with a second, ordinary extra sheet beside the matching one in every test so removing or flagging the wrong one fails.
- [ ] **Step 2: Run, expect failures. Step 3: Implement.** `!rebuild_matching` holds no puzzle lock today and takes none here; the refresh takes its own lock.
- [ ] **Step 4: Run the new files with `tests/test_web_route_gating.py`, the payload tests and the matching command tests; `npm test`, `npm run build`; then the full suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** (`feat(answers): !rebuild_matching in a puzzle's channel; the matching tab cannot be removed`)

---

