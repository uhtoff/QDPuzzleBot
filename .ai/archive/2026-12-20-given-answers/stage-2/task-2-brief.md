### Task 2: Pure rules

**Files:**
- Modify: `bot/core/matching.py`, `bot/core/given.py`
- Test: `tests/test_given_matching.py` (new), `tests/test_given_rules.py`

**Interfaces:**
- Produces in `bot/core/matching.py`:
  - `given_count(group: TagGroupData | None, given_answers: Sequence[AnswerData]) -> MetaCount`: `assigned` = the given answers with `group.id` in their placements; `pending` 0; `expected` / `confirmed` from `group.expected_feeding_answers` / `_confirmed`; `need = expected - assigned` or None. `group` None (no hidden group yet) gives `MetaCount(0, 0, 0, None, True, None)`.
- Produces in `bot/core/given.py`:
  - `find_given_by_text(puzzle: PuzzleData, text: str) -> AnswerData` (text only, compared stripped and upper-cased; ValueError when two match, LookupError when none; never a position)
  - `@dataclass class MiniAndGiven: mini: PuzzleData; answer: AnswerData`
  - `split_mini_and_given(words: Sequence[str], minis: Sequence[PuzzleData], puzzle: PuzzleData) -> MiniAndGiven | None`: tries each leading run of `words` as a mini and the rest as a given answer's exact text. A mini is matched by its name (case and runs of spaces ignored), else, when the run is one all-digit word, by its 1-based number in `minis`. Returns the split when exactly one fits, None when none fits; when several fit, the longest mini name wins.

- [ ] **Step 1: Write the failing tests**

```python
def test_given_count_counts_only_this_minis_placements():
    # g1 expects 3 (confirmed); ARIEL on [g1], BAKER on [g1, g2], CAROL on [g2], DELTA on []
    assert given_count(g1, answers) == MetaCount(g1.id, 2, 0, 3, True, 1)
    assert given_count(g2, answers) == MetaCount(g2.id, 2, 0, None, True, None)

def test_given_count_over_and_guess():
    # g1 expects 1, a guess
    assert given_count(g1, answers) == MetaCount(g1.id, 2, 0, 1, False, -1)

def test_given_count_without_a_group():
    assert given_count(None, answers) == MetaCount(0, 0, 0, None, True, None)

def test_is_overfill_applies_to_given_counts():
    assert is_overfill(MetaCount(1, 3, 0, 3, True, 0), MetaCount(1, 4, 0, 3, True, -1)) is True

def test_split_by_mini_name_and_by_number():
    # minis: "Split Pea" (#1), "Oxtail" (#2); given: ARIEL, MOCK TURTLE
    assert _names(split_mini_and_given(["oxtail", "ariel"], minis, p)) == ("Oxtail", "ARIEL")
    assert _names(split_mini_and_given(["split", "pea", "mock", "turtle"], minis, p)) == ("Split Pea", "MOCK TURTLE")
    assert _names(split_mini_and_given(["1", "ariel"], minis, p)) == ("Split Pea", "ARIEL")

def test_split_needs_both_halves():
    assert split_mini_and_given(["oxtail", "plum"], minis, p) is None      # PLUM is not a given answer
    assert split_mini_and_given(["roundx", "ariel"], minis, p) is None     # not a mini
    assert split_mini_and_given(["oxtail"], minis, p) is None              # no answer

def test_split_a_mini_named_with_a_number_wins_over_the_number():
    # minis: "2" (#1), "Oxtail" (#2)
    assert _names(split_mini_and_given(["2", "ariel"], minis, p)) == ("2", "ARIEL")

def test_find_given_by_text_never_reads_a_position():
    # given: ARIEL, BAKER
    with pytest.raises(LookupError): find_given_by_text(p, "1")
    assert find_given_by_text(p, " baker ").answer == "BAKER"
```

- [ ] **Step 2: Run, expect failures.** `timeout 60 $PY -m pytest tests/test_given_matching.py tests/test_given_rules.py -q > /tmp/given2-t2.log 2>&1`
- [ ] **Step 3: Implement.** `given_count` reads stored placements as they are: a placement onto a deleted group cannot exist (foreign key cascade).
- [ ] **Step 4: Run with `tests/test_matching.py`; expect pass.**
- [ ] **Step 5: Commit** (`feat(answers): the count for a mini's given answers; telling "MINI ANSWER" apart`)

---

