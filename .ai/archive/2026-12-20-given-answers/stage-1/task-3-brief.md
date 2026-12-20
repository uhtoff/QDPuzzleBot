### Task 3: Service seams

**Files:**
- Modify: `bot/core/puzzle_service.py` (beside `remove_answer` / `edit_answer`, near line 4233)
- Test: `tests/test_service_given_answers.py` (new; follow `tests/test_service_answer_seam.py` for how the service is built and how a board push is asserted)

**Interfaces:**
- Consumes: Task 1's store methods, Task 2's `GivenOnMini`, `normalize_answer`.
- Produces, each decorated `@pushes_board()`:
  - `async def add_given_answers(self, hunt, puzzle, texts: list[str], *, by: str | None = None) -> list[AnswerData]`
  - `async def edit_given_answer(self, hunt, puzzle, answer_id: int, text: str) -> None`
  - `async def remove_given_answer(self, hunt, puzzle, answer_id: int) -> str` (returns the removed text)

  Each leaves `puzzle.given_answers` holding the fresh list. `texts` is final: asking about duplicates is the edge's job.

- [ ] **Step 1: Write the failing tests**

```python
async def test_add_writes_through_the_store_and_reloads():
    # store.add_given_answers returns two rows; store.get_given_answers returns them
    out = await service.add_given_answers(hunt, puzzle, ["ARIEL", "BAKER"], by="sam")
    db.add_given_answers.assert_called_once_with(puzzle.id, ["ARIEL", "BAKER"], "sam")
    assert [a.answer for a in puzzle.given_answers] == ["ARIEL", "BAKER"]

async def test_add_changes_nothing_about_the_puzzles_own_answers():
    # puzzle: unsolved, expected_answers 1, answers [], solution ""
    await service.add_given_answers(hunt, puzzle, ["ARIEL", "BAKER"])
    assert (puzzle.solved, puzzle.solution, puzzle.answers, puzzle.answers_dirty) == (False, "", [], False)
    db.commit.assert_not_called()

async def test_add_is_refused_on_a_mini():
    puzzle.mini_of = 7
    with pytest.raises(GivenOnMini):
        await service.add_given_answers(hunt, puzzle, ["ARIEL"])
    db.add_given_answers.assert_not_called()

async def test_add_with_nothing_writes_nothing():
    assert await service.add_given_answers(hunt, puzzle, []) == []
    db.add_given_answers.assert_not_called()

async def test_edit_normalises_and_raises_lookup_for_an_unknown_id():
    await service.edit_given_answer(hunt, puzzle, 5, " ariel b ")
    db.update_given_answer.assert_called_once_with(puzzle.id, 5, "ARIEL B")
    db.update_given_answer.return_value = False
    with pytest.raises(LookupError):
        await service.edit_given_answer(hunt, puzzle, 99, "X")

async def test_edit_refuses_empty_text():
    with pytest.raises(ValueError):
        await service.edit_given_answer(hunt, puzzle, 5, "   ")

async def test_remove_returns_the_text_and_raises_lookup_for_an_unknown_id():
    # puzzle.given_answers: ARIEL (id 5), BAKER (id 6)
    assert await service.remove_given_answer(hunt, puzzle, 6) == "BAKER"
    db.delete_given_answer.assert_called_once_with(puzzle.id, 6)
    with pytest.raises(LookupError):
        await service.remove_given_answer(hunt, puzzle, 99)

async def test_each_seam_pushes_the_board_once():
    ...  # one assertion per seam, in the style test_service_answer_seam.py uses
```

- [ ] **Step 2: Run, expect failures**

Run: `timeout 60 pipenv run python -m pytest tests/test_service_given_answers.py -q > /tmp/test.log 2>&1`

- [ ] **Step 3: Implement the three seams**

They do not call `_finish_answer_write`, touch no sheet, announce nothing and never call `PuzzleJsonDb.commit`. `edit_given_answer` normalises with `normalize_answer` (so `AnswerTooLong` propagates). `remove_given_answer` reads the text from the store's current rows, not from the object it was handed.

- [ ] **Step 4: Run, expect pass**

- [ ] **Step 5: Commit** (`feat(answers): service seams to add, edit and remove given answers`)

---

