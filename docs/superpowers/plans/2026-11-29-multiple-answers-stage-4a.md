# Multiple answers stage 4a — foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every metapuzzle group carries an expected count of feeding answers; one pure counting
rule (assigned / pending / need, hunt totals, over-fill) is used by a new `!feeders` command, an
over-fill line on `!feeds`/`!feeds_only`, and a new web route; the board payload carries the count.

**Architecture:** Schema for all of stage 4 in migration 071. Pure rules in a new
`bot/core/matching.py` (no I/O, like `placements.py`). One service seam
`PuzzleService.set_expected_feeding_answers` plus a read helper `PuzzleService.feeding_counts`;
the Discord command and the web route both go through them.

**Tech Stack:** Python 3.12, discord.py, Quart, MySQL/MariaDB, pytest, TypeScript (types only).

**Spec:** `docs/superpowers/specs/2026-11-29-multiple-answers-stage-4-design.md` — sections
"The counting rule", "Worked examples", "Stage 4a", "Reconciled with staging fa89d16e",
"Test design". Read those before any task.

## Global Constraints

- Tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/t.log 2>&1` (single
  statement; read the log). Gates before each commit: the task's tests, `pipenv run ruff check`,
  and at the last task `pipenv run basedpyright bot/` (0 errors) plus the full suite.
- CI is MySQL 8.0, production MariaDB 10.11: plain `ALTER TABLE … ADD COLUMN`, no `IF NOT EXISTS`.
- Expected counts are 1–50, parsed by `bot.core.answers.parse_expected` (`"6"` → `(6, True)`,
  `"6?"` → `(6, False)`). NULL = unknown.
- A meta is named by its **group name** (`TagGroupData.name`) everywhere.
- Listed metas exclude metametas: a group with ≥1 `feeds` member where every `feeds` member is a
  target puzzle (same test as `_meta_sub_rank` in `bot/web/data.py`).
- No server-computed counts in the board payload.
- User-facing copy says "tag", never "edge".
- Do not push. Do not touch `refresh_unassigned*` names (the rename is stage 4c's first commit).

## Review Focus

1. A stale `TagGroupData` saved whole (rename, solve, make-target all `commit()` a group) must not
   revert a just-set expected count — the two fields are written only by their own UPDATE
   (Task 1 test `test_group_commit_does_not_write_expected_fields`).
2. `!feeders` in a channel that is a target of a non-Metapuzzle group (Capstone, Runaround), of a
   metameta, or in a plain puzzle channel is refused, never sets anything (Task 4 tests).
3. `!feeders 0`, `!feeders 51`, `!feeders abc` reply with usage and set nothing (Task 4).
4. The web route rejects `count: true`, `count: 0`, `count: "6"` with 400 `bad_count`, and a
   group from another hunt the user can't see with the usual not-found (Task 5).
5. A puzzle carrying both a placement on G and a stale stored placement on a group it no longer
   feeds counts once, on G only (fixture P14 + Task 2 `assigned` values).

---

### Task 1: Migration 071 and the stored fields

**Files:**
- Create: `migrations/071_matching.sql`
- Modify: `bot/store/tag_group_data.py`, `bot/store/hunt_data.py`, `bot/store/mysqldb.py`
  (`MySQLTagGroupJsonDb`)
- Test: `tests/test_expected_feeding_answers_store.py` (live-DB, new; add its name to the
  live-DB list in `AGENTS.md`)

**Interfaces:**
- Produces: `TagGroupData.expected_feeding_answers: Optional[int] = None`,
  `TagGroupData.expected_feeding_answers_confirmed: bool = True`;
  `HuntData.matching_sheet_page_id / matching_metas_table_id / matching_feeders_table_id:
  Optional[int] = None`;
  `TagGroupJsonDb.set_expected_feeding_answers(tag_group_id: int, count: Optional[int],
  confirmed: bool) -> None`.

Migration body (exact):

```sql
ALTER TABLE `tag_group`
  ADD COLUMN `expected_feeding_answers` INT NULL DEFAULT NULL,
  ADD COLUMN `expected_feeding_answers_confirmed` TINYINT(1) NOT NULL DEFAULT 1;

ALTER TABLE `hunts`
  ADD COLUMN `matching_sheet_page_id` INT(11) DEFAULT NULL,
  ADD COLUMN `matching_metas_table_id` INT(11) DEFAULT NULL,
  ADD COLUMN `matching_feeders_table_id` INT(11) DEFAULT NULL;
```

(Types copy `010_unassigned.sql`.) Before writing it: `ls migrations/ | tail -2` here and in
every worktree under `/home/russ/projects/puzzbot` — stop if any has a `071_`.

- [ ] **Step 1: Write the migration; apply it locally**
  Run: `pipenv run python migrate.py migrate` then `pipenv run python migrate.py status`.
  Expected: 071 applied, nothing pending.
- [ ] **Step 2: Write failing live-DB tests** (convention: `from bot.store import mydb`,
  `live_hunt_id()`, insert a tag_group row, tear down in `finally`):
  - `test_set_expected_round_trips`: `set_expected_feeding_answers(gid, 6, False)` then
    `get_by_attr(id=gid)` → `expected_feeding_answers == 6`,
    `expected_feeding_answers_confirmed is False` (a real `bool`, not `0`).
  - `test_clear_to_unknown`: set 6 then `(None, True)` → reads back `None`, `True`.
  - `test_new_group_defaults`: a freshly committed `TagGroupData` reads back `None`, `True`.
  - `test_group_commit_does_not_write_expected_fields`: load group, set 6 via the setter,
    `commit()` the stale object loaded before → still 6.
- [ ] **Step 3: Run, confirm they fail** (AttributeError / missing setter).
- [ ] **Step 4: Implement.** Add the fields (comment: written only by the setter, like hunts'
  `canvas_enabled`). Add `SPECIAL_ATTR = ['expected_feeding_answers',
  'expected_feeding_answers_confirmed']` on `MySQLTagGroupJsonDb` and the setter as one
  `UPDATE`. In `TagGroupData.import_dict` coerce `expected_feeding_answers_confirmed` with
  `bool(...)`, defaulting to `True` when the key is absent. Hunt fields are plain (generic commit).
- [ ] **Step 5: Run the new file plus `tests/test_tag_edges.py tests/test_canvas_toggle_store.py`
  → PASS.**
- [ ] **Step 6: Commit** `feat(answers): migration 071 — expected feeding answers + matching tab ids`

### Task 2: `bot/core/matching.py` — the counting rule

**Files:**
- Create: `bot/core/matching.py`, `tests/test_matching.py`

**Interfaces:**
- Consumes: `bot.core.placements` (`eligible_targets`, `effective_placements`, `answer_state`,
  `is_unassigned_puzzle`).
- Produces (exact names):

```python
@dataclass(frozen=True)
class MetaCount:
    group_id: int
    assigned: int
    pending: int
    expected: int | None
    confirmed: bool
    need: int | None          # None when expected is None; negative = over

def is_feeder(puzzle: PuzzleData) -> bool                       # not is_target, no parent_puzzle_id
def is_metameta(group: TagGroupData, puzzles: Sequence[PuzzleData]) -> bool
def listed_metas(groups: Sequence[TagGroupData], puzzles: Sequence[PuzzleData]) -> list[TagGroupData]
    # type == "Metapuzzle", target_puzzle_id > 0, not metameta; input order kept
def group_count(group: TagGroupData, puzzles: Sequence[PuzzleData],
                target_of: Mapping[int, int]) -> MetaCount
def hunt_totals(groups: Sequence[TagGroupData], puzzles: Sequence[PuzzleData]) -> tuple[int, int]
    # (still_needed, unassigned)
def is_overfill(before: MetaCount, after: MetaCount) -> bool
def format_expected(count: int | None, confirmed: bool) -> str  # "5", "6?", "" for unknown
def format_need(need: int | None, confirmed: bool) -> str       # "1", "2?", "1 over", "" unknown
```

`target_of` maps group id → `target_puzzle_id` (0 when none); eligibility per puzzle is
`placements.eligible_targets(puzzle, lambda g: target_of.get(g, 0))`. Definitions are the spec's
"The counting rule", verbatim — do not re-derive.

- [ ] **Step 1: Write the fixture and failing tests.** A module-level builder `_fixture()`
  returning `(groups, puzzles)` for the spec's "Worked examples" table — every row P1–P15, M1,
  and groups FIRE/WATER/SKY/EARTH/SUN with the stated expected values (use `make_puzzle` +
  `AnswerData`; set `tag_edges`/`tags`, `solved`, `expected_answers`, `is_target`,
  `parent_puzzle_id`, `no_meta` explicitly; P10 is `solved=True, expected_answers=0, answers=[]`;
  M1 `is_target=True` with a `feeds` edge to SUN). Tests:
  - `test_group_counts_match_worked_examples`: parametrised over the spec's result table —
    FIRE (3, 1, 5, 1), WATER (1, 0, 6?, 5), SKY (0, 1, unknown, None), EARTH (3, 0, 2, −1).
  - `test_hunt_totals`: `hunt_totals(...) == (6, 4)`.
  - `test_listed_metas_excludes_metameta`: names are `[FIRE, WATER, SKY, EARTH]`; SUN absent;
    `is_metameta(SUN, puzzles)` is True, `is_metameta(FIRE, puzzles)` False.
  - `test_overfill_checks`: parametrised over all 8 rows of the spec's over-fill table. Build
    "after" from a fresh `_fixture()` by mutation: placing an answer = `placements.place(p, a,
    gid, only=False)` plus `p.add_edge(gid, "feeds")` if absent; "P2 gets its first answer" =
    append `AnswerData(answer="NEW", placements=[FIRE])`, `solved=True`; "P6 → EARTH" =
    `add_edge(EARTH, "feeds")`. Assert `is_overfill(before, after)` equals the Ask? column.
  - `test_format_helpers`: `format_expected(5, True) == "5"`, `(6, False) == "6?"`,
    `(None, True) == ""`; `format_need(1, True) == "1"`, `(2, False) == "2?"`,
    `(-1, True) == "1 over"`, `(None, True) == ""`.
- [ ] **Step 2: Run → FAIL** (module missing).
- [ ] **Step 3: Implement `bot/core/matching.py`.**
- [ ] **Step 4: Mutation check.** Temporarily drop the `not solved` clause from pending → the
  WATER row must go red (P4 would count). Restore by editing back.
- [ ] **Step 5: Run → PASS; `ruff check`.**
- [ ] **Step 6: Commit** `feat(answers): matching rules — expected feeding answers, need, over-fill`

### Task 3: Service seam

**Files:**
- Modify: `bot/core/puzzle_service.py`
- Test: `tests/test_service_feeding_answers.py` (new; patch DAOs at `bot.core.puzzle_service.*`)

**Interfaces:**
- Consumes: Task 1 setter, Task 2 functions.
- Produces:
  - `PuzzleService.feeding_counts(hunt, group) -> MetaCount` — loads
    `PuzzleJsonDb.get_all_from_hunt(hunt.id)` and `TagGroupJsonDb.get_all(hunt.id)`, returns
    `matching.group_count`.
  - `PuzzleService.meta_group_for_target(hunt, puzzle) -> TagGroupData | None` — the group whose
    `target_puzzle_id == puzzle.id`, but only when it is a listed meta
    (`matching.listed_metas`: Metapuzzle, has a target, not a metameta); otherwise None. This is
    the one check `!feeders` uses for every form, report included.
  - `@pushes_board() async def set_expected_feeding_answers(self, hunt, group, count: int | None,
    *, confirmed: bool, by=None) -> None` — raises `ValueError("not a metapuzzle")` when
    `group.type != "Metapuzzle"` or it has no target, `ValueError("metameta")` when
    `matching.is_metameta`; otherwise calls the setter, updates the in-memory `group`, logs
    `by`. Nothing else (4c adds the tab refresh). `count is None` stores unknown with
    `confirmed=True`.

- [ ] **Step 1: Failing tests:** sets (setter awaited with `(gid, 6, False)`), clear (`None,
  True`), refuses Capstone / targetless / metameta with the setter not called, and the method
  carries `_pushes_board` (`getattr(PuzzleService.set_expected_feeding_answers,
  "_pushes_board", False)`). `feeding_counts` returns the FIRE `MetaCount` for a small two-puzzle
  setup (one placed answer, one unsolved tagged puzzle → assigned 1, pending 1).
  `meta_group_for_target`: returns the Metapuzzle group for its target; None for a Capstone
  target, a metameta's target, and a puzzle that is no group's target.
- [ ] **Step 2: Run → FAIL. Step 3: Implement. Step 4: Run → PASS** (plus any board-push census
  test that lists decorated mutators — `grep -rln _pushes_board tests/` and run those).
- [ ] **Step 5: Commit** `feat(answers): service seam for expected feeding answers`

### Task 4: `!feeders` and the Discord over-fill line

**Files:**
- Modify: `bot/cogs/puzzles.py` (new command beside `answers`; `feeds`, `feeds_only`,
  `_place_answer_cmd`), `docs/commands.md`, `tests/test_command_gating.py`
- Test: `tests/test_feeders_command.py` (new), `tests/test_placement_commands.py` (additions)

**Interfaces:**
- Consumes: Task 3 (`feeding_counts`, `meta_group_for_target`, `set_expected_feeding_answers`),
  `matching.is_overfill`, `matching.format_expected`, `answers.parse_expected`.

`!feeders` — `@commands.hybrid_command(description=...)`, `@with_puzzle_mutex(wait=False)`,
`async def feeders(self, ctx, *, count: str = "")`, gating "anyone" (add
`("feeders", "anyone")` to `tests/test_command_gating.py`). Run in a puzzle channel; `group = self.service.meta_group_for_target(hunt, puzzle)`; None →
the refusal below:
- `""` → report. Numbers are the rule's; wording (pin it in the test):
  `"{name}: {assigned} answers placed, {pending} unsolved puzzles matched, expecting
  {format_expected or 'an unknown number'} — {need text}."` where need text is
  `"{n} still needed"`, `"{n} over"`, or `"set a count with !feeders N"` when unknown.
- `"6"` / `"6?"` → set, reply `":white_check_mark: {name} now expects {6|6?} feeding answers."`
- `"clear"` (case-insensitive) → unknown, reply `":white_check_mark: {name}'s expected count is
  cleared."`
- parse failure → `":x: Usage: \`!feeders N\` (or \`N?\` for a guess, or \`clear\`), N from 1 to 50."`
- not a metapuzzle's channel / Capstone / Runaround / metameta → one `":x: "` line saying
  `!feeders` runs in a metapuzzle's own channel; nothing set.

Over-fill line: in bare `feeds`, bare `feeds_only` and `_place_answer_cmd`, take
`before = await self.service.feeding_counts(hunt, group)` immediately before the mutation and
`after` immediately after (only when `group.type == "Metapuzzle"`); if `matching.is_overfill`,
append to the success reply on a new line:
`"⚠ {name} now has {after.assigned + after.pending} of an expected {after.expected}."`
Never on solve/auto-placement.

- [ ] **Step 1: Failing tests** — each bullet above as one test (report wording exact with
  assigned 3, pending 1, expected 5 → `"Fire: 3 answers placed, 1 unsolved puzzles matched,
  expecting 5 — 1 still needed."`; guess and unknown variants; set/guess/clear call the service
  with `(hunt, group, 6, confirmed=True|False, by=...)` / `None`; `0`, `51`, `abc` → usage, service
  not awaited; Capstone channel and plain puzzle channel refused). In `test_placement_commands.py`:
  `feeding_counts` mocked to return need 0 then −1 on a confirmed meta → reply's last line is the
  ⚠ line; a guess → no ⚠ line; a non-Metapuzzle group → `feeding_counts` not awaited.
- [ ] **Step 2: Run → FAIL. Step 3: Implement** (house-style docstring like `answers`; row in
  `docs/commands.md` Solve/Meta table next to `!answers`, permission "anyone").
- [ ] **Step 4: Run new files + `tests/test_placement_commands.py tests/test_command_gating.py`
  → PASS.**
- [ ] **Step 5: Commit** `feat(answers): !feeders N — expected feeding answers; over-fill warning on !feeds`

### Task 5: Web route, board payload, types

**Files:**
- Modify: `bot/web/actions.py`, `bot/web/data.py` (`get_all_tag_groups`, `build_board.ensure`),
  `frontend/src/types.ts` (`BoardGroup`), `tests/test_web_route_gating.py`
- Test: `tests/test_web_feeding_answers.py` (new; mirror `tests/test_web_placements.py` setup),
  `tests/test_build_board.py` (additions)

**Interfaces:**
- Route: `POST /tag_groups/<int:tag_group_id>/expected_feeding_answers`, body
  `{"count": int 1..50 | null, "guess": bool}` (same shape as `/answers/expected`; `guess`
  means unconfirmed). Context via `_route_ctx(_visible_hunt_for_tag_group(tag_group_id))` with
  **no** `tier=` (open tier). Loads the group with `TagGroupJsonDb.get_by_attr(id=...)`; calls
  `cog.service.set_expected_feeding_answers(hunt_obj, group, count, confirmed=not guess,
  by=_display_name(...))`. Errors: bad count (bool, non-int, out of range) → 400 `bad_count`;
  missing group → 404 `round_not_found`; service `ValueError` → 400 `not_a_metapuzzle`.
  Audit `"expected_feeding_answers"`, detail `f"tag_group_id={id} count={count}{'?' if guess else ''}"`.
  Response `{"ok": true}`. Add the route to `UNGATED_BY_DECISION` with the comment
  `# Matching is a whole-team job, like !feeders (anyone).`
- Payload: `get_all_tag_groups` selects `tg.expected_feeding_answers,
  tg.expected_feeding_answers_confirmed` and returns them; `ensure` adds
  `"expected_feeding_answers": group_info.get(id, {}).get("expected_feeding_answers")` and
  `"expected_feeding_answers_confirmed": bool(group_info.get(id, {}).get(
  "expected_feeding_answers_confirmed", True))`.
- `BoardGroup` gains `expected_feeding_answers?: number | null;` and
  `expected_feeding_answers_confirmed?: boolean;` with a one-line doc comment each.

- [ ] **Step 1: Failing tests:** route sets/guess/clears (service awaited with exact args);
  `count: true`, `0`, `51`, `"6"` → 400 `bad_count`; unknown group → 404; service ValueError →
  400 `not_a_metapuzzle`; gating census passes with the new entry. `test_build_board.py`:
  `test_group_carries_expected_feeding_answers` (all_groups dict with 6 / False → group dict has
  `6`, `False`; a bucket group has `None`, `True`) and
  `test_untagged_puzzle_with_its_only_answer_excluded_is_in_feeds_nothing` (fixture P8: no
  rounds, `answers=[_bb_ans(1, no_meta=True)]`, `no_meta=False` → in bucket −1, not in 0).
- [ ] **Step 2: Run → FAIL** (the P8 test may already pass — `4925d0fa` fixed it; keep it as a
  pin). **Step 3: Implement. Step 4: Run new tests + `tests/test_web_route_gating.py
  tests/test_build_board.py` → PASS; `cd frontend && npx tsc --noEmit` → clean.**
- [ ] **Step 5: Full gate:** `timeout 900 pipenv run python -m pytest tests/ -q > /tmp/4a.log 2>&1` (no xdist in
  this project; serial),
  `pipenv run ruff check`, `pipenv run basedpyright bot/`.
- [ ] **Step 6: Commit** `feat(answers): expected feeding answers route and board payload`
