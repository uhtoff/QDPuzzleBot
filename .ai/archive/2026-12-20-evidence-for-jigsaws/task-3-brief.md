### Task 3: Store and route for "used"

**Files:**
- Create: `migrations/084_evidence_used.sql`
- Modify: `bot/store/evidence_data.py` (`EvidenceData`)
- Modify: `bot/web/data.py:~1172` (evidence payload)
- Modify: `bot/web/actions.py` (`update_evidence`, PATCH `/evidence/<int:item_id>`)
- Modify: `bot/store/mysqldb.py` (evidence DAO, next to `update_media`)
- Test: `tests/test_add_evidence_web.py` (or the existing PATCH test file — find with `grep -ln "evidence/.*PATCH\|update_evidence" tests`), plus a migration/store test following `tests/test_subpuzzle_rollups_migration.py`'s pattern

**Interfaces:**
- Produces: column `evidence_items.used TINYINT(1) NULL DEFAULT NULL` (after `media_id`). NULL = follow default, 1 = marked used, 0 = marked not used.
- Produces: `EvidenceData.used: Optional[bool] = None`.
- Produces: `MySQLEvidenceDb.set_used(item_id: int, used: Optional[bool]) -> Optional[EvidenceData]` (same shape as `update_media`).
- Produces: evidence payload key `"used": true | false | null`; PATCH body accepts key `used` with `true|false|null`; any other value → 400 `{"error": "bad_used"}`. Response adds `"used"`.

- [ ] **Step 1: Write the migration** in 083's header style: purpose, spec link, the three meanings, "fails loudly on a second apply", PRE-FLIGHT `SHOW COLUMNS FROM evidence_items LIKE 'used';` expect 0 rows, POST-CHECK `SELECT COUNT(*) FROM evidence_items WHERE used IS NOT NULL;` expect 0. Body: `ALTER TABLE \`evidence_items\` ADD COLUMN \`used\` TINYINT(1) NULL DEFAULT NULL AFTER \`media_id\`;`
- [ ] **Step 2: Apply** to `puzzlebot_test`: `pipenv run python migrate.py migrate`; confirm 084 applied.
- [ ] **Step 3: Failing tests:**
  - store round-trip: `set_used(id, True)` → `get_by_id(id).used is True`; `False` → `False`; `None` → `None`. Assert `True` and `False` read back differently (two values, not one).
  - route: PATCH `{"used": true}` → 200, body `used` true, `EvidenceJsonDb.set_used` called with `(id, True)`; `{"used": null}` → called with `(id, None)`; `{"used": "yes"}` → 400 `bad_used`.
  - route: a used-only PATCH does **not** call `refresh_target_for_puzzle`, `refresh_evidence_safe` or `refresh_pins_for_puzzles`, but does call `_notify_board` (patch targets in `bot.web.actions`).
  - payload: `data.py` serializer includes `"used"`.
- [ ] **Step 4: Run**; FAIL.
- [ ] **Step 5: Implement.** In `update_evidence`, handle `"used" in body` before the refresh block; skip the sheet/pin refreshes when `used` is the only key in the body. Keep the unconditional `_notify_board`.
- [ ] **Step 6: Run** the touched test files plus `tests/test_evidence_*`; PASS. `basedpyright bot/` 0 errors.
- [ ] **Step 7: Commit** `feat(evidence): store a used marking per item (migration 084)`

