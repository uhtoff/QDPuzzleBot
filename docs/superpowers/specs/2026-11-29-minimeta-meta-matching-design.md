# Meta matching inside a minimeta (given feeders) — design

> **Superseded 2026-12-17** by `2026-12-17-given-answers-design.md` (a mini is now a puzzle with a
> `subpuzzle` tag; `parent_puzzle_id` is gone). Kept as the record of the 2026-11-29 decisions.

Date: 2026-11-29. Status: draft for approval. Builds on
`2026-11-25-multiple-answers-design.md` (stages 1–4, on staging). Supersedes the parked
`meta-matching` branch's feeder-pool design (`2026-08-12-feeder-pool-design.md`: claims,
confirmation, matrix tabs), which is not being resumed.

## Why

Stages 1–4 made answers first-class rows, placed per answer, counted per meta, and gave the
hunt a Meta Matching tab. That machinery is most of what a **meta matching puzzle** needs,
but such puzzles can't use it yet.

Worked example: *Pure Meta Soup* (QD Puzzle Potluck 2nd ed.). One puzzle hands solvers 45
**given feeders** (ADULTERATING, ARIEL, BAKER, …) and five soups (Split Pea, Oxtail,
Campbell's, Mock Turtle, Primordial), each a small meta with its own mechanism; the soups'
answers feed **Bird's Nest Soup**, the final answer (5 5). No feeder needs solving; the whole
work is deciding which feeder belongs to which soup.

What's missing today:

1. **Given feeders have nowhere to live.** Every answer belongs to a puzzle someone solved.
   Entering 45 given answers would mean 45 fake puzzles (45 channels).
2. **Scope.** The soups are internal to one puzzle. The Meta Matching tab is hunt-wide and
   would mix them with the hunt's real metas.
3. **Bulk entry.** 45 answers need to go in as one paste.

The puzzle is modelled as a **minimeta** (`!make_minimeta`) whose **minis** are the soups
(`!add_mini`: each a thread + sheet tab). The minimeta's existing contribution table over the
minis' answers already covers Bird's Nest. This design adds the given feeders and matching
them onto the minis.

## Goals

- Store given feeders on a minimeta and assign them to its minis using the **stage 4
  mechanisms**: answer rows, placements, expected count, Assigned / Expected / Still needed,
  No meta, notes per row, the same sheet table shapes, the same dashboard chips.
- Bulk-add from a pasted list.
- A matching view scoped to the one minimeta, on **the minimeta's own sheet tab** (user
  decision), and on the dashboard.
- Discord / dashboard parity for every action.

## Non-goals

- Pencilled / tentative / overlapping-claim placements. **Placements are just placements**
  (user decision): cheap to make and move; the counts show the state.
- Announcements when a given feeder is placed (45 moves would be noise).
- Given feeders on anything other than a minimeta (e.g. a round with real puzzles).
- Any change to how a minimeta's own answer, its minis' answers, or its contribution table work.
- Resuming the feeder-pool branch's claims, confirm-on-solve or tick-box matrix.

## Anti-goals

- **A given feeder counting as its minimeta's answer.** The minimeta's solved state, "k of n",
  `puzzles.solution`, announcements and sheet header must be exactly what they'd be with no
  given feeders. Breaking this un-solves or falsely solves puzzles.
- Soups leaking into the hunt: as board columns, in the hunt-wide Meta Matching tab, or in its
  row-1 totals.
- Any change to the common, non-minimeta case.

## Approaches considered

- **A. Reuse the stage 4 mechanisms (chosen, user decision).** Given feeders are answer rows on
  the minimeta, marked given; each mini gets a placement-target group; the matching code runs
  scoped to one minimeta. Cost: answer readers must keep given rows out of the minimeta's own
  answers — contained by loading them into a separate attribute (below).
- **B. A separate given-feeders store with its own placements.** Nothing existing can regress,
  but it is a second copy of answers + placements + counts + chips + sheet tables. Rejected.
- **C. Promote the soups to real hunt metas** with a hidden carrier puzzle holding the given
  answers. Soups get channels, appear on the board and in the hunt-wide tab, and a fake puzzle
  must be skipped everywhere. Rejected.

## Decisions

### Storing given feeders

- `puzzle_answers` gains **`given`** (bool, default false). A given row belongs to a minimeta
  (`puzzle_id` = the minimeta) and is otherwise an ordinary answer row: text (upper-cased),
  `position` (its own sequence among given rows), `no_meta`, `created_by`, `created_at`.
- **The one rule:** the store loads given rows into a **separate attribute**
  (`PuzzleData.given_answers`), never into `PuzzleData.answers`. Every existing reader of
  `answers` (solved derivation, k-of-n, the derived `puzzles.solution`, announcements, sheet
  header, board chips) therefore never sees them. Raw SQL readers of `puzzle_answers`
  (`bot/store/answer_data.py`, `puzzle_data.py`, `mysqldb.py`, `bot/web/data.py`) filter
  `given = 0` explicitly. The `puzzles.solution` rebuild must ignore given rows. So must every
  placement path keyed on a puzzle's `feeds` tags (e.g. bare `!feeds` placing "all answers",
  migration 070's shape): if the minimeta itself is tagged to a hunt meta, its given rows must
  never be placed there. Tested.
- Only a minimeta may hold given rows. `!remove_minimeta` deletes them (and so their
  placements). Converting a minimeta back is otherwise unchanged.
- **Duplicates ask, never block (user decision, 2026-11-29).** If any pasted item equals
  (case/accent-insensitive, as the puzzle-name rule) an existing given feeder of the same
  minimeta, or another item in the same paste, nothing is written yet: the bot names the
  duplicates and asks "Are you sure?" with the existing `ConfirmView` buttons
  (`bot/cogs/ui.py`) — **[Add all]** **[Add without duplicates]** **[Cancel]**; timeout =
  cancel. The dashboard shows the same choices before submitting. A paste with no duplicates
  adds straight away. Same prompt on `!edit_given` when the new text duplicates another
  feeder.

### Minis as placement targets

- `answer_placements` targets a `tag_group`. Each mini gets **its own group** whose
  `target_puzzle_id` is the mini, created **lazily** the first time something needs it (first
  placement onto it, or `!feeders` in its thread) — *my call*: no backfill, and minis in
  non-matching minimetas never get one. Deleted with the mini: **explicitly** — `tag_group`
  has no FK on `target_puzzle_id`, so `!remove_mini` / `!remove_minimeta` (and web
  equivalents) must delete mini groups themselves; the placements then cascade.
- **A mini group must not make its mini a target.** `_hydrate_is_target`
  (`bot/store/mysqldb.py`) sets `is_target` on any puzzle a `tag_group` targets, and ~90 places
  read that flag (solve path, announcements, sheet geometry, `matching.is_feeder`). Mini groups
  are excluded from that hydration, and a test proves a soup's solve behaves identically with
  and without its group. The existing guard refusing to make a mini a target of a *real* group
  (`puzzle_service.py`) stays; it also means no existing data has a mini as a target, so the
  "target has a `parent_puzzle_id`" derivation is safe.
- A **mini group** is recognised by derivation, not a new column: its target puzzle has a
  `parent_puzzle_id`. Mini groups are:
  - never board columns, never in board groupings/tags UI;
  - excluded from the hunt-wide Meta Matching tab (`matching.listed_metas`) and its totals;
  - excluded from the hunt's group code namespace if codes collide — *builder's call* how mini
    groups are named/coded; placement commands address soups by mini name or number (below).
- Given feeders' **eligible targets** are the minimeta's mini groups, derived from the cluster —
  **not** from `feeds` tags. Placing a given feeder adds **no** tag to anything (*my call*): a
  minimeta "feeding" its own soups would confuse board columns, `meta_kind`, and the
  runaround walk. This is the one place given feeders depart from stage 3's "placing adds a
  feeds tag".
- Expected count per soup reuses `tag_group.expected_feeding_answers` / `_confirmed` on the mini
  group, shown as `N` / `N?`.

### Counting

- Reuse `bot/core/matching.py`'s pure rule, called with a **scoped input**: the minimeta's mini
  groups as the metas and its given rows as the feeder answers. Assigned / Expected / Still
  needed / over and `is_overfill` mean what they mean at hunt level. There are no "pending
  unsolved puzzles" here (given feeders are always answers), so Pending is always 0.
- The TypeScript mirror used by the dashboard gets the same scoped entry point and the same
  worked examples.
- *Builder's call* whether this is new scoped functions in `matching.py` or the existing ones
  fed a synthetic feeder; the counting rule itself must not fork.

### Commands (Discord)

All go through `PuzzleService` seams with `@pushes_board`; all have dashboard equivalents.

- **`!add_given <list>`** in the minimeta's channel: one feeder per line, or comma-separated
  (a line containing commas is split on them — *builder's call* on exact parsing; `/` is never a
  separator, per one-entry-one-answer). Reply: "Added 45 given feeders (2 skipped as
  duplicates: …)". Refused outside a minimeta.
- **`!edit_given`** / **`!remove_given`**: one item, matched as `!remove_answer` matches (text
  first, then position; ambiguous text asks for the position).
- **`!given`**: list them (paged), with where each is placed.
- **Placing:** the stage 3 forms, run in the minimeta's channel, take a soup (mini name, or its
  mini number) instead of a meta code, and match the answer against the given feeders:
  `!feeds SOUP FEEDER`, `!feeds_only SOUP FEEDER`, `!remove_from SOUP FEEDER`,
  `!feeds_nothing FEEDER` / `!feeds_something FEEDER`. Bare (no-feeder) forms are not offered
  for soups. *Builder's call* whether these are the existing commands extended or `!place` /
  `!unplace` style aliases — the user-facing forms above are the requirement; exact syntax for
  telling a soup from a meta code is the builder's to settle and document.
- **`!feeders N` / `N?` / `clear`** run in a **mini's thread** sets that soup's expected count
  (lazily creating its group); bare `!feeders` reports it.
- No announcement in a soup's thread on placement.

### The matching view on the minimeta's tab (user decision: same tab)

- The minimeta's existing sheet tab gains the stage 4 two-table layout, scoped to this minimeta:
  - **Soups** table (as Metas): Soup (linked to the mini's tab), Answer (the mini's answer once
    solved), Assigned, Expected (`N?`), Still needed (formula). Notes user-owned. One row per
    mini, solved ones stay.
  - **Feeders** table: Feeder, Length, Assigned to (soup names, linked), No meta. Notes
    user-owned. Keyed per given answer id, never pruned on assignment; assigned rows hidden by
    the default filter set once at creation.
  - Row-1-style totals (still needed / unassigned) as sheet formulas, written once.
- Same reconciler and renderer as the hunt tab, parameterised by scope and table placement — not
  a copy. Native Tables; solver note columns kept inside the Table; row operations span the full
  Table width; notes stay with their row for its whole life.
- **Placement on the tab:** must not collide with the existing contribution table or with
  solver content as either grows. The feeder-pool investigation established that two bot Tables
  can share a tab in separate column bands (`reconcile_table` reads its key column from the
  table's own range). *Builder's call* between a column band to the right of the contribution
  table and stacking below it with row insertion; either way the stored table ids live on the
  minimeta (new nullable columns on `puzzles`, or a small side table — *builder's call*).
- Created on first given-feeder add; `!rebuild_matching` run in the minimeta's channel rebuilds
  this view (in a non-minimeta channel it keeps rebuilding the hunt tab).
- Refreshed after every given-feeder / placement / expected-count / mini-solve write, batched as
  stage 4 does (one SA, Sheets quota).

### Dashboard

- The minimeta's puzzle view gets a **Matching panel scoped to it**, mirroring the stage 4
  Matching panel: soups with counts and inline expected edit; given feeders as chips with a
  "show assigned" toggle. Dragging (or tap-then-tap) a chip onto a soup places it; onto
  Unassigned unplaces it; No-meta toggle per chip. Over-fill prompt as at hunt level.
- A bulk "Add given feeders" box (paste), plus edit/remove per chip.
- Optimistic: actions show instantly, work in the background (project preference).
- Where the panel opens from (puzzle card menu, minimeta view) is the builder's call.

### Build order (each a reviewable stage)

1. Migration (`puzzle_answers.given`, minimeta view table ids) + store split
   (`given_answers` vs `answers`, raw-SQL filters) + the seam to add/edit/remove given rows.
   Tests proving a minimeta with given rows has the same solved/k-of-n/solution as without.
2. Mini groups (lazy creation, derivation, exclusion from board / hunt tab / totals), given
   placement + expected count via the service, scoped counting (Python + TS), Discord commands.
3. Sheet view on the minimeta's tab.
4. Dashboard scoped Matching panel + bulk add.

## Constraints

- Both entrypoints (Discord, web) through the shared `PuzzleService` seams; every mutation
  pushes to the dashboard.
- Migrations run on MariaDB 10.11 and MySQL 8.0; pre-flight defaulted columns in every
  environment before pushing; check the next free migration number against other worktrees
  (next on staging at time of writing: 072).
- CI gates on basedpyright `bot/` as well as pytest/ruff.
- Sheets quota: per-feeder rows must not multiply API calls per write; batch as stage 4.
- `answers` vs `given_answers` must not be conflated anywhere — this is the regression risk to
  test hardest (mutation-test the filter).

## Left to the builder

Everything marked *builder's call*; exact column names and indexes; command help text and
aliases; how soups are addressed in commands vs meta codes (documented in the command
reference); API payload shape (a `given_answers` array alongside `answers` is the expected
direction).
