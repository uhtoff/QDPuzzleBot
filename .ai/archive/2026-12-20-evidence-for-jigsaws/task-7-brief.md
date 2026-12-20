### Task 7: The Image column appears only once a roll-up has an image (amendment, 2026-12-19)

**Files:** `bot/cogs/puzzles_gsheet.py` (`_own_table_header`, `_upgrade_contribution_image_column`, `render_contribution`), tests in `tests/test_contribution_table_requests.py` and the files Task 5 changed, `docs/hand-tests/2026-12-19-rollup-image-column.md`.

**Rule (spec "When a roll-up gets the column"):** created at 4 columns; upgraded on the first render whose evidence includes an item with a non-empty `image_url`; never removed.

- [ ] Creation and promote use the 4-column legacy header again for non-mini targets (`_own_table_header`); promote opens 4. The 5-name header is only reached by upgrade.
- [ ] `_upgrade_contribution_image_column(..., has_image: bool)`: with `has_image` False it returns False, sends nothing, does no header read and does **not** record the memo (the next render with an image must still upgrade). `render_contribution` passes `any(e.get("image_url") for e in evidence)`.
- [ ] Tests: new target → 4-column Table; legacy Table + evidence without image → no read, no batch, 4-cell rows; same Table, next render with an image → upgrade sent, 5-cell rows; an upgraded Table whose image is later removed keeps 5 cells (Image blank); promote of a non-mini target opens 4; demote still reads the real width. Restate Task 5's changed tests whose expectations move back to 4 with the reason (creation width reverted by the user's rule).
- [ ] Hand-test: setup gains "a target with no image evidence stays 4 columns" before check 1; check 5 becomes "a brand-new target's roll-up is created with 4 columns; attaching an image evidence adds Image".
- [ ] Commit `feat(rollup): the Image column appears only once a roll-up has an image to show`

### Final verification

- [ ] `timeout 600 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1` (AGENTS.md form); 0 failed, skipped count unchanged from staging.
- [ ] `cd frontend && timeout 300 npx vitest run > /tmp/vitest.log 2>&1` and `npm run build`; PASS, skipped count unchanged.
- [ ] `pipenv run basedpyright bot/` 0 errors; `pipenv run ruff check bot tests` clean.
- [ ] Pre-flight 084 on test and live (`SHOW COLUMNS FROM evidence_items LIKE 'used';` → 0 rows) — hand to the user (Plesk, per memory); push to staging only after.
- [ ] Merge to `staging`; the push deploys to test; run the hand-test script.
