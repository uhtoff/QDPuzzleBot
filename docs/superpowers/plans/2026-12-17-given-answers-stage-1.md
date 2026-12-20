# Given answers, stage 1 (store and the list) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A puzzle can hold a list of given answers, added in bulk, edited, removed and listed from Discord and the dashboard, without any of them ever counting as the puzzle's own answer.

**Architecture:** Given answers are rows of `puzzle_answers` marked `given = 1`. The store loads them into `PuzzleData.given_answers`, never into `PuzzleData.answers`, and writes them by direct store calls (no dirty flag). Pure rules live in a new `bot/core/given.py`; `PuzzleService` gets three seams; the cog and the web routes are thin edges over them.

**Tech Stack:** Python 3.12, discord.py 2.7.1, Quart, MySQL 8.0 / MariaDB 10.11, pytest; React + Mantine + TanStack Query, vitest.

**Spec:** `docs/superpowers/specs/2026-12-17-given-answers-design.md` (build order item 1). Stages 2 to 4 (a mini's hidden group and placing, the matching tab, the dashboard Matching panel) each get their own plan after this one is live.

## Global Constraints

- **Anti-goal:** a puzzle's solved state, k-of-n, `puzzles.solution`, announcements, sheet header and board payload `answers` are exactly what they would be with no given answers.
- Every raw SQL statement on `puzzle_answers` names `given` explicitly. Always write the column as `` `given` `` (backticked).
- No placements, no hidden groups, no sheet writes and no announcements in this stage.
- Migration number **081**. Before merging, check other worktrees for a second 081 (`git worktree list`, then `ls migrations` in each).
- Migrations are plain `.sql` that runs on MySQL 8.0 (CI) and MariaDB 10.11: no `IF NOT EXISTS` on `ADD COLUMN`.
- Tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`, one statement, read the log. Patch DAOs at the service import site (`bot.core.puzzle_service.PuzzleJsonDb`). Factories from `tests/conftest.py`, not fixtures.
- Gates before the last commit: full pytest, `pipenv run ruff check`, `pipenv run basedpyright bot/` (0 errors), `npm test` and `npm run build` in `frontend/`. Never blind-apply `ruff --fix` for F401.
- Every bang command has a dashboard equivalent through the same `PuzzleService` seam, under the same puzzle lock.
- Dashboard actions show at once and work in the background; a layout change is shown to the user as a before and after before it is committed.
- Work in a worktree cut from **local** `staging` (origin is behind on purpose). Copy the gitignored `config.json` and `google_secrets.json` from the main checkout or the suite dies at import. Use the worktree's own paths for every edit and commit.
- Do not push. A push to `staging` is a deploy; the user decides when.
- User-facing words: "given answer", "mini". Commit trailers as the session's attribution reminder gives them.

## Review Focus

1. **`!unsolve` on a puzzle with given answers.** It clears every own answer through the "delete all rows" branch of the commit reconcile; the given answers must survive. (Task 1)
2. **A messy paste:** Windows line endings, blank lines, a trailing comma, mixed case, doubled spaces. One clean upper-cased list, no empty items. (Task 2)
3. **One item over 250 characters in a 45-item paste.** Nothing is written and the reply names the item. (Tasks 2, 4, 5)
4. **Every pasted item is already on the list, and the solver picks "Add without duplicates".** A plain "nothing added" reply, not an error and not an empty write. (Tasks 4, 5)
5. **A reference that is both a text and a position** (`!remove_given 3` when `3` is itself a given answer). Text wins, as `!remove_answer` does. (Task 2)

---

## File Structure

| File | Responsibility |
|---|---|
| `migrations/081_given_answers.sql` (new) | The `given` column |
| `bot/store/puzzle_data.py` | `PuzzleData.given_answers` |
| `bot/store/mysqldb.py` | Split load, scoped reconcile, three direct writers |
| `bot/web/data.py` | Board payload: `answers` leaves given rows out, `given_answers` carries them |
| `bot/core/given.py` (new) | Pure rules: parse a paste, find duplicates, find one by reference |
| `bot/core/puzzle_service.py` | `add_given_answers`, `edit_given_answer`, `remove_given_answer` |
| `bot/cogs/puzzles.py` | `!add_given`, `!edit_given`, `!remove_given`, `!given` |
| `bot/web/actions.py` | `POST/PATCH/DELETE /api/puzzles/<id>/given[...]` |
| `frontend/src/lib/given.ts` (new) | TypeScript mirror of parse and duplicates |
| `frontend/src/components/GivenAnswersSection.tsx` (new) | The drawer section |
| `frontend/src/types.ts`, `frontend/src/api.ts`, `frontend/src/components/PuzzleDrawer.tsx` | Type, hooks, mounting |
| `docs/commands.md`, `docs/user-guide.md`, `AGENTS.md`, `docs/PLANS.md` | Reference, guide, the durable rule, the hand-test script |

---

### Task 1: The mark and the store split

**Files:**
- Create: `migrations/081_given_answers.sql`
- Modify: `bot/store/puzzle_data.py` (beside `answers`), `bot/store/mysqldb.py` (`SPECIAL_ATTR` near line 944, `_hydrate_answers` near 1268, the answers reconcile in `commit` near 1445), `bot/web/data.py` (the two queries near 681 to 693)
- Test: `tests/test_given_answers_store.py` (new, LIVE `puzzlebot_test`; copy the helpers and the `try/finally` teardown from `tests/test_puzzle_answers_store.py`). Add the file name to the "Live-DB tests" list in `AGENTS.md`.

**Interfaces:**
- Produces:
  - `PuzzleData.given_answers: Optional[List[AnswerData]] = None` (None = not loaded; `[]` after a load with none)
  - `PuzzleJsonDb.add_given_answers(puzzle_id: int, texts: list[str], by: str | None) -> list[AnswerData]`
  - `PuzzleJsonDb.update_given_answer(puzzle_id: int, answer_id: int, text: str) -> bool`
  - `PuzzleJsonDb.delete_given_answer(puzzle_id: int, answer_id: int) -> bool`
  - `PuzzleJsonDb.get_given_answers(puzzle_id: int) -> list[AnswerData]`

- [ ] **Step 1: Write the migration**

```sql
ALTER TABLE `puzzle_answers`
  ADD COLUMN `given` TINYINT(1) NOT NULL DEFAULT 0 AFTER `feeds_nothing`;
```

Header comment, in the style of `077_hunt_team_name.sql`: what the column means (1 = handed out by the puzzle, never one of its own answers; spec path), that a second apply fails loudly on the duplicate column, and these two checks:

```sql
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SHOW COLUMNS FROM puzzle_answers LIKE 'given';
-- POST-CHECK (after the deploy has finished): expect 0.
--   SELECT COUNT(*) FROM puzzle_answers WHERE `given` <> 0;
```

Apply it locally: `pipenv run python migrate.py migrate`.

- [ ] **Step 2: Write the failing store tests**

`_insert_answer` in the new file takes a `given` argument. The tests, by name and assertion:

```python
def test_hydrate_splits_given_from_own():
    # own: PLUM(1), PEAR(2); given: ARIEL(1), BAKER(2)
    p = PuzzleJsonDb.get_by_attr(id=pid)
    assert [a.answer for a in p.answers] == ["PLUM", "PEAR"]
    assert [a.answer for a in p.given_answers] == ["ARIEL", "BAKER"]

def test_puzzle_with_no_given_rows_loads_an_empty_list():
    assert PuzzleJsonDb.get_by_attr(id=pid).given_answers == []

def test_dirty_commit_dropping_one_own_answer_keeps_given():
    p.answers = [p.answers[0]]; p.answers_dirty = True; PuzzleJsonDb.commit(p)
    assert _rows(pid, given=0) == ["PLUM"]
    assert _rows(pid, given=1) == ["ARIEL", "BAKER"]

def test_dirty_commit_clearing_every_own_answer_keeps_given():   # the !unsolve path
    p.answers = []; p.answers_dirty = True; PuzzleJsonDb.commit(p)
    assert _rows(pid, given=0) == []
    assert _rows(pid, given=1) == ["ARIEL", "BAKER"]

def test_add_given_continues_positions_and_marks_rows():
    PuzzleJsonDb.add_given_answers(pid, ["ARIEL", "BAKER"], "sam")
    added = PuzzleJsonDb.add_given_answers(pid, ["CAROL"], "sam")
    assert [(a.answer, a.position) for a in added] == [("CAROL", 3)]
    assert _rows(pid, given=1) == ["ARIEL", "BAKER", "CAROL"]
    assert _rows(pid, given=0) == []

def test_update_and_delete_given_refuse_an_own_answer():
    # own PLUM has id own_id; given ARIEL has id given_id
    assert PuzzleJsonDb.update_given_answer(pid, own_id, "X") is False
    assert PuzzleJsonDb.delete_given_answer(pid, own_id) is False
    assert _rows(pid, given=0) == ["PLUM"]
    assert PuzzleJsonDb.update_given_answer(pid, given_id, "ARIEL B") is True
    assert PuzzleJsonDb.delete_given_answer(pid, given_id) is True

def test_update_and_delete_given_refuse_another_puzzles_row():
    assert PuzzleJsonDb.delete_given_answer(other_pid, given_id) is False

def test_deleting_the_puzzle_deletes_its_given_rows():
    _delete_puzzle(pid); assert _rows(pid, given=1) == []
```

- [ ] **Step 3: Run them, expect failures**

Run: `timeout 120 pipenv run python -m pytest tests/test_given_answers_store.py -q > /tmp/test.log 2>&1`
Expected: errors on the missing attribute and methods.

- [ ] **Step 4: Implement the split in `bot/store/`**

- `PuzzleData.given_answers` beside `answers`, with a comment giving the rule. Add `'given_answers'` to `MySQLPuzzleJsonDb.SPECIAL_ATTR` (the generic `commit()` writes every other field as a column).
- `_hydrate_answers`: select `` `given` `` too; rows with 0 go to `answers`, rows with 1 to `given_answers`; both lists start `[]`. Placements are attached to both (stage 2 reads them).
- The reconcile in `commit`: both `DELETE FROM puzzle_answers` statements gain `` AND `given` = 0 ``; the `UPDATE` gains it too; the `INSERT` names the column with 0.
- The three writers and `get_given_answers`: every statement carries `` WHERE puzzle_id = %s AND `given` = 1 ``; `add_given_answers` numbers positions from the puzzle's current highest given position, in one transaction, and returns the new rows with ids.

- [ ] **Step 5: Run the store tests, expect pass. Then prove the two that guard the anti-goal by mutation.**

Remove `` AND `given` = 0 `` from the "delete all" branch: `test_dirty_commit_clearing_every_own_answer_keeps_given` must go red. Restore by editing the line back. Do the same for the load filter against `test_hydrate_splits_given_from_own`.

- [ ] **Step 6: Board payload, failing test first**

Find the test file that exercises the hunt payload builder in `bot/web/data.py` (start from `tests/test_web_answers.py`) and add, in its style:

```python
async def test_payload_answers_leave_given_rows_out():
    # puzzle 1: own PLUM; given ARIEL, BAKER
    assert [a["answer"] for a in puzzle["answers"]] == ["PLUM"]
    assert [a["answer"] for a in puzzle["given_answers"]] == ["ARIEL", "BAKER"]
    assert set(puzzle["given_answers"][0]) == {"id", "answer", "position", "feeds_nothing"}

async def test_payload_given_answers_is_empty_without_any():
    assert puzzle["given_answers"] == []
```

- [ ] **Step 7: Implement in `bot/web/data.py`**

The answers query and the placements query each gain `` AND a.`given` = 0 ``. A third query reads the hunt's given rows in `(puzzle_id, position, id)` order. Every top-level puzzle in the payload gets `given_answers` (a list, `[]` when none); a mini gets no such key.

- [ ] **Step 8: Run both test files and the existing answer suites**

Run: `timeout 180 pipenv run python -m pytest tests/test_given_answers_store.py tests/test_puzzle_answers_store.py tests/test_answer_placements_store.py tests/test_web_answers.py -q > /tmp/test.log 2>&1`
Expected: all pass.

- [ ] **Step 9: Commit** (`feat(answers): given mark on puzzle_answers, loaded apart from a puzzle's own answers (migration 081)`)

---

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

### Task 4: Discord commands

**Files:**
- Modify: `bot/cogs/puzzles.py` (beside `remove_answer`, near line 6022; the help map near line 143)
- Test: `tests/test_given_commands.py` (new; follow `tests/test_answer_commands.py`)

**Interfaces:**
- Consumes: Task 2 (`parse_given`, `duplicates`, `without_duplicates`, `find_given`, the two exceptions), Task 3's seams, `ChoiceView` from `bot/cogs/ui.py`.
- Produces: `add_given`, `edit_given`, `remove_given`, `given` as `commands.hybrid_command`s, each `@with_puzzle_mutex(wait=False)`.

Exact copy:

| Case | Reply |
|---|---|
| Not a puzzle channel | the existing `send_not_puzzle_channel` |
| In a mini's thread (any of the four) | `:x: Given answers go on the main puzzle, not a mini. Run this in the puzzle's channel.` |
| `!add_given` with nothing | ``:x: Usage: `!add_given` then the answers, one per line or separated by commas.`` |
| Added | `Added 45 given answers.` / `Added 1 given answer.` |
| Duplicates found | ``These are already on the list or repeated: `ARIEL`, `BAKER`. Are you sure?`` with buttons **Add all** (`all`), **Add without duplicates** (`skip`), **Cancel** (`cancel`) |
| Cancelled or timed out | `Nothing added.` |
| "Add without duplicates" leaves none | `Nothing added: every one is already on the list.` |
| Item too long | ``:x: `XXXXXXXXXXXXXXXXXXXX…` is longer than 250 characters. Nothing added.`` (first 20 characters) |
| Over the cap | `:x: That is 201 answers; the most in one go is 200. Nothing added.` |
| `!given` with none | ``No given answers. Add them with `!add_given`.`` |
| `!given` | `Given answers (45):` then ``1. `ARIEL` `` per line, split across messages under Discord's 2000-character limit |
| `!remove_given REF` done | ``Removed given answer `ARIEL`.`` |
| `!edit_given REF = NEW` done | ``Changed given answer `ARIEL` to `ARIEL B`.`` |
| Edit would duplicate | ``` `ARIEL B` is already on the list. Are you sure?``` with **Change** (`all`), **Cancel** (`cancel`) |
| Ambiguous reference | ``:x: `ARIEL` matches more than one given answer — give its position instead.`` then the list |
| No match | ``:x: No given answer matches `ZEBRA`.`` then the list |

`!edit_given` takes `REF = NEW` (split on the first `=`); missing either side is a usage line.

- [ ] **Step 1: Write the failing tests**

One test per row of the table, asserting the exact reply text and what the service was asked to do. The ones that carry weight:

```python
async def test_add_given_with_no_duplicates_adds_straight_away():
    await cog.add_given(ctx, text="ariel\nbaker")
    service.add_given_answers.assert_awaited_once_with(hunt, puzzle, ["ARIEL", "BAKER"], by=ctx.author.display_name)
    ctx.send.assert_awaited_with("Added 2 given answers.")

async def test_duplicates_ask_and_add_without_duplicates_drops_them():
    # puzzle.given_answers: ARIEL; paste "ARIEL\nBAKER\nBAKER"; ChoiceView resolves "skip"
    service.add_given_answers.assert_awaited_once_with(hunt, puzzle, ["BAKER"], by=...)

async def test_duplicates_add_all_adds_every_item_typed():
    # same paste; ChoiceView resolves "all"
    service.add_given_answers.assert_awaited_once_with(hunt, puzzle, ["ARIEL", "BAKER", "BAKER"], by=...)

async def test_duplicates_timeout_writes_nothing():
    service.add_given_answers.assert_not_awaited(); ctx.send.assert_awaited_with("Nothing added.")

async def test_all_duplicates_then_skip_says_nothing_added():
    ctx.send.assert_awaited_with("Nothing added: every one is already on the list.")
    service.add_given_answers.assert_not_awaited()

async def test_too_long_item_writes_nothing(): ...
async def test_refused_in_a_minis_thread(): ...
async def test_given_lists_in_position_order(): ...
```

- [ ] **Step 2: Run, expect failures**

Run: `timeout 60 pipenv run python -m pytest tests/test_given_commands.py -q > /tmp/test.log 2>&1`

- [ ] **Step 3: Implement the four commands**

The duplicate question follows the pattern `remove_answer` uses for its reopen question: ask after the lock is released, then take the lock again, reload the puzzle and work out the final list against the list **as it is then** (so two solvers pasting the same list do not both add it unasked). Help text for each command in the docstring style of its neighbours, and a `"given"` entry in the help map near line 143.

- [ ] **Step 4: Run, expect pass**

- [ ] **Step 5: Commit** (`feat(answers): !add_given, !edit_given, !remove_given and !given`)

---

### Task 5: Web routes

**Files:**
- Modify: `bot/web/actions.py` (beside `edit_puzzle_answer`, near line 759)
- Test: `tests/test_web_given.py` (new; follow `tests/test_web_answers.py`)

**Interfaces:**
- Consumes: Tasks 2 and 3; `_route_ctx(_visible_hunt_for_puzzle(puzzle_id))` and `puzzle_lock(puzzle_id)` as `_answer_write_route` uses them, with the same permission and audit calls (audit names `given_add`, `given_edit`, `given_remove`). `_answer_write_route` itself is not reused: its tail presents an answer write, and nothing is presented here.
- Produces:

| Route | Body | 200 | Errors |
|---|---|---|---|
| `POST /api/puzzles/<int:puzzle_id>/given` | `{"text": str, "duplicates": "ask" \| "all" \| "skip"}` (default `ask`) | `{"added": n, "given_answers": [...]}` in the payload shape of Task 1 | 409 `{"error": "given_duplicates", "duplicates": [...]}` (mode `ask` and some found; nothing written); 400 `bad_given` (nothing parsed), `answer_too_long`, `too_many_given` with `"max": 200`, `given_on_mini`; 404 `puzzle_not_found` |
| `PATCH /api/puzzles/<int:puzzle_id>/given/<int:answer_id>` | `{"answer": str, "confirm_duplicate": bool}` | `{"given_answers": [...]}` | 409 `given_duplicate` (unless confirmed); 400 `bad_answer`, `answer_too_long`; 404 `given_not_found` |
| `DELETE /api/puzzles/<int:puzzle_id>/given/<int:answer_id>` | none | `{"given_answers": [...]}` | 404 `given_not_found` |

- [ ] **Step 1: Write the failing tests**: one per cell of the errors column, one per success, plus:

```python
async def test_post_skip_when_all_are_duplicates_returns_added_zero():
    # list: ARIEL; body {"text": "ARIEL", "duplicates": "skip"}
    assert (status, body["added"]) == (200, 0)
    service.add_given_answers.assert_not_awaited()

async def test_post_checks_duplicates_inside_the_lock():
    # the puzzle is loaded after puzzle_lock is entered, and that copy's list is what is compared
```

- [ ] **Step 2: Run, expect failures**

Run: `timeout 60 pipenv run python -m pytest tests/test_web_given.py -q > /tmp/test.log 2>&1`

- [ ] **Step 3: Implement the three routes**, sharing one small helper for the ctx, lock, load and audit.

- [ ] **Step 4: Run, expect pass**

- [ ] **Step 5: Commit** (`feat(web): routes to add, edit and remove given answers`)

---

### Task 6: Dashboard drawer section

**Files:**
- Create: `frontend/src/lib/given.ts`, `frontend/src/lib/given.test.ts`, `frontend/src/components/GivenAnswersSection.tsx`, `frontend/src/components/GivenAnswersSection.test.tsx`
- Modify: `frontend/src/types.ts` (`Puzzle.given_answers?: GivenAnswer[]`, `GivenAnswer = {id, answer, position, feeds_nothing}`), `frontend/src/api.ts` (`useAddGiven`, `useEditGiven`, `useRemoveGiven`; `friendlyError` lines for `given_duplicates`, `given_duplicate`, `given_on_mini`, `too_many_given`, `given_not_found`, `bad_given`), `frontend/src/components/PuzzleDrawer.tsx`

**Interfaces:**
- Consumes: Task 5's routes, Task 1's payload field.
- Produces: `parseGiven(text): string[]`, `givenKey(text): string`, `duplicates(existing, fresh): string[]`, `withoutDuplicates(existing, fresh): string[]`; `<GivenAnswersSection puzzle={...} huntUid={...} />`.

- [ ] **Step 1: Mock-up for the user, before any component code is committed**

A before and after of the puzzle drawer from the mocked dashboard, served on the LAN (`0.0.0.0`, report the `hostname -I` address): the drawer of a puzzle with none (a single "Add given answers" control), with 45 (a count, the list as chips, edit and remove on each), the paste box open, and the three-way duplicates question. Wait for the user's answer and record it in this file under the step. No Alt+click anywhere; touch works by tap.

  *Answer (user, 2026-12-17): "Looks good", to the section sitting after Minis and before Images, the chips in a capped box that scrolls, "Add more" beneath, and a chip's Edit / Remove menu. Shown from the built, uncommitted section rendered against the mocked API.*

- [ ] **Step 2: Write the failing `given.test.ts`**: the same cases, values and expected results as `tests/test_given_rules.py` for parse, key, `duplicates` and `withoutDuplicates` (throwing `RangeError` where Python raises `TooManyGiven`; length is left to the server).

- [ ] **Step 3: Run, expect failures.** Run: `npx vitest run src/lib/given.test.ts` in `frontend/`.

- [ ] **Step 4: Implement `given.ts`; run; expect pass.**

- [ ] **Step 5: Write the failing component tests**

```tsx
it("is not shown for a mini")
it("adds a clean paste at once: chips appear before the request resolves")
it("asks when the paste repeats the list, and 'Add without duplicates' sends duplicates: 'skip'")
it("puts the chips back and shows a toast when the request fails")
it("removes a chip at once and restores it on failure")
it("asks before an edit that matches another given answer, and sends confirm_duplicate on Change")
```

- [ ] **Step 6: Implement the section and the hooks, as approved in Step 1**

Optimistic for add, edit and remove (the pattern the drawer's other answer actions use, with the failure toast). The duplicates question is asked on the client from `duplicates(...)` before anything is sent; a 409 from the server (the list changed meanwhile) reopens the same question with the server's list. Mounted in `PuzzleDrawer.tsx` for any puzzle that is not a mini.

- [ ] **Step 7: Run `npm test` and `npm run build` in `frontend/`; expect both clean.**

- [ ] **Step 8: Commit** (`feat(dashboard): given answers in the puzzle drawer`)

---

### Task 7: Docs, the hand-test script, final gates

**Files:**
- Modify: `docs/commands.md`, `docs/user-guide.md`, `AGENTS.md`, `docs/PLANS.md`

- [ ] **Step 1: `docs/commands.md`**: the four commands with usage and one example each.

- [ ] **Step 2: `docs/user-guide.md`**: a short "Given answers" item, dashboard way first, a *From Discord:* line after. Say what they are for in one sentence (a puzzle that hands you a list to sort onto its minis) and that sorting them arrives in a later release. Build-check the guide: symlink the main checkout's `frontend/node_modules` into the worktree, `node build-guide.mjs` from `frontend/`, remove the symlink.

- [ ] **Step 3: `AGENTS.md`**, under "Database & migrations":

> A puzzle's given answers (`puzzle_answers.given = 1`) load into `PuzzleData.given_answers`, never `answers`. Any SQL on `puzzle_answers` must say which it wants. Code from before migration 081 reads them as the puzzle's own answers: once a site holds given answers, fix forward, never roll back.

- [ ] **Step 4: `docs/PLANS.md`**: a "Given answers, stage 1: to check on test" block. State at its top that the setup was written from the code and has not been run. Setup: a scratch hunt, `!p Soup Test`, `!add_mini Oxtail`. Checks, numbered, each with what to do and what should be seen; do 3, 4 and 5 first (they rest on behaviour the suite only reaches through a mocked Discord or a local database):

1. Pre-flight and post-check queries from the migration header, on test, with their expected results.
2. `!add_given` with six lines: reply "Added 6 given answers."; `!given` lists six in order.
3. The puzzle's pin, board card and sheet header still read unsolved, 0 of 1.
4. `!solve PLUM`, then `!unsolve`: after each, `!given` still lists six.
5. `!add_answer` / `!remove_answer` on the puzzle: `!given` still lists six, and `!answers` never shows a given one.
6. `!add_given` repeating two of them: the question names both; "Add without duplicates" adds only the new ones.
7. `!add_given` in Oxtail's thread: refused with the mini message.
8. Dashboard drawer: the six show; paste three more and they appear at once; edit one; remove one; reload and the list is as left.
9. A second dashboard tab shows each change without a reload.
10. `!remove_given 2`, `!edit_given ARIEL = ARIEL B`: replies as in the table.
11. The hunt's Matching panel and Meta Matching tab show no given answer anywhere.
12. Delete the puzzle: no error; the post-check count for it is 0.

- [ ] **Step 5: Final gates**

```bash
timeout 600 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1
```
```bash
pipenv run ruff check
```
```bash
pipenv run basedpyright bot/
```
Expected: all tests pass with the skipped count unchanged from `staging`; no ruff findings; 0 basedpyright errors. `npm test` and `npm run build` were run in Task 6; re-run if anything in `frontend/` changed since.

- [ ] **Step 6: Commit** (`docs(answers): given answers stage 1: commands, guide, the store rule, hand-test script`)

- [ ] **Step 7: Stop.** Report what was built, the gate results and the commit ids. Merging to `staging` and pushing are the user's calls.
