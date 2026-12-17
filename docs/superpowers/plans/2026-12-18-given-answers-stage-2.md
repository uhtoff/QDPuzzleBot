# Given answers, stage 2 (placing on minis) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A given answer can be placed on, moved between and taken off the minis of the puzzle that holds it, each mini shows Assigned / Expected / Need for them, from Discord and through the API.

**Architecture:** A mini gets a hidden group of the existing stored type `Minimeta` (made by the existing `_hidden_group_for`), and a given answer's placement is an ordinary `answer_placements` row onto it. Given placements are written by direct store calls, never by the puzzle `commit` reconcile. Where a given answer may go is worked out from the parent's minis, not from `feeds` tags, and placing adds no tag. No sheet work (stage 3) and no dashboard panel (stage 4): this stage ends at the Discord commands, the routes, the board payload and the TypeScript count.

**Tech Stack:** Python 3.12, discord.py 2.7.1, Quart, MySQL 8.0 / MariaDB 10.11, pytest; TypeScript, vitest.

**Spec:** `docs/superpowers/specs/2026-12-17-given-answers-design.md` (build order item 2; sections "A mini's hidden group", "Where a given answer may be placed", "Counting", "Commands", the lock rules, examples B to E, H and I). Stage 1 plan: `docs/superpowers/plans/2026-12-17-given-answers-stage-1.md`.

## Global Constraints

- **Anti-goals:** a mini's hidden group appears nowhere a group appears (board, Arrange, group lists and codes, the hunt's Matching, totals); `is_target` and `is_minimeta` stay false for a mini that has one; a mini with given answers placed on it solves, unsolves, renames and announces exactly as one without; the hunt's Matching counts and lists are identical with and without a puzzle that has given answers placed; a given answer never counts as the puzzle's own.
- **Placing a given answer adds no tag to anything, announces nothing, and refreshes no sheet.**
- A given answer may be placed only on a mini of the puzzle that holds it.
- A mini still cannot be promoted, cannot have minis, and no puzzle can be tagged into its hidden group.
- **Locks** (same in Discord and on the web): adding, editing, removing a given answer holds the parent's lock (stage 1). A mini's hidden group is only made or deleted while that mini's lock is held. Placing, moving, taking off, or marking "feeds nothing" holds the parent's lock and its minis' locks in ONE sorted acquisition (`puzzles_lock(with_minis_lock_ids(parent_id))`), never nested inside another puzzle lock. A Discord button prompt is asked with no lock held.
- Every SQL statement on `puzzle_answers` names `` `given` `` (the guard test `tests/test_given_sql_guard.py` enforces it); every new statement on `answer_placements` for given answers joins `puzzle_answers` with `` `given` = 1 `` and the parent's `puzzle_id`.
- No migration in this stage.
- Tests: `PY=~/.local/share/virtualenvs/subpuzzle-stage-3-_PzkyRwr/bin/python` (`pipenv run` does not work in this worktree); `timeout 180 $PY -m pytest <files> -q > /tmp/<name>.log 2>&1` as one statement, read the log; foreground only. Patch DAOs at the service import site. Factories from `tests/conftest.py`.
- Gates before the last commit: full pytest, `$PY -m ruff check`, `basedpyright --pythonpath $PY bot/` (0 errors), `npm test` and `npm run build` in `frontend/`. Never blind-apply `ruff --fix` for F401.
- Two instances in every placement test (two given answers, two minis), chosen so a swapped argument fails.
- Work in the worktree `/home/russ/projects/puzzbot/.claude/worktrees/given-answers-1`, branch `given-answers-2`. Do not push.
- User-facing words: "given answer", "mini".

## Review Focus

1. **Deleting a mini that has given answers on it**, by every route (one mini, all minis, the parent, a group delete, a target swap that deletes, the hunt): the hidden group goes, the placements go, the given answers stay, unplaced. (Task 3)
2. **A mini whose name is also a group's name or code**, or is a number: `!feeds Oxtail ARIEL` goes to the mini when ARIEL is a given answer; a hunt group of the same name still works for the puzzle's own answers. (Tasks 2, 4)
3. **A given answer whose text equals one of the puzzle's own answers** in `!feeds_nothing`: the bot asks, never picks. (Task 4)
4. **Solving, unsolving and renaming a mini that has a hidden group**: same announcements and sheet calls as without, and the group's name and status follow. (Task 3)
5. **Two solvers placing at once, and a placement racing a mini delete**: no second hidden group for one mini, none left behind for a deleted mini. (Tasks 3, 4, 5)

---

## File Structure

| File | Responsibility |
|---|---|
| `bot/store/mysqldb.py` | Direct writers for a given answer's placements and flag; lookup of a parent's minis' hidden groups |
| `bot/core/matching.py` | `given_count`: the count for one mini |
| `bot/core/given.py` | Telling "MINI ANSWER" apart in typed text; finding a given answer by text |
| `bot/core/puzzle_service.py` | Seams: place, unplace, feeds-nothing, expected count, counts; dropping a mini's hidden group wherever a mini is deleted |
| `bot/cogs/puzzles.py` | `!feeds` / `!feeds_only` / `!remove_from` with a mini; `!feeds_nothing` / `!feeds_something` with a given answer; `!given` shows placements; `!feeders` in a mini's thread |
| `bot/web/actions.py`, `bot/web/data.py` | Three routes; payload: where each given answer is placed, each mini's expected count |
| `frontend/src/types.ts`, `frontend/src/lib/matching.ts` | Types and the mirrored count (no UI) |
| `ops/subpuzzle/check-2a.sh` | Allow a hidden group whose target puzzle is a mini |
| `docs/commands.md`, `docs/user-guide.md`, `AGENTS.md`, `docs/PLANS.md` | Reference, guide, the durable rule, the hand-test script |

---

### Task 1: Store

**Files:**
- Modify: `bot/store/mysqldb.py` (beside the stage 1 given writers near line 1327; `MySQLTagGroupJsonDb` near `get_minimeta_group`, line 717)
- Test: `tests/test_given_placements_store.py` (new, LIVE `puzzlebot_test`; helpers and `try/finally` teardown as in `tests/test_given_answers_store.py`; add it to the Live-DB list in `AGENTS.md`, keeping the two columns aligned)

**Interfaces:**
- Produces, on `PuzzleJsonDb`:
  - `place_given(puzzle_id: int, answer_id: int, group_id: int, *, only: bool) -> bool` (True if anything changed; `only` removes the answer's other placements; also clears the answer's `feeds_nothing`)
  - `unplace_given(puzzle_id: int, answer_id: int, group_id: int) -> bool`
  - `clear_given_placements(puzzle_id: int, answer_id: int) -> int` (rows removed)
  - `set_given_feeds_nothing(puzzle_id: int, answer_id: int, on: bool) -> bool` (`on` also removes every placement of the answer)
- Produces, on `TagGroupJsonDb`:
  - `get_given_groups(parent_id: int) -> dict[int, TagGroupData]`: the `Minimeta` groups whose target puzzle is a mini of `parent_id`, keyed by the mini's puzzle id.
- Each writer returns False / 0 and writes nothing when `answer_id` is not a given answer of `puzzle_id`.

- [ ] **Step 1: Write the failing tests**

Fixture, built by SQL in the test: parent P with given answers ARIEL, BAKER and own answer PLUM; minis M1, M2 (each with a `subpuzzle` tag into P's `Minimeta` group); hidden groups G1 (target M1) and G2 (target M2), each `Minimeta` with a `target` tag.

```python
def test_place_adds_and_only_moves():
    assert PuzzleJsonDb.place_given(P, ariel, G1, only=False) is True
    assert PuzzleJsonDb.place_given(P, ariel, G2, only=False) is True
    assert _placements(ariel) == [G1, G2]
    assert PuzzleJsonDb.place_given(P, ariel, G2, only=True) is True
    assert _placements(ariel) == [G2]
    assert _placements(baker) == []                      # the other answer is untouched

def test_place_again_changes_nothing():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    assert PuzzleJsonDb.place_given(P, ariel, G1, only=False) is False

def test_place_clears_feeds_nothing():
    PuzzleJsonDb.set_given_feeds_nothing(P, ariel, True)
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    assert _feeds_nothing(ariel) is False

def test_feeds_nothing_on_removes_placements_and_off_restores_nothing():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    assert PuzzleJsonDb.set_given_feeds_nothing(P, ariel, True) is True
    assert (_feeds_nothing(ariel), _placements(ariel)) == (True, [])
    assert PuzzleJsonDb.set_given_feeds_nothing(P, ariel, False) is True
    assert _placements(ariel) == []

def test_unplace_and_clear():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False); PuzzleJsonDb.place_given(P, ariel, G2, only=False)
    assert PuzzleJsonDb.unplace_given(P, ariel, G1) is True
    assert PuzzleJsonDb.unplace_given(P, ariel, G1) is False
    assert PuzzleJsonDb.clear_given_placements(P, ariel) == 1

def test_writers_refuse_an_own_answer_and_another_puzzles_answer():
    assert PuzzleJsonDb.place_given(P, plum, G1, only=False) is False
    assert PuzzleJsonDb.place_given(OTHER, ariel, G1, only=False) is False
    assert PuzzleJsonDb.set_given_feeds_nothing(P, plum, True) is False
    assert _placements(plum) == [] and _feeds_nothing(plum) is False

def test_hydrate_carries_given_placements():
    PuzzleJsonDb.place_given(P, ariel, G2, only=False)
    p = PuzzleJsonDb.get_by_attr(id=P)
    assert [(a.answer, a.placements) for a in p.given_answers] == [("ARIEL", [G2]), ("BAKER", [])]

def test_own_answer_commit_leaves_given_placements_alone():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    p = PuzzleJsonDb.get_by_attr(id=P); p.answers = []; p.answers_dirty = True; PuzzleJsonDb.commit(p)
    assert _placements(ariel) == [G1]

def test_deleting_the_group_removes_its_placements_and_keeps_the_answer():
    PuzzleJsonDb.place_given(P, ariel, G1, only=False)
    TagGroupJsonDb.delete(G1)
    assert _placements(ariel) == [] and _given_texts(P) == ["ARIEL", "BAKER"]

def test_get_given_groups_is_keyed_by_mini_and_leaves_the_parents_group_out():
    assert {m: g.id for m, g in TagGroupJsonDb.get_given_groups(P).items()} == {M1: G1, M2: G2}
    assert TagGroupJsonDb.get_given_groups(OTHER) == {}
```

- [ ] **Step 2: Run, expect failures on the missing methods.**

Run: `timeout 120 $PY -m pytest tests/test_given_placements_store.py -q > /tmp/given2-t1.log 2>&1`

- [ ] **Step 3: Implement**

Every writer's statements are scoped through `puzzle_answers` on `puzzle_id = %s` and `` `given` = 1 `` (an `INSERT ... SELECT` from `puzzle_answers`, or a `DELETE ... WHERE answer_id IN (SELECT ...)`); use `INSERT IGNORE`-free SQL that runs on both servers (check for the row first, or `ON DUPLICATE KEY UPDATE`). `get_given_groups` uses the helpers in `bot/store/subpuzzle_sql.py` to find the minis of `parent_id`.

- [ ] **Step 4: Run the new file with `tests/test_given_answers_store.py`, `tests/test_answer_placements_store.py` and `tests/test_given_sql_guard.py`; expect pass.** Prove `test_writers_refuse_an_own_answer_and_another_puzzles_answer` by mutation (drop the `` `given` = 1 `` scope from `place_given`, see red, restore by editing back).

- [ ] **Step 5: Commit** (`feat(answers): store writers for a given answer's placements; a parent's minis' hidden groups`)

---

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

### Task 4: Discord commands

**Files:**
- Modify: `bot/cogs/puzzles.py` (`feeds` near 2986, `feeds_only` near 3024, `remove_from` near 3060, `_feeds_nothing_cmd` near 3188, `feeders` near 5940, `given` from stage 1)
- Test: `tests/test_given_placement_commands.py` (new; follow `tests/test_placement_commands.py` and `tests/test_given_commands.py`)

**Interfaces:**
- Consumes: Task 2 (`split_mini_and_given`, `find_given_by_text`), Task 3's seams, `matching.is_overfill`, `matching.format_expected`, `ChoiceView`, `after_puzzle_unlock`, `_relock_puzzle(ctx, puzzle_id, with_minis=True)`.

**Behaviour**

- In `feeds`, `feeds_only` and `remove_from`, before any group is resolved: when the puzzle holds given answers and has minis, try `split_mini_and_given([meta_code, *answer.split()], minis, puzzle)` (for a slash invocation: `meta_code` as the whole mini reference and `answer` as the whole answer). A split means the given path; None means today's behaviour, unchanged.
- The given path runs after the command's own lock is released (`after_puzzle_unlock`), under `_relock_puzzle(ctx, puzzle.id, with_minis=True)`, on the reloaded puzzle and the mini re-read by id; if the mini or the given answer has gone meanwhile it replies with the "no longer" line and writes nothing.
- `_feeds_nothing_cmd` with text: an all-digit reference always means one of the puzzle's own answers, as today. Otherwise look for the text among the own answers and among the given answers. Only given: the given path. Only own, or neither: today's behaviour. Both: ask with `ChoiceView` (no lock held), then act.
- `!given` lists where each is placed.
- `!feeders` in a mini's thread whose parent holds given answers handles that mini's expected count (the decorator already holds the mini's lock). In any other channel, and in a mini's thread whose parent holds none, it behaves as today.

Exact copy:

| Case | Reply |
|---|---|
| `!feeds Oxtail ARIEL` | ``:white_check_mark: `ARIEL` is now on Oxtail.`` |
| `!feeds_only Oxtail ARIEL` | ``:white_check_mark: `ARIEL` is now on Oxtail only.`` |
| Already there, nothing changed | ``:information_source: `ARIEL` is already on Oxtail.`` |
| Over-fill after a placement (`is_overfill` true) | the success line, then a new line `⚠ Oxtail now has 10 of an expected 9.` |
| `!remove_from Oxtail ARIEL` | ``:white_check_mark: `ARIEL` is off Oxtail.`` |
| Not on that mini | ``:x: `ARIEL` isn't on Oxtail.`` |
| Mini or answer gone during the wait | `:x: That mini or given answer is no longer there. Nothing changed.` |
| `!feeds_nothing ARIEL` (given) | ``:white_check_mark: Given answer `ARIEL` feeds nothing.`` |
| `!feeds_something ARIEL` (given) | ``:white_check_mark: Given answer `ARIEL` can be placed again.`` |
| Text is both an own and a given answer | ``Is `PLUM` this puzzle's own answer, or the given answer?`` with buttons **Own answer** (`own`), **Given answer** (`given`), **Cancel** (`cancel`); cancel or timeout: `Nothing changed.` |
| `!given` | `Given answers (3):` then ``1. `ARIEL` → Split Pea, Oxtail``, ``2. `BAKER` (feeds nothing)``, ``3. `CAROL` `` (minis in number order) |
| `!feeders` bare, in Oxtail's thread | `Oxtail: 3 given answers placed, expecting 9 — 6 still needed.`; with none expected: `Oxtail: 3 given answers placed, no expected count set.`; exact: `… expecting 3 — all placed.`; over: `… expecting 2 — 1 over.`; a guess shows `9?`; one placed reads `1 given answer placed` |
| `!feeders 9` / `!feeders 9?` | `:white_check_mark: Oxtail now expects 9 given answers.` / `… expects 9? given answers.` |
| `!feeders clear` | `:white_check_mark: Oxtail's expected count is cleared.` |
| `!feeders 0`, `!feeders 201`, not a number | `:x: Give a number from 1 to 200, optionally with a ? for a guess, or clear.` |

- [ ] **Step 1: Write the failing tests**: one per row, asserting the exact reply and the exact service call (which mini, which answer id, `only`), with two minis and two given answers throughout. The ones that carry weight:

```python
async def test_feeds_mini_given_places_on_that_mini():
    await cog.feeds(ctx, "Oxtail", answer="ARIEL")
    service.place_given_answer.assert_awaited_once_with(hunt, fresh_parent, oxtail, ariel.id, only=False)
    service.place_answer.assert_not_awaited(); service.tag_with_edge.assert_not_awaited()

async def test_feeds_with_a_group_code_is_unchanged_when_the_rest_is_not_a_given_answer():
    await cog.feeds(ctx, "TROUND", answer="PLUM")        # falls through to resolve_group_and_answer
    service.place_given_answer.assert_not_awaited()

async def test_feeds_takes_the_parent_and_minis_locks_after_releasing_its_own():
    # the write happens inside _relock_puzzle(ctx, parent.id, with_minis=True), entered after the decorator's lock is released

async def test_feeds_nothing_number_is_always_an_own_answer(): ...
async def test_feeds_nothing_text_in_both_asks_and_never_picks(): ...
async def test_overfill_line_follows_a_placement_past_a_confirmed_count(): ...
async def test_feeders_in_a_minis_thread_whose_parent_has_no_given_answers_is_unchanged(): ...
```

- [ ] **Step 2: Run, expect failures.** `timeout 120 $PY -m pytest tests/test_given_placement_commands.py -q > /tmp/given2-t4.log 2>&1`
- [ ] **Step 3: Implement.** One private helper for "run this given write under the parent-and-minis lock, on fresh objects". Help text for each changed command gains one line with the mini form.
- [ ] **Step 4: Run with `tests/test_placement_commands.py`, `tests/test_given_commands.py`, `tests/test_prompt_outside_lock.py`; expect pass; then the full suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** (`feat(answers): place given answers on minis from Discord; !feeders in a mini's thread`)

---

### Task 5: Web routes and payload

**Files:**
- Modify: `bot/web/actions.py` (beside the stage 1 given routes), `bot/web/data.py` (where `given_answers` and `mini_puzzles` are built), `tests/test_web_route_gating.py` (register the routes as the stage 1 given routes are)
- Test: `tests/test_web_given_placements.py` (new), the payload test file used in stage 1

**Interfaces:**

| Route | Body | 200 | Errors |
|---|---|---|---|
| `POST /api/puzzles/<int:puzzle_id>/given/<int:answer_id>/placement` | `{"mini_id": int, "mode": "add" \| "only" \| "remove" \| "clear"}` (`mini_id` not needed for `clear`) | `{"given_answers": [...], "minis": [{"id", "given_expected", "given_expected_confirmed"}]}` | 400 `bad_mode`, `bad_mini` (not a mini of this puzzle), `not_placed`, `given_on_mini`; 404 `puzzle_not_found`, `given_not_found` |
| `POST /api/puzzles/<int:puzzle_id>/given/<int:answer_id>/feeds_nothing` | `{"on": bool}` | same | 400 `bad_request`; 404 as above |
| `POST /api/puzzles/<int:mini_id>/given_expected` | `{"count": 1..200 \| null, "guess": bool}` | `{"given_expected", "given_expected_confirmed"}` | 400 `bad_count`, `not_a_mini`, `no_given_answers`; 404 `puzzle_not_found` |

- The first two hold `puzzles_lock(with_minis_lock_ids(puzzle_id))`; the third holds `puzzle_lock(mini_id)`. Puzzles are loaded after the lock is entered. Same visibility check and audit pattern as the stage 1 given routes (audit names `given_placement`, `given_feeds_nothing`, `given_expected`; details through `_audit_detail`).
- Payload (`bot/web/data.py`):
  - each item of a puzzle's `given_answers` gains `"placed_on": [mini puzzle ids]` (mini-number order), and its `feeds_nothing` stays;
  - each item of `mini_puzzles` gains `"given_expected": int | null` and `"given_expected_confirmed": bool` (null and true when the mini has no hidden group);
  - no hidden group appears anywhere else in the payload, and the hunt's groups, their counts and the Unassigned lists are byte-for-byte what they are without given placements.
- The stage 1 route responses' `given_answers` items gain `placed_on` too (one shared builder).

- [ ] **Step 1: Write the failing tests**: one per error cell, one per success, and:

```python
async def test_only_moves_between_minis():
    # ARIEL on Split Pea; POST {"mini_id": oxtail, "mode": "only"}
    service.place_given_answer.assert_awaited_once_with(hunt, parent, oxtail_puzzle, ariel_id, only=True)

async def test_placement_holds_the_parent_and_minis_locks_and_loads_inside():  # enter, load, write, exit

async def test_payload_placed_on_and_given_expected():
    assert [(a["answer"], a["placed_on"]) for a in parent["given_answers"]] == [("ARIEL", [m1]), ("BAKER", [m1, m2]), ("CAROL", [])]
    assert [(m["name"], m["given_expected"], m["given_expected_confirmed"]) for m in parent["mini_puzzles"]] == [
        ("Split Pea", 2, True), ("Oxtail", None, True)]

async def test_payload_groups_are_unchanged_by_given_placements():
    # build the payload for the same hunt with and without the placement rows and the minis' hidden groups:
    # the "groups"/board section and every puzzle's "answers" are equal
```

- [ ] **Step 2: Run, expect failures.** `timeout 120 $PY -m pytest tests/test_web_given_placements.py -q > /tmp/given2-t5.log 2>&1`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run with `tests/test_web_given.py`, `tests/test_web_answers.py`, `tests/test_hunt_puzzles_payload.py`, `tests/test_web_route_gating.py`, `tests/test_given_sql_guard.py`; expect pass; then the full suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** (`feat(web): routes to place given answers on minis; payload says where each is placed`)

---

### Task 6: Types and the mirrored count

**Files:**
- Modify: `frontend/src/types.ts` (`GivenAnswer.placed_on?: number[]`; the mini puzzle type gains `given_expected?: number | null`, `given_expected_confirmed?: boolean`), `frontend/src/lib/matching.ts`, `frontend/src/lib/matching.test.ts`, `frontend/src/api.ts` (the three hooks' cache writes keep `placed_on` when the server returns it)

**Interfaces:**
- Produces: `givenCount(mini: Puzzle, givenAnswers: GivenAnswer[]): MetaCount` in `matching.ts` (`groupId` is the mini's puzzle id; `pending` 0), with the same four cases and values as `tests/test_given_matching.py`.
- No component changes: the drawer section from stage 1 is untouched, and still works when `placed_on` is present.

- [ ] **Step 1: Write the failing tests** (the Python cases, in TypeScript).
- [ ] **Step 2: Run, expect failures.** `npx vitest run src/lib/matching.test.ts` in `frontend/`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: `npm test` and `npm run build`; both clean; skipped count unchanged (0).**
- [ ] **Step 5: Commit** (`feat(dashboard): types and the count for given answers placed on a mini`)

---

### Task 7: The checks script, docs, hand-test, gates

**Files:**
- Modify: `ops/subpuzzle/check-2a.sh`, `docs/commands.md`, `docs/user-guide.md`, `AGENTS.md`, `docs/PLANS.md`

- [ ] **Step 1: `ops/subpuzzle/check-2a.sh`**: the "no subpuzzle tag" rule no longer reports a `Minimeta` group whose target puzzle is itself a mini (it holds a `subpuzzle` tag into another group). The other three rules, and the name / status / solve-time checks, still apply to it. Run the script's SQL against the local database by hand (read-only) and report the result; `tests/test_given_mini_group_lifecycle.py::test_group_checks_pass` reads the queries from the script so the two cannot drift.
- [ ] **Step 2: `docs/commands.md`**: the mini forms of `!feeds`, `!feeds_only`, `!remove_from`, `!feeds_nothing`, `!feeds_something`; `!feeders` in a mini's thread; `!given` showing placements.
- [ ] **Step 3: `docs/user-guide.md`**: extend "Given answers": sorting them onto minis from Discord, the expected count per mini, and that the sheet tab and the dashboard panel come in a later release. Build-check the guide (`node build-guide.mjs` from `frontend/`).
- [ ] **Step 4: `AGENTS.md`**, under "Database & migrations": a mini can be the target puzzle of a hidden `Minimeta` group that holds only its parent's given answers (no members); placing a given answer adds no tag; such a group is made and deleted only under that mini's lock, and placing holds the parent's and its minis' locks in one acquisition.
- [ ] **Step 5: `docs/PLANS.md`**: "Given answers, stage 2: to check on test", written from the code and marked as not run. Setup continues from the stage 1 script's end state or starts fresh: `!p Soup Test`, `!add_mini Split Pea`, `!add_mini Oxtail`, six given answers. Numbered checks with exact replies, the list of placements stated after each step, covering spec examples B (place), C (move), D (expected, over-fill), E (solve the mini: its row in the parent's roll-up table as for any mini, placements kept), H (delete the mini: answers unplaced, kept) and I (nothing in the hunt's Matching panel or Meta Matching tab), the both-kinds question, two people placing at once, and `ops/subpuzzle/check-2a.sh post` on test after the run (expect every "must be empty" query empty). Do first: the checks that rest on real Discord threads and locks.
- [ ] **Step 6: Final gates**: full pytest, ruff, basedpyright, `npm test`, `npm run build`; report each result line and the skipped counts.
- [ ] **Step 7: Commit** (`docs(answers): given answers stage 2: commands, guide, the hidden-group rule, hand-test script; checks allow a mini's group`)
- [ ] **Step 8: Stop.** Report what was built, the gate results and the commit ids.
