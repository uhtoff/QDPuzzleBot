### Task 5: Web routes

**Files:**
- Modify: `bot/web/actions.py` (beside `edit_puzzle_answer`, near line 759)
- Test: `tests/test_web_given.py` (new; follow `tests/test_web_answers.py`)

**Interfaces:**
- Consumes: Tasks 2 and 3; `_route_ctx(_visible_hunt_for_puzzle(puzzle_id))` and `puzzle_lock(puzzle_id)` as `_answer_write_route` uses them, with the same permission and audit calls (audit names `given_add`, `given_edit`, `given_remove`). `_answer_write_route` itself is not reused: its tail presents an answer write, and nothing is presented here.
- Produces:

| Route | Body | 200 | Errors |
|---|---|---|---|
| `POST /api/puzzles/<int:puzzle_id>/given` | `{"text": str, "duplicates": "ask" \| "all" \| "skip"}` (default `ask`) | `{"added": n, "given_answers": [...]}` in the payload shape of Task 1 | 409 `{"error": "given_duplicates", "duplicates": [...]}` (mode `ask` and some found; nothing written); 400 `bad_given` (nothing parsed), `answer_too_long`, `too_many_given` with `"max": 200`, `given_on_mini`; 404 `puzzle_not_found` |
| `PATCH /api/puzzles/<int:puzzle_id>/given/<int:answer_id>` | `{"answer": str, "confirm_duplicate": bool}` | `{"given_answers": [...]}` | 409 `given_duplicate` (unless confirmed); 400 `bad_answer`, `answer_too_long`; 404 `given_not_found` |
| `DELETE /api/puzzles/<int:puzzle_id>/given/<int:answer_id>` | none | `{"given_answers": [...]}` | 404 `given_not_found` |

- [ ] **Step 1: Write the failing tests**: one per cell of the errors column, one per success, plus:

```python
async def test_post_skip_when_all_are_duplicates_returns_added_zero():
    # list: ARIEL; body {"text": "ARIEL", "duplicates": "skip"}
    assert (status, body["added"]) == (200, 0)
    service.add_given_answers.assert_not_awaited()

async def test_post_checks_duplicates_inside_the_lock():
    # the puzzle is loaded after puzzle_lock is entered, and that copy's list is what is compared
```

- [ ] **Step 2: Run, expect failures**

Run: `timeout 60 pipenv run python -m pytest tests/test_web_given.py -q > /tmp/test.log 2>&1`

- [ ] **Step 3: Implement the three routes**, sharing one small helper for the ctx, lock, load and audit.

- [ ] **Step 4: Run, expect pass**

- [ ] **Step 5: Commit** (`feat(web): routes to add, edit and remove given answers`)

---

