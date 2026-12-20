### Task 3: Service seams and deleting a mini

**Files:**
- Modify: `bot/core/puzzle_service.py` (beside the stage 1 given seams near line 4255; `_hidden_group_for` near 5112; every place a mini's row is deleted: `delete_puzzle` near 3603, `delete_round` near 3813, `_drop_mini_row` near 2896, `delete_hunt` near 7274)
- Test: `tests/test_service_given_placements.py` (new), `tests/test_given_mini_group_lifecycle.py` (new, LIVE DB for the delete routes where the store is real; follow `tests/test_minimeta_parent_deletion.py`)

**Interfaces:**
- Consumes: Task 1, Task 2, the existing `_hidden_group_for(self, hunt, parent)` (it works unchanged for a mini: it finds or creates the `Minimeta` group, adds the `target` tag and copies a solved status).
- Produces, each `@pushes_board()`:
  - `async def place_given_answer(self, hunt, parent, mini, answer_id: int, *, only: bool) -> bool` (True if anything changed)
  - `async def unplace_given_answer(self, hunt, parent, mini, answer_id: int) -> None`
  - `async def clear_given_placements(self, hunt, parent, answer_id: int) -> None`
  - `async def set_given_feeds_nothing(self, hunt, parent, answer_id: int, on: bool) -> None`
  - `async def set_given_expected(self, hunt, mini, count: int | None, *, confirmed: bool) -> None`
- Produces, plain:
  - `def given_counts(self, hunt, parent) -> list[tuple[PuzzleData, MetaCount]]` (one per mini, in mini-number order)
  - `def given_placed_on(self, parent) -> dict[int, list[int]]` (given answer id to the ids of the minis it is on, in mini-number order)
- Errors, all raised before any write: `LookupError` (no such given answer of `parent`); `ValueError("not a mini")` (`mini.mini_of != parent.id`); `ValueError("not placed")`; `ValueError("no given answers")` from `set_given_expected` when the mini's parent holds none; `ValueError("bad count")` for a count outside 1..200.
- After each write `parent.given_answers` is reloaded from the store.

- [ ] **Step 1: Write the failing service tests** (mocked DAOs)

```python
async def test_place_makes_the_minis_group_then_places():
    # no group yet: TagGroupJsonDb.get_minimeta_group(mini.id) is None, _hidden_group_for creates g
    assert await service.place_given_answer(hunt, parent, oxtail, ariel.id, only=False) is True
    db.place_given.assert_called_once_with(parent.id, ariel.id, g.id, only=False)

async def test_place_adds_no_tag_announces_nothing_refreshes_nothing():
    await service.place_given_answer(hunt, parent, oxtail, ariel.id, only=False)
    db.tag_puzzle_with_edge.assert_called_once_with(oxtail.id, g.id, "target")   # the group's own target tag, nothing else
    db.commit.assert_not_called(); notifier.announce.assert_not_called(); gsheet.assert_not_called()

async def test_place_refuses_a_mini_of_another_puzzle_and_an_unknown_answer():
    stranger = make_puzzle(id=77, mini_of=999)
    with pytest.raises(ValueError, match="not a mini"): await service.place_given_answer(hunt, parent, stranger, ariel.id, only=False)
    with pytest.raises(LookupError): await service.place_given_answer(hunt, parent, oxtail, 4242, only=False)
    db.place_given.assert_not_called()

async def test_unplace_refuses_when_not_placed():
    # ARIEL is on split_pea only
    with pytest.raises(ValueError, match="not placed"): await service.unplace_given_answer(hunt, parent, oxtail, ariel.id)

async def test_set_expected_on_a_mini_makes_its_group_and_stores_the_count():
    await service.set_given_expected(hunt, oxtail, 9, confirmed=False)
    groups.set_expected_feeding_answers.assert_called_once_with(g.id, 9, False)

async def test_set_expected_refusals():
    # count 0, count 201, and a mini whose parent has no given answers

async def test_given_counts_is_per_mini_in_number_order():
    # Split Pea (#1): expects 2, ARIEL + BAKER placed; Oxtail (#2): no group
    assert [(m.name, c.assigned, c.expected, c.need) for m, c in service.given_counts(hunt, parent)] == [
        ("Split Pea", 2, 2, 0), ("Oxtail", 0, None, None)]

async def test_given_placed_on_maps_answers_to_minis():
    assert service.given_placed_on(parent) == {ariel.id: [split_pea.id], baker.id: [split_pea.id, oxtail.id], carol.id: []}

async def test_each_seam_pushes_the_board_once(): ...   # real assertions, one per seam
```

- [ ] **Step 2: Write the failing lifecycle tests** (LIVE DB; the service under test with Discord and Sheets mocked as `tests/test_minimeta_parent_deletion.py` does). Fixture: parent P with given ARIEL, BAKER; minis M1, M2; ARIEL placed on M1 (so M1 has a hidden group), BAKER on M2.

```python
async def test_deleting_one_mini_drops_its_group_and_keeps_the_given_answers():
    await service.delete_mini(guild, hunt, m1)
    assert TagGroupJsonDb.get_minimeta_group(M1) is None
    assert _placements(ariel) == [] and _placements(baker) == [G2]
    assert _given_texts(P) == ["ARIEL", "BAKER"]

async def test_deleting_all_minis_drops_every_group():          # service.delete_minis
async def test_deleting_the_parent_leaves_no_hidden_group():    # service.delete_puzzle on P: no Minimeta row targets P, M1 or M2
async def test_deleting_a_group_that_takes_the_parent():        # service.delete_round(keep_puzzles=False)
async def test_deleting_the_hunt_leaves_no_hidden_group():      # service.delete_hunt
async def test_solving_a_mini_with_a_group_sets_the_groups_status_and_is_target_stays_false():
    await service.solve(...)      # as the neighbouring solve tests call it, with STEW
    assert TagGroupJsonDb.get_minimeta_group(M1).status == "solved"
    assert PuzzleJsonDb.get_by_attr(id=M1).is_target is False
    assert PuzzleJsonDb.get_by_attr(id=M1).is_minimeta is False
async def test_renaming_a_mini_renames_its_group(): ...
async def test_group_checks_pass():
    # the four "must be empty" queries of ops/subpuzzle/check-2a.sh as amended in Task 7 return no row for this fixture
```

- [ ] **Step 3: Run both files, expect failures.** `timeout 180 $PY -m pytest tests/test_service_given_placements.py tests/test_given_mini_group_lifecycle.py -q > /tmp/given2-t3.log 2>&1`

- [ ] **Step 4: Implement**

- The seams call the Task 1 writers; `place_given_answer` and `set_given_expected` obtain the group with `self._hidden_group_for(hunt, mini)`; `unplace_given_answer` reads it with `TagGroupJsonDb.get_minimeta_group(mini.id)` and never creates one.
- One private helper `_drop_given_group(self, mini_id: int) -> None` (delete the `Minimeta` group targeting `mini_id`, if any), called at every place a mini's puzzle row is deleted. Read `_drop_empty_minimeta_group` and its six callers first: it must keep deleting a PARENT's group only when it has no `subpuzzle` members, and must never be handed a mini's id in a path where the mini survives. Say in the report which of the delete routes already removed the group before your change (a test that was green before the implementation is not evidence; check by reverting the helper call).
- `set_expected_feeding_answers` and `!feeders`'s meta path are unchanged.

- [ ] **Step 5: Run both files with `tests/test_minimeta_parent_deletion.py`, `tests/test_minimeta_service.py`, `tests/test_service_placements.py`; expect pass. Then the full suite once.**

- [ ] **Step 6: Commit** (`feat(answers): place given answers on a mini's hidden group; the group goes with its mini`)

---

