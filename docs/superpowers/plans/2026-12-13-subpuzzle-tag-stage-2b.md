# Subpuzzle tag, stage 2b (commands, screens, counts) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A puzzle with minis behaves as an ordinary puzzle that has parts: no "make minimeta" step, one command and one drawer button to delete all its minis, minis that take several answers, counts that include minis, and two new evidence refusals.

**Architecture:** No schema change and no migration (080 stays free). The service keeps one seam per rule: `delete_minis` replaces `remove_minimeta`; `matching.effective_expected` gives a group's Expect (hand-set, or worked out from its minis and feeders) and is mirrored in `frontend/src/lib/matching.ts`; `evidence_target_refusal` is the one check behind all three places a clue's target is set. Refusal sentences move to one module so the cog and the web layer stop holding copies.

**Tech Stack:** Python 3.12, discord.py, Quart, MySQL/MariaDB, pytest; React + Mantine + vitest in `frontend/`.

**Spec:** `docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md` — "Counts", "Commands and screens", "Stage 2 rulings" (2b bullet, and the two rulings of 2026-12-13 at its end). Notes gathered in 2a: `docs/PLANS.md`, "For the stage 2b plan".

## Calls made in this plan, for the user to check

Items 1–4 were put to the user on 2026-12-13 and are **ruled** (1 as the user worded it; 2, 3 and 4 as recommended). Item 5 is ruled too (user, 2026-12-13: "0 is right"); whether a feeder should count the same way was not asked and is unchanged.

1. **`!p name` in a mini's thread asks which was meant** (user, 2026-12-13): "Did you mean a new mini here or a puzzle in the group?", with one button for each and Cancel. The mini's pinned info says so. (Task 4.)
2. **`!remove_minimeta` stays as a second name for `!delete_minis`; `!make_minimeta` stays as a command that changes nothing and replies** "You don't need this any more: `!add_mini name` works in any puzzle's channel." Both go at stage 3. An unknown command gets no reply at all, which is why they are not simply removed. (Task 2.)
3. **`is_minimeta` means "has minis", nothing else.** A puzzle still carrying `puzzle_type = 'Minimeta'` with no minis shows as an ordinary puzzle: no badge, no nested list. The stored type is left alone until stage 3. (Task 2.)
4. **Clues already assigned in a way that is now refused stay as they are.** Only a new assignment is refused. (Task 1.)
5. **Ruled: pending for a mini counts answers, not puzzles.** An unsolved mini expecting 3 with 1 in counts 1 assigned and 2 pending, so Need is 0 when every mini is known. A feeder keeps today's rule (pending 1 while unsolved with nothing placed here). Without this, the worked-out Expect would show a Need that no new puzzle can fill. (Tasks 5 and 6.)
6. **The hand-set Expect moves with the minis wherever minis join or leave a group**: add, delete, delete all, a mini's own count changing, and a promote or target swap that moves minis between groups. A hidden group never holds a hand-set value. (Task 5.)
7. **`make_minimeta` (service) becomes private `_mark_has_minis`**, since `create_mini` is its only caller and the public action is gone; **`remove_minimeta` (service) becomes `delete_minis`** (ruled 2026-12-12). Each is its own commit.
8. **New route:** `DELETE /api/puzzles/<id>/minis` (delete all), beside the existing `DELETE /api/puzzles/<id>/minis/<mini_id>`. `POST …/make-minimeta` and `POST …/remove-minimeta` are removed.
9. **Permissions unchanged:** "Add mini" is open to any member; "Delete all minis…" and `!delete_minis` are organiser-only, as `!remove_minimeta` and `!delete_mini` are.
10. **Not in 2b** (true before 2a, left): a group keeps its name through a target swap; a target swap that fails half-way; frontend interaction-test setup; widening "Assigned to".

## Global Constraints

- Work in a worktree off local `staging` (`docs/WORKTREES.md`); copy the gitignored `config.json` and `google_secrets.json` from the main checkout. Run tools with the main checkout's interpreter: `/home/russ/projects/puzzbot/.venv/bin/python -m pytest|ruff|basedpyright` (basedpyright needs `--pythonpath /home/russ/projects/puzzbot/.venv/bin/python`).
- Python tests: `timeout 180 /home/russ/projects/puzzbot/.venv/bin/python -m pytest <files> -q > /tmp/test.log 2>&1`, one statement, foreground, read the log. Frontend, from `frontend/`: `timeout 180 npm test -- <file> > /tmp/fe.log 2>&1`; `npm run build` type-checks.
- Before the last commit: the full Python suite (0 skipped; the count only goes up), `ruff check bot tests`, `basedpyright bot/` (0 errors), `npm test` and `npm run build` in `frontend/`.
- No migration. `ops/subpuzzle/check-2a.sh post` (the 078 and 079 checks) returns no rows before and after.
- `parent_puzzle_id` and `puzzle_type` `'Mini'` / `'Minimeta'` are still **written** as today (stage 3 removes them). Nothing new reads either.
- A mini's answers show only in its own target puzzle's roll-up and answers box; a mini's clue counts as its parent's (user, 2026-12-12). Nothing here changes that.
- `puzzle.tags` / `puzzle.tag_edges` never contain a `subpuzzle` tag; a mini is found by `mini_of` / `mini_group_id`. "Is a target puzzle" is read from `tag_group.target_puzzle_id`.
- User-facing words: "mini", "minis", "puzzle with minis". Not "minimeta cluster", not "mini-puzzle". The board badge label `MINIMETA` is unchanged in 2b.
- `bot/core/matching.py` and `frontend/src/lib/matching.ts` change together, with mirrored tests using the same numbers.
- Patch DAOs at the service import site (`bot.core.puzzle_service.PuzzleJsonDb` …), never `bot.store`.
- A pre-existing test that changes is listed in its commit message with what changed and why; no assertion gets weaker.
- Renames are their own commits, apart from behaviour.
- A push is a deploy. Do not push; the user pushes after reading the result.

## Review Focus

1. **A promoted parent's last mini is deleted, or all are.** The puzzle is still a visible group's target: its tab must keep the target layout and the group its other rows. (Task 2 tests 2–3.)
2. **A hand-set Expect when minis move in a block** (promote, target swap, delete all). The margin over the mini total is kept and the value never lands below it. (Task 5 tests 6–8.)
3. **A group with no minis.** Expect, Assigned and Need are exactly as before: empty stays "unknown", not 0. (Task 5 test 1; Task 6 test 1.)
4. **A mini with several answers solved from the parent's channel.** `!solve_mini 2 BETA` on a mini expecting 2 with ALPHA in adds BETA and solves; on a complete mini it replies as `!solve` does there, and never overwrites. (Task 4 tests 2–3.)
5. **A clue with no source, or whose source or target has been deleted.** The new check must pass these through as today, not raise. (Task 1 test 5.)

---

### Task 1: Two evidence refusals

**Files:**
- Create: `bot/core/refusals.py`
- Modify: `bot/core/puzzle_service.py` (`log_clues`, near 5512), `bot/core/canvas.py` (near 62), `bot/web/actions.py` (`update_evidence`; the `_MINI_REFUSALS` dict and `_mini_refusal`), `bot/cogs/puzzles.py` (the `_MINI_REFUSALS` dict), `frontend/src/api.ts` (error sentences), `frontend/src/components/EvidencePanel.tsx` (target picker)
- Test: `tests/test_evidence_target_refusal.py` (new), `tests/test_evidence_web.py`, `frontend/src/components/EvidencePanel.test.tsx` (or the lib the picker's options come from)

**Interfaces:**
- Produces, in `bot/core/refusals.py`:
  - `MINI_REFUSALS: dict[str, str]` — the two existing codes moved unchanged, plus
    `"mini_as_target": "A mini can't be a clue's target. Use the puzzle it belongs to."` and
    `"mini_clue_on_parent": "A mini's clue already counts as its puzzle's own, so it can't be assigned to that puzzle."`
  - `evidence_target_refusal(source: PuzzleData | None, target: PuzzleData | None) -> str | None` — `"mini_as_target"` when `target.mini_of`; else `"mini_clue_on_parent"` when `source.mini_of == target.id`; else `None`. Either argument `None` gives `None`.

- [ ] **Step 1: Failing tests** in `tests/test_evidence_target_refusal.py`: (1) target is a mini → `"mini_as_target"`; (2) source is Mini Two of Parent, target Parent → `"mini_clue_on_parent"`; (3) source Mini Two, target Lone → `None`; (4) source Parent, target Parent → `None` (not a mini's clue; unchanged); (5) `source=None`, and `target=None` → `None`; (6) target is a mini **and** source is its sibling → `"mini_as_target"`.
- [ ] **Step 2:** Run; expect an import error.
- [ ] **Step 3:** Write `bot/core/refusals.py`; point both `_MINI_REFUSALS` uses at `MINI_REFUSALS` and delete the two dicts.
- [ ] **Step 4: Failing web tests** in `tests/test_evidence_web.py`: `PATCH /evidence/<id>` with a mini as `target_puzzle_id` → 409 `{"error": "mini_as_target", "message": …}` and `EvidenceJsonDb.set_target` not called; a mini's clue with its parent as target → 409 `mini_clue_on_parent`, not called; `target_puzzle_id: null` on an item whose stored target is a mini → 200 (clearing is always allowed); a note-only edit on such an item → 200.
- [ ] **Step 5:** Call `evidence_target_refusal` before each of the three `set_target` sites. `update_evidence`: 409 via `_mini_refusal`. `log_clues` and `canvas.py`: raise `RuntimeError(code)` before any write; the caller's existing error path words it with `MINI_REFUSALS` (cog) or `_mini_refusal` (web).
- [ ] **Step 6:** `frontend/src/api.ts`: the two sentences, same text. `EvidencePanel.tsx`: the target list leaves out the source's own parent when the source is a mini (minis are already not offered). Vitest: a clue whose source is a mini of Parent does not list Parent; a clue from Parent's sibling Other still lists Parent.
- [ ] **Step 7:** Run the three files and `npm run build`; all pass. Mutate: return `None` for case 2, see test 2 go red, restore.
- [ ] **Step 8:** Commit `feat(evidence): a mini is refused as a clue's target, and a mini's clue on its own puzzle`.

### Task 2: `!delete_minis`; "make minimeta" goes

**Files:**
- Modify: `bot/core/puzzle_service.py` (`make_minimeta`, `remove_minimeta`, `create_mini`, `delete_puzzle`), `bot/cogs/puzzles.py` (`make_minimeta`, `remove_minimeta`, `add_mini` docstring, the `is_minimeta` hint at line 133), `bot/web/actions.py` (the two routes), `bot/web/data.py` (`derive_is_minimeta`), `bot/core/sheet_tables.py` (comment naming the old method)
- Test: `tests/test_minimeta_service.py`, `tests/test_minimeta_commands.py`, `tests/test_remove_minimeta_web.py` → `tests/test_delete_minis_web.py`, `tests/test_is_minimeta.py`, `tests/test_minimeta_parent_deletion.py`

**Interfaces:**
- Produces:
  - `PuzzleService.delete_minis(guild, hunt, puzzle) -> int` (`@pushes_board()`): deletes every mini, returns how many. `RuntimeError("no_minis")` when it has none. Leaves the puzzle exactly as deleting its last mini one at a time would.
  - `PuzzleService._mark_has_minis(puzzle) -> None`: sets `puzzle_type = "Minimeta"` and commits; no board push of its own.
  - `DELETE /api/puzzles/<int:puzzle_id>/minis` → `{"ok": true, "deleted": n}` (+ `sheet_warning`); 400 `{"error": "no_minis"}`; organiser tier.
  - Bang: `!delete_minis` with alias `remove_minimeta`; `!make_minimeta` replies only.

- [ ] **Step 1: Rename commits, no behaviour change.** `remove_minimeta` → `delete_minis` (service method and every caller and mock; the bang command and route keep their names for now); `make_minimeta` (service) → `_mark_has_minis`. Count the call sites first with `grep -rn` and put the counts in the commit messages. Suite green after each.
- [ ] **Step 2: Failing service tests:**
  1. unpromoted Parent with three minis → all three deleted, the hidden group gone, `_demote_tab_if_promoted` awaited once, returns 3;
  2. Parent is the target of visible group G with two minis and feeder Y → both minis deleted, G still exists with Y tagged `feeds`, `_demote_tab_if_promoted` **not** awaited, `refresh_target` awaited for G;
  3. the same state after `delete_mini` on each of the two minis in turn ends identical to test 2 (same group rows, same tags, tab not demoted);
  4. a puzzle with no minis and `puzzle_type == "Minimeta"` → `RuntimeError("no_minis")`, nothing written;
  5. one mini's delete raising is logged and the other two still go (kept from today's test, re-pointed).
- [ ] **Step 3:** Implement. The guard is "has minis" only. Demote the tab only when no visible group targets the puzzle; otherwise refresh that group's roll-up once, after the loop.
- [ ] **Step 4: `!delete_puzzle` in a mini's thread.** Failing test: `delete_puzzle(guild, hunt, mini)` re-renders the parent's roll-up (the same call `delete_mini` makes) exactly once, and `delete_minis` deleting three minis renders once in total, not four times. Implement by moving the parent refresh to one place both paths reach; keep `delete_mini`'s return value.
- [ ] **Step 5: `derive_is_minimeta`.** Failing test in `tests/test_is_minimeta.py`: a puzzle with `puzzle_type == "Minimeta"` and no `mini_puzzles` → `is_minimeta` False; with one mini → True. State in the commit message that the old "type marker alone" case changed, and why (call 3). Do the same for `PuzzleData.is_minimeta` hydration if it reads the type.
- [ ] **Step 6: Commands.** Failing tests: `!delete_minis` asks to confirm with "Delete all 3 minis of **Parent** (threads and sheet tabs)? This can't be undone."; replies ":white_check_mark: Deleted 3 minis of **Parent**."; `no_minis` → ":x: This puzzle has no minis."; `!remove_minimeta` runs the same command; `!make_minimeta` writes nothing and replies with the sentence in call 2. `!add_mini`'s help reads "Run in any puzzle's channel." Line 133's hint reads "It's worked out from the puzzle's minis."
- [ ] **Step 7: Routes.** Add `DELETE …/minis` (same shape as `remove_minimeta_puzzle`: organiser, puzzle lock, `SheetRefreshError` first, audit `delete_minis`, `web_refresh_info`); delete both old routes and their tests' old paths. Web tests: 200 with `deleted`; 400 `no_minis`; 403 for a non-organiser; the old two paths 404/405.
- [ ] **Step 8:** Run the five test files; pass. Commit per step group: `feat: !delete_minis deletes a puzzle's minis; make minimeta is no longer a step`.

### Task 3: A puzzle with minis can be promoted either way; a mini never

**Files:**
- Modify: `bot/core/puzzle_service.py` (`make_group_target` guards near 2404–2407, `convert_to_type`), `bot/cogs/puzzles.py` (wording near 3336), `frontend/src/lib/makeTarget.ts` (`canMakeTarget`), `frontend/src/components/DragBoard.tsx` (card menu), `frontend/src/api.ts` (`is_minimeta` sentence)
- Test: `tests/test_minis_follow_parent_live_db.py`, the existing make-target and convert tests, `frontend/src/lib/makeTarget.test.ts`

**Interfaces:**
- Consumes: `_rehome_minis(hunt, parent, minis=None)` (2a).
- Produces: `make_group_target` no longer raises `is_minimeta`; `convert_to_type` raises `RuntimeError("is_mini")` for a mini before any write.

- [ ] **Step 1: Failing tests:** (1) spec example D: round R with no target, Parent in R with three minis; `make_group_target(R, Parent, new_type="Metapuzzle")` → the three minis hold a `subpuzzle` tag into R, Parent's hidden group is gone, R's roll-up refresh is awaited; (2) `convert_to_type(mini, "Metapuzzle")` → `RuntimeError("is_mini")`, no group created; (3) `make_group_target` on a mini still raises `is_mini`.
- [ ] **Step 2:** Implement: drop the `is_minimeta` refusal and call `_rehome_minis` where the puzzle becomes the group's target (read its minis before the target is set, as `_rehome_minis` documents); add the `convert_to_type` guard.
- [ ] **Step 3: Frontend.** `canMakeTarget` no longer returns false for `is_minimeta`; test: a puzzle with minis in a group with no target → true; a mini → not offered (it has no card). In `DragBoard.tsx` the "Convert to meta / capstone / runaround" items show for a puzzle with minis (today they sit inside `!puzzle.is_minimeta`). Remove the `is_minimeta` case from `api.ts` once nothing returns it.
- [ ] **Step 4:** Run; pass. Mutate: skip the rehome, see test 1 red, restore. Commit `feat: a puzzle with minis can be made a group's target; its minis follow`.

### Task 4: A mini takes several answers; its pinned info says so

**Files:**
- Modify: `bot/core/puzzle_service.py` (`set_expected_answers` near 3872, `solve_mini_by_number`), `bot/cogs/puzzles.py` (`puzzle`, `solve_mini`, `_solve_commands_field_value`, the welcome embed near 4786), `frontend/src/components/PuzzleDrawer.tsx` and `MiniPuzzlePanel.tsx` (only if a mini hides the answer-count control)
- Test: `tests/test_minimeta_service.py`, `tests/test_minimeta_commands.py`, the pinned-info test file that covers `_solve_commands_field_value`

- [ ] **Step 1: Failing tests:**
  1. `set_expected_answers(mini, 3, confirmed=True)` succeeds and the mini reads `expected_answers == 3` (replaces the "Mini puzzles have one answer" test; say so in the commit message);
  2. mini expecting 2 with ALPHA in: `solve_mini_by_number(parent, n, "BETA")` → answers `[ALPHA, BETA]`, solved;
  3. mini expecting 1, solved as ALPHA: `!solve_mini n BETA` gives the same reply and end state as `!solve BETA` typed in a solved ordinary puzzle's channel (assert both against the same expected text; ALPHA is still an answer);
  4. a mini's pinned "Solving" field contains `!answers N` and `!ps ANSWER`; its "Commands" field reads `` `!info` re-post this · `!p name` add a mini or a puzzle (it asks which) ``;
  5. an ordinary puzzle's pinned info is byte-for-byte what it is today.
- [ ] **Step 2:** Implement. Remove the refusal and its docstring sentence. `solve_mini_by_number` goes through the same call the `!solve` command makes for a puzzle in that state, not straight to `service.solve`.
- [ ] **Step 2a: `!p name` in a mini's thread asks.** `ChoiceView` in `bot/cogs/ui.py` is the prompt to use. Failing tests in `tests/test_minimeta_commands.py`, for `!p Extra` typed in the thread of Mini Two (a mini of Parent, which is in group Round One):
  1. the bot asks "Did you mean a new mini of **Parent**, or a puzzle in **Round One**?" with buttons "New mini", "Puzzle in the group" and "Cancel", and nothing is created yet;
  2. "New mini" → `service.create_mini` awaited once with Parent and "Extra", `create_puzzle` not awaited, and the reply is `!add_mini`'s;
  3. "Puzzle in the group" → exactly the call and reply `!p Extra` gives today from that thread, `create_mini` not awaited;
  4. Cancel or a timeout → nothing created, reply ":x: Cancelled.";
  5. only the person who typed the command can press a button;
  6. `!p Extra` in Parent's own channel, and in an ordinary puzzle's channel, does not ask (unchanged);
  7. `!p A; B` (or however several names are given today) in a mini's thread asks once and applies the choice to every name.
  Implement in the `puzzle` command, before anything is created; the mini branch goes through the same code `!add_mini` runs, with the parent's lock.
- [ ] **Step 3:** In the dashboard, open a mini's drawer in the mocked dashboard: if the expected-answers control or "add another answer" is hidden for a mini, show it as for any puzzle and add a vitest for it; if it already shows, record that in the commit message and change nothing.
- [ ] **Step 4:** Run; pass. Commit `feat: a mini takes several answers`.

### Task 5: Expect, Assigned and Need count minis (Python)

**Files:**
- Modify: `bot/core/matching.py` (`group_count`, new `effective_expected`, `mini_total`), `bot/core/puzzle_service.py` (`set_expected_feeding_answers`, `create_mini`, `delete_puzzle`/`delete_mini`, `delete_minis`, `set_expected_answers`, `_rehome_minis`), `bot/cogs/puzzles.py` (`!feeders` near 5456), `bot/web/actions.py` (`set_expected_feeding_answers` route), `bot/core/refusals.py`
- Test: `tests/test_matching.py`, `tests/test_expected_feeding_answers_service.py` (new), `tests/test_minimeta_service.py`

**Interfaces:**
- Produces, in `bot/core/matching.py`:
  - `mini_total(group, puzzles) -> int`: the sum of `expected_answers or 1` over puzzles with `mini_group_id == group.id`.
  - `effective_expected(group, puzzles) -> tuple[int | None, bool]`: the stored value and its flag when set; else `(None, True)` when the group has no minis; else `mini_total` plus `expected_answers or 1` of every puzzle tagged `feeds` onto the group, flagged a guess when any counted puzzle's own count is a guess.
  - `group_count` uses it for `expected` / `confirmed`, and counts minis: every answer of a mini of this group is assigned; an unsolved mini adds `max((expected_answers or 1) - len(answers), 0)` pending.
- Produces, in the service: `set_expected_feeding_answers` raises `ValueError("below_minis")` when `count` is not `None` and below `mini_total`; private `_shift_hand_set_expected(group, delta: int) -> None` (no-op when the stored value is `None` or the group's type is `Minimeta`).
- `MINI_REFUSALS["below_minis"] = "It can't be set below the {n} answers its minis give."` (format with `mini_total`).

- [ ] **Step 1: Failing tests** in `tests/test_matching.py`, using the spec's numbers:
  1. a group with no minis, nothing stored → `expected is None`, `need is None`; counts as today;
  2. example C: X promoted, five minis each expecting 1, three solved, feeder Y placed → assigned 4, pending 2, expected 6, need 0;
  3. five minis, one expecting 2, none solved, no feeder → expected 6;
  4. one mini's count a guess → `confirmed` False; all confirmed → True;
  5. stored 8, confirmed → expected 8 whatever the minis are;
  6. a mini expecting 3 with 1 answer, unsolved → assigned 1, pending 2;
  7. a mini of another group is not counted here (two groups, each with minis).
- [ ] **Step 2:** Implement in `matching.py`. Run; pass. Mutate: drop the pending term for minis, see test 2 red, restore.
- [ ] **Step 3: Failing service tests** (spec: floor 6, set 8, a sixth mini makes 9):
  1. floor 6: set 5 → `ValueError("below_minis")`, nothing stored; set 8 → stored 8; set `None` → stored `None`;
  2. at 8, `create_mini` (expecting 1) → 9;
  3. at 9, deleting that mini → 8;
  4. at 8, `set_expected_answers(mini, 3)` on a mini expecting 1 → 10; back to 1 → 8;
  5. nothing stored: `create_mini` leaves it `None`;
  6. at 8 (margin 2 over six), `delete_minis` → 2;
  7. example D with R hand-set to 4 before Parent (three minis) becomes its target → 7;
  8. example E: G at 8 with X's six-answer minis; swap the target to Z keeping X → G reads 2, X's new hidden group stores `None`.
- [ ] **Step 4:** Implement `_shift_hand_set_expected` and call it at each of the five places, after the tag or count write has committed.
- [ ] **Step 5: Edges.** `!feeders 5` below the floor replies ":x: " + the sentence; `!feeders clear` on a group with minis replies with the worked-out number; the web route returns 409 `below_minis` with the message. Tests for each.
- [ ] **Step 6:** Run `tests/test_matching*.py`, the new file, `tests/test_minimeta_service.py`; pass. Commit `feat(matching): Expect, Assigned and Need count a puzzle's minis`.

### Task 6: The same counts on the dashboard, and the badge

**Files:**
- Modify: `frontend/src/lib/matching.ts` (`groupCount`, new `effectiveExpected`, `miniTotal`), `frontend/src/lib/matchingFixture.ts`, `frontend/src/components/MiniCountBadge.tsx`, `frontend/src/components/BoardGroup.tsx` and `PuzzleTable.tsx` (pass the badge what it needs), the Expect editor in `MatchingPanel.tsx`
- Test: `frontend/src/lib/matching.test.ts`, `frontend/src/components/MiniCountBadge.test.tsx` (new)

**Interfaces:**
- Produces: `miniTotal(g: BoardGroup, puzzles: Puzzle[]): number` and `effectiveExpected(g, puzzles): { expected: number | null; confirmed: boolean }`, reading the minis from `mini_puzzles` of the puzzle whose id is `g.target_puzzle_id`; `memberBadge(parent: Puzzle, group: BoardGroup | null, puzzles: Puzzle[]): { solved: number; total: number }`.
- The payload is unchanged: `expected_feeding_answers` stays the stored value, `null` meaning "not set by hand".

- [ ] **Step 1: Failing tests** mirroring Task 5 Step 1, cases 1–7, with the same numbers.
- [ ] **Step 2:** Implement; pass.
- [ ] **Step 3: Badge.** Failing tests: unpromoted parent, five minis, three solved → `3/5`, tip "3/5 minis solved"; example C (promoted, feeder Y solved) → `4/6`, tip "4/6 solved (minis and feeders)"; a puzzle with no minis → no badge.
- [ ] **Step 4: Expect editor.** With nothing stored on a group with minis it shows the worked-out number (with "?" when a guess); entering a number below `miniTotal` is refused in place with the server's sentence; clearing returns to the worked-out number. Vitest on the lib function the editor calls for its minimum and its display value.
- [ ] **Step 5:** `npm test` and `npm run build`; pass. Commit `feat(dashboard): counts and the badge include minis`.

### Task 7: The drawer's Minis row; the Arrange menu loses two items

**Files:**
- Modify: `frontend/src/components/PuzzleDrawer.tsx`, `frontend/src/components/DragBoard.tsx` (remove "Make minimeta", "Remove minimeta status…", their modal, handlers and props), `frontend/src/api.ts` (remove `useMakeMinimeta`, `useRemoveMinimeta`; add `useDeleteMinis`)
- Test: `frontend/src/components/PuzzleDrawer.test.tsx` (the lib functions behind the row if the drawer has no component test)

**Interfaces:**
- Consumes: `DELETE /api/puzzles/<id>/minis` (Task 2), `useCreateMini`, `TypedConfirmModal`, `trackInToast`.
- Produces: `useDeleteMinis(uid)`.

- [ ] **Step 1: Mock-up first, nothing committed.** In the mocked dashboard build the drawer's "Minis" row for a puzzle that is not a mini: "2 of 5 solved" (or "No minis"), then **Add mini** and, only when it has minis and the viewer is an organiser, **Delete all minis…**. Serve before and after on the LAN (`0.0.0.0`, report the `hostname -I` URL) and **stop for the user's yes**. The user is on stetson: no Alt+click.
- [ ] **Step 2: Failing tests:** the row is absent in a mini's drawer; "Delete all minis…" is absent with no minis and for a non-organiser; "Add mini" is present for any member on any non-mini puzzle; confirming needs the puzzle's name typed, as "Delete puzzle…" does.
- [ ] **Step 3:** Implement as approved. "Add mini" uses the same name prompt as the nested list's "Add Mini" (which stays). "Delete all minis…" closes on confirm and reports through a toast: pending "Deleting the minis of "Parent"…", done "Deleted 5 minis of "Parent".", failed "Couldn't delete the minis of "Parent": <reason>". Add the `no_minis` and `below_minis` sentences to `api.ts`.
- [ ] **Step 4:** Remove the two Arrange menu items and everything only they used. `grep -rn -i "minimeta" frontend/src` afterwards shows only `is_minimeta`, the `MINIMETA` badge, and comments.
- [ ] **Step 5:** `npm test`, `npm run build`; pass. Commit `feat(dashboard): add and delete minis from the puzzle drawer`.

### Task 8: Guide, command docs, the hand-test script, gates

**Files:**
- Modify: `docs/user-guide.md` ("Minimetas" at 921, and 363, 468, 1194–1199), `frontend/build-guide.mjs` (`RENAMED_IDS`), `docs/commands.md` (38, 219–232), `docs/dashboard.md` (10), `README.md` (50), `docs/PLANS.md`, the spec's "Commands and screens" table (mark as built), `ops/guide-screenshots` (the minimeta screenshot)

- [ ] **Step 1:** Rewrite the guide section dashboard-first: a puzzle gets minis from its drawer (**Add mini**) or the nested list; several answers per mini; the badge; **Delete all minis…**; then Discord (`!add_mini`, `!solve_mini`, `!list_minis`, `!delete_mini`, `!delete_minis`). Add the renamed heading and command ids to `RENAMED_IDS`. Build-check the guide from the worktree and regenerate the screenshot.
- [ ] **Step 2:** `docs/commands.md`: remove `!make_minimeta` from the Create row and the table; `!remove_minimeta` becomes `!delete_minis` (alias noted until stage 3). `README.md` and `docs/dashboard.md` to match.
- [ ] **Step 3: The hand-test script** in `docs/PLANS.md`, headed "Stage 2b: to check on test", in the form used for 2a: exact setup (a new tabs hunt; Parent with five minis one expecting two; Lone; promote Parent; feeder Y), numbered checks each saying what to do and what is seen, the checks resting on live Sheets or Discord first (delete all on a promoted parent keeps the table; several answers from `!solve_mini`; the Expect numbers 6, 7, 8, 9 from the spec; both evidence refusals from the Evidence panel; `!remove_minimeta` and `!make_minimeta` replies). Say at its top that the setup has not been run.
- [ ] **Step 4:** In `docs/PLANS.md` strike the "seen and left" items this plan closed (`!delete_puzzle` in a mini's thread; `!remove_minimeta` on a promoted parent; the duplicated refusal sentences; "Convert to meta" not offered; `convert_to_type` with no refusal for a mini) and keep the rest.
- [ ] **Step 5: Gates.** Full Python suite, `ruff check bot tests`, `basedpyright bot/`, `npm test`, `npm run build`, `ops/subpuzzle/check-2a.sh post` on the local database. Record the numbers in the last commit message. Do not push.
