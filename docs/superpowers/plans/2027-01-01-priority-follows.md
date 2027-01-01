# Priority Follows Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** A puzzle's shown priority is worked out from what it feeds; people's own choices are all that is stored.

**Architecture:** `bot/core/priority.py` holds the one rule as a pure function over light facts. The board builds those
facts from its payload, Discord from one DAO read. Nothing else decides a priority. Today's lowering code goes.

**Tech Stack:** Python (Quart, discord.py), MariaDB, React + Mantine.

**Spec:** `docs/superpowers/specs/2027-01-01-priority-follows-design.md`

## Global Constraints

- Migration number 098; SQL valid on MySQL 8.0 and MariaDB. The pre-flight is only reads.
- `puzzles.priority`, `puzzles.priority_kept`, `tag_group.priority` are in `SPECIAL_ATTR`, each with its own setter.
- Stored values are lowercase `PRIORITIES`; "solved" is shown, never stored. `follow` is an input, never stored.
- A command and its route take the same lock. User-facing copy says "tag", never "edge".
- No push.

## Review Focus

- Two metas feeding each other, or a meta feeding itself: a result, never a hang or a recursion error.
- A puzzle feeding one solved and one open meta: the open one's priority, never Low.
- A multi-answer puzzle with an answer not placed yet: not lowered.
- The bot restarts, then a meta is raised: its feeders' pins are still refreshed.
- A dashboard tab from before the deploy gets `priority` in the old shape: nothing breaks.

### Task 1: The rule

**Files:** create `bot/core/priority.py`, `tests/test_priority_rules.py`; modify `bot/core/constants.py` (`PRIORITY_SOLVED`).

**Produces:**
- `PuzzleFacts(id, name, solved, own, kept, feeds: frozenset[int], informs: frozenset[int], groups: frozenset[int], parent: int | None, all_placed: bool)`
- `GroupFacts(id, name, target: int, own)`
- `Shown(priority: str, own: str | None, unset: str, floor: str | None, floor_from: tuple[str, ...])`: `unset` is what it
  would show with nothing set; `floor` the lowest that may be set, None for none.
- `work_out(puzzles, groups) -> Priorities` with `.puzzles: dict[int, Shown]`, `.groups: dict[int, Shown]`

- [ ] Failing tests: every example in the spec by name, a cycle, a self-feed, each case of
  `test_solved_meta_low_priority.py` that is about the outcome; then implement; then commit.

### Task 2: Storage

**Files:** `migrations/098_priority_follows.sql`, `bot/store/puzzle_data.py`, `bot/store/tag_group_data.py`,
`bot/store/mysqldb.py`, `bot/cogs/puzzles.py` (`_UNSTORED_SETTING_KEYS`), tests beside the live-DB ones.

**Produces:** `PuzzleJsonDb.set_priority(puzzle_id, priority | None, kept: bool)`,
`PuzzleJsonDb.clear_priority_kept(puzzle_id)`, `TagGroupJsonDb.set_priority(group_id, priority | None)`,
`PuzzleJsonDb.priority_facts(hunt_id) -> tuple[list[PuzzleFacts], list[GroupFacts]]`.

- [ ] Failing live-DB tests (a whole-row save leaves all three alone; facts of a small hunt with a child, two edges, a
  plain group and answers); implement; commit.

### Task 3: The service and Discord

**Files:** `bot/core/puzzle_service.py`, `bot/core/notifier.py`, `bot/cogs/puzzles.py`, their tests.

**Consumes:** tasks 1 and 2. **Produces:**
- `PuzzleService.set_priority(hunt, puzzle, value)` and `.set_group_priority(hunt, group, value)`; `PriorityRefused(ValueError)`
  with `.code` in `bad_priority | priority_too_low | puzzle_solved`, `.floor`, `.floor_from` and a sentence as its text.
- `update_puzzle_field(..., "priority", ...)` calls `set_priority`.
- Removed: `_no_longer_needed`, `_schedule_lower_feeders`, `_lower_feeders`, lowering in `tag_with_edge`, `create_puzzle`
  and `create_mini`.
- `bot/core/priority_pins.py`: `PriorityPins(bot, refresh)` with `seed(hunt)` and `changed(hunt)`, debounced per hunt;
  called from `DiscordNotifier.board_changed`; seeded at start-up for active hunts.

- [ ] Failing tests; implement; map every changed test in the commit message; commit.

### Task 4: The board and the routes

**Files:** `bot/web/data.py`, `bot/web/api.py`, `bot/web/actions.py`, `tests/test_build_board.py`, route tests.

**Produces:** puzzle payload `priority` (shown) and `priority_info: {own, unset, floor, floor_from}`; group payload the same
two; `POST /api/tag_groups/<id>/priority {"priority": ...}`; 409 `priority_too_low` / `puzzle_solved`.

- [ ] Failing tests (order by priority then kind then age, groups' shown priority, parity with `priority_facts` on the
  live test DB); implement; commit.

### Task 5: The dashboard

**Files:** `frontend/src/lib/priority.ts`, `types.ts`, `api.ts`, `components/{PuzzleEditCells,PuzzleTable,PuzzleDrawer,BoardGroup,PuzzleFilterBar}.tsx`, tests, an e2e.

- [ ] Failing tests (rank of "solved", which options are greyed, the follow item, the change shown at once and put back
  on an error); implement; check in a browser at laptop and phone width, light and dark; commit.

### Task 6: Documents and hand test

- [ ] User guide, AGENTS.md, PLANS row, `docs/hand-tests/2027-01-01-priority.md`; all gates; commit.
