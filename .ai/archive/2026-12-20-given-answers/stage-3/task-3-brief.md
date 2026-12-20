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

