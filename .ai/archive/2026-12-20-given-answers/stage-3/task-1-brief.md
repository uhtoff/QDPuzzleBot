### Task 1: The flag

**Files:**
- Create: `migrations/082_given_matching_sheet.sql`
- Modify: `bot/store/puzzle_data.py` (`AdditionalSheetData`), `bot/store/mysqldb.py` (the sheets DAO)
- Test: `tests/test_given_matching_sheet_store.py` (new, LIVE DB; add to the `AGENTS.md` live-DB list)

**Interfaces:**
- Produces: `AdditionalSheetData.given_matching: bool = False`; `SheetsJsonDb.get_given_matching(puzzle_id: int) -> AdditionalSheetData | None` (the puzzle's extra sheet with the flag, lowest id if several).

- [ ] **Step 1: Migration**

```sql
ALTER TABLE `additional_sheets`
  ADD COLUMN `given_matching` TINYINT(1) NOT NULL DEFAULT 0 AFTER `solver_tab`;
```
Header comment in the house style: 1 = the bot's matching tab for the puzzle's given answers; pre-flight `SHOW COLUMNS FROM additional_sheets LIKE 'given_matching';` expects no row; post-check `SELECT COUNT(*) FROM additional_sheets WHERE given_matching <> 0;` expects 0 until someone adds given answers. Apply locally with `$PY migrate.py migrate`.

- [ ] **Step 2: Failing tests**

```python
def test_flag_round_trips_through_commit_and_hydrate():
    # a puzzle with two extras: "Scratch" (plain) and "Matching" (given_matching=True)
    p = PuzzleJsonDb.get_by_attr(id=pid)
    assert [(s.puzzle_name, s.given_matching) for s in p.additional_sheets] == [("Scratch", False), ("Matching", True)]

def test_get_given_matching_finds_only_the_flagged_one_of_this_puzzle():
    assert SheetsJsonDb.get_given_matching(pid).puzzle_name == "Matching"
    assert SheetsJsonDb.get_given_matching(other_pid) is None

def test_deleting_the_puzzle_deletes_the_row():   # the existing FK cascade
```

- [ ] **Step 3: Run, expect failures. Step 4: Implement; every read of `additional_sheets` that builds an `AdditionalSheetData` carries the flag (find them all; the board payload's own query is Task 5). Step 5: Run with the existing extra-sheet store tests; expect pass.**
- [ ] **Step 6: Commit** (`feat(answers): a flag for a puzzle's given-answers matching tab (migration 082)`)

---

