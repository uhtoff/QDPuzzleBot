# Task 5 report: web routes and payload

Built: three routes in bot/web/actions.py (place_given, set_given_feeds_nothing, set_given_expected), shared builders `_given_payload(puzzle, placed_on)`, `_given_minis_payload`, `_given_state`; `_given_route` gained `with_minis=` (puzzles_lock(with_minis_lock_ids)). Payload fields in bot/web/data.py (given_answers[].placed_on; mini_puzzles[].given_expected / given_expected_confirmed).

Rulings: 1 locks (place/feeds: puzzles_lock(with_minis_lock_ids); expected: puzzle_lock(mini_id)); 2 mini picked from cog.service.get_minis(parent.id) inside the lock, parent loaded inside; 3-4 slugs per brief; 5 shared builder, stage 1 items gain placed_on; 6 two new queries (hidden Minimeta groups of hunt; given placements), 9 -> 11 queries; 7 fake-dispatcher anti-goal test + live test; 8 audit names/details; 9 routes registered in UNGATED_BY_DECISION.

Pre-existing tests changed: test_web_given.py (key set gains placed_on; fixture sets given_placed_on={}), test_web_answers.py (key set), test_hunt_puzzles_payload.py (dispatcher branches; query count 9 -> 11), test_web_mini_reads_live_db.py (two new keys on each expected mini), test_web_route_gating.py (registry). No assertion weakened; only keys added.

Mutations: (a) mini looked up by id instead of picked from get_minis: 6 tests red (add/only/remove/bad_mini[999]/lock order/read-inside-lock). (b) placed_on emits hidden group id: test_payload_placed_on_and_given_expected and the live test red.

Results: new file 30 tests pass; full suite 6043 passed, 0 skipped; ruff clean; basedpyright 0 errors.

## Fix round 1

- bot/store/mysqldb.py `get_given_answers`: now returns placements (one extra query, scoped by `puzzle_id` and `given` = 1; sorted). Docstring updated.
- bot/core/puzzle_service.py `_reload_given`: uses `PuzzleJsonDb.get_given_answers` instead of a full `get_by_attr` load. Stage 1 seams already used that reader, so they now carry placements. Nothing else on the parent was relied upon from the full load.
- bot/web/actions.py `_given_minis_payload(parent_id, minis)`: uses the parent's id (Minor).
- Tests: tests/test_given_placements_store.py (placements returned; own answers' placements never appear), tests/test_given_mini_group_lifecycle.py (real service: place, edit, add, remove keep `given_placed_on`), tests/test_service_given_placements.py (reload test points at `get_given_answers`, asserts no `get_by_attr`; fixture stubs the reader).
- Focused 8 files: 136 passed. Full suite: 6045 passed, 0 skipped. ruff clean; basedpyright 0 errors.
- Mutation (skip the placements read in get_given_answers): the new lifecycle test and the new store test went red; restored.
- Query count per placement reload: about 8 (full puzzle load) before, 2 after.
