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

