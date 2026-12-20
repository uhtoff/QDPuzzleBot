# Task 3 report: evidence "used" marking

Status: DONE. Commit: see `git log -1` (feat(evidence): store a used marking per item (migration 084)).

## Implemented
- migrations/084_evidence_used.sql: `used TINYINT(1) NULL DEFAULT NULL AFTER media_id`, 083-style header. Applied to puzzlebot_test ("Applying 084_evidence_used.sql ... done").
- EvidenceData.used Optional[bool]; import_dict coerces 0/1 to bool.
- MySQLEvidenceDb.set_used(item_id, used) (shape of update_media); reached via EvidenceJsonDb, no wiring needed.
- data.py evidence payload key "used"; PATCH accepts `used` true/false/null, else 400 bad_used before any write (identity check, so 1/0/"yes" refused); response includes "used".
- update_evidence: used-only body skips refresh_target_for_puzzle, refresh_evidence_safe, refresh_pins_for_puzzles; _notify_board and _audit kept. used plus other keys behaves as before and also sets used.

## Tests
- tests/test_evidence_web.py: stored+echoed (3 values), bad_used (6 values, no write incl. note), used-only no refreshes but notify, used+note refreshes, payload per item (True/False/None on three items).
- tests/test_evidence_used_live_db.py: live round trip None/True/False/None, missing id -> None.
- Existing fixtures that build evidence SimpleNamespaces got `used=None` (4 test files), since serializer/response now read item.used.

## TDD
RED: route tests failed (11 failed) before actions.py change. Caveat: I wrote the store/data.py code before the tests (ordering slip), so store/payload tests were never seen red; they would fail without the code. Mutation: removing `not used_only` from the refresh condition turned test_a_used_only_patch_refreshes_nothing_but_still_notifies red; restored.
GREEN: focused 98 passed. Full suite: 6228 passed, 0 skipped lines reported (no skips). basedpyright 0 errors; ruff clean.

## Concerns
- The worktree venv was empty; ran `pipenv sync --dev` first.
- The pins-refresh condition already excluded used-only (no media_id/note key); `not used_only` added for explicitness.
