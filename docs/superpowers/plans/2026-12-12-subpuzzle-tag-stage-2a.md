# Subpuzzle tag, stage 2a (the code reads the tag) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every read of `puzzles.parent_puzzle_id` moves to a value worked out from the mini's `subpuzzle` tag, and a parent's roll-up table is rendered by the one group-keyed roll-up path; nothing else a user sees changes.

**Architecture:** The store works out two values when it loads a puzzle, from its `subpuzzle` tag: `mini_of` (the parent puzzle's id) and `mini_group_id` (the group the tag points into). Python reads of the column become reads of `mini_of`; SQL reads use two shared SQL fragments. The puzzle-keyed roll-up (`refresh_minimeta` and friends) is deleted: a parent's table is rendered by `refresh_target` on the group its minis are tagged into, whose membership gains the minis. Migration 079 re-points the `rollups` rows and tidies hidden groups. The column is still written when a mini is made, so this stage can be backed out.

**Tech Stack:** Python 3.12, discord.py, MySQL/MariaDB via `bot/store/mysqldb.py`, Quart (`bot/web/data.py`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md`, sections "Stage 2" and "Stage 2 rulings". This plan is 2a only. 2b (commands, screens, counts) gets its own plan after 2a is live.

## Calls made in this plan, for the user to check

1. **`is_target` keeps its stage 1 meaning: the target puzzle of a *visible* group.** The spec's stage 2 bullet says a parent "is a target puzzle (`is_target`)". Setting the flag for an unpromoted parent would send it through about 25 places that treat a target as a meta (refuse delete, refuse promote, move the tab to the front, label it a meta), each needing a new "unless hidden" exception. Everything the spec asks for on screen is reached without it: the parent's tab layout already follows `is_minimeta`, and the roll-up follows the group. `is_minimeta` is now worked out from tags.
2. **A mini's `subpuzzle` tag stays out of `puzzle.tags` / `puzzle.tag_edges`.** Those keep meaning "visible tags", so matching, Unassigned, auto-untag and `commit()`'s tag sync are untouched. The explicit "skip a mini" checks therefore stay (re-pointed to `mini_of`); none is deleted in 2a.
3. **Names:** `mini_of`, `mini_group_id`. (`parent_id` was avoided: discord.py threads already have a `parent_id`.)
4. **Roll-up row keys for a mini** are `subpuzzle:<puzzle id>` and `subpuzzle:<puzzle id>:a<answer id>`, Type "Subpuzzle". Existing `feeds:<puzzle id>` rows are re-keyed in place by the existing reconcile rule (same puzzle id), so solver columns stay beside them; a mini's second and later answers are appended below the table's last row, as a feeder's are today.
5. **Order in the table:** minis first, in id order (their mini numbers), then the other members as today.
6. **`rollups.target_puzzle_id` is NULL on every row** once the migration has run; every roll-up is keyed by `tag_group_id`.
7. **Convert back and target swap:** the tab is still demoted and re-promoted as today, but the parent's roll-up is rendered straight after, so the table is back at once. Anything typed in a notes column of it is lost at that moment, as it is today.
8. **The web payload still carries `parent_puzzle_id`** as a key name, filled from the tag. The frontend and the extension are not touched in 2a.

## Global Constraints

- Work in a worktree off local `staging` (`docs/WORKTREES.md`); copy the gitignored `config.json` and `google_secrets.json` from the main checkout. In the worktree run tools with the main checkout's interpreter: `/home/russ/projects/puzzbot/.venv/bin/python -m pytest|ruff|basedpyright` (`pipenv run` has no venv for a new worktree path; basedpyright needs `--pythonpath /home/russ/projects/puzzbot/.venv/bin/python`).
- Test command: `timeout 180 /home/russ/projects/puzzbot/.venv/bin/python -m pytest <files> -q > /tmp/test.log 2>&1`, one statement, foreground, read the log. Before the last commit: the full suite (expect 5475 or more passed, 0 skipped), `ruff check bot tests`, `basedpyright bot/` (0 errors).
- Tag type value `subpuzzle`, group type value `Minimeta`: use `SUBPUZZLE_EDGE` and `MINIMETA_GROUP_TYPE` from `bot.store`.
- Migration number 079. Check `ls migrations | tail` in every worktree and on `staging` before merging; renumber if taken.
- Migrations are plain `.sql`, full-line `--` comments only, no MariaDB-only syntax (CI runs MySQL 8.0). A statement that deletes from or updates a table it also reads in a subquery wraps the subquery in a derived table, as `078_subpuzzle_tags.sql` does.
- `parent_puzzle_id` is still **written** by `create_mini` and still a `PuzzleData` field. After this plan, `grep -rn parent_puzzle_id bot/` returns only: the dataclass field, the `create_mini` write, the web payload key and its SQL alias, and comments that say the column is kept until stage 3.
- `puzzle.tags` and `puzzle.tag_edges` never contain a `subpuzzle` tag or a `Minimeta` group. `_VISIBLE_TAG` and the group-side `COALESCE(type,'') <> 'Minimeta'` filters stay as they are.
- "Is a target puzzle" is read from `tag_group.target_puzzle_id`, never from a `target` tag.
- No command, button, label, payload key or count changes. The only changes on screen: the roll-up table's rows on a parent's tab, and (item 7 above) the table staying through a convert back.
- Patch DAOs at the service import site (`bot.core.puzzle_service.PuzzleJsonDb`, `…TagGroupJsonDb`, `…RollupsJsonDb`), never `bot.store`.
- A test changed to follow a moved read keeps its coverage one-for-one. Any test changed in a way other than `parent_puzzle_id=` → `mini_of=` on an input is listed in the commit message with what changed and why.
- Identifiers whose names are now false are **listed, not renamed** (Task 7). Renames need the user's yes.
- A push is a deploy. Do not push; the user pushes after reading the result.

## Review Focus

1. **A puzzle built in memory, not loaded** has no `mini_of`. `create_mini` must set `mini_of` and `mini_group_id` on the object it returns, or the code that runs straight after (welcome pin, sheet tab, board push) treats the new mini as an ordinary puzzle. (Task 1 test 5; Task 3 test 1.)
2. **A parent that is the target of a visible group and has minis.** One table, both kinds of row, neither refresh removing the other's rows. (Task 4 tests 2 and 5.)
3. **Hunt 187's table**: 26 `feeds:<id>` rows become about 78 rows. Rows are re-keyed in place and nothing is duplicated; solver-added columns survive. (Task 4 test 4; hand-test check 6.)
4. **A puzzle-keyed `rollups` row made by the old code in the seconds between the migration and the restart.** The migration must be safe to re-run and the post-check must find the row. (Task 5 test 3.)
5. **A mini that already holds a visible tag** (`!feeds` in a mini's thread was never refused). It must still load as a mini with the right parent, and the pre-flight must list it. (Task 1 test 3; Task 5 pre-flight; Task 6 test 1.)

---

### Task 1: The store works out a mini's parent from its tag

**Files:**
- Create: `bot/store/subpuzzle_sql.py`
- Modify: `bot/store/puzzle_data.py` (fields beside `is_minimeta`), `bot/store/mysqldb.py` (`MySQLPuzzleJsonDb`), `bot/store/__init__.py` (re-export)
- Test: `tests/test_mini_of_hydration_live_db.py` (live DB, in the style of `tests/test_subpuzzle_hidden_live_db.py`; add it to the live-DB list in `AGENTS.md`)

**Interfaces:**
- Produces:
  - `PuzzleData.mini_of: Optional[int] = None` and `PuzzleData.mini_group_id: Optional[int] = None`, both transient: add both names to `MySQLPuzzleJsonDb.SPECIAL_ATTR`.
  - `bot/store/subpuzzle_sql.py`:
    - `is_mini_sql(alias: str) -> str` returns `EXISTS (SELECT 1 FROM tags st WHERE st.puzzle_id = {alias}.id AND st.edge_type = 'subpuzzle')`
    - `mini_parent_sql(alias: str) -> str` returns `(SELECT sg.target_puzzle_id FROM tags st JOIN tag_group sg ON sg.id = st.tag_group_id WHERE st.puzzle_id = {alias}.id AND st.edge_type = 'subpuzzle' ORDER BY st.tag_group_id LIMIT 1)`
  - `MySQLPuzzleJsonDb._hydrate_mini_of(puzzles)`, called from `construct_puzzles` after `_hydrate_tags`: one `IN (...)` query joining `tags` to `tag_group` on `edge_type = 'subpuzzle'`.
  - `MySQLPuzzleJsonDb._hydrate_is_minimeta` re-based: True iff some group with `target_puzzle_id` = this puzzle has a `subpuzzle` member.
  - `MySQLPuzzleJsonDb.get_children(parent_id: int)`: puzzles `subpuzzle`-tagged into any group whose `target_puzzle_id` is `parent_id`, `ORDER BY id ASC`.
  - `MySQLPuzzleJsonDb.get_subpuzzle_members(tag_group_id: int) -> List[PuzzleData]`: puzzles `subpuzzle`-tagged into that group, `ORDER BY id ASC`.
  - `get_file_owner` and `find_top_level_by_name`: `parent_puzzle_id IS NULL` becomes `NOT {is_mini_sql('puzzles')}`.

- [ ] **Step 1: Write the failing tests.** Each inserts its own rows into the hunt from `live_hunt_id()` and deletes them in `finally`. Every mini row is inserted with `parent_puzzle_id` set to a value that **disagrees** with its tag (NULL, or another puzzle) so a read of the column fails the test.

```python
def test_mini_of_comes_from_the_tag_not_the_column():
    # parents P, Q; hidden group GP targeting P; mini C: tags (GP, 'subpuzzle'), column parent_puzzle_id = Q
    # loaded C: mini_of == P.id, mini_group_id == GP.id; C.tags == [] and C.tag_edges == {}
    # loaded P and Q: mini_of is None, mini_group_id is None

def test_is_minimeta_and_get_children_come_from_tags():
    # P with hidden group GP and minis C1, C2 (column NULL on both); Q with column-only "mini" D (no tag)
    # loaded P.is_minimeta is True; loaded Q.is_minimeta is False
    # [c.id for c in get_children(P.id)] == [C1.id, C2.id]; get_children(Q.id) == []
    # [c.id for c in get_subpuzzle_members(GP.id)] == [C1.id, C2.id]

def test_a_mini_with_a_visible_tag_is_still_a_mini():
    # as test 1, plus C tagged (R, 'feeds') into visible group R
    # loaded C: mini_of == P.id; C.tags == [R.id]; C.tag_edges == {R.id: {'feeds'}}

def test_minis_of_a_visible_groups_target():
    # visible group G (type 'Metapuzzle') targeting X; mini C tagged (G, 'subpuzzle')
    # loaded C: mini_of == X.id, mini_group_id == G.id; X.is_minimeta is True and X.is_target is True
    # get_all_from_tag_group(G.id) does not contain C

def test_commit_keeps_the_tag_and_does_not_write_the_new_fields():
    # load C (a mini), set C.mini_of = 999999, commit C, reload
    # reloaded C.mini_of == P.id; the (GP, 'subpuzzle') row is still there

def test_file_owner_and_top_level_lookup_skip_minis_by_tag():
    # P and its mini C share google_sheet_id 'F'; C's column is NULL; both are named in turn
    # get_file_owner('F').id == P.id
    # find_top_level_by_name(hunt, C.name) is None; find_top_level_by_name(hunt, P.name).id == P.id
```

- [ ] **Step 2: Run them; expect FAIL** (`AttributeError: mini_of`, and test 2's `is_minimeta` assertions the wrong way round).
- [ ] **Step 3: Implement** the Interfaces above. `subpuzzle_sql.py` holds only the two functions and a module docstring saying these are the only SQL spellings of "is a mini" and "a mini's parent".
- [ ] **Step 4: Run the new file, then `tests/test_puzzle_batch_hydration.py tests/test_is_minimeta.py tests/test_is_target_derivation.py tests/test_subpuzzle_hidden_live_db.py`.** The first three stub the cursor: extend each stub's routing for the new query without touching an assertion, and say so per test in the commit message. Expect PASS.
- [ ] **Step 5: Mutation.** In `_hydrate_mini_of` read `puzzles.parent_puzzle_id` instead of the tag: tests 1 and 5 must fail. Restore by editing the line back.
- [ ] **Step 6: Commit** `feat(store): a mini's parent is worked out from its subpuzzle tag`.

---

### Task 2: The web reads follow the tag

**Files:**
- Modify: `bot/web/data.py` (17 uses of `parent_puzzle_id`, at about lines 162, 182, 421, 430, 445–457, 494, 548, 582, 619–640, 728, 974–980; match by quoted text, the numbers drift), `bot/web/unread.py:103`, `bot/web/api.py:575`
- Test: `tests/test_web_mini_reads_live_db.py` (live DB; add to the list in `AGENTS.md`)

**Interfaces:**
- Consumes: `is_mini_sql`, `mini_parent_sql` from Task 1.
- Produces: every payload byte-for-byte as before for converted data. Rule for each SQL site:
  - `X.parent_puzzle_id IS NULL` → `NOT {is_mini_sql('X')}`; `IS NOT NULL` → `{is_mini_sql('X')}`.
  - a selected `X.parent_puzzle_id` → `{mini_parent_sql('X')} AS parent_puzzle_id`, so the row dicts and every `row["parent_puzzle_id"]` / `p.get("parent_puzzle_id")` downstream stay as written.
  - `ORDER BY p.parent_puzzle_id IS NOT NULL` → `ORDER BY {is_mini_sql('p')}`.
  - the parent lookup at `_CHAT_LOOKUP_COLS` / `match["parent_puzzle_id"]` keeps working through the alias.

- [ ] **Step 1: Write the failing tests.** One fixture builds, in the live hunt: parent P in visible round R with hidden group GP, minis C1 (solved, one answer) and C2; an ordinary puzzle L in R. **The column is NULL on C1 and C2** (tag only).

```python
def test_board_lists_minis_under_their_parent_by_tag():
    # hunt board payload: top-level puzzle ids contain P and L and neither C1 nor C2
    # P's "mini_puzzles" ids == [C1.id, C2.id]; each mini dict's "parent_puzzle_id" == P.id
    # P's "is_minimeta" is True; L's is False

def test_a_minis_chat_lookup_resolves_to_its_parent_by_tag():
    # the chat lookup for C1's page/channel returns P's chat, as it does today for a column-keyed mini
    # (call the same function tests/test_subpuzzle_hidden_web_live_db.py's page-key test calls)

def test_unread_and_voice_lists_leave_minis_out_by_tag():
    # the unread-counts candidate list (bot/web/unread.py) and the api.py:575 channel list
    # contain P's and L's channel ids and neither mini's

def test_converted_data_payloads_are_unchanged():
    # same fixture but WITH the column set as well (as on live): board payload, groups list and
    # page-key rows are equal, as whole structures, to those captured from the same fixture
    # before this task (capture them in Step 2 and paste the expected ids/keys, not the blob)
```

- [ ] **Step 2: Run; expect tests 1–3 FAIL** (minis appear at top level, no `mini_puzzles`). Record what test 4 needs.
- [ ] **Step 3: Apply the rule** to each site. The Python-side reads in this file (`puz.get("parent_puzzle_id")`, `m["parent_puzzle_id"]`) are not edited: they read the aliased value.
- [ ] **Step 4: Run** the new file and `tests/test_subpuzzle_hidden_web_live_db.py tests/test_page_key_rows_live_db.py tests/test_unread_counts_live_db.py`. Expect PASS.
- [ ] **Step 5: Commit** `feat(web): board, chat lookup and unread read a mini's parent from its tag`.

---

### Task 3: The service, cogs and helpers read `mini_of`

**Files:**
- Modify: `bot/core/puzzle_service.py` (62 uses), `bot/cogs/puzzles.py` (6), `bot/cogs/puzzles_gsheet.py` (5), `bot/core/notifier.py` (3), `bot/core/matching.py` (2), `bot/core/placements.py`, `bot/core/voice.py`, `bot/web/api.py:724`, `bot/web/actions.py:3645`, `tests/conftest.py` (`make_puzzle`)
- Test: `tests/test_mini_of_service.py`, and the existing files that pass `parent_puzzle_id` as input

**Interfaces:**
- Consumes: `PuzzleData.mini_of`, `mini_group_id` (Task 1).
- Produces:
  - Every Python read of `.parent_puzzle_id` (attribute, `getattr`, comprehension) reads `.mini_of`. Local variables and parameters named `parent_puzzle_id` that carry the value (for example `_feeds_targets_from(fed_group_ids, parent_puzzle_id=None, …)`) are renamed `mini_of` with their callers.
  - `create_mini` still passes `parent_puzzle_id=minimeta.id` to `PuzzleData(...)` (the one write) and, straight after the tag is written, sets `mini.mini_of = minimeta.id` and `mini.mini_group_id = group.id`.
  - `tests/conftest.py` `make_puzzle(...)` gains `mini_of=None` and `mini_group_id=None` and sets both on the puzzle. Its `parent_puzzle_id` parameter stays.
  - Not in this task: the roll-up calls (`refresh_minimeta`, Task 4), `_hydrate_*` (Task 1), SQL (Tasks 1, 2).

- [ ] **Step 1: Write the failing tests** in `tests/test_mini_of_service.py` (mocked, DAOs patched at the service import site):

```python
async def test_create_mini_returns_a_puzzle_that_knows_its_parent():
    # parent id 5; _subpuzzle_group_for returns a group with id 77
    # mini = await service.create_mini(None, hunt, parent, "Child")
    # mini.mini_of == 5 and mini.mini_group_id == 77 and mini.parent_puzzle_id == 5

async def test_a_tag_only_mini_is_treated_as_a_mini_by_solve():
    # mini = make_puzzle(id=9, mini_of=5, parent_puzzle_id=None); PuzzleJsonDb.get_by_attr returns the parent
    # after service.solve(None, hunt, mini, "ANSWER"): the parent lookup was made with id=5
    # (assert on PuzzleJsonDb.get_by_attr.assert_any_call(id=5))

def test_a_column_only_puzzle_is_not_a_mini():
    # p = make_puzzle(id=9, parent_puzzle_id=5, mini_of=None)
    # _not_a_mini({"puzzle": p}) is True
    # each of the two functions in bot/core/matching.py that skip a mini (`if p.parent_puzzle_id:` today)
    # includes p when given a hunt holding only p   (the skip reads mini_of)
```

- [ ] **Step 2: Run; expect FAIL** (`make_puzzle` has no `mini_of`; then the reads).
- [ ] **Step 3: Change the reads.** List them with `grep -rn 'parent_puzzle_id' bot --include=*.py`; after the change the same grep returns only what Global Constraints allows.
- [ ] **Step 4: Re-point the existing tests.** `grep -rln 'parent_puzzle_id' tests` (52 files). Where a test passes `parent_puzzle_id=` as **input** to code under test, pass `mini_of=` (and keep `parent_puzzle_id=` only where the test asserts the column is written). Where a test builds `SimpleNamespace`/`MagicMock` puzzles, set `mini_of` explicitly on every one (an unset attribute on a `MagicMock` is truthy: see `docs/agents/python.md`). Live-DB tests that insert a mini by column alone and then load it must also insert its `subpuzzle` tag and group. No assertion is weakened or removed; list every file changed beyond the plain keyword swap in the commit message.
- [ ] **Step 5: Run the full suite.** Expect the same pass count as before the task plus the new tests, 0 skipped.
- [ ] **Step 6: Mutation.** In `_not_a_mini` read `parent_puzzle_id` again: test 3 fails. Restore.
- [ ] **Step 7: Commit** `refactor(minis): every read of a mini's parent goes through mini_of`. Second commit if needed for the test sweep alone.

---

### Task 4: One roll-up path

**Files:**
- Modify: `bot/core/contribution.py`, `bot/core/puzzle_service.py` (`select_rollup_members`, `_record_rollup_tab`, the eight `refresh_minimeta` call sites, `_feeders_of`, the reconcile block near "A minimeta's table is puzzle-keyed", `remove_minimeta`'s rollup delete near `RollupsJsonDb.get_by_attr(target_puzzle_id=puzzle.id)`, `convert_to_puzzle` and `_demote_group_target` after `_rehome_minis`), `bot/cogs/puzzles_gsheet.py` (delete `render_minimeta_contribution`), `bot/web/data.py` (the two `rollups` reads), `bot/store/rollup_data.py` (comments)
- Delete: `refresh_minimeta`, `_find_or_create_rollup_for_puzzle`, `render_minimeta_contribution`
- Test: `tests/test_contribution.py`, `tests/test_parent_rollup.py`; `tests/test_refresh_minimeta.py` and `tests/test_web_mini_refresh.py` re-pointed

**Interfaces:**
- Consumes: `mini_group_id`, `get_subpuzzle_members` (Task 1).
- Produces:
  - `contribution_rows`: before the edge branches, `if p.mini_group_id == tag_group_id:` the member yields mini rows and nothing else from the other branches for this group. Rows: with no answers, `["subpuzzle:<id>", name, "Subpuzzle", ""]` if unsolved (named `"(? of n)"` by the same `_answer_total` rule as `_pending_row`) or the legacy solution text if it has one; with answers, one row per answer, **every** answer (no placement test), key `subpuzzle:<id>:a<answer id>`, name suffixed `" (k of n)"` by the same rule as feeder rows. Refactor `_feeder_rows` / `_pending_row` to take the key prefix and Type label rather than copying them.
  - `select_rollup_members(tag_group, rollup)`: in every mode the result is `PuzzleJsonDb.get_subpuzzle_members(tag_group.id)` followed by today's result, with no puzzle twice.
  - `async def refresh_parent_rollup(self, hunt, parent) -> None` on the service: the group is `TagGroupJsonDb.get_by_attr(target_puzzle_id=parent.id) or TagGroupJsonDb.get_minimeta_group(parent.id)`; none → return; else `await self.refresh_target(hunt, group)`. Exceptions propagate, as `refresh_minimeta`'s did; each call site keeps its own try/except and log line.
  - `_record_rollup_tab`: `ident` is always `rollup.tag_group_id`.
  - Reconcile block: after the `metas` loop, for each puzzle with `is_minimeta and not is_target`, `refresh_parent_rollup`, failures reported under the same `minimeta roll-up (<name>)` label.
  - `convert_to_puzzle` and `_demote_group_target`: after `_rehome_minis`, when the puzzle has minis, `refresh_parent_rollup`, best-effort (log, do not fail the convert).
  - `bot/web/data.py`: the per-puzzle stale badge query becomes `SELECT g.target_puzzle_id, r.last_ok, r.last_error FROM rollups r JOIN tag_group g ON g.id = r.tag_group_id WHERE r.hunt_id = %s AND g.type = 'Minimeta'`; `get_rollups_by_tag_group` adds a join that leaves out groups of type `Minimeta` (NULL-safe, `COALESCE`), so no hidden group id appears in that map.
  - `remove_minimeta`: no rollup delete of its own (the `rollups` foreign key cascades when the hidden group is deleted; prove it in test 6).

- [ ] **Step 1: Write the failing tests.**

```python
# contribution rows (pure)
def test_a_mini_shows_every_answer_without_placements():
    # mini m (id 7, mini_group_id 3, no tag_edges), answers A (id 11), B (id 12), expected 2 confirmed, no placements
    # contribution_rows(3, [m], []) ==
    #   [["subpuzzle:7:a11", "M (1 of 2)", "Subpuzzle", "A"], ["subpuzzle:7:a12", "M (2 of 2)", "Subpuzzle", "B"]]

def test_an_unsolved_mini_shows_a_pending_row():
    # unsolved mini id 8, no answers, expected 1 -> [["subpuzzle:8", "N", "Subpuzzle", ""]]
    # unsolved mini id 9, no answers, expected 3 confirmed -> name "O (? of 3)"

def test_minis_and_feeders_share_the_table():
    # mini m (mini_group_id 3) and feeder f (tag_edges {3: {"feeds"}}, one answer placed on 3)
    # rows' Type column == ["Subpuzzle", "Feeder"] in member order; keys "subpuzzle:…" and "feeds:…"

def test_a_mini_of_another_group_gets_no_mini_row_here():
    # m.mini_group_id == 4, no edge to 3, passed as a member of group 3 (subtree walk)
    # rendered by the existing subtree branch as "Feeder", key "feeds:…"  (today's behaviour, pinned)

# service (mocked)
async def test_members_are_minis_first_then_the_rest():
    # get_subpuzzle_members -> [m1, m2]; get_all_from_tag_group -> [f1 (feeds), t (target)]
    # select_rollup_members(group, rollup(mode "round")) ids == [m1, m2, f1]
    # mode "explicit" with f1 pooled ('none') -> [m1, m2, f1]

async def test_refresh_parent_rollup_uses_the_visible_group_when_there_is_one():
    # get_by_attr(target_puzzle_id=5) -> visible G; refresh_target awaited once with (hunt, G); get_minimeta_group not needed
    # get_by_attr -> None, get_minimeta_group(5) -> hidden H; refresh_target awaited once with (hunt, H)
    # both None -> refresh_target not awaited

async def test_solving_a_mini_refreshes_its_parents_group_rollup():
    # mini (mini_of=5) solved through service.solve; refresh_target awaited with the parent's group
    # and the name refresh_minimeta no longer exists on the service (hasattr is False)

# reconcile planning (pure, bot/core/table_reconcile.py)
def test_old_mini_rows_are_rekeyed_in_place():
    # current rows: (5, ["feeds:7", "M", "Feeder", "A", "solver note"]), (6, ["feeds:8", "N", "Feeder", ""])
    # desired: subpuzzle:7:a11, subpuzzle:7:a12, subpuzzle:8
    # plan.updates == [(5, <subpuzzle:7:a11 row>), (6, <subpuzzle:8 row>)]; plan.deletes == []; plan.appends == [<subpuzzle:7:a12 row>]

# live DB
def test_deleting_a_hidden_group_removes_its_rollups_row():
    # hidden group H with a rollups row (tag_group_id = H); TagGroupJsonDb.delete(H) -> no rollups row for H
```

- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement** the Interfaces above. Replace each `refresh_minimeta(hunt, x)` call with `refresh_parent_rollup(hunt, x)`; delete the three functions and their tests' now-dead mocks. In `tests/test_refresh_minimeta.py` and `tests/test_web_mini_refresh.py`, each test's behaviour claim (a mini solve / add / delete / web action re-renders the parent's table; a failure is badged and does not fail the action) is kept and re-pointed at `refresh_parent_rollup` / `refresh_target`; list each test and its new assertion in the commit message.
- [ ] **Step 4: Run** the new tests, `tests/test_refresh_minimeta.py tests/test_web_mini_refresh.py tests/test_minimeta_service.py tests/test_subpuzzle_promotion.py`, and every file matched by `grep -rln 'refresh_minimeta\|render_minimeta_contribution\|_find_or_create_rollup_for_puzzle' tests` (14 files). Expect PASS, and that grep over `bot/` returns nothing.
- [ ] **Step 5: Mutation.** Drop the `get_subpuzzle_members` line from `select_rollup_members`: the members test fails. Restore.
- [ ] **Step 6: Commit** `feat(rollup): a parent's table is the group roll-up; the puzzle-keyed path is gone`.

---

### Task 5: Migration 079

**Files:**
- Create: `migrations/079_subpuzzle_rollups.sql`
- Test: `tests/test_subpuzzle_rollups_migration.py` (live DB, in the style of `tests/test_subpuzzle_tags_migration.py`: run the real file through `migrate.split_statements`, scope to the test's own rows, delete in `finally`; add to the list in `AGENTS.md`)
- Modify: `migrations/078_subpuzzle_tags.sql` header comment only: a re-run repairs a mini with no `subpuzzle` tag and a missing `target` tag, nothing else.

**Interfaces:**
- Produces, in this order, each statement safe to run twice:
  1. A puzzle that is the target of both a `Minimeta` group and a visible group: its minis' `subpuzzle` tags move from the hidden group to the visible one (the lowest-id visible group, as `get_by_attr` picks).
  2. `tags` rows of, then the rows of, every `Minimeta` group that has no `subpuzzle` tags or whose target puzzle does not exist.
  3. `rollups`: delete a puzzle-keyed row (`tag_group_id IS NULL AND target_puzzle_id IS NOT NULL`) when the group it would move to already has a row, or when its puzzle is the target of no group; then set `tag_group_id` to the puzzle's group (visible first, else hidden: `ORDER BY (COALESCE(g.type,'') = 'Minimeta'), g.id LIMIT 1`) and `target_puzzle_id = NULL` on the rest.
  4. Every `Minimeta` group: `name` = its target puzzle's name; `status` / `solve_time` = `'solved'` and the puzzle's `solve_time` when the puzzle is solved, else `'active'` and NULL.
- Header, in the form 078 uses: **pre-flight** queries with what is expected: (a) minis holding any tag other than `subpuzzle` (expected none; rows are for the user to rule on, the migration does not touch them); (b) both 078 CHECK queries (expected none); (c) count of puzzle-keyed `rollups` rows (note it); (d) the groups statement 2 will remove (note them). A **post-check** between `-- CHECK (` and `-- END CHECK` returning no rows when clean: any `rollups` row with `tag_group_id IS NULL`; any puzzle targeted by both a hidden and a visible group; any `Minimeta` group whose name or status differs from its puzzle's.

- [ ] **Step 1: Write the failing tests.**

```python
def test_a_parents_rollup_row_moves_to_its_hidden_group():
    # P with hidden group H and one mini; rollups row (tag_group_id NULL, target_puzzle_id P, last_ok 0, last_error 'x', tab_page_id 42)
    # run; exactly one rollups row for the hunt's test ids: tag_group_id == H, target_puzzle_id IS NULL, last_ok 0, last_error 'x', tab_page_id 42

def test_a_visible_targets_puzzle_keyed_row_is_dropped_or_moved():
    # X target of visible G with minis; puzzle-keyed row for X AND a group row for G -> after: only G's row, unchanged
    # Y target of visible G2 with minis; puzzle-keyed row for Y only -> after: one row, tag_group_id == G2

def test_rerun_moves_a_late_puzzle_keyed_row():
    # run; insert a fresh puzzle-keyed row for P (H already has a row); post-check returns it; run again; post-check empty; H has one row

def test_empty_and_orphan_hidden_groups_go():
    # hidden E with only its target's 'target' tag; hidden O whose target puzzle id does not exist; hidden H with a mini
    # run; E and O and their tags rows are gone; H and its three tags rows remain

def test_mixed_state_is_merged():
    # X target of hidden H (mini C tagged into H) and of visible G
    # run; C has exactly one tags row: (G, 'subpuzzle'); H is gone; the puzzle-keyed/hidden rollups row follows statement 3

def test_hidden_group_name_and_status_follow_the_puzzle():
    # hidden H named 'Old', status 'active', target P named 'New', solved with solve_time T
    # run; H.name == 'New', status 'solved', solve_time == T
    # hidden H2, status 'solved', target unsolved -> 'active', solve_time NULL
```

- [ ] **Step 2: Run; expect FAIL** (no file).
- [ ] **Step 3: Write the migration.** Apply it to `puzzlebot_test` with `/home/russ/projects/puzzbot/.venv/bin/python migrate.py migrate`.
- [ ] **Step 4: Run** the new file and `tests/test_subpuzzle_tags_migration.py tests/test_backfill_consistency.py`. Expect PASS.
- [ ] **Step 5: Mutation.** In statement 3 drop the `ORDER BY (… = 'Minimeta')`: `test_a_visible_targets…` (Y case) or `test_mixed_state_is_merged` fails. Restore.
- [ ] **Step 6: Commit** `feat(migration 079): roll-up rows keyed by group; hidden groups tidied and in step`.

---

### Task 6: Hidden groups stay in step; a mini takes no second tag

**Files:**
- Modify: `bot/core/puzzle_service.py` (`tag_with_edge`, `bulk_re_edge`'s member loop, `solve` and `unsolve` beside the `for tag in puzzle.tags` group-status loops, `rename_puzzle`, `_subpuzzle_group_for`, `_promote_group_to_target`, `create_mini`, the `reconcile` docstring), `bot/cogs/puzzles.py` (the error-code message table near `"is_minimeta": "It's worked out…"`), `bot/web/actions.py` (the route that tags a puzzle into a group: map the new code to a 409)
- Test: `tests/test_hidden_group_upkeep.py`

**Interfaces:**
- Produces:
  - `tag_with_edge(puzzle, group, edge, …)`: first line, `if puzzle.mini_of: raise RuntimeError("mini_no_tags")`. Message shown by both surfaces: `A mini can't be tagged into a group.` Trace each caller of `tag_with_edge` (bang `!feeds` / `!informs` and their pooled sibling, the web tag and place-answer routes, bulk and sync paths) and make each report that message and change nothing; none may surface a traceback.
  - `create_mini(guild, hunt, minimeta, name, …)`: `if minimeta.mini_of: raise RuntimeError("mini_of_a_mini")` before anything is made (before `make_minimeta`). Message on both surfaces: `A mini can't have minis of its own.` (`is_mini` is taken: its message is about group targets.) If a surface already refuses this before calling the service, keep that refusal and its wording, and add the service guard behind it.
  - Solve: after the visible-group loop, `hidden = TagGroupJsonDb.get_minimeta_group(puzzle.id)`; if found, `status = "solved"`, `solve_time` = now, commit. Unsolve: `status = "active"`, `solve_time = None`, commit.
  - `_subpuzzle_group_for`: when it **creates** the hidden group for a solved parent, it sets `status = "solved"` and `solve_time = parent.solve_time` and commits.
  - `rename_puzzle`: after the puzzle is committed, a hidden group targeting it gets `name = name` and is committed.
  - `_promote_group_to_target`: when the member it reuses as the new target has minis, call `self._rehome_minis(hunt, puzzle)` after the group's `target_puzzle_id` is committed, then `self._drop_empty_minimeta_group(puzzle.id)`.

- [ ] **Step 1: Write the failing tests** (mocked):

```python
async def test_tagging_a_mini_is_refused_and_writes_nothing():
    # mini = make_puzzle(id=9, mini_of=5); with pytest.raises(RuntimeError, match="mini_no_tags"): await service.tag_with_edge(mini, group, "feeds")
    # PuzzleJsonDb.tag_puzzle_with_edge.assert_not_called()
    # an ordinary puzzle (mini_of=None) is tagged as before: tag_puzzle_with_edge called once with (id, group.id, "feeds")

async def test_a_mini_cannot_have_minis():
    # with pytest.raises(RuntimeError, match="mini_of_a_mini"): await service.create_mini(None, hunt, make_puzzle(id=9, mini_of=5), "X")
    # PuzzleJsonDb.commit.assert_not_called()

async def test_solve_and_unsolve_carry_the_hidden_group():
    # parent with hidden group H (status 'active'); solve -> the committed H has status 'solved' and a solve_time
    # unsolve -> committed H has status 'active', solve_time None
    # a puzzle with no hidden group: TagGroupJsonDb.commit not called for a Minimeta group

async def test_a_hidden_group_made_for_a_solved_parent_starts_solved():
    # parent.solved True, solve_time T; create_minimeta_group returns H('active'); _subpuzzle_group_for(hunt, parent)
    # returns H with status 'solved', solve_time T, and TagGroupJsonDb.commit awaited/called once with it
    # unsolved parent: commit not called for H

async def test_rename_carries_the_hidden_groups_name():
    # get_minimeta_group -> H(name "Old"); rename_puzzle(None, hunt, parent, "New"); committed H.name == "New"

async def test_promote_reusing_a_member_with_minis_leaves_one_group():
    # group G's get_all_from_tag_group returns member M holding a 'target' edge; M.is_minimeta True
    # after _promote_group_to_target(None, hunt, G, "Metapuzzle"): _rehome_minis called once with (hunt, M),
    # then _drop_empty_minimeta_group called once with M.id, in that order
```

Plus one test per surface for the refusal: the bang command replies with the message above and the web route returns 409 with it (follow the nearest existing refusal test for each).

- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement.** Fix the `reconcile` docstring (minis are tagged: a hidden `subpuzzle` tag).
- [ ] **Step 4: Run** the new file and `tests/test_subpuzzle_promotion.py tests/test_subpuzzle_dual_write.py tests/test_minimeta_service.py tests/test_rename_mini.py tests/test_backfill_consistency.py`. Expect PASS.
- [ ] **Step 5: Mutation.** Remove the guard in `tag_with_edge`: test 1 fails. Restore.
- [ ] **Step 6: Commit** `fix(minis): hidden groups follow their puzzle's status and name; a mini takes no second tag`.

---

### Task 7: Records, the hand-test script, gates

**Files:**
- Modify: `docs/PLANS.md` ("Puzzle kinds": a "Stage 2a: built" entry and the script below), `docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md` (one line under "Stage 2 rulings": built as planned, or what differs), `AGENTS.md` (live-DB list; a line under "Database & migrations": a mini's parent is `mini_of`, from its tag; the column is written only, until stage 3)

- [ ] **Step 1: Names now false.** List, with call-site counts from grep, every identifier whose name no longer says what it is (candidates: `get_children`'s parameter, `_hydrate_is_minimeta`'s docstring wording, `make_puzzle(parent_puzzle_id=…)`, the `is_minimeta` error code on a promoted parent, comments that say "puzzle-keyed"). Put the list in the PLANS entry under "For the user: renames to rule on". Rename nothing. Correct comments and docstrings that state something false.
- [ ] **Step 2: Write the hand-test script** into `docs/PLANS.md` as "Stage 2a: to check on test", numbered, each check saying what to do and what is seen, stating that the setup has not been run. It must contain at least:
  1. Before the push, on test and on live: the four pre-flight queries of 079, with the expected results.
  2. After the push: 079's post-check and both 078 CHECK queries, empty. If the post-check returns a row, run 079 again and check again.
  3. `!add_mini` on an ordinary puzzle, solve the mini from Discord and another from the dashboard: the parent's tab shows one "Subpuzzle" row per mini, the answer filled in; board, badge and nested list as before.
  4. A mini with two answers: two rows, "(1 of 2)" and "(2 of 2)".
  5. A promoted parent (`!convert_to_meta` on a puzzle with minis) with an ordinary puzzle tagged onto it and its answer placed: one table with "Subpuzzle" and "Feeder" rows; solve another mini and the feeder's row is still there (do first: this is the fault noted in stage 1).
  6. Hunt 187 on a copy, or on live straight after the push: before, note the parent's 26 rows and any solver-typed columns; run `!rebuild`; after, one row per answer (about 78), no row twice, solver columns still beside the same minis (do first).
  7. Convert a parent back to an ordinary puzzle and swap a target away from a parent: its table is there straight after, listing its minis.
  8. Rename a parent, then `SELECT name FROM tag_group WHERE type='Minimeta' AND target_puzzle_id = <id>`: the new name. Solve it: `status` is `solved`.
  9. `!feeds <code>` in a mini's thread: refused with "A mini can't be tagged into a group."; `!add_mini` in a mini's thread: refused.
  10. `!delete_mini` on the last mini, and `!remove_minimeta`: the tab goes back to the ordinary layout, no `Minimeta` group and no `rollups` row is left for the puzzle.
  11. The dashboard's stale-sheet badge on a parent: make its refresh fail if a way is to hand, otherwise read `rollups` for the hidden group and confirm one row keyed by `tag_group_id`.
- [ ] **Step 3: Gates.** Full suite, `ruff check bot tests`, `basedpyright bot/`. Then `grep -rn parent_puzzle_id bot/` and confirm only what Global Constraints allows; paste the remaining lines into the PLANS entry.
- [ ] **Step 4: Commit** `docs(plans): subpuzzle stage 2a built; its checklist for the test site`.
