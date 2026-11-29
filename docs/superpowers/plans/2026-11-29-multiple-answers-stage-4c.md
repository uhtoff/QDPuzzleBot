# Multiple answers stage 4c — the "Meta Matching" sheet tab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the "Unassigned Feeders" tab with a "Meta Matching" tab — a Metas table above
a Feeders table, rows never removed because something was assigned, solver notes kept — kept in
step by a coalesced background refresh.

**Architecture:** Pure row builders in `bot/core/matching.py` (added to 4a's module). An opt-in
whole-row mode in `GoogleSheets.reconcile_table`, used only by the two new Tables. A new
`ensure_matching_tab` on the gsheet cog builds the tab once. `PuzzleService.refresh_matching_tab`
reconciles Feeders then Metas under one lock; `refresh_matching_tab_safe` coalesces.

**Tech Stack:** Python 3.12, Google Sheets API v4 (native Tables), pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-multiple-answers-stage-4-design.md` — read
"Stage 4c", "Rename (approved)", "Test design", "Appendix A". Stage 4a (on this branch) already
added `bot/core/matching.py`, migration 071's `hunts.matching_*` columns, and
`PuzzleService.set_expected_feeding_answers`.

## Global Constraints

- Tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/t.log 2>&1` (one statement,
  read the log). Before each commit: task tests + `pipenv run ruff check`; last task also the
  full suite (`timeout 900 …tests/ -q`) and `pipenv run basedpyright bot/` (0 errors).
- Without the new mode, `reconcile_table` sends **exactly the requests it sends today** for the
  same inputs; every existing test in `tests/test_contribution_table_requests.py`,
  `tests/test_table_reconcile_plan.py`, `tests/test_evidence_service.py` passes **unchanged**.
- Solver-owned Notes columns are never written (except the one-time cut-over copy).
- Row operations on the Meta Matching tab are whole sheet rows (`deleteDimension` /
  `insertDimension`), never `deleteRange`.
- Tab title `"Meta Matching"`; Table names `"MatchingMetas"` / `"MatchingFeeders"`; old tab
  renamed `"Unassigned Feeders (old)"`. Tables are found by name, never by row number.
- The warning formula is the `MAP`/`SUBTOTAL(103, …)` form in the spec, verbatim; never the
  `OFFSET` form.
- A meta is named by its group name. Sheets: one service account, no extra API calls per solve
  beyond the coalesced refresh.
- Do not push.

## Review Focus

1. A hunt with **no** feeders and **no** metas yet (fresh hunt): tab creation and the row-1
   formulas must not error (`IFERROR(…, 0)` guards) and the reconcile sends no row ops (Task 4
   test `test_refresh_on_empty_hunt_creates_tab_and_writes_no_rows`).
2. A burst of 10 refresh requests while one runs → exactly 2 refreshes (Task 5).
3. A meta renamed / a puzzle renamed: existing rows updated in place, notes kept (keys are ids,
   so the plan updates; Task 2 covers via `plan_rows`).
4. A hunt in flight with the old tab whose old tab was deleted by hand: cut-over must not crash
   (rename + notes copy are best-effort, logged) (Task 6).
5. The Metas table growing pushes the Feeders table down without the Metas reconcile adopting
   any Feeders row (bounded extent; Task 3).

---

### Task 1: The approved rename (mechanical, no behaviour change)

**Files:** every file `grep -rln "refresh_unassigned\|rebuild_unassigned" bot tests docs` lists.

- [ ] **Step 1: Count.** `grep -rn "refresh_unassigned_safe" bot | wc -l` (and tests), bare
  `refresh_unassigned\b`, `rebuild_unassigned`. Record the counts in the report.
- [ ] **Step 2: Rename** `refresh_unassigned_safe` → `refresh_matching_tab_safe`,
  `refresh_unassigned` → `refresh_matching_tab`, command `rebuild_unassigned` →
  `rebuild_matching` (keep `aliases=["rebuild_unassigned"]`; update the gating entry in
  `tests/test_command_gating.py` and `docs/commands.md` mentions of the command name). Nothing
  else: the method still refreshes the old tab; strings like `"Unassigned Feeders"` and
  `rollup_lock(("unassigned", …))` stay.
- [ ] **Step 3: Verify** `grep -rn "refresh_unassigned\|rebuild_unassigned" bot tests docs` shows
  only the alias; full suite passes; ruff, basedpyright clean.
- [ ] **Step 4: Commit** `refactor(answers): rename refresh_unassigned → refresh_matching_tab, !rebuild_unassigned → !rebuild_matching`

### Task 2: Row builders

**Files:** Modify `bot/core/matching.py`; Test `tests/test_matching_rows.py` (new; import the
4a fixture builder from `tests/test_matching.py` — `from tests.test_matching import _fixture` —
do not copy it).

**Interfaces (produces):**

```python
def metas_rows(groups, puzzles, link_for: Callable[[PuzzleData], str | None] | None) -> list[list]
    # one per listed meta, groups sorted by id:
    # [f"m:{gid}", Link(group.name, url of target puzzle), target answer, assigned,
    #  pending or "", format_expected(...), need or ""]   (need int when known, else "")
def feeders_rows(groups, puzzles, link_for) -> list[list]
    # every feeder puzzle (is_feeder), puzzles sorted by id; per answer (by position):
    # [f"a:{pid}:{aid}", Link(name, url), answer, length, assigned_to]
    # no answers: [f"p:{pid}", Link(name, url), "✅" if expected_answers == 0 else "", "", assigned_to]
def assigned_to_text(puzzle, answer_or_None, name_of: Mapping[int, str], target_of) -> str
```

- target answer = the target puzzle's `solution` upper-cased when solved, else `""`.
- length = letters excluding spaces (as `unassigned_row`), `""` when no answer.
- `assigned_to`: answer → effective placement group names `", "`-joined, in
  `effective_placements` order; else `"Feeds nothing"` if the answer's state is `excluded`;
  else `""`. Placeholder → `"No answer"` if `expected_answers == 0`; `"Feeds nothing"` if
  `puzzle.no_meta`; else eligible feeds-target names joined; else `""`.
- `link_for=None` → plain `Link(name, None)`.

- [ ] **Step 1: Failing tests** from the 4a fixture (names are the group names "Fire" etc.):
  - `test_feeders_rows_assigned_to`: map key → assigned_to equals exactly
    `{"a:1:*": "Fire", "p:2": "Fire", "a:3:*": "Fire", LEMON: "Fire", LIME: "", PEAR: "Water",
    "p:6": "", PLUM: "", DATE: "Feeds nothing", "p:9": "Feeds nothing", "p:10": "No answer",
    GRAPE/OLIVE/MELON: "Earth", PEACH: ""}` (write real keys from the fixture's ids); P15 and
    M1 have no row; P10's Answer cell is `"✅"`.
  - `test_blank_assigned_to_count_equals_unassigned`: blanks == `hunt_totals(...)[1]` == 4.
  - `test_metas_rows`: keys `["m:FIRE", "m:WATER", "m:SKY", "m:EARTH"]` (ids), cells
    FIRE `[3, 1, "5", 1]`, WATER `[1, "", "6?", 5]`, SKY `[0, 1, "", ""]`, EARTH `[3, "", "2", -1]`
    for (Assigned, Unsolved, Expected, Need); SUN absent; a solved target shows its answer.
  - `test_rekey_via_plan_rows` (spec "Re-keying", through `table_reconcile.plan_rows` with real
    keys, a puzzle 7 with two answers 31 and 32 so a wrong match shows):
    (a) current `p:7` row, desired `a:7:31`,`a:7:32` → `p:7`'s grid row updated with `a:7:31`,
    `a:7:32` appended; (b) current `a:7:31`,`a:7:32`, desired `p:7` → first row re-keyed to
    `p:7`, second deleted; (c) current `a:7:31`,`a:7:32`, desired `a:7:31` → `a:7:32` row deleted,
    `a:7:31` kept in place.
- [ ] **Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS** (`member_identity` already
  reads both key forms — if (a)–(c) fail, STOP and report; `plan_rows` must not change).
- [ ] **Step 5: Commit** `feat(answers): Meta Matching row builders`

### Task 3: `reconcile_table` whole-row mode

**Files:** Modify `bot/cogs/puzzles_gsheet.py` (`reconcile_table`); Test
`tests/test_reconcile_whole_rows.py` (new; reuse the `_cog` / `_capture_with_table` helper shape
from `tests/test_contribution_table_requests.py` — import them if importable, else copy the
minimum).

**Interface:** new keyword `whole_rows: bool = False`. When True:
1. Read only the Table's rows: `'{tab}'!{key}1:{end}{table_end}` (A1 rows; `table_end` = the
   Table's `endRowIndex`); extent is exactly `header_row+1 .. table_end` (no stretch over keyed
   rows below). With no Table found → log error and return (no writes).
2. Deletes: `deleteDimension` `{"range": {"sheetId", "dimension": "ROWS", "startIndex": r,
   "endIndex": r+1}}`, bottom-up, after the updates.
3. Appends: one `insertDimension` `{"range": {"sheetId", "dimension": "ROWS", "startIndex":
   append_start, "endIndex": append_start+n}, "inheritFromBefore": true}` then the existing
   append `updateCells` at `append_start`.
4. `updateTable` resize as today. No `grey_below` in this mode (ignored).
5. A batch with any `deleteDimension` or `insertDimension` → `retry_ambiguous=False`.

- [ ] **Step 1: Failing tests:**
  - `test_whole_rows_exact_requests`: Table header at row index 3, data rows 4,5,6 keyed
    `m:1`,`m:2`,`m:3`, Table range rows 3–7, cols 0–8; desired `m:1`,`m:3`,`m:4`. Request kinds
    in order exactly `["updateCells", "updateCells", "deleteDimension", "insertDimension",
    "updateCells", "updateTable"]`; updates at rows 4 and 6; delete rows 5–6; insert rows 6–7
    with `inheritFromBefore` True; append written at row 6 with key `m:4`; `updateTable`
    rows 3–7; `_retry_ambiguous` False.
  - `test_whole_rows_does_not_adopt_rows_below`: Table rows 3–5 (one data row `m:1`) and a keyed
    row `a:9:1` at index 8 in the values below; desired `m:1` → no delete, no request touches
    row 8, the values read is bounded (assert the A1 range ends at row 5).
  - `test_default_mode_unchanged`: run the scenario of the existing
    `test_deletes_bottom_up_and_append_after_compaction` without the flag and assert the same
    request kinds list it produces today (record it from the current code first, before editing).
- [ ] **Step 2: Run → FAIL** (unknown kwarg). **Step 3: Implement** — branch only where the mode
  changes behaviour. **Step 4: Run new + the three existing files → PASS, existing unchanged.**
- [ ] **Step 5: Commit** `feat(sheets): reconcile_table whole-row mode for stacked Tables`

### Task 4: The tab and `refresh_matching_tab`

**Files:** Modify `bot/cogs/puzzles_gsheet.py` (new `ensure_matching_tab`),
`bot/core/sheet_tables.py` (two name constants), `bot/core/puzzle_service.py`
(`refresh_matching_tab` body, reserved titles, hunt-level tab check); Test
`tests/test_matching_tab_service.py`, `tests/test_matching_tab_requests.py` (new).

**Interfaces:**
- `MATCHING_METAS_TABLE_NAME = "MatchingMetas"`, `MATCHING_FEEDERS_TABLE_NAME = "MatchingFeeders"`
  in `bot/core/sheet_tables.py`.
- `GoogleSheets.ensure_matching_tab(page_id) -> tuple[str, str]` (metas table id, feeders table
  id). One batch where possible: pin the tab to index 0; write rows 0–1 and both header rows;
  `addTable` ×2; hide column A; add the grey conditional-format rule. Layout (0-based rows,
  columns A=0): row 0 — B `"Answers still needed:"`, C formula, D `"Unassigned:"`, E formula,
  G warning formula; row 1 — B the filter tip from the spec sketch; row 3 — Metas header
  `key, Meta, Answer, Assigned, Unsolved, Expected, Need, Notes` (Table cols 0–8, rows 3–4);
  row 6 — Feeders header `key, Puzzle, Answer, Length, Assigned to, Notes` (Table cols 0–6,
  rows 6–7). Column types: Assigned/Unsolved/Need/Length number, others text.
  Formulas (written with `USER_ENTERED`):
  C1 `=IFERROR(SUMIF(MatchingMetas[Need],">0"),0)`;
  E1 `=IFERROR(COUNTIFS(MatchingFeeders[Puzzle],"<>",MatchingFeeders[Assigned to],""),0)`;
  G1 the spec's warning formula with `<Unassigned cell>` = `E1`, wrapped in `IFERROR(…,"")`.
  Grey rule: `addConditionalFormatRule`, range rows 7..rowCount, cols 0–6, `CUSTOM_FORMULA`
  `=$E8<>""`, format grey text (`SOCIAL_GREY`-like) italic.
- `PuzzleService.refresh_matching_tab(hunt)` under `rollup_lock(("matching", hunt.id))`:
  lazily `_ensure_bot_tab(hunt, cog, "Meta Matching")` + `ensure_matching_tab`, store the three
  ids, commit the hunt; load groups (`TagGroupJsonDb.get_all`) and puzzles
  (`PuzzleJsonDb.get_all_from_hunt`); one `sheet_list` snapshot; reconcile Feeders
  (`data_col_count=5`, `numeric_cols=(3,)`, `table_name=MATCHING_FEEDERS_TABLE_NAME`,
  `whole_rows=True`, `sheet_snapshot=…`) **then** Metas (`data_col_count=7`,
  `numeric_cols=(3, 4, 6)`, Metas name, `whole_rows=True`, same snapshot).
- `RESERVED_TAB_TITLES` gains `"Meta Matching"` and `"Unassigned Feeders (old)"`; the hunt-level
  page-id list in `_collect_orphan_tabs` gains `matching_sheet_page_id` (keep
  `unassigned_sheet_page_id`).

- [ ] **Step 1: Failing tests:** requests test — `ensure_matching_tab` sends two `addTable` with
  the exact names, header column names and row ranges above, the three formulas verbatim, a
  conditional rule with formula `=$E8<>""`, tab index 0. Service test (DAOs and gsheet cog
  mocked) — first refresh creates and stores the three ids; feeders reconcile awaited before
  metas, both with `whole_rows=True` and the same snapshot object;
  `test_refresh_on_empty_hunt_creates_tab_and_writes_no_rows` (no groups/puzzles → desired
  rows `[]` for both); a second refresh does not call `ensure_matching_tab`; orphan scan skips
  the matching page id.
- [ ] **Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS. Step 5: Commit**
  `feat(answers): Meta Matching tab — Metas above Feeders`

### Task 5: Coalescing and triggers

**Files:** `bot/core/puzzle_service.py`, `bot/cogs/puzzles.py`, `bot/web/actions.py`; Test
`tests/test_matching_tab_triggers.py` (new).

**Coalescing** (`refresh_matching_tab_safe(hunt)`; the algorithm is pinned):

```python
st = self._matching_refresh.setdefault(hunt.id, {"running": False, "queued": False})
if st["running"]:
    st["queued"] = True
    return
st["running"] = True
try:
    while True:
        st["queued"] = False
        try:
            await self.refresh_matching_tab(HuntJsonDb.get_by_attr(id=hunt.id) or hunt)
        except Exception:
            logger.exception("background refresh_matching_tab failed for hunt %s", hunt.id)
        if not st["queued"]:
            break
finally:
    st["running"] = False
```

(`self._matching_refresh: dict = {}` set in `__init__`.) The `show_round` parameter is dropped.

**Triggers** (add `asyncio.create_task(self.refresh_matching_tab_safe(hunt))` where not already
present): `set_expected_feeding_answers`; group create, delete, rename, change type; a target
puzzle solved or unsolved. Find each seam with grep (`create_tag_group`, `delete_round`,
`rename_group`, `change_group_type`/convert methods, the solve/unsolve service paths) and put the
call in the **service** method so both Discord and web entry points get it; where a site already
schedules it, do not double it.

- [ ] **Step 1: Failing tests:** 10 calls while the first refresh is blocked on an
  `asyncio.Event` → `refresh_matching_tab` awaited exactly twice; an exception in the first
  refresh still lets the queued one run; one test per trigger above asserting the safe refresh
  is scheduled (patch it with an `AsyncMock`, `await asyncio.sleep(0)`).
- [ ] **Step 2–4: FAIL → implement → PASS. Step 5: Commit**
  `feat(answers): coalesced Meta Matching refresh and its triggers`

### Task 6: Cut-over, removal of the old tab code, docs

**Files:** `bot/core/puzzle_service.py`, `bot/cogs/puzzles_gsheet.py`, `bot/core/unassigned.py`,
`bot/core/sheet_tables.py`, tests that only covered the removed code, `docs/commands.md`,
`docs/user-guide.md`, `docs/PLANS.md`; Test `tests/test_matching_cutover.py` (new).

- Cut-over inside `refresh_matching_tab`, only when `matching_sheet_page_id` is None at entry
  **and** `unassigned_sheet_page_id` is set: rename that tab to `"Unassigned Feeders (old)"`
  (one `updateSheetProperties` title request); read its `A:E` values (A = puzzle id, E = Notes);
  after the first Feeders reconcile, write each non-empty note to the Notes cell (column F) of
  that puzzle's **first** row in the Feeders Table (find by key `a:<pid>:…` or `p:<pid>`, from a
  fresh read of column A within the Table range) in one `batch_update`. Every step best-effort:
  catch, `logger.exception`, carry on.
- After cut-over nothing writes the old tab. Delete `ensure_unassigned_table`,
  `UNASSIGNED_HEADER`, `unassigned_row`, `diff_rows` if no caller remains (grep first), the old
  tab body of `refresh_matching_tab`, and tests that only exercised them (list each removed test
  file/function in the report with the reason). `UNASSIGNED_TABLE_NAME` stays if anything still
  imports it.
- Docs: replace "Unassigned Feeders" tab descriptions with the Meta Matching tab (what each table
  shows, greyed assigned rows, the row-1 warning and the "Is empty" filter tip), `!rebuild_matching`
  (alias `!rebuild_unassigned`). `PLANS.md`: mark the worktable row done (stage 4c).

- [ ] **Step 1: Failing tests:** cut-over renames the old tab, copies notes for two puzzles —
  one with two answers (note lands on its first row only) and one placeholder — and skips an
  empty note; old tab missing (rename raises `HttpError`) → refresh still completes; a hunt with
  no old tab → no rename request.
- [ ] **Step 2–4: FAIL → implement → PASS; full suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** `feat(answers): Meta Matching cut-over; old Unassigned tab code removed`

### Task 7: Live check (controller, not a subagent)

On a scratch spreadsheet owned by the service account (as Appendix A's spikes), run
`ensure_matching_tab` + two reconciles with real rows, then confirm by API read-back and record
in the ledger: both Tables exist by name; formulas in C1/E1/G1 evaluate (not `#ERROR!`) on empty
and populated tables; growing the Metas table moves the Feeders table down intact; a deleted
Feeders row removes the whole sheet row. Delete the scratch spreadsheet. Anything only visible by
eye (grey rule look) is reported as unchecked at hand-over.
