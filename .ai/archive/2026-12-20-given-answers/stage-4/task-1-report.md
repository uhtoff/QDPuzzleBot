# Task 1 report

Built: `rebuild_given_matching` in bot/web/actions.py (just before `_PlacementError`, after `set_given_expected`): POST /api/puzzles/<id>/given_matching/rebuild, organiser tier, no puzzle lock, loads the puzzle, 404 puzzle_not_found, 400 no_given_answers (mini, or no given answers and no matching extra), awaits refresh_given_matching_tab(hunt, puzzle, rewrite_header_rows=True), 200 {"ok":true,"problems":[...]}, audit `given_matching_rebuild` (detail "Soup Test: 1 problem" / "ok") only on success. No board push (rebuild_rollup does _notify_board unconditionally; the refresh announces its own new tab, per brief).
rebuild_rollup on failure: generic Exception -> logger.exception, returns 200 {"ok": false, "error": "internal_error"}, no audit (it also maps discord errors via _discord_error_response; I matched only the generic branch since the refresh raises Sheets errors). I did the same.
set_given_expected: every `bad_count` body (two range checks, and the service ValueError fallback slug) gains "max": 200. The literal 200 was already inline in the route (no constant).
RED: 15 failed (6 new route tests, 6 bad_count params, 3 gating census). GREEN: 121 passed (3 files). Added test_rebuild_is_organiser_only (patches require_organiser to refuse).
Mutations: (a) puzzle_lock around the await -> test_rebuild_holds_no_puzzle_lock_while_it_awaits red; (b) rewrite_header_rows=False -> test_rebuild_awaits_the_refresh_with_header_rows_and_returns_its_problems red. Both restored.
Pre-existing tests touched: tests/test_web_given_placements.py test_expected_bad_count (body now includes "max": 200, a stated contract change); tests/test_web_route_gating.py EXPECTED gained the route.
Full suite 6173 passed; ruff clean; basedpyright 0 errors.
Concerns: none.
