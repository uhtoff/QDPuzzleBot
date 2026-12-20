### Task 5: Image column in contribution rows (new Tables)

**Files:**
- Modify: `bot/core/contribution.py` (`contribution_rows`)
- Modify: `bot/core/puzzle_service.py:~1475` (evidence dicts), `bot/core/puzzle_service.py:224` (`evidence_cell_content` stays; add a sibling)
- Modify: `bot/cogs/puzzles_gsheet.py:1627` (`CONTRIBUTION_HEADER`), `render_contribution` (~2828)
- Test: `tests/test_contribution.py`, `tests/test_contribution_table_requests.py`

**Interfaces:**
- Produces: `evidence_image_url(item) -> str` in `puzzle_service.py` = `f"{base}/api/media/{media_id}"` or `""` (no media or no `web_frontend_url`); `evidence_cell_content` reuses it.
- Produces: evidence dicts gain `"note": str` and `"image_url": str` (keep `"content"` for the old layout).
- Produces: `contribution_rows(tag_group_id, members, evidence, link_for=None, image_column: bool = True)`. With `image_column=True` every row has 5 cells: evidence rows `[key, name, "Information", e["note"], Link("image", url) if url else ""]`, all others `""` in position 4. With `False`, today's 4-cell rows (`e["content"]`), unchanged.
- Produces: `GoogleSheets.CONTRIBUTION_HEADER = ["key", "Source", "Type", "Content", "Image"]`; `GoogleSheets.LEGACY_CONTRIBUTION_HEADER = ["key", "Source", "Type", "Content"]`.
- Produces: `contribution_has_image(header: list[str]) -> bool` in `bot/core/contribution.py` — true when `"Image"` is the cell right after `"Content"`.

- [ ] **Step 1: Failing tests** (`test_contribution.py`):
  - evidence with note "is blue" and url → row `[..., "is blue", Link("image", url)]`.
  - evidence without image → `[..., "near water", ""]`.
  - a feeds row and a none row have `""` at index 4 and length 5.
  - `image_column=False` → existing expectations, byte-for-byte (keep the current tests passing under that flag).
  - `contribution_has_image(["key","Source","Type","Content","Image","Theory"])` true; `["key","Source","Type","Content","Theory"]` false; `["key","Answer","Length","Notes"]` false.
- [ ] **Step 2: Run**; FAIL.
- [ ] **Step 3: Implement.** In `render_contribution`, pass `data_col_count=len(CONTRIBUTION_HEADER)` and `rows_for_header=lambda h: None if contribution_has_image(h) else (contribution_rows(..., image_column=False), 4)`. Mirror `feeders_layout` at `puzzle_service.py:~6915`.
- [ ] **Step 4: Update `test_contribution_table_requests.py`** where it pins the 4-name header: the header is now 5 names. Stated reason in the commit body: new Tables carry the Image column by design; the assertion stays an exact list match.
- [ ] **Step 5: Run** `tests/test_contribution.py tests/test_contribution_table_requests.py tests/test_reconcile.py tests/test_refresh_meta.py tests/test_evidence_informs.py`; PASS. Mutation check: make the legacy branch return 5 cells → the 4-column test goes red; restore.
- [ ] **Step 6: Commit** `feat(rollup): evidence note and image link in separate columns`

