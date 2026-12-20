# Task 5 report

Built:
- bot/cogs/puzzles.py `rebuild_matching`: puzzle branch (puzzle exists, not a mini, has given answers or a `given_matching` extra in `puzzle.additional_sheets`) awaits `refresh_given_matching_tab(hunt, puzzle, rewrite_header_rows=True)`; three replies verbatim. Else old body. No `with_puzzle_mutex` (comment says why).
- `remove_sheet` command (by number is its only form): catches `RuntimeError("matching_sheet")` -> refusal line; other RuntimeErrors re-raised.
- bot/web/actions.py DELETE sheet route: `matching_sheet` -> 400, before the audit; others stay 404.
- bot/web/data.py: query selects `s.given_matching`; each sheet item gains `"matching"`. Minis go through the same loop (gain it); hunt-level sheets use a separate builder, unchanged.
- Frontend: `matching?: boolean` in types.ts; drawer remove hidden when `s.matching`; `friendlyError` line.
Rulings: all met as written (cog gate uses puzzle.additional_sheets, no store call).

Tests: tests/test_given_matching_tab_commands.py (9), tests/test_web_given_matching_tab.py (3), new payload test, frontend/src/components/PuzzleDrawer.sheets.test.tsx (3; Mantine Drawer mocked to render inline since portals don't server-render). Lock assertion: `__wrapped__` present on remove_sheet, absent on rebuild_matching.
RED: 7 failed (command x5, web x1, payload x1) before implementation; drawer 1 failed (expected 2 to be 1) with the fix reverted.
Mutations: (a) rewrite_header_rows=False -> test_puzzle_branch_rewrites_given_tab_and_not_the_hunts red; (b) flag from solver_tab -> test_the_given_matching_tab_is_flagged_and_only_it red; (c) hide for all -> all 3 drawer tests red.
Pre-existing touched: tests/test_hunt_puzzles_payload.py — added `"given_matching": 0/1` to the 8 fake sheet rows (the query now selects it; real rows always have it). No census changed.
Results: full suite 6141 passed, 0 skipped; ruff clean; basedpyright 0 errors; npm test 985 passed (82 files); npm build ok.
