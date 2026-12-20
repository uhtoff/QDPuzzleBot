### Task 2: Layouts and rows (pure)

**Files:**
- Modify: `bot/core/sheet_tables.py`, `bot/core/matching.py`
- Test: `tests/test_given_matching_rows.py` (new), `tests/test_matching_layout.py` (new)

**Interfaces:**
- Produces in `bot/core/sheet_tables.py`: `given_minis_table_name(page_id) -> str` (`f"GivenMinis {page_id}"`), `given_answers_table_name(page_id) -> str` (`f"GivenAnswers {page_id}"`), `page_table_renames(old_page, new_page) -> dict[str, str]` (old name to new name for every page-derived bot Table name: the contribution Table and these two).
- Produces in `bot/core/matching.py`:

```python
@dataclass(frozen=True)
class MatchingLayout:
    upper_header: tuple[str, ...]
    lower_header: tuple[str, ...]
    upper_row: int            # 0-based sheet row of the upper header
    lower_row: int
    need_col: str             # column letter of Need in the upper Table
    name_col: str             # column letter of the name cell in the lower Table (for the hidden-row formula)
    assigned_col: str         # column letter of "Assigned to" in the lower Table
    lower_key_pattern: str    # regex for lower-Table keys, e.g. "^[ap]:"
    labels: tuple[str, str]   # ("Answers still needed:", "Unassigned:")
    tip: str
    pin_first: bool           # move the tab to index 0
    def needed_formula(self) -> str: ...
    def unassigned_formula(self) -> str: ...
    def warning_formula(self) -> str: ...
    def grey_rule_formula(self) -> str: ...      # e.g. '=$E8<>""'
    def header_rows(self) -> list[list[str]]: ... # the two rows written at B1
```
  - `HUNT_LAYOUT`: exactly today's hunt tab (headers from `MATCHING_METAS_HEADER` / `MATCHING_FEEDERS_HEADER`, rows 3 and 6, Need `G`, name `B`, Assigned to `E`, pattern `^[ap]:`, labels `("Answers still needed:", "Unassigned:")`, today's tip, `pin_first=True`). Its four formulas equal the existing constants character for character.
  - `GIVEN_LAYOUT`: upper `("key", "Mini", "Answer", "Assigned", "Expected", "Need", "Notes")`, lower `("key", "Given answer", "Length", "Assigned to", "Notes")`, rows 3 and 6, Need `F`, name `B`, Assigned to `D`, pattern `^a:`, labels `("Answers still needed:", "Unplaced:")`, tip `'To hide placed rows: filter "Assigned to" by condition → Is empty (not by ticking Blanks). Add your own columns after Notes, never between the bot\'s columns.'`, `pin_first=False`.
  - `given_minis_rows(minis: Sequence[PuzzleData], groups_by_mini: Mapping[int, TagGroupData], given_answers: Sequence[AnswerData], link_for) -> list[list]`: one row per mini in the order given: `[f"m:{mini.id}", Link(mini.name, url), <the mini's own answers, upper-cased and joined with ", " once it is solved, else "">, assigned, format_expected(expected, confirmed), "" if need is None else need]` using `given_count`.
  - `given_answers_rows(given_answers: Sequence[AnswerData], minis: Sequence[PuzzleData], groups_by_mini: Mapping[int, TagGroupData]) -> list[list]`: one row per given answer in position order: `[f"a:{a.id}", text, len(text.replace(" ", "")), <the names of the minis it is on, in the order of minis, joined with ", "; "Feeds nothing" when flagged; "" when unplaced>]`.

- [ ] **Step 1: Failing tests**

```python
def test_hunt_layout_formulas_equal_todays_constants():
    from bot.cogs.puzzles_gsheet import GoogleSheets as G
    assert HUNT_LAYOUT.needed_formula() == G.MATCHING_NEEDED_FORMULA
    assert HUNT_LAYOUT.unassigned_formula() == G.MATCHING_UNASSIGNED_FORMULA
    assert HUNT_LAYOUT.warning_formula() == G.MATCHING_WARNING_FORMULA
    assert HUNT_LAYOUT.grey_rule_formula() == '=$E8<>""'
    assert HUNT_LAYOUT.header_rows() == [["Answers still needed:", G.MATCHING_NEEDED_FORMULA, "Unassigned:",
                                          G.MATCHING_UNASSIGNED_FORMULA, "", G.MATCHING_WARNING_FORMULA],
                                         [G.MATCHING_FILTER_TIP, "", "", "", "", ""]]

def test_given_layout_formulas():
    assert GIVEN_LAYOUT.needed_formula() == '=SUMIFS(F3:F,A3:A,"m:*",F3:F,">0")'
    assert GIVEN_LAYOUT.unassigned_formula() == '=COUNTIFS(A3:A,"a:*",D3:D,"")'
    assert GIVEN_LAYOUT.grey_rule_formula() == '=$D8<>""'
    assert '"^a:"' in GIVEN_LAYOUT.warning_formula() and "D3:D" in GIVEN_LAYOUT.warning_formula()

def test_given_minis_rows():
    # minis Split Pea (id 11, unsolved, group g1 expects 2 confirmed), Oxtail (id 12, solved STEW, no group)
    # given: ARIEL on [g1], BAKER on [g1, g2?] ...  (use two groups so a swapped mini fails)
    assert rows == [["m:11", Link("Split Pea", "u11"), "", 2, "2", 0],
                    ["m:12", Link("Oxtail", "u12"), "STEW", 1, "", ""]]

def test_given_answers_rows_in_position_order_with_mini_names_in_mini_order():
    assert rows == [["a:5", "ARIEL", 5, "Split Pea"],
                    ["a:6", "MOCK TURTLE", 10, "Split Pea, Oxtail"],
                    ["a:7", "CAROL", 5, "Feeds nothing"],
                    ["a:8", "DELTA", 5, ""]]

def test_given_rows_with_no_minis_and_no_answers():
    assert given_minis_rows([], {}, answers, None) == [] and given_answers_rows([], minis, {}) == []

def test_page_table_renames_covers_all_three_names():
    assert page_table_renames(5, 9) == {"Contributions 5": "Contributions 9",
                                        "GivenMinis 5": "GivenMinis 9", "GivenAnswers 5": "GivenAnswers 9"}
```

- [ ] **Step 2: Run, expect failures. Step 3: Implement. Step 4: Run with `tests/test_matching.py`, `tests/test_matching_rows.py`, `tests/test_given_matching.py`; expect pass.**
- [ ] **Step 5: Commit** (`feat(answers): a second matching layout and the rows for a puzzle's given answers`)

---

