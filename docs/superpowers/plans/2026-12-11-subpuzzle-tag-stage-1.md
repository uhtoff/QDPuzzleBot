# Subpuzzle tag, stage 1 (convert and write both records) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every existing mini a `subpuzzle` tag and every parent a group, keep both records in step for new minis, and change nothing a user can see.

**Architecture:** Migration 078 adds groups and tags from `puzzles.parent_puzzle_id`. The store hides those rows from every existing read (one shared SQL condition), so today's code keeps running on the column. The service writes the tag beside the column when a mini is made and removes the hidden group when its last mini or its parent goes.

**Tech Stack:** Python 3.12, discord.py, MySQL/MariaDB via `bot/store/mysqldb.py`, Quart (`bot/web/data.py`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md` (section "Stage 1"). This plan covers stage 1 only. Stages 2, 3a and 3b each get their own plan, written after this one is live, because their anchors are the code this stage leaves behind.

## Global Constraints

- **Do not start** until points 1 and 5 of "Puzzle kinds" in `docs/PLANS.md` have been through their test-site checklists (user decision, 2026-12-11).
- Work in a worktree off local `staging`; copy the gitignored `config.json` and `google_secrets.json` from the main checkout before running tests.
- Tag type value: `subpuzzle`. Group type value: `Minimeta`. Exact strings.
- Migration number 078; check `ls migrations | tail` in every worktree and on `staging` before merging, and renumber if taken.
- Migrations are plain `.sql`, full-line `--` comments only, no MariaDB-only syntax (CI runs MySQL 8.0).
- Nothing a user sees may change: no new column, section, card, badge, command output or payload field.
- `parent_puzzle_id` stays the record every existing read uses. No existing read of it is changed or removed in this stage.
- No spreadsheet is touched. `rollups` rows are not touched (moved to stage 2; see Task 1 note).
- Test command: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`, one statement, read the log. Before the last commit: the full suite, `pipenv run ruff check bot tests`, and `pipenv run basedpyright bot/`.
- Patch DAOs at the service import site (`bot.core.puzzle_service.PuzzleJsonDb`, `…TagGroupJsonDb`), never `bot.store`.
- A push is a deploy. Do not push; the user pushes after reading the result.

## Review Focus

1. **A commit of a converted puzzle must not delete its hidden tag.** `MySQLPuzzleJsonDb.commit` deletes every `tags` row not in `puzzle.tag_edges`; hidden rows are not in it. (Task 2, test 2.)
2. **A parent that is already the target puzzle of a real group** (possible today: `_teardown_group_target` handles minis of a target). Its minis are tagged into that visible group and must not show as members of it. (Task 1 test 2; Task 2 test 3; Task 3 test 2.)
3. **A mini made by the old code between the migration and the restart** has no tag. The migration must be safe to re-run, and the checking query must find it. (Task 1, test 3.)
4. **Deleting a parent, its last mini, or all its minis** must not leave a `Minimeta` group behind. (Task 4, tests 3–5.)
5. **A puzzle marked `puzzle_type = 'Minimeta'` with no minis** gets no group. (Task 1, test 1.)

---

### Task 1: Migration 078 and its checking query

**Files:**
- Create: `migrations/078_subpuzzle_tags.sql`
- Create: `tests/test_subpuzzle_tags_migration.py`

**Interfaces:**
- Produces: for every puzzle with minis, a `tag_group` row with `type = 'Minimeta'` unless it is already some group's target; a `target` tag for each new group's target; one `subpuzzle` tag per mini into its parent's group. A checking query (in the file header) that returns no rows when column and tags agree.

Note: the spec has stage 1 also re-pointing the puzzle-keyed `rollups` rows. That moves to stage 2's migration: this stage's code still finds those rows by `target_puzzle_id` and nothing gains from changing them early. Update the spec's Stage 1 and Stage 2 bullets to say so in this task's commit.

- [ ] **Step 1: Write the failing tests** in `tests/test_subpuzzle_tags_migration.py`, live DB, following `tests/test_puzzle_answers_repair_migration.py` (run the real file's statements via `migrate.split_statements`, scope each statement to the hunt the test inserts into, delete everything in `finally`).

```python
def test_parent_gets_minimeta_group_and_minis_get_subpuzzle_tags():
    # parent P with minis C1, C2; lone puzzle L with puzzle_type 'Minimeta' and no minis
    # run migration
    # exactly one tag_group with target_puzzle_id == P: type 'Minimeta', name == P's name,
    #   hunt_id == P's hunt, category_id == P's channel_id, status 'active', solve_time NULL
    # a second parent P2 with one mini in the same run also gets its group (the unique key on category_id)
    # tags rows for that group == {(P, 'target'), (C1, 'subpuzzle'), (C2, 'subpuzzle')}
    # no tag_group targets L; L, C1, C2 have no other tags rows
    # checking query (scoped to the hunt) returns no rows

def test_parent_already_a_target_keeps_its_group():
    # group G (type 'Metapuzzle') with target X; X has minis C1, C2
    # run migration
    # still exactly one tag_group targets X, and it is G with type 'Metapuzzle'
    # C1 and C2 each have exactly one tags row: (G, 'subpuzzle')

def test_rerun_is_harmless_and_picks_up_a_late_mini():
    # parent P with mini C1; run migration; insert C2 with parent_puzzle_id = P and no tag
    # checking query returns C2's id
    # run migration again
    # one tag_group targets P; tags for it == {(P,'target'), (C1,'subpuzzle'), (C2,'subpuzzle')}
    # checking query returns no rows

def test_solved_parent_group_is_solved():
    # parent P solved with solve_time T, one mini; run migration
    # the group's status == 'solved' and solve_time == T  (tests/test_backfill_consistency.py invariant)

def test_checking_query_reports_a_tag_pointing_at_the_wrong_parent():
    # parents P and Q, mini C of P; run migration; UPDATE puzzles SET parent_puzzle_id = Q for C
    # checking query returns C's id
```

- [ ] **Step 2: Run them; expect failure** (file not found).

Run: `timeout 180 pipenv run python -m pytest tests/test_subpuzzle_tags_migration.py -q > /tmp/test.log 2>&1`

- [ ] **Step 3: Write `migrations/078_subpuzzle_tags.sql`.** Three statements, each safe to re-run:

```sql
INSERT INTO `tag_group` (`name`, `hunt_id`, `target_puzzle_id`, `type`, `category_id`, `status`, `solve_time`)
SELECT p.`name`, p.`hunt_id`, p.`id`, 'Minimeta', p.`channel_id`,
       CASE WHEN p.`solve_time` IS NULL THEN 'active' ELSE 'solved' END, p.`solve_time`
FROM `puzzles` p
WHERE EXISTS (SELECT 1 FROM `puzzles` c WHERE c.`parent_puzzle_id` = p.`id`)
  AND NOT EXISTS (SELECT 1 FROM (SELECT `target_puzzle_id` FROM `tag_group`) g WHERE g.`target_puzzle_id` = p.`id`);

INSERT IGNORE INTO `tags` (`tag_group_id`, `puzzle_id`, `edge_type`)
SELECT g.`id`, g.`target_puzzle_id`, 'target' FROM `tag_group` g WHERE g.`type` = 'Minimeta';

INSERT IGNORE INTO `tags` (`tag_group_id`, `puzzle_id`, `edge_type`)
SELECT (SELECT MIN(g.`id`) FROM `tag_group` g WHERE g.`target_puzzle_id` = c.`parent_puzzle_id`),
       c.`id`, 'subpuzzle'
FROM `puzzles` c WHERE c.`parent_puzzle_id` IS NOT NULL;
```

`tag_group.category_id` has a UNIQUE key (`round_id`), so it cannot be 0 for more than one row: the group's home is its parent's own channel id, the convention `TagGroupData` documents for a puzzle converted in place.

**Dry run, 2026-12-12**, against copies of the live and test databases (four tables each, loaded into scratch tables and dropped afterwards). Live: 9 parents, 72 minis, all three pre-flight queries empty, 9 groups and 9 + 72 tags made, check query empty, re-run changed nothing. Test: 4 parents, 9 minis, one puzzle typed `Minimeta` with no minis (correctly given no group), same clean result. The first attempt used `category_id = 0` and failed on the unique key; that is why the statement reads as it does. `group_code` stays NULL (many NULLs are allowed under its unique index; a code is minted at promotion, stage 2).

Header comment, in the style of `070` and `076`: what it does; that it is safe to re-run; the PRE-FLIGHT queries below with "expect no rows" and what a row means; the CHECK query.

Pre-flight (information only; a row changes nothing about the migration but must be read before pushing):

```sql
-- a mini that itself has minis (the model forbids it; stop and ask):
SELECT c.id FROM puzzles c JOIN puzzles gc ON gc.parent_puzzle_id = c.id WHERE c.parent_puzzle_id IS NOT NULL;
-- a mini that already has a tag (it will end with two; stop and ask):
SELECT c.id, t.tag_group_id, t.edge_type FROM puzzles c JOIN tags t ON t.puzzle_id = c.id WHERE c.parent_puzzle_id IS NOT NULL;
-- a parent that is already a target (allowed; note the count):
SELECT DISTINCT p.id FROM puzzles p JOIN puzzles c ON c.parent_puzzle_id = p.id JOIN tag_group g ON g.target_puzzle_id = p.id;
```

Check (expect no rows after applying, and at any later time until the column is dropped):

```sql
SELECT c.id FROM puzzles c
LEFT JOIN tags t ON t.puzzle_id = c.id AND t.edge_type = 'subpuzzle'
LEFT JOIN tag_group g ON g.id = t.tag_group_id
GROUP BY c.id, c.parent_puzzle_id
HAVING (c.parent_puzzle_id IS NOT NULL AND (COUNT(t.puzzle_id) <> 1 OR MAX(g.target_puzzle_id) <> c.parent_puzzle_id))
    OR (c.parent_puzzle_id IS NULL AND COUNT(t.puzzle_id) > 0);
```

- [ ] **Step 4: Run the tests; expect 5 passed.** Also run `tests/test_migrate.py` and `tests/test_backfill_consistency.py`.

- [ ] **Step 5: Mutation check.** Change `'subpuzzle'` to `'feeds'` in the third statement; tests 1–3 must fail. Restore by editing the line back.

- [ ] **Step 6: Commit** (`feat(db): 078 gives every mini a subpuzzle tag and every parent a group`), including the spec edit from the note above.

---

### Task 2: The store hides subpuzzle tags and Minimeta groups

**Files:**
- Modify: `bot/store/tag_group_data.py` (two constants)
- Modify: `bot/store/__init__.py` (re-export them)
- Modify: `bot/store/mysqldb.py` — `MySQLTagGroupJsonDb.get_by_attr`, `.get_all`; `MySQLPuzzleJsonDb._hydrate_tags`, `._hydrate_is_target`, `.get_all_from_tag_group` (the `tags` subquery near line 1041), `.commit` (the `db_pairs` SELECT near line 1296); the channel UNION near line 2072
- Test: `tests/test_subpuzzle_hidden_live_db.py`

**Interfaces:**
- Produces, in `bot/store/tag_group_data.py`:
  - `SUBPUZZLE_EDGE = "subpuzzle"`
  - `MINIMETA_GROUP_TYPE = "Minimeta"`
- Produces, on `TagGroupJsonDb`:
  - `get_minimeta_group(target_puzzle_id: int) -> TagGroupData | None` — the `Minimeta`-type group targeting that puzzle, else None. The only read that returns a hidden group.
  - `get_by_attr(...)` and `get_all(hunt_id)` never return a group whose `type` is `Minimeta`.
- Produces, on `PuzzleJsonDb`:
  - `count_subpuzzles(tag_group_id: int) -> int` — `tags` rows with `edge_type = 'subpuzzle'` in that group.
  - `get_subpuzzle_group_id(puzzle_id: int) -> int | None` — the group a puzzle is `subpuzzle`-tagged into.
  - Hydrated `puzzle.tags` / `puzzle.tag_edges` never include a `subpuzzle` row or any row into a `Minimeta` group; `puzzle.is_target` is False for a puzzle whose only targeting group is `Minimeta`; `get_all_from_tag_group` never returns a `subpuzzle`-tagged member.

The hiding condition is written once, as a module constant in `mysqldb.py`, and used by every `tags` read above:

```python
_VISIBLE_TAG = ("tags.edge_type <> 'subpuzzle' AND tags.tag_group_id NOT IN "
                "(SELECT id FROM tag_group WHERE type = 'Minimeta')")
```

- [ ] **Step 1: Write the failing tests** (live DB; insert a hunt-scoped parent P with minis C1, C2 converted as Task 1 leaves them, plus a `Metapuzzle` group G with target X, feeder F tagged `feeds`, and mini M of X tagged `subpuzzle` into G; delete all in `finally`).

```python
def test_hydration_hides_the_new_rows():
    # PuzzleJsonDb.get_by_attr(id=...) for P, C1, M:
    #   P.tags == [] and P.tag_edges == {} and P.is_target is False
    #   C1.tags == [] ; M.tags == []
    # X.is_target is True; X.tag_edges == {G: {'target'}}; F.tag_edges == {G: {'feeds'}}

def test_commit_keeps_hidden_tags():
    # load C1, change its name, PuzzleJsonDb.commit(C1); load P, commit(P); load M, commit(M)
    # tags table still holds (minimeta group, C1, 'subpuzzle'), (minimeta group, P, 'target'), (G, M, 'subpuzzle')

def test_group_reads_hide_minimeta_groups():
    # TagGroupJsonDb.get_all(hunt) ids == [G]
    # TagGroupJsonDb.get_by_attr(target_puzzle_id=P) is None
    # TagGroupJsonDb.get_by_attr(target_puzzle_id=X).id == G
    # TagGroupJsonDb.get_minimeta_group(P).type == 'Minimeta'; get_minimeta_group(X) is None
    # [p.id for p in PuzzleJsonDb.get_all_from_tag_group(G)] contains F (and X if it did before) and not M

def test_subpuzzle_lookups():
    # PuzzleJsonDb.count_subpuzzles(minimeta group id) == 2 ; count_subpuzzles(G) == 1
    # PuzzleJsonDb.get_subpuzzle_group_id(C1) == minimeta group id ; get_subpuzzle_group_id(F) is None
```

- [ ] **Step 2: Run; expect failures** (attribute errors, and P/C1 showing tags).
- [ ] **Step 3: Implement** the constants, `_VISIBLE_TAG`, the four read changes, the `db_pairs` SELECT using `_VISIBLE_TAG`, `AND type <> 'Minimeta'` on the two group reads, on `_hydrate_is_target` and on the `tag_group` arm of the channel UNION, and the three new methods.
- [ ] **Step 4: Run; expect 4 passed.** Then run `tests/test_tag_edges.py tests/test_edge_primitives.py tests/test_puzzle_batch_hydration.py tests/test_page_key_rows_live_db.py`; expect no change from before.
- [ ] **Step 5: Mutation check.** Remove `_VISIBLE_TAG` from the `db_pairs` SELECT only; `test_commit_keeps_hidden_tags` must fail with the rows gone. Restore by editing back.
- [ ] **Step 6: Commit** (`feat(store): subpuzzle tags and Minimeta groups are hidden from existing reads`).

---

### Task 3: The web payload hides them too

**Files:**
- Modify: `bot/web/data.py` — the `tags JOIN tag_group` query near line 186; the `is_target` EXISTS and the two LEFT JOINs in `get_hunt_puzzles` near lines 565–576; the groups query near line 841
- Test: `tests/test_subpuzzle_hidden_web_live_db.py`

**Interfaces:**
- Consumes: the row shapes Task 1 leaves.
- Produces: no change to any payload for a converted hunt.

The LEFT JOIN on `tags` takes the condition in its `ON` clause (not in `WHERE`, which would drop puzzles with no visible tag):
`LEFT JOIN tags ON puzzles.id = tags.puzzle_id AND tags.edge_type <> 'subpuzzle' AND tags.tag_group_id NOT IN (SELECT id FROM tag_group WHERE type = 'Minimeta')`.
The EXISTS becomes `… WHERE mt.target_puzzle_id = puzzles.id AND mt.type <> 'Minimeta'`.

- [ ] **Step 1: Write the failing tests** (live DB, same rows as Task 2; call the real async functions, as `tests/test_puzzle_lookup_live_db.py` does).

```python
async def test_board_payload_is_unchanged_by_conversion():
    # build P with C1, C2 and X/G/F/M WITHOUT the new rows; a = await data.get_hunt_puzzles(hunt, None)
    # add the Task 1 rows (run the migration statements scoped to the hunt)
    # b = await data.get_hunt_puzzles(hunt, None)
    # a == b

async def test_groups_list_and_tab_group_rows_are_unchanged():
    # same before/after comparison for the function owning the query near line 841,
    # and for the function owning the query near line 186
```

- [ ] **Step 2: Run; expect failures** (P gains a round and `is_target`; a `Minimeta` group appears in the groups list).
- [ ] **Step 3: Implement** the three query changes.
- [ ] **Step 4: Run; expect pass.** Then `tests/test_hunt_puzzles_payload.py tests/test_meta_kind.py tests/test_matching.py`.
- [ ] **Step 5: Commit** (`feat(web): converted hunts send the same payload`).

---

### Task 4: The service writes the tag beside the column

**Files:**
- Modify: `bot/core/puzzle_service.py` — `create_mini` (near 4585), `delete_mini` (near 4554), `remove_minimeta` (near 4061), `delete_puzzle` (the mini sweep near 3331)
- Test: `tests/test_subpuzzle_dual_write.py` (mocked DAOs, as `tests/test_minimeta_service.py`)

**Interfaces:**
- Consumes: `SUBPUZZLE_EDGE`, `MINIMETA_GROUP_TYPE`, `TagGroupJsonDb.get_minimeta_group`, `TagGroupJsonDb.get_by_attr`, `PuzzleJsonDb.count_subpuzzles`, `PuzzleJsonDb.tag_puzzle_with_edge`, `TagGroupJsonDb.delete` (which also deletes the group's `tags` rows).
- Produces, on the service:
  - `_subpuzzle_group_for(self, hunt, parent) -> TagGroupData` — the group a new mini of *parent* is tagged into: the visible group targeting *parent* if there is one, else its `Minimeta` group, created (name = parent's name, `hunt_id`, `target_puzzle_id`, `type = MINIMETA_GROUP_TYPE`, `category_id = parent.channel_id`, no code) and given the parent's `target` tag if missing.
  - `_drop_empty_minimeta_group(self, parent_id: int) -> None` — deletes *parent*'s `Minimeta` group when `count_subpuzzles` is 0; does nothing for a visible group or when minis remain.

Tags are written with `PuzzleJsonDb.tag_puzzle_with_edge` only. Do **not** call `puzzle.add_edge`, set `is_target`, or touch the sheet: in-memory puzzles stay as the store hydrates them.

- [ ] **Step 1: Write the failing tests.**

```python
async def test_first_mini_creates_group_target_tag_and_subpuzzle_tag():
    # get_by_attr(target_puzzle_id) -> None, get_minimeta_group -> None; group commit sets id 70; mini commit sets id 9
    # await service.create_mini(guild, hunt, parent, "Child One")
    # TagGroupJsonDb.commit called once with type 'Minimeta', name parent.name, target_puzzle_id parent.id,
    #   category_id == parent.channel_id (tag_group.category_id is UNIQUE: 0 would clash on the second parent)
    # tag_puzzle_with_edge calls == [(parent.id, 70, 'target'), (9, 70, 'subpuzzle')]
    # the committed mini still has parent_puzzle_id == parent.id

async def test_second_mini_reuses_the_group():
    # get_minimeta_group -> group id 70
    # no TagGroupJsonDb.commit; tag_puzzle_with_edge called once with (mini id, 70, 'subpuzzle')

async def test_mini_of_a_target_puzzle_tags_into_its_visible_group():
    # get_by_attr(target_puzzle_id=parent.id) -> Metapuzzle group id 5
    # no group created; tag_puzzle_with_edge called once with (mini id, 5, 'subpuzzle')

async def test_deleting_the_last_mini_drops_the_minimeta_group():
    # count_subpuzzles -> 0 after the delete; TagGroupJsonDb.delete awaited/called once with 70
    # and with count_subpuzzles -> 1: delete not called

async def test_remove_minimeta_and_parent_delete_drop_the_group():
    # remove_minimeta(guild, hunt, parent): TagGroupJsonDb.delete called once with 70
    # delete_puzzle(guild, hunt, parent) for a parent with a Minimeta group: TagGroupJsonDb.delete called once with 70
    # delete_puzzle of an ordinary puzzle (get_minimeta_group -> None): delete not called

async def test_a_visible_group_is_never_dropped():
    # parent is target of Metapuzzle group 5, last mini deleted: TagGroupJsonDb.delete not called
```

- [ ] **Step 2: Run; expect failures.**
- [ ] **Step 3: Implement** the two helpers and call them: `_subpuzzle_group_for` plus the `subpuzzle` tag in `create_mini` after the mini's first commit (it needs the id); `_drop_empty_minimeta_group` at the end of `delete_mini`, after the loop in `remove_minimeta`, and in `delete_puzzle` after a parent's minis are swept and before the parent's own row goes.
- [ ] **Step 4: Run; expect 6 passed.** Then `tests/test_minimeta_service.py tests/test_minimeta_commands.py tests/test_minimeta_parent_deletion.py tests/test_delete_mini_web.py tests/test_remove_minimeta_web.py tests/test_make_target_teardown_e2e.py`. A pre-existing test that now fails because a mocked DAO lacks one of the new calls gets the missing mock set and nothing else; say so per test in the commit message.
- [ ] **Step 5: Mutation check.** Make `_drop_empty_minimeta_group` return immediately; tests 4 and 5 must fail. Restore.
- [ ] **Step 6: Commit** (`feat(minis): a new mini gets its subpuzzle tag; an emptied parent loses its hidden group`).

---

### Task 5: Hand-test script, gates

**Files:**
- Modify: `docs/PLANS.md` — under "2–4, 6", a "Stage 1: to check on test (not yet done)" block in the form used for points 1 and 5

- [ ] **Step 1: Write the script.** State that the setup has not been run. Contents:
  1. Before the push, on the test database: the three pre-flight queries, with what each should return.
  2. After the push: the check query returns no rows.
  3. On a hunt that had minis before the push (on live, hunt 187's parent with 26 minis is the one to use): the board, Arrange, the Matching panel and the parent's sheet tab look as they did (take a screenshot before pushing).
  4. `!puzzle Parent`, `!make_minimeta`, `!add_mini Child One`: the nested list shows it; the check query still returns no rows; `SELECT type FROM tag_group WHERE target_puzzle_id = <Parent id>` returns `Minimeta`.
  5. Solve and unsolve Child One from the dashboard: the parent's roll-up updates; check query no rows.
  6. `!delete_mini 1`: `SELECT COUNT(*) FROM tag_group WHERE target_puzzle_id = <Parent id>` returns 0.
  7. Two minis, then `!remove_minimeta`: the same count returns 0.
  8. A parent with minis, deleted from the dashboard: no `tag_group` row targets its id.
  9. The same pre-flight and check on the live database before and after the live push.
- [ ] **Step 2: Run the full suite, ruff and basedpyright** (commands under Global Constraints). Compare the skipped count with `staging`'s; a change is a failure until explained.
- [ ] **Step 3: Commit** (`docs(plans): stage 1 of the subpuzzle tag built; its checklist for the test site`).

---

### Task 6: A parent's group follows it through promote and demote (added 2026-12-12; runs before Task 5)

Found by Task 4's review: `convert_to_type`'s promote-in-place branch looks for the puzzle's group with `get_by_attr(target_puzzle_id=…)`, which no longer returns a `Minimeta` group, so for a puzzle with minis it made a second group with the same `category_id` (the puzzle's channel) and hit the unique key. Promoting a puzzle with minis works today. User ruling, 2026-12-12: **the hidden group becomes the visible one** (the spec's "Promotion" section, pulled forward for the paths that exist today). Converting back leaves the puzzle with a hidden group again.

**Files:**
- Modify: `bot/core/puzzle_service.py` — `convert_to_type` (the promote-in-place branch, `if tag_group is None:` after the `not_a_metapuzzle` refusal), `convert_to_puzzle`, `_demote_group_target`; one new helper beside `_subpuzzle_group_for`
- Test: `tests/test_subpuzzle_promotion.py`

**Interfaces:**
- Consumes: `TagGroupJsonDb.get_minimeta_group`, `PuzzleJsonDb.get_children`, `PuzzleJsonDb.get_subpuzzle_group_id`, `PuzzleJsonDb.delete_tag_edge(puzzle_id, tag_group_id, edge_type)`, `PuzzleJsonDb.tag_puzzle_with_edge`, `self._subpuzzle_group_for`, `SUBPUZZLE_EDGE`.
- Produces, on the service:
  - `_rehome_minis(self, hunt, parent) -> None` — for a puzzle that has just stopped being a visible group's target: if it has minis (`PuzzleJsonDb.get_children(parent.id)`), `group = self._subpuzzle_group_for(hunt, parent)` (which now finds or makes its `Minimeta` group), and for each mini whose `get_subpuzzle_group_id` is not `group.id`: `delete_tag_edge(mini.id, old, SUBPUZZLE_EDGE)` when there is an old one, then `tag_puzzle_with_edge(mini.id, group.id, SUBPUZZLE_EDGE)`. No minis: does nothing.

**Rules:**

1. **Promote.** In `convert_to_type`'s promote-in-place branch, when `TagGroupJsonDb.get_minimeta_group(puzzle.id)` returns a group, that group is used instead of a new `TagGroupData`: set `type = new_type`, `name = puzzle.name`, `group_code = TagGroupJsonDb.generate_uid("group_code", 6, puzzle.name)`, commit. Everything after (target id, `puzzle.add_tag`, `_make_target_in_place`, the edge flip, source mode, glyphs) runs as it does for a new group. No second `tag_group` row is made. The minis' `subpuzzle` tags are not touched. `already_grouped` stays False.
2. **Convert back.** In `convert_to_puzzle`, after the visible group is deleted and its id is cleared from the puzzle in memory, call `self._rehome_minis(hunt, puzzle)`. (The group delete took the minis' tags with it; this gives them a fresh hidden group. Deleting and re-making, not retyping, so every cascade a group delete runs today still runs.)
3. **Demoted but kept.** In `_demote_group_target`, when `deleting` is False, after the group's `target_puzzle_id` is cleared and committed, call `self._rehome_minis(hunt, target)`: its minis leave the surviving group for a hidden group of their own.
4. `make_group_target` still refuses a puzzle with minis (`is_minimeta`) and a mini (`is_mini`); unchanged.
5. **A hidden group has no home: its `category_id` is NULL** (ruling 2026-12-12, replacing "the parent's channel id" in Task 1, Task 4 and the spec). The column is `bigint unsigned DEFAULT NULL` with a unique key, and a unique key allows any number of NULLs. The parent's channel id is not safe: a visible group promoted in place holds that same value and can outlive the puzzle as its target (a target swap moves `category_id` only at its step 6, after the demote; a convert to Group with a kept chat never moves it), and a member of such a group could not be given a first mini at all. Changes, done first in this task:
   - `migrations/078_subpuzzle_tags.sql`, statement 1: `NULL` in place of `p.channel_id`; header comment to match. `tests/test_subpuzzle_tags_migration.py`: the group's `category_id` IS NULL (was: equals the parent's channel id); the two-parents case stays (two NULLs must both insert).
   - `bot/store/mysqldb.py`, `MySQLTagGroupJsonDb`: `create_minimeta_group(self, name: str, hunt_id: int, target_puzzle_id: int) -> TagGroupData` — one INSERT with `type = 'Minimeta'`, `category_id` NULL, `status = 'active'`, no `group_code`; returns the stored row (as `get_minimeta_group` reads it). Add it wherever Task 2 added `get_minimeta_group`. One live-DB test in `tests/test_subpuzzle_hidden_live_db.py`: two calls for two puzzles both succeed, each row has `category_id` NULL and type `Minimeta`.
   - `_subpuzzle_group_for` makes the group with `TagGroupJsonDb.create_minimeta_group(parent.name, hunt.id, parent.id)` instead of committing a `TagGroupData`. `tests/test_subpuzzle_dual_write.py` test 1 asserts that call (exact arguments) in place of the `TagGroupJsonDb.commit` assertion; state the change in the commit message.
   - On promote (rule 1) the retyped group also gets `category_id = puzzle.channel_id`, as a group made in that branch has today.
   - Spec: the two sentences saying the hidden group's home is the puzzle's own channel now say it has none (NULL) until it is promoted.

- [ ] **Step 1: Write the failing tests** (mocked DAOs at the service import site, as `tests/test_subpuzzle_dual_write.py`).

```python
async def test_promoting_a_parent_retypes_its_hidden_group():
    # get_by_attr(target_puzzle_id) -> None; get_minimeta_group -> group id 70, type 'Minimeta', name 'Old Name'
    # await service.convert_to_type(guild, hunt, parent, "Metapuzzle")
    # every TagGroupJsonDb.commit call was given the SAME object, id 70; its type == 'Metapuzzle',
    #   name == parent.name, category_id == parent.channel_id, group_code is the generate_uid value;
    #   no commit of any other group; create_minimeta_group not called
    # the returned group is that object; tag_puzzle_with_edge was never called with 'subpuzzle'

async def test_promoting_a_puzzle_without_minis_still_makes_a_new_group():
    # get_minimeta_group -> None: a new TagGroupData is committed with category_id == puzzle.channel_id (today's behaviour)

async def test_convert_back_gives_the_minis_a_new_hidden_group():
    # parent is target of Metapuzzle group 5; get_children -> [mini 9, mini 10]
    # after the delete: get_by_attr(target_puzzle_id) -> None, get_minimeta_group -> None,
    #   get_subpuzzle_group_id -> None for both
    # await service.convert_to_puzzle(guild, hunt, parent)
    # TagGroupJsonDb.delete called once with 5, BEFORE create_minimeta_group (call order pinned)
    # create_minimeta_group called once with (parent.name, hunt.id, parent.id), returning group id 71
    # tag_puzzle_with_edge calls include (parent.id, 71, 'target'), (9, 71, 'subpuzzle'), (10, 71, 'subpuzzle')

async def test_convert_back_without_minis_makes_no_group():
    # get_children -> []: no TagGroupJsonDb.commit, no 'subpuzzle' tag call

async def test_demoted_target_keeps_its_minis_in_a_hidden_group():
    # _demote_group_target(guild, hunt, group 5, target with minis 9 and 10, edge 'none')
    # get_subpuzzle_group_id -> 5 for both; new hidden group id 71
    # delete_tag_edge calls == [(9, 5, 'subpuzzle'), (10, 5, 'subpuzzle')]
    # tag_puzzle_with_edge includes (9, 71, 'subpuzzle'), (10, 71, 'subpuzzle')
    # and with deleting=True: no hidden group made, no 'subpuzzle' call
```

- [ ] **Step 2: Run; expect failures.**
- [ ] **Step 3: Implement** the helper and the three call sites.
- [ ] **Step 4: Run; expect 5 passed.** Then `tests/test_subpuzzle_dual_write.py tests/test_make_target_teardown_e2e.py tests/test_minimeta_service.py` and every test file that covers `convert_to_type`, `convert_to_puzzle` and `_demote_group_target` (find them with grep). A pre-existing test that fails because a mocked DAO lacks one of the new calls gets the missing mock set and nothing else; say so per test in the commit message.
- [ ] **Step 5: Mutation checks.** (a) Make the promote branch ignore the hidden group (always build a new `TagGroupData`): test 1 must fail. (b) Make `_rehome_minis` return immediately: tests 3 and 5 must fail. Restore by editing back.
- [ ] **Step 6: Commit** (`feat(minis): a parent's hidden group is promoted with it, and its minis keep a group when it is demoted`).

Known and left for the stage 2 plan: `_promote_group_to_target` can reuse an existing member as a group's new target; if that member has minis it then has both a hidden group (holding its minis' tags) and the visible one. The check query still passes.
