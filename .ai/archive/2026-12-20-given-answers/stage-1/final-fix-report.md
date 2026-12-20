# Final-fix report (given answers stage 1)

1. Audit detail: bot/web/actions.py `_audit_detail` helper (cap 255, ends with an ellipsis if cut); used by add (`"N: " + items`), edit (new text), remove (removed text). Tests in tests/test_web_given.py: 45-item add (starts `45: `, <=255), short add exact `2: ARIEL, BAKER`, long edit <=255. (Edit's detail is the new text only, as before; the cap is applied.)
2. bot/core/given.py `GivenTooLong(AnswerTooLong)` with `.item`; parse_given raises it. Cog `_too_long_given_text` deleted, uses `exc.item[:20]`. Web add 400 gains `item`. frontend/src/api.ts friendlyError uses item when present; unchanged wording otherwise. Tests: test_given_rules (long item second of three), existing cog test unchanged and green, web `item` assertion, api.test.ts with-item case (the without-item case is the existing test).
3. tests/test_given_sql_guard.py (ast scan of bot/**/*.py; allow-list for the `_hydrate_answers` placements join, plus a stale-entry check); comment added at that statement in bot/store/mysqldb.py. Mutation: removed `AND given = 0` from the commit-reconcile DELETE -> guard failed naming bot/store/mysqldb.py:1546; restored (diff of mysqldb.py is only the new comment).
4. tests/test_given_does_not_count.py. Deviation: expected = 3, not 2, because with 2 the `solve_shortfall(.., "PEAR")` is None both ways and could not catch a count that included given answers; with 3 it is (2, 3). Pinned: (1, "PLUM", "1 of 3", True, (2, 3)), equal to the no-given puzzle.
5. api.ts: JSDoc moved back above givenOptions; givenErrorToasts keeps its own comment.
6. docs/PLANS.md check 8 line re-wrapped, no wording change.

Gates: pytest tests/ 5916 passed, 0 skipped; ruff All checks passed; basedpyright 0 errors; npm test 977 passed; npm run build ok.
