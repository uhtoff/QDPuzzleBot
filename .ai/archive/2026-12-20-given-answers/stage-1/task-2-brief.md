### Task 2: Pure rules

**Files:**
- Create: `bot/core/given.py`, `tests/test_given_rules.py`

**Interfaces:**
- Consumes: `normalize_answer`, `AnswerTooLong` from `bot/core/answers.py`.
- Produces:
  - `MAX_GIVEN_PER_PASTE = 200` (a guess, not a ruling; say so in the comment)
  - `class TooManyGiven(ValueError)` with `.count`; `class GivenOnMini(ValueError)`
  - `parse_given(text: str) -> list[str]`
  - `given_key(text: str) -> str`
  - `duplicates(existing: Sequence[str], new: Sequence[str]) -> list[str]`
  - `without_duplicates(existing: Sequence[str], new: Sequence[str]) -> list[str]`
  - `find_given(puzzle: PuzzleData, ref: str) -> AnswerData`

- [ ] **Step 1: Write the failing tests**

```python
def test_parse_lines_and_commas():
    assert parse_given("ariel\nBaker, carol\n") == ["ARIEL", "BAKER", "CAROL"]

def test_parse_messy_paste():
    assert parse_given("ariel\r\n\r\n  baker ,, carol,\n\n") == ["ARIEL", "BAKER", "CAROL"]

def test_slash_is_part_of_the_answer():
    assert parse_given("AC/DC\nB") == ["AC/DC", "B"]

def test_parse_keeps_repeats_for_the_caller_to_ask_about():
    assert parse_given("ARIEL\nARIEL") == ["ARIEL", "ARIEL"]

def test_one_item_too_long_refuses_the_paste():
    with pytest.raises(AnswerTooLong):
        parse_given("ARIEL\n" + "X" * 251)

def test_too_many():
    with pytest.raises(TooManyGiven) as e:
        parse_given("\n".join(f"A{i}" for i in range(201)))
    assert e.value.count == 201

def test_key_ignores_case_accents_and_spacing():
    assert given_key("Café  au lait") == given_key("CAFE AU LAIT")

def test_duplicates_against_the_list_and_within_the_paste():
    assert duplicates(["ARIEL"], ["BAKER", "ariel", "CAROL", "BAKER"]) == ["ariel", "BAKER"]
    assert duplicates(["ARIEL"], ["BAKER", "CAROL"]) == []

def test_without_duplicates_keeps_first_spellings_in_order():
    assert without_duplicates(["ARIEL"], ["BAKER", "ARIEL", "CAROL", "BAKER"]) == ["BAKER", "CAROL"]
    assert without_duplicates(["ARIEL"], ["ARIEL"]) == []

def test_find_given_text_wins_over_position():
    # given_answers: ARIEL(1), 3(2), BAKER(3)
    assert find_given(p, "3").answer == "3"
    assert find_given(p, "1").answer == "ARIEL"

def test_find_given_ambiguous_and_missing():
    # given_answers: ARIEL(1), ARIEL(2)
    with pytest.raises(ValueError): find_given(p, "ariel")
    with pytest.raises(LookupError): find_given(p, "ZEBRA")
    with pytest.raises(LookupError): find_given(p, "9")
```

- [ ] **Step 2: Run, expect import failure**

Run: `timeout 60 pipenv run python -m pytest tests/test_given_rules.py -q > /tmp/test.log 2>&1`

- [ ] **Step 3: Implement `bot/core/given.py`**

- `parse_given`: split on line breaks; a line with a comma in it is split on commas; trim; drop empties; `normalize_answer` each (it upper-cases and raises `AnswerTooLong`); raise `TooManyGiven` past the cap. No quoting rule.
- `given_key`: NFKD, drop combining marks, collapse runs of whitespace, `casefold()`.
- `duplicates` returns each offending item of `new` once, as typed, in order of first offence: it matches something in `existing`, or an earlier item of `new`.
- `find_given` mirrors `find_answer` in `bot/core/answers.py`, over `puzzle.given_answers` sorted by position.

- [ ] **Step 4: Run, expect pass**

- [ ] **Step 5: Commit** (`feat(answers): pure rules for a pasted list of given answers`)

---

