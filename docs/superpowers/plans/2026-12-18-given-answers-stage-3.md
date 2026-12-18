# Given answers, stage 3 (the puzzle's matching tab) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A puzzle that holds given answers gets its own sheet tab, beside its own, listing its minis with their counts and its given answers with where each is placed, kept in step by the bot.

**Architecture:** The tab is a bot-owned **extra sheet** of the puzzle (a new flag on `additional_sheets`), so the code that already renames, moves and deletes a puzzle's extra sheets carries it. It is prepared by the hunt tab's `ensure_matching_tab`, given a second **layout** (headers, formulas, Table names), and filled by the same `reconcile_table`. Its two Tables are named from the tab's page id and found by name, so nothing but the extra-sheet row is stored. A debounced, per-puzzle refresh is scheduled from the given-answer seams and wherever a mini changes.

**Tech Stack:** Python 3.12, discord.py 2.7.1, Google Sheets API v4 (native Tables), MySQL 8.0 / MariaDB 10.11, pytest; a one-line change in the React drawer.

**Spec:** `docs/superpowers/specs/2026-12-17-given-answers-design.md` (build order item 3; section "The puzzle's matching tab"). Earlier stages: `docs/superpowers/plans/2026-12-17-given-answers-stage-1.md`, `2026-12-18-given-answers-stage-2.md`.

## Global Constraints

- **The hunt's Meta Matching tab is unchanged**: `ensure_matching_tab`, `write_matching_header_rows` and `refresh_matching_tab` called as they are today produce byte-for-byte the requests they produce today. The existing tests in `tests/test_matching_tab_requests.py`, `test_matching_tab_service.py`, `test_matching_tab_triggers.py`, `test_matching_refresh_cost.py` pass unedited.
- **The puzzle's own tab is unchanged**: its roll-up table, header and layout are untouched by this stage.
- Native Tables only; no bot-set filter; formulas use open-ended ranges over the hidden key column, never Table references; header cells are written before `addTable`, which is given a range only (no `columnProperties`).
- Stacked Tables: the lower Table is reconciled before the upper, both with `whole_rows=True`.
- A solver's note in a Notes cell, and any column a solver adds after Notes, is never overwritten and stays with its row.
- Table names are unique in a spreadsheet: this tab's are `GivenMinis {page_id}` and `GivenAnswers {page_id}`, derived in one place.
- **Sheets quota** (one service account for every team): a refresh in the steady state is at most 3 reads and 2 writes; refreshes are debounced per puzzle (at most one running and one trailing); 45 placements in a row do not make 45 refreshes.
- A sheet failure never fails the write that triggered it: the given answer is stored, the refresh is logged and retried by the next trigger or by `!rebuild_matching`.
- Migration **082**, plain `.sql` for MySQL 8.0 and MariaDB 10.11; migration → deploy → code (the store writes every `AdditionalSheetData` field by name).
- Tests: `PY=~/.local/share/virtualenvs/subpuzzle-stage-3-_PzkyRwr/bin/python`; `timeout 180 $PY -m pytest <files> -q > /tmp/<name>.log 2>&1` as one statement; foreground only. Google Sheets is faked as the neighbouring tests fake it (see `tests/test_matching_tab_service.py`, `tests/test_matching_tab_requests.py`, `tests/test_reconcile_whole_rows.py`).
- Gates before the last commit: full pytest, `$PY -m ruff check`, `basedpyright --pythonpath $PY bot/` (0 errors), `npm test` and `npm run build` in `frontend/`.
- Work in the worktree `/home/russ/projects/puzzbot/.claude/worktrees/given-answers-1`, branch `given-answers-3`. Do not push. No agent runs anything against a real spreadsheet.
- User-facing words: "given answer", "mini", "matching tab".

## Decisions made in this plan (the spec left them to the builder)

- **Tab title:** `Matching (<puzzle name>)`, the pattern extra tabs already use, so the existing rename code retitles it. The extra sheet's own name is `Matching`.
- **Layout** (columns that mean nothing here are dropped):
  - Row 1: `B1` "Answers still needed:", `C1` the Need total, `D1` "Unplaced:", `E1` the unplaced count, `G1` the hidden-row warning. Row 2: the tip.
  - Upper Table, header at sheet row 4: `key` (hidden), `Mini`, `Answer`, `Assigned`, `Expected`, `Need`, `Notes`.
  - Lower Table, header at sheet row 7: `key` (hidden), `Given answer`, `Length`, `Assigned to`, `Notes`.
  - Keys: `m:<mini puzzle id>` and `a:<given answer id>`.
- **Stored:** one `additional_sheets` row with `given_matching = 1`. No table ids.
- **When it exists:** made by the first refresh after the puzzle has a given answer; kept until the puzzle is deleted; if it is deleted by hand it is made again by the next refresh.
- **It cannot be removed** with `!remove_sheet` or the dashboard's remove.

## Review Focus

1. **A solved puzzle in a tabs hunt**: the tab moves to the solved spreadsheet with the puzzle, its Tables are renamed for the new page, and the next refresh finds them there; unsolve brings it back. (Tasks 3, 4)
2. **The solve header**: solving the puzzle writes a header into its main tab and its ordinary extra tabs; it must write nothing into the matching tab, whose row 1 holds formulas. (Task 3)
3. **A tab deleted or renamed by hand**, or a Table renamed from its pill: the next refresh repairs or re-creates it without losing the stored given answers. (Task 4)
4. **A burst**: 45 placements in quick succession end in the right final sheet with a handful of refreshes, and a refresh that fails does not wedge the queue. (Task 4)
5. **A puzzle with given answers and no minis**, and a mini with no hidden group: an empty upper Table, and a row with a blank Expected and Need. (Tasks 2, 4)

---

## File Structure

| File | Responsibility |
|---|---|
| `migrations/082_given_matching_sheet.sql` (new) | The flag on `additional_sheets` |
| `bot/store/puzzle_data.py`, `bot/store/mysqldb.py` | `AdditionalSheetData.given_matching`; finding a puzzle's matching extra |
| `bot/core/sheet_tables.py` | The two Table names for a page |
| `bot/core/matching.py` | `MatchingLayout`, the two layouts, the two row builders |
| `bot/cogs/puzzles_gsheet.py` | `ensure_matching_tab` / `write_matching_header_rows` take a layout; moved-Table renames; the solve header leaves the tab alone |
| `bot/core/puzzle_service.py` | Make, refresh and schedule the tab; the triggers; refusing its removal |
| `bot/cogs/puzzles.py`, `bot/web/actions.py`, `bot/web/data.py`, `frontend/src/components/PuzzleDrawer.tsx`, `frontend/src/types.ts` | `!rebuild_matching` in the puzzle's channel; the refusal; the payload flag; no remove control |
| `docs/commands.md`, `docs/user-guide.md`, `AGENTS.md`, `docs/PLANS.md` | Reference, guide, durable facts, hand-test script |

---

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

### Task 3: The sheet cog

**Files:**
- Modify: `bot/cogs/puzzles_gsheet.py` (`ensure_matching_tab` near 1682, `write_matching_header_rows` near 1747, `_moved_table_renames` near 715, `_extra_header_requests` and the solve / unsolve / creation paths that write a header into extra tabs)
- Test: `tests/test_given_matching_tab_requests.py` (new), `tests/test_move_puzzle_sheet_ordering.py` (extend), a new `tests/test_given_matching_tab_untouched_by_headers.py`

**Interfaces:**
- Consumes: Task 2.
- Produces:
  - `async def ensure_matching_tab(self, page_id, spreadsheet_id: str | None = None, *, layout: MatchingLayout = HUNT_LAYOUT, upper_name: str = MATCHING_METAS_TABLE_NAME, lower_name: str = MATCHING_FEEDERS_TABLE_NAME)`: same batch as today, with headers, rows, the grey rule and Table names from the arguments; the `index 0` request only when `layout.pin_first`. Returns the two table ids as today.
  - `async def write_matching_header_rows(self, page_id, spreadsheet_id: str | None = None, *, layout: MatchingLayout = HUNT_LAYOUT)`.
  - `_moved_table_renames` renames every Table whose name is a key of `page_table_renames(old_page, new_page)` (or that key plus a `_N` suffix Sheets added), to the mapped name.
  - An extra sheet with `given_matching` set gets no header cells written by any path (solve, unsolve, creation, rename of the puzzle); it is still moved, re-coloured and re-positioned with the puzzle's other tabs.

- [ ] **Step 1: Failing tests**

```python
async def test_given_layout_batch():
    upper, lower = await cog.ensure_matching_tab(900, "SS", layout=GIVEN_LAYOUT,
                                                 upper_name="GivenMinis 900", lower_name="GivenAnswers 900")
    reqs = _flat(sent)
    assert not any("index" in str(r.get("updateSheetProperties", {})) for r in reqs)        # not pinned first
    assert _header_cells(reqs, row=3) == ["key", "Mini", "Answer", "Assigned", "Expected", "Need", "Notes"]
    assert _header_cells(reqs, row=6) == ["key", "Given answer", "Length", "Assigned to", "Notes"]
    assert [t["name"] for t in _added_tables(reqs)] == ["GivenMinis 900", "GivenAnswers 900"]
    assert _added_tables(reqs)[1]["range"]["endColumnIndex"] == 5
    assert _grey_rule(reqs)["condition"] == '=$D8<>""' and _grey_rule(reqs)["endColumnIndex"] == 5
    assert _hidden_columns(reqs) == [(0, 1)]
    assert header_rows_written == ("'Matching (Soup Test)'!B1:G2", GIVEN_LAYOUT.header_rows())

async def test_hunt_layout_batch_is_unchanged():
    # the request list for the default call equals a snapshot taken from the code before this task
    # (build the snapshot by calling the pre-change method in the RED step and pasting its output)

async def test_a_moved_matching_tabs_tables_are_renamed_for_the_new_page():
    # dest sheet 777 holds Tables "GivenMinis 900" and "GivenAnswers 900_2" after copyTo from page 900
    assert _table_renames(batch) == {"T1": "GivenMinis 777", "T2": "GivenAnswers 777"}

async def test_solving_writes_no_header_into_the_matching_tab():
    # puzzle with a plain extra (page 801) and the matching extra (page 802), tabs hunt with a solved spreadsheet
    cells_by_sheet = _update_cells_by_sheet(sent)
    assert 801 in cells_by_sheet and 802 not in cells_by_sheet
    assert moved_pages == [801, 802, <main>]            # it still moves with the puzzle

async def test_unsolving_writes_no_header_into_the_matching_tab(): ...
```

- [ ] **Step 2: Run, expect failures. Step 3: Implement.** The two matching methods take their headers, rows, formulas and names from the layout and the arguments; nothing about the hunt call changes. Find every path that builds header requests for a puzzle's extra tabs (start from `_extra_header_requests` and `_puzzle_tab_header_requests`' callers) and make each skip a `given_matching` extra the way it already skips a solver's tab.
- [ ] **Step 4: Run with `tests/test_matching_tab_requests.py`, `tests/test_move_puzzle_sheet_ordering.py`, `tests/test_solved_sheet_seam.py`, `tests/test_files_mode_lifecycle.py`, `tests/test_rename_extra_sheet_tabs.py`; all pass, the pre-existing ones unedited.**
- [ ] **Step 5: Commit** (`feat(sheets): the matching tab takes a layout; moved Tables are renamed by page; headers leave a matching tab alone`)

---

### Task 4: Making, refreshing and scheduling

**Files:**
- Modify: `bot/core/puzzle_service.py`
- Test: `tests/test_given_matching_tab_service.py` (new), `tests/test_given_matching_tab_triggers.py` (new)

**Interfaces:**
- Consumes: Tasks 1 to 3; `reconcile_table`, `create_blank_tab`, `get_puzzle_sheet_index`, `get_unique_tab_name`, `_extra_tab_title`, `spreadsheet_of`, `sheet_list`, `_sheet_link_for`, `rollup_lock`, `SheetsJsonDb`, `given_counts` inputs (`get_minis`, `TagGroupJsonDb.get_given_groups`).
- Produces:
  - `async def refresh_given_matching_tab(self, hunt, parent, *, rewrite_header_rows: bool = False) -> list[str]` (problem lines; Sheets errors raise).
  - `async def refresh_given_matching_safe(self, hunt, parent_id: int) -> None` (catches and logs; per-puzzle `running` / `queued`, one trailing re-run after `MATCHING_RERUN_DELAY`).
  - `def schedule_given_matching(self, hunt, parent_id: int | None) -> None` (does nothing for None; otherwise `asyncio.create_task(self.refresh_given_matching_safe(hunt, parent_id))`).
  - `RuntimeError("matching_sheet")` from `remove_sheet` / `remove_sheet_by_index` for the flagged extra.

**Behaviour of `refresh_given_matching_tab`**, under `rollup_lock(("given_matching", parent.id))`, with the parent re-read from the store:

1. Not for a mini. If the puzzle holds no given answers and has no matching extra: return `[]`, no Sheets call.
2. Find the extra (`SheetsJsonDb.get_given_matching`) and the spreadsheet it is in (`gsheet_cog.spreadsheet_of(extra)`; for a new one, `spreadsheet_of(parent)`), and read that spreadsheet's sheet list once.
3. No extra, or its page is not in the sheet list: create the tab with `create_blank_tab(spreadsheet, get_unique_tab_name(_extra_tab_title("Matching", parent.name), spreadsheet), get_puzzle_sheet_index(parent, spreadsheet) + 1)`, prepare it with `ensure_matching_tab(page, spreadsheet, layout=GIVEN_LAYOUT, upper_name=given_minis_table_name(page), lower_name=given_answers_table_name(page))`, then store or update the extra: `AdditionalSheetData(puzzle_id=parent.id, puzzle_name="Matching", google_page_id=str(page), google_sheet_id=<as an ordinary extra made now would have>, on_solved_sheet=<as the parent's main tab>, tab_title=<the title>, given_matching=True)`. Re-read the sheet list.
4. The page exists but one of its two Tables is not found by name: if a Table on that page has the other bot name pattern for a different page id (a leftover after a move), rename it; otherwise prepare the tab again as in 3 only when NEITHER Table exists and the tab is empty of Tables; if exactly one is missing, return a problem line `the <name> table is missing from the matching tab` and write nothing to that Table.
5. `rewrite_header_rows`: `write_matching_header_rows(page, spreadsheet, layout=GIVEN_LAYOUT)`.
6. Reconcile the lower Table, then the upper, each `reconcile_table(page_id=page, desired_rows=..., data_col_count=<4 lower, 6 upper>, numeric_cols=<(2,) lower, (3, 5) upper>, table_name=..., whole_rows=True, sheet_snapshot=<the sheet list>, spreadsheet_id=spreadsheet, skip_unchanged=not rewrite_header_rows)`. A False return becomes a problem line.

**Triggers** (each `self.schedule_given_matching(hunt, parent_id)` after the write has succeeded):
- the eight given seams (`add_given_answers`, `edit_given_answer`, `remove_given_answer`, `place_given_answer` when it changed something, `unplace_given_answer`, `clear_given_placements`, `set_given_feeds_nothing`, `set_given_expected`);
- `refresh_parent_rollup(hunt, parent)`: wherever a mini's change already refreshes its parent's roll-up table (create, solve, unsolve, an answer written, delete), the parent's matching tab is scheduled too, when the parent has a matching extra or given answers;
- `rename_puzzle` of a mini (its name is in both Tables) and of the parent (after the extra's tab has been retitled by the existing code, a refresh re-links nothing but keeps the cache honest);
- `delete_minis`.
A trigger never raises and never awaits Sheets.

- [ ] **Step 1: Failing service tests** (mocked gsheet as in `tests/test_matching_tab_service.py`)

```python
async def test_first_refresh_makes_the_tab_after_the_puzzles_own_and_records_the_extra():
    # parent "Soup Test" (page 500) with given ARIEL, BAKER; minis Split Pea, Oxtail; no extra; get_puzzle_sheet_index -> 4
    g.create_blank_tab.assert_awaited_once_with("SS", "Matching (Soup Test)", 5)
    g.ensure_matching_tab.assert_awaited_once_with(42, "SS", layout=GIVEN_LAYOUT,
                                                   upper_name="GivenMinis 42", lower_name="GivenAnswers 42")
    saved = sheets_db.commit.call_args.args[0]
    assert (saved.puzzle_id, saved.puzzle_name, saved.google_page_id, saved.tab_title, saved.given_matching) == \
           (parent.id, "Matching", "42", "Matching (Soup Test)", True)

async def test_lower_table_is_reconciled_before_the_upper_with_the_right_shapes():
    calls = g.reconcile_table.await_args_list
    assert [c.kwargs["table_name"] for c in calls] == ["GivenAnswers 42", "GivenMinis 42"]
    assert [(c.kwargs["data_col_count"], c.kwargs["numeric_cols"], c.kwargs["whole_rows"]) for c in calls] == \
           [(4, (2,), True), (6, (3, 5), True)]
    assert calls[0].kwargs["desired_rows"] == [["a:5", "ARIEL", 5, "Split Pea"], ["a:6", "BAKER", 5, ""]]

async def test_no_given_answers_and_no_extra_makes_no_sheets_call():
    g.sheet_list.assert_not_awaited(); g.create_blank_tab.assert_not_awaited()

async def test_a_tab_deleted_by_hand_is_made_again_and_the_extra_updated_not_duplicated():
async def test_an_existing_tab_is_not_prepared_again():
async def test_one_table_missing_is_a_problem_line_and_the_other_is_still_reconciled():
async def test_the_extra_on_the_solved_spreadsheet_is_refreshed_there():
    # extra.on_solved_sheet True, tabs hunt: every Sheets call carries the solved spreadsheet's id
async def test_a_puzzle_with_given_answers_and_no_minis_gets_an_empty_upper_table():
async def test_rewrite_header_rows_writes_the_given_layout_and_turns_skip_unchanged_off():
async def test_a_mini_is_refused():           # returns [] and calls nothing
async def test_remove_sheet_refuses_the_matching_extra():
    with pytest.raises(RuntimeError, match="matching_sheet"): await service.remove_sheet(hunt, parent, matching.id)
    g.delete_sheet.assert_not_awaited(); sheets_db.delete.assert_not_called()
```

- [ ] **Step 2: Failing trigger tests**

```python
@pytest.mark.parametrize("seam", [...the eight...])
async def test_each_given_seam_schedules_one_refresh_for_the_parent(seam): ...
async def test_a_placement_that_changed_nothing_schedules_none(): ...
async def test_refresh_parent_rollup_schedules_it_when_the_parent_has_given_answers_and_not_otherwise(): ...
async def test_renaming_a_mini_schedules_it(): ...
async def test_a_burst_of_45_runs_at_most_two_refreshes():
    # refresh_given_matching_tab is slow (awaits an event); 45 schedule calls -> 1 running + 1 trailing
async def test_a_failing_refresh_is_logged_and_the_next_trigger_runs():
async def test_a_sheet_failure_does_not_fail_the_given_write():
```

- [ ] **Step 3: Run both, expect failures. Step 4: Implement.** Reuse the hunt tab's debounce shape (`_matching_refresh`, `MATCHING_RERUN_DELAY`) with a per-puzzle dictionary; do not change the hunt tab's.
- [ ] **Step 5: Run both with every `tests/test_matching_*.py`, `tests/test_given_*.py`, `tests/test_service_given_*.py`, `tests/test_files_mode_lifecycle.py`, `tests/test_minimeta_service.py`; expect pass; then the full suite, ruff, basedpyright.**
- [ ] **Step 6: Commit** (`feat(answers): a puzzle's matching tab is made, refreshed and kept in step`)

---

### Task 5: Commands, routes, payload, drawer

**Files:**
- Modify: `bot/cogs/puzzles.py` (`rebuild_matching` near 1535, `remove_sheet` near 2187), `bot/web/actions.py` (the sheet delete route near 500), `bot/web/data.py` (the extra-sheets query near 664), `frontend/src/types.ts`, `frontend/src/components/PuzzleDrawer.tsx`
- Test: `tests/test_given_matching_tab_commands.py` (new), `tests/test_web_given_matching_tab.py` (new), the payload test files, a drawer test beside the existing ones

**Behaviour and exact copy:**

| Case | Result |
|---|---|
| `!rebuild_matching` in the channel of a puzzle that holds given answers (organiser, as today) | awaits `refresh_given_matching_tab(hunt, puzzle, rewrite_header_rows=True)`; replies `:white_check_mark: Matching tab for Soup Test reconciled.`; with problems `:warning: Matching tab for Soup Test only partly reconciled: <problems joined with "; ">`; on an exception `:warning: Failed to reconcile the matching tab for Soup Test. Run \`!rebuild_matching\` again to finish.` |
| `!rebuild_matching` anywhere else, or in a mini's thread | today's behaviour, unchanged (the hunt's tab) |
| `!remove_sheet` naming the matching tab | `:x: The matching tab belongs to this puzzle's given answers and can't be removed.` |
| `DELETE /api/puzzles/<id>/sheets/<sheet_id>` for it | 400 `{"error": "matching_sheet"}` |
| Board payload, each item of a puzzle's `sheets` | gains `"matching": bool` |
| Drawer | no remove control on a sheet whose `matching` is true (as for `manual`); nothing else changes |
| `friendlyError` | `matching_sheet`: "The matching tab belongs to this puzzle's given answers and can't be removed." |

- [ ] **Step 1: Failing tests** for each row, with a second, ordinary extra sheet beside the matching one in every test so removing or flagging the wrong one fails.
- [ ] **Step 2: Run, expect failures. Step 3: Implement.** `!rebuild_matching` holds no puzzle lock today and takes none here; the refresh takes its own lock.
- [ ] **Step 4: Run the new files with `tests/test_web_route_gating.py`, the payload tests and the matching command tests; `npm test`, `npm run build`; then the full suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** (`feat(answers): !rebuild_matching in a puzzle's channel; the matching tab cannot be removed`)

---

### Task 6: Docs, hand-test script, gates

**Files:**
- Modify: `docs/commands.md`, `docs/user-guide.md`, `AGENTS.md`, `docs/PLANS.md`

- [ ] **Step 1: `docs/commands.md`**: `!rebuild_matching` in a puzzle's channel; `!remove_sheet` and the matching tab.
- [ ] **Step 2: `docs/user-guide.md`**: in "Given answers": the matching tab (where it is, the two tables, grey rows, the Notes column and adding your own columns after it, the filter tip, that it follows the puzzle and stays when everything is placed, not renaming its tables). Build-check the guide.
- [ ] **Step 3: `AGENTS.md`**: the matching tab is an `additional_sheets` row with `given_matching = 1`; its Tables are named from the page id and found by name; `MatchingLayout`; the refresh is scheduled, never awaited, from the given seams and `refresh_parent_rollup`; header writers skip it.
- [ ] **Step 4: `docs/PLANS.md`**: "Given answers, stage 3: to check on test", written from the code and marked as not run, continuing after the stage 2 script. It needs a real spreadsheet, so every check is first-hand: the tab appears beside the puzzle's own after `!add_given` (tabs hunt and files hunt); the two tables' rows after placing, moving, `!feeders`, `!feeds_nothing`; a typed note stays with its row through a move and an edit; a solver-added column after Notes survives; grey rows; row 1 totals; the filter and the hidden-row warning; renaming a Table from its pill and `!rebuild_matching`; deleting the tab by hand, then any placement; renaming the puzzle and a mini; solving the puzzle in a tabs hunt with a solved spreadsheet (tab moves, still refreshes) and unsolving; `!remove_sheet` refused; deleting a mini; deleting the puzzle; the pre-flight and post-check for migration 082; and a count of Sheets calls from the log for 10 quick placements.
- [ ] **Step 5: Final gates**: full pytest, ruff, basedpyright, `npm test`, `npm run build`; report each result line and the skipped counts.
- [ ] **Step 6: Commit** (`docs(answers): given answers stage 3: the matching tab, hand-test script`)
- [ ] **Step 7: Stop.** Report what was built, the gate results and the commit ids.
