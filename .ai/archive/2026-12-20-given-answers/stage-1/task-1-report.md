# Task 1 report: the mark and the store split

Status: DONE_WITH_CONCERNS (environment note only).

## Implemented
- migrations/081_given_answers.sql: `given TINYINT(1) NOT NULL DEFAULT 0` on puzzle_answers (applied locally to puzzlebot_test).
- PuzzleData.given_answers (None = not loaded), added to MySQLPuzzleJsonDb.SPECIAL_ATTR.
- _hydrate_answers splits on `given`; placements attach to both lists.
- commit() reconcile: both DELETEs and the UPDATE carry `given` = 0; INSERT names `given` (0).
- New store methods: get_given_answers, add_given_answers (one INSERT...SELECT per text, position = MAX(given position)+1, atomic per row; autocommit connection, so not a single transaction), update_given_answer, delete_given_answer; all `given` = 1 and puzzle-scoped.
- bot/web/data.py: own-answers and placements queries gain a.`given` = 0; a third query fills `given_answers` (id, answer, position, feeds_nothing) on top-level puzzles only; minis get no key.
- AGENTS.md live-DB list gains test_given_answers_store.py.

## Pre-existing tests touched (reason)
- tests/test_puzzle_answers_store.py: mock hydrate row gained `"given": 0` (the query now selects it); assertion unchanged.
- tests/test_hunt_puzzles_payload.py: _Dispatcher gained a `given` feed; query-count assertion 8 -> 9 (the new given-answers query).
- tests/test_web_mini_reads_live_db.py: expected top-level board entries gained `'given_answers': []` (two entries, minis unchanged).
- bot/cogs/puzzles.py _UNSTORED_SETTING_KEYS: `given_answers` entry (test_update_settings_voice requires every SPECIAL_ATTR key listed).

## TDD
- RED: `python -m pytest tests/test_given_answers_store.py -q` -> 9 failed, 1 passed (AttributeError given_answers / update_given_answer missing; the cascade test passes by FK). Web tests: KeyError 'given_answers'.
- GREEN: 10 passed (store); answer suites + payload 60 passed; full suite 5830 passed; ruff clean; basedpyright 0 errors.

## Mutations
1. Removed `AND given = 0` from the "delete all" branch: test_dirty_commit_clearing_every_own_answer_keeps_given went red (1 failed). Restored.
2. Removed the given/own routing in hydrate: test_hydrate_splits_given_from_own and test_dirty_commit_does_not_touch_a_given_row_through_a_stale_own_id went red (2 failed). Restored (diff against backup empty).

## Concerns
- This worktree has no pipenv venv and Python 3.12 is not installed, so `pipenv run` fails. I ran everything with another worktree's venv (subpuzzle-stage-3, Python 3.13) directly: `~/.local/share/virtualenvs/subpuzzle-stage-3-_PzkyRwr/bin/python -m pytest ...`, and `basedpyright --pythonpath <that python> bot/` (without --pythonpath it reports 109 missing-import errors).
- add_given_answers is per-row atomic, not one transaction (shared autocommit connection, per store comments).
