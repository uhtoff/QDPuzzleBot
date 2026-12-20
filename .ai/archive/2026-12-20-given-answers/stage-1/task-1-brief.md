### Task 1: The mark and the store split

**Files:**
- Create: `migrations/081_given_answers.sql`
- Modify: `bot/store/puzzle_data.py` (beside `answers`), `bot/store/mysqldb.py` (`SPECIAL_ATTR` near line 944, `_hydrate_answers` near 1268, the answers reconcile in `commit` near 1445), `bot/web/data.py` (the two queries near 681 to 693)
- Test: `tests/test_given_answers_store.py` (new, LIVE `puzzlebot_test`; copy the helpers and the `try/finally` teardown from `tests/test_puzzle_answers_store.py`). Add the file name to the "Live-DB tests" list in `AGENTS.md`.

**Interfaces:**
- Produces:
  - `PuzzleData.given_answers: Optional[List[AnswerData]] = None` (None = not loaded; `[]` after a load with none)
  - `PuzzleJsonDb.add_given_answers(puzzle_id: int, texts: list[str], by: str | None) -> list[AnswerData]`
  - `PuzzleJsonDb.update_given_answer(puzzle_id: int, answer_id: int, text: str) -> bool`
  - `PuzzleJsonDb.delete_given_answer(puzzle_id: int, answer_id: int) -> bool`
  - `PuzzleJsonDb.get_given_answers(puzzle_id: int) -> list[AnswerData]`

- [ ] **Step 1: Write the migration**

```sql
ALTER TABLE `puzzle_answers`
  ADD COLUMN `given` TINYINT(1) NOT NULL DEFAULT 0 AFTER `feeds_nothing`;
```

Header comment, in the style of `077_hunt_team_name.sql`: what the column means (1 = handed out by the puzzle, never one of its own answers; spec path), that a second apply fails loudly on the duplicate column, and these two checks:

```sql
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SHOW COLUMNS FROM puzzle_answers LIKE 'given';
-- POST-CHECK (after the deploy has finished): expect 0.
--   SELECT COUNT(*) FROM puzzle_answers WHERE `given` <> 0;
```

Apply it locally: `pipenv run python migrate.py migrate`.

- [ ] **Step 2: Write the failing store tests**

`_insert_answer` in the new file takes a `given` argument. The tests, by name and assertion:

```python
def test_hydrate_splits_given_from_own():
    # own: PLUM(1), PEAR(2); given: ARIEL(1), BAKER(2)
    p = PuzzleJsonDb.get_by_attr(id=pid)
    assert [a.answer for a in p.answers] == ["PLUM", "PEAR"]
    assert [a.answer for a in p.given_answers] == ["ARIEL", "BAKER"]

def test_puzzle_with_no_given_rows_loads_an_empty_list():
    assert PuzzleJsonDb.get_by_attr(id=pid).given_answers == []

def test_dirty_commit_dropping_one_own_answer_keeps_given():
    p.answers = [p.answers[0]]; p.answers_dirty = True; PuzzleJsonDb.commit(p)
    assert _rows(pid, given=0) == ["PLUM"]
    assert _rows(pid, given=1) == ["ARIEL", "BAKER"]

def test_dirty_commit_clearing_every_own_answer_keeps_given():   # the !unsolve path
    p.answers = []; p.answers_dirty = True; PuzzleJsonDb.commit(p)
    assert _rows(pid, given=0) == []
    assert _rows(pid, given=1) == ["ARIEL", "BAKER"]

def test_add_given_continues_positions_and_marks_rows():
    PuzzleJsonDb.add_given_answers(pid, ["ARIEL", "BAKER"], "sam")
    added = PuzzleJsonDb.add_given_answers(pid, ["CAROL"], "sam")
    assert [(a.answer, a.position) for a in added] == [("CAROL", 3)]
    assert _rows(pid, given=1) == ["ARIEL", "BAKER", "CAROL"]
    assert _rows(pid, given=0) == []

def test_update_and_delete_given_refuse_an_own_answer():
    # own PLUM has id own_id; given ARIEL has id given_id
    assert PuzzleJsonDb.update_given_answer(pid, own_id, "X") is False
    assert PuzzleJsonDb.delete_given_answer(pid, own_id) is False
    assert _rows(pid, given=0) == ["PLUM"]
    assert PuzzleJsonDb.update_given_answer(pid, given_id, "ARIEL B") is True
    assert PuzzleJsonDb.delete_given_answer(pid, given_id) is True

def test_update_and_delete_given_refuse_another_puzzles_row():
    assert PuzzleJsonDb.delete_given_answer(other_pid, given_id) is False

def test_deleting_the_puzzle_deletes_its_given_rows():
    _delete_puzzle(pid); assert _rows(pid, given=1) == []
```

- [ ] **Step 3: Run them, expect failures**

Run: `timeout 120 pipenv run python -m pytest tests/test_given_answers_store.py -q > /tmp/test.log 2>&1`
Expected: errors on the missing attribute and methods.

- [ ] **Step 4: Implement the split in `bot/store/`**

- `PuzzleData.given_answers` beside `answers`, with a comment giving the rule. Add `'given_answers'` to `MySQLPuzzleJsonDb.SPECIAL_ATTR` (the generic `commit()` writes every other field as a column).
- `_hydrate_answers`: select `` `given` `` too; rows with 0 go to `answers`, rows with 1 to `given_answers`; both lists start `[]`. Placements are attached to both (stage 2 reads them).
- The reconcile in `commit`: both `DELETE FROM puzzle_answers` statements gain `` AND `given` = 0 ``; the `UPDATE` gains it too; the `INSERT` names the column with 0.
- The three writers and `get_given_answers`: every statement carries `` WHERE puzzle_id = %s AND `given` = 1 ``; `add_given_answers` numbers positions from the puzzle's current highest given position, in one transaction, and returns the new rows with ids.

- [ ] **Step 5: Run the store tests, expect pass. Then prove the two that guard the anti-goal by mutation.**

Remove `` AND `given` = 0 `` from the "delete all" branch: `test_dirty_commit_clearing_every_own_answer_keeps_given` must go red. Restore by editing the line back. Do the same for the load filter against `test_hydrate_splits_given_from_own`.

- [ ] **Step 6: Board payload, failing test first**

Find the test file that exercises the hunt payload builder in `bot/web/data.py` (start from `tests/test_web_answers.py`) and add, in its style:

```python
async def test_payload_answers_leave_given_rows_out():
    # puzzle 1: own PLUM; given ARIEL, BAKER
    assert [a["answer"] for a in puzzle["answers"]] == ["PLUM"]
    assert [a["answer"] for a in puzzle["given_answers"]] == ["ARIEL", "BAKER"]
    assert set(puzzle["given_answers"][0]) == {"id", "answer", "position", "feeds_nothing"}

async def test_payload_given_answers_is_empty_without_any():
    assert puzzle["given_answers"] == []
```

- [ ] **Step 7: Implement in `bot/web/data.py`**

The answers query and the placements query each gain `` AND a.`given` = 0 ``. A third query reads the hunt's given rows in `(puzzle_id, position, id)` order. Every top-level puzzle in the payload gets `given_answers` (a list, `[]` when none); a mini gets no such key.

- [ ] **Step 8: Run both test files and the existing answer suites**

Run: `timeout 180 pipenv run python -m pytest tests/test_given_answers_store.py tests/test_puzzle_answers_store.py tests/test_answer_placements_store.py tests/test_web_answers.py -q > /tmp/test.log 2>&1`
Expected: all pass.

- [ ] **Step 9: Commit** (`feat(answers): given mark on puzzle_answers, loaded apart from a puzzle's own answers (migration 081)`)

---

