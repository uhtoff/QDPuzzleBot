### Task 1: Store

**Files:**
- Modify: `bot/store/mysqldb.py` (beside the stage 1 given writers near line 1327; `MySQLTagGroupJsonDb` near `get_minimeta_group`, line 717)
- Test: `tests/test_given_placements_store.py` (new, LIVE `puzzlebot_test`; helpers and `try/finally` teardown as in `tests/test_given_answers_store.py`; add it to the Live-DB list in `AGENTS.md`, keeping the two columns aligned)

**Interfaces:**
- Produces, on `PuzzleJsonDb`:
  - `place_given(puzzle_id: int, answer_id: int, group_id: int, *, only: bool) -> bool` (True if anything changed; `only` removes the answer's other placements; also clears the answer's `feeds_nothing`)
  - `unplace_given(puzzle_id: int, answer_id: int, group_id: int) -> bool`
  - `clear_given_placements(puzzle_id: int, answer_id: int) -> int` (rows removed)
  - `set_given_feeds_nothing(puzzle_id: int, answer_id: int, on: bool) -> bool` (`on` also removes every placement of the answer)
- Produces, on `TagGroupJsonDb`:
  - `get_given_groups(parent_id: int) -> dict[int, TagGroupData]`: the `Minimeta` groups whose target puzzle is a mini of `parent_id`, keyed by the mini's puzzle id.
- Each writer returns False / 0 and writes nothing when `answer_id` is not a given answer of `puzzle_id`.

- [ ] **Step 1: Write the failing tests**

Fixture, built by SQL in the test: parent P with given answers ARIEL, BAKER and own answer PLUM; minis M1, M2 (each with a `subpuzzle` tag into P's `Minimeta` group); hidden groups G1 (target M1) and G2 (target M2), each `Minimeta` with a `target` tag.

```python
def test_place_adds_and_only_moves():
    assert PuzzleJsonDb.place_given(P, ariel, G1, only=False) is True
    assert PuzzleJsonDb.place_given(P, ariel, G2, only=False) is True
    assert _placements(ariel) == [G1, G2]
    assert PuzzleJsonDb.place_given(P, ariel, G2, only=True) is True
    assert _placements(ariel) == [G2]
    assert _placements(baker) == []                      # the other answer is untouched

def test_place_again_changes_nothing():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    assert PuzzleJsonDb.place_given(P, ariel, G1, only=False) is False

def test_place_clears_feeds_nothing():
    PuzzleJsonDb.set_given_feeds_nothing(P, ariel, True)
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    assert _feeds_nothing(ariel) is False

def test_feeds_nothing_on_removes_placements_and_off_restores_nothing():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    assert PuzzleJsonDb.set_given_feeds_nothing(P, ariel, True) is True
    assert (_feeds_nothing(ariel), _placements(ariel)) == (True, [])
    assert PuzzleJsonDb.set_given_feeds_nothing(P, ariel, False) is True
    assert _placements(ariel) == []

def test_unplace_and_clear():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False); PuzzleJsonDb.place_given(P, ariel, G2, only=False)
    assert PuzzleJsonDb.unplace_given(P, ariel, G1) is True
    assert PuzzleJsonDb.unplace_given(P, ariel, G1) is False
    assert PuzzleJsonDb.clear_given_placements(P, ariel) == 1

def test_writers_refuse_an_own_answer_and_another_puzzles_answer():
    assert PuzzleJsonDb.place_given(P, plum, G1, only=False) is False
    assert PuzzleJsonDb.place_given(OTHER, ariel, G1, only=False) is False
    assert PuzzleJsonDb.set_given_feeds_nothing(P, plum, True) is False
    assert _placements(plum) == [] and _feeds_nothing(plum) is False

def test_hydrate_carries_given_placements():
    PuzzleJsonDb.place_given(P, ariel, G2, only=False)
    p = PuzzleJsonDb.get_by_attr(id=P)
    assert [(a.answer, a.placements) for a in p.given_answers] == [("ARIEL", [G2]), ("BAKER", [])]

def test_own_answer_commit_leaves_given_placements_alone():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    p = PuzzleJsonDb.get_by_attr(id=P); p.answers = []; p.answers_dirty = True; PuzzleJsonDb.commit(p)
    assert _placements(ariel) == [G1]

def test_deleting_the_group_removes_its_placements_and_keeps_the_answer():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    TagGroupJsonDb.delete(G1)
    assert _placements(ariel) == [] and _given_texts(P) == ["ARIEL", "BAKER"]

def test_get_given_groups_is_keyed_by_mini_and_leaves_the_parents_group_out():
    assert {m: g.id for m, g in TagGroupJsonDb.get_given_groups(P).items()} == {M1: G1, M2: G2}
    assert TagGroupJsonDb.get_given_groups(OTHER) == {}
```

- [ ] **Step 2: Run, expect failures on the missing methods.**

Run: `timeout 120 $PY -m pytest tests/test_given_placements_store.py -q > /tmp/given2-t1.log 2>&1`

- [ ] **Step 3: Implement**

Every writer's statements are scoped through `puzzle_answers` on `puzzle_id = %s` and `` `given` = 1 `` (an `INSERT ... SELECT` from `puzzle_answers`, or a `DELETE ... WHERE answer_id IN (SELECT ...)`); use `INSERT IGNORE`-free SQL that runs on both servers (check for the row first, or `ON DUPLICATE KEY UPDATE`). `get_given_groups` uses the helpers in `bot/store/subpuzzle_sql.py` to find the minis of `parent_id`.

- [ ] **Step 4: Run the new file with `tests/test_given_answers_store.py`, `tests/test_answer_placements_store.py` and `tests/test_given_sql_guard.py`; expect pass.** Prove `test_writers_refuse_an_own_answer_and_another_puzzles_answer` by mutation (drop the `` `given` = 1 `` scope from `place_given`, see red, restore by editing back).

- [ ] **Step 5: Commit** (`feat(answers): store writers for a given answer's placements; a parent's minis' hidden groups`)

---

