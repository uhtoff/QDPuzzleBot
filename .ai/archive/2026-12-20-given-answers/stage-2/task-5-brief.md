### Task 5: Web routes and payload

**Files:**
- Modify: `bot/web/actions.py` (beside the stage 1 given routes), `bot/web/data.py` (where `given_answers` and `mini_puzzles` are built), `tests/test_web_route_gating.py` (register the routes as the stage 1 given routes are)
- Test: `tests/test_web_given_placements.py` (new), the payload test file used in stage 1

**Interfaces:**

| Route | Body | 200 | Errors |
|---|---|---|---|
| `POST /api/puzzles/<int:puzzle_id>/given/<int:answer_id>/placement` | `{"mini_id": int, "mode": "add" \| "only" \| "remove" \| "clear"}` (`mini_id` not needed for `clear`) | `{"given_answers": [...], "minis": [{"id", "given_expected", "given_expected_confirmed"}]}` | 400 `bad_mode`, `bad_mini` (not a mini of this puzzle), `not_placed`, `given_on_mini`; 404 `puzzle_not_found`, `given_not_found` |
| `POST /api/puzzles/<int:puzzle_id>/given/<int:answer_id>/feeds_nothing` | `{"on": bool}` | same | 400 `bad_request`; 404 as above |
| `POST /api/puzzles/<int:mini_id>/given_expected` | `{"count": 1..200 \| null, "guess": bool}` | `{"given_expected", "given_expected_confirmed"}` | 400 `bad_count`, `not_a_mini`, `no_given_answers`; 404 `puzzle_not_found` |

- The first two hold `puzzles_lock(with_minis_lock_ids(puzzle_id))`; the third holds `puzzle_lock(mini_id)`. Puzzles are loaded after the lock is entered. Same visibility check and audit pattern as the stage 1 given routes (audit names `given_placement`, `given_feeds_nothing`, `given_expected`; details through `_audit_detail`).
- Payload (`bot/web/data.py`):
  - each item of a puzzle's `given_answers` gains `"placed_on": [mini puzzle ids]` (mini-number order), and its `feeds_nothing` stays;
  - each item of `mini_puzzles` gains `"given_expected": int | null` and `"given_expected_confirmed": bool` (null and true when the mini has no hidden group);
  - no hidden group appears anywhere else in the payload, and the hunt's groups, their counts and the Unassigned lists are byte-for-byte what they are without given placements.
- The stage 1 route responses' `given_answers` items gain `placed_on` too (one shared builder).

- [ ] **Step 1: Write the failing tests**: one per error cell, one per success, and:

```python
async def test_only_moves_between_minis():
    # ARIEL on Split Pea; POST {"mini_id": oxtail, "mode": "only"}
    service.place_given_answer.assert_awaited_once_with(hunt, parent, oxtail_puzzle, ariel_id, only=True)

async def test_placement_holds_the_parent_and_minis_locks_and_loads_inside():  # enter, load, write, exit

async def test_payload_placed_on_and_given_expected():
    assert [(a["answer"], a["placed_on"]) for a in parent["given_answers"]] == [("ARIEL", [m1]), ("BAKER", [m1, m2]), ("CAROL", [])]
    assert [(m["name"], m["given_expected"], m["given_expected_confirmed"]) for m in parent["mini_puzzles"]] == [
        ("Split Pea", 2, True), ("Oxtail", None, True)]

async def test_payload_groups_are_unchanged_by_given_placements():
    # build the payload for the same hunt with and without the placement rows and the minis' hidden groups:
    # the "groups"/board section and every puzzle's "answers" are equal
```

- [ ] **Step 2: Run, expect failures.** `timeout 120 $PY -m pytest tests/test_web_given_placements.py -q > /tmp/given2-t5.log 2>&1`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run with `tests/test_web_given.py`, `tests/test_web_answers.py`, `tests/test_hunt_puzzles_payload.py`, `tests/test_web_route_gating.py`, `tests/test_given_sql_guard.py`; expect pass; then the full suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** (`feat(web): routes to place given answers on minis; payload says where each is placed`)

---

