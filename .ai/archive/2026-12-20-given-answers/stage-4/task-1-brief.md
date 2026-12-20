### Task 1: The rebuild route and error text

**Files:**
- Modify: `bot/web/actions.py` (beside the stage 2 given routes; `set_given_expected`'s `bad_count`), `tests/test_web_route_gating.py`
- Test: `tests/test_web_given_matching_rebuild.py` (new), `tests/test_web_given_placements.py` (the `bad_count` body)

**Interfaces:**
- `POST /api/puzzles/<int:puzzle_id>/given_matching/rebuild`, organiser tier (`_route_ctx(_visible_hunt_for_puzzle(puzzle_id), tier="organiser")`), no body.
  - 200 `{"ok": true, "problems": [str, ...]}` (the refresh's problem lines; empty when clean).
  - 400 `{"error": "no_given_answers"}` when the puzzle is a mini, or holds no given answer and has no matching extra.
  - 404 `puzzle_not_found`. A Sheets failure: handled as `rebuild_rollup` handles one (read it and match its status and body).
  - It takes **no** puzzle lock; it loads the puzzle, then awaits `cog.service.refresh_given_matching_tab(hunt_obj, puzzle, rewrite_header_rows=True)`. Audit name `given_matching_rebuild`, written only on a 200.
- `set_given_expected`'s 400 `bad_count` body gains `"max": 200`.
- Registered in `tests/test_web_route_gating.py`'s `EXPECTED` as `"organiser"`.

- [ ] **Step 1: Failing tests**

```python
async def test_rebuild_awaits_the_refresh_with_header_rows_and_returns_its_problems():
    service.refresh_given_matching_tab.assert_awaited_once_with(hunt, puzzle, rewrite_header_rows=True)
    assert (status, body) == (200, {"ok": True, "problems": ["the GivenAnswers 42 table is missing from the matching tab"]})

async def test_rebuild_holds_no_puzzle_lock_while_it_awaits():
    # the fake refresh asserts _PUZZLE_LOCKS[puzzle.id] is not locked when it runs

async def test_rebuild_refuses_a_mini_and_a_puzzle_with_nothing_to_match():   # 400 no_given_answers, refresh not awaited
async def test_rebuild_is_organiser_only():                                    # the route's tier, as the gating census asserts
async def test_rebuild_audits_only_on_success():
async def test_given_expected_bad_count_carries_its_max():                     # {"error": "bad_count", "max": 200}
```

- [ ] **Step 2: Run, expect failures. Step 3: Implement. Step 4: Run with `tests/test_web_route_gating.py`, `tests/test_web_given_placements.py`; then the full suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** (`feat(web): rebuild a puzzle's matching tab from the dashboard`)

---

