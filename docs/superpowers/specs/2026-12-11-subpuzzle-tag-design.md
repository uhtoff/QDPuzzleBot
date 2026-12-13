# A mini is a puzzle with a `subpuzzle` tag — design

Date: 2026-12-11. Status: design approved by the user 2026-12-11. Nothing here is built.
Stage 1 is live (2026-12-12). Stage 2 is two pushes, 2a and 2b: see "Stage 2 rulings".
Stage 1 as built differs in two places: a hidden group's `category_id` is NULL, and promote / convert-back / target-swap of a puzzle with minis are handled in stage 1 (plan Task 6).

Source: `docs/PLANS.md`, "Puzzle kinds", section "2–4, 6" and "Open for the design pass".
Where this document and that section disagree, this document is later and wins; the
PLANS section gets a "superseded by" line for each ruling changed here (listed under
"What this supersedes").

Words: users say **mini** and **minimeta**; those words stay on every screen and command.
In the model a mini is a puzzle with a `subpuzzle` tag, and its **parent** is the target
puzzle of the group that tag points into.

## How this works in real life

Confirmed by the user in this design conversation or in the PLANS rulings of 2026-12-10/11.

- One team works a hunt on one Discord server with the dashboard open in several tabs.
  Minis are made by whoever opens the puzzle and finds it has parts, in the middle of
  solving, from Discord or the dashboard.
- A puzzle with minis is, to a solver, **a normal puzzle that happens to have parts**. It
  is not a meta and is not treated as a group anywhere a user can see.
- A puzzle becomes a parent by getting its first mini. Nobody declares it a minimeta
  first. It stops being one when its last mini goes.
- Other puzzles can feed a puzzle that has minis only after someone **promotes** it, the
  same way any puzzle is promoted.
- Minis made on the wrong puzzle happen; removing them all at once is wanted.
- Cost of mistakes: a wrong tag or a deleted mini is put right by hand in a minute. Losing
  the record of which puzzle a mini belongs to across existing hunts would not be
  recoverable by hand, so the conversion of existing hunts is checked before anything
  depends on it.
- Mystery Hunt is in January 2027. This is on the test site and live before then.

## Intent

Stop special-casing minis. Today a mini is a second kind of puzzle: a `parent_puzzle_id`
column read in about 115 places in `bot/` (56 in `bot/core/puzzle_service.py`), `'Mini'` /
`'Minimeta'` values in `puzzles.puzzle_type`, and a second, puzzle-keyed roll-up path
(`refresh_minimeta`, `_find_or_create_rollup_for_puzzle`, `render_minimeta_contribution`).
After this work a mini is an ordinary puzzle whose one `subpuzzle` tag is the whole record
of the relationship, and every mini rule follows from that tag.

## Goals

- A new tag type `subpuzzle` in `tags.edge_type`, beside `feeds` / `informs` / `none` / `target`.
- A new stored group type `Minimeta` in `tag_group.type`: the hidden group a puzzle gets
  with its first mini.
- Every existing hunt converted, finished ones included.
- `parent_puzzle_id`, the `'Mini'` / `'Minimeta'` puzzle types and the puzzle-keyed
  roll-up removed.
- `!make_minimeta` and its dashboard action removed; `!add_mini` works on any eligible puzzle.
- Bulk delete of a puzzle's minis kept, renamed.
- A puzzle with minis can be promoted to a metapuzzle, capstone or runaround.

## Non-goals

- A mini's thread as its own chat in the extension. That is the next piece, designed
  later (user, 2026-12-11), with its own store release. This work keeps today's behaviour
  (a mini resolves to its parent's chat), read from the tag. A mini stays an ordinary
  puzzle **with a thread**, not a channel: `puzzles.channel_id` holds the thread's id.
- Renaming internal identifiers that say "mini" (`get_minis`, `create_mini`,
  `mini_puzzles`, `MiniPuzzlePanel`, …). "Mini" is still the user's word and still true.
  Any identifier whose name becomes false is raised with the user before it is renamed
  (see "Left to the builder").
- A backfill of spreadsheets. No sheet is touched by a migration.
- Tracing why hunt 187 has minis solved with 2–7 answers while expected reads "1?".
  Still open in PLANS.

## Anti-goals

- A derived copy of the parent stored anywhere once the column is gone. The tag is the
  only record (user, 2026-12-11).
- Any screen or command where an unpromoted puzzle with minis appears as a group, a
  column, a destination or a meta.
- A window in which a mini made on the test or live site has no recorded parent.

## Constraints

- **A push is a deploy**: `deploy.sh` runs `migrate.py` and then restarts, so a migration
  runs while the previous code is still serving. A column can be added before the code
  that uses it, and can be dropped only after code that no longer reads or writes it is live.
- The generic `commit()` in `bot/store/mysqldb.py` writes every dataclass field by name,
  so `PuzzleData.parent_puzzle_id` must be removed from the dataclass before the column
  is dropped.
- Migrations are plain `.sql`, and CI runs MySQL 8.0 while test and live run MariaDB: no
  MariaDB-only syntax.
- Next free migration number is 078. Check for a collision with other worktrees before merging.
- Every bang command has a dashboard equivalent, and solve / unsolve / delete each have
  two entry points (Discord and web) that must go through the shared service seam.
- Dashboard actions show their result at once and do the slow work in the background.
- Points 1 and 5 of "Puzzle kinds" are on staging and not yet tried on the test site.
  Building this starts after their checklists have been run.

## Approaches

1. **Three stages, old and new record side by side for a while. Chosen** (user, 2026-12-11).
   Convert and dual-write; then switch the code to the tag; then remove the column. The
   conversion is checked across every hunt before anything depends on it, and the code
   switch can be backed out with the column intact. Cost: more rounds on the test site.
2. **Two stages**: migration and the whole code switch together, then drop the column.
   One round fewer, but the conversion is first exercised by the code that depends on it,
   and backing out loses the parent of any mini made in between.
3. **Keep the column and fill the tag from it.** Ruled out (user, 2026-12-11): the tag is
   the only record.

## The model

### The tag

- A mini has exactly one tag: `subpuzzle`, into its parent's group. It is created with
  it. It cannot be removed, changed or joined by another tag of any type.
- A mini cannot be a target puzzle, cannot be promoted, and cannot have minis.
- A mini's answers count as placed on its parent's group because of the tag. No
  `answer_placements` rows are stored for them (design call: "nothing to choose", so
  nothing that can drift).
- A mini's answer cannot be marked "feeds nothing"; a mini cannot carry an `informs` tag.
- Same as any puzzle: several answers, partials, expected count, the one solve seam.
- Presentation is unchanged: a thread in the parent's channel, a tab in the parent's file
  (files hunt) or spreadsheet, the "mini" format on the sheet, the numbered nested list
  under the parent on the board, no card in Arrange.

Because existing code acts on `feeds` tags only, these follow with no new rule: matching
and Unassigned never offer a mini's answer; auto-untag never removes the tag; the
runaround walk does not descend into minis (the explicit skip in `_runaround_subtree` goes).

### The `Minimeta` group

- `!add_mini` (or "Add mini" in the drawer) on a puzzle that is not a target puzzle makes
  a group of stored type `Minimeta`, named after the puzzle, with the puzzle as its target
  puzzle. The puzzle keeps every tag it already had. The group has no home: its
  `category_id` is NULL until it is promoted, when it takes the puzzle's own channel, as
  for a puzzle converted in place (the column is unique, and allows many NULLs).
- A `Minimeta` group is **hidden as a group**: no column in Arrange, no board section, no
  Discord tag (the puzzle-piece), not listed by any command that lists groups, not a
  destination in Matching, and its code is not accepted by `!feeds` / `!informs` or any
  route that tags a puzzle into a group.
- Its target puzzle shows as today's minimeta: the "MINIMETA" badge, the solved-over-total
  count, the nested list. It is not labelled a meta. `classify_meta` gains the kind from
  the stored type; a `Minimeta` group never has `feeds` or `informs` members, so no other
  branch applies.
- Its target puzzle's sheet tab has the target layout (the roll-up table), as a parent's
  has today. In a tabs hunt it is **not** moved to the front of the spreadsheet; it sorts
  with ordinary puzzles.
- When the last mini is deleted the group is deleted, the puzzle is an ordinary puzzle
  again and its tab goes back to the ordinary layout. That removes the roll-up table and
  anything typed into a notes column of it (accepted by the user).
- Deleting the target puzzle of a `Minimeta` group deletes the puzzle, its minis and the
  group together.

### Promotion

- The existing promote action (`convert_to_type`; Metapuzzle, Capstone or Runaround, all
  three allowed) works on the target puzzle of a `Minimeta` group. No second group is
  made: the group's stored type changes and it becomes visible like any group of that
  type, with its column, section, Discord tag and code. The minis are untouched.
- From promotion on it is labelled as any freshly promoted puzzle is ("meta" for a
  metapuzzle), fed or not. A target puzzle with both `subpuzzle` and `feeds` members is
  labelled just "meta" (user, 2026-12-11).
- Turning a promoted puzzle back into an ordinary puzzle while it has minis untags its
  other members as today and sets the group's type back to `Minimeta`. The group itself
  cannot go while it has `subpuzzle` members.
- A puzzle that is already a target puzzle gets minis straight into its existing group,
  whatever its type. No `Minimeta` group, no second group.
- **Minis follow their parent** (user, 2026-12-11: no extra rules, a puzzle with minis is
  promoted and swapped like any other). The second promote action,
  "make this member the group's target" (`make_group_target`), is allowed for a puzzle
  with minis: its minis are re-tagged into that group and its `Minimeta` group is
  deleted. When a target puzzle with minis stops being its group's target (the target is
  swapped to another puzzle, or the group is converted to one with no target), its minis
  move with it into a new `Minimeta` group and it is an ordinary puzzle with minis again.
  The `target_elsewhere` and `is_minimeta` refusals in `check_group_target` no longer
  apply to a puzzle whose only group is its `Minimeta` group. Where the old target is
  deleted by the swap (`old_target="delete"`), its minis are deleted with it.
- Deleting: `delete_puzzle` refuses every target puzzle today and a target goes through
  the group delete (`delete_round`). After this work: the target puzzle of a `Minimeta`
  group is the one exception `delete_puzzle` allows (it deletes the puzzle, its minis and
  the group). A promoted one is refused by `delete_puzzle` as any target puzzle is, and
  deleting its group deletes its minis with it; other members are relocated as today.

### Examples

- **A.** `!puzzle Parent` in round R, then `!add_mini Child One` in Parent's channel. A
  `Minimeta` group is made with Parent as target; Child One has a `subpuzzle` tag into it;
  Parent stays tagged into R and keeps its card in R's column. Nothing new appears in Arrange.
- **A, refused.** In ordinary puzzle Y's channel, `!feeds <Parent>`: refused, as it is for
  any ordinary puzzle.
- **A, promoted.** Promote Parent to a metapuzzle: an empty column for Parent's group
  appears in Arrange; Y can be dropped on it; Parent is labelled "meta".
- **A, undone.** Delete Child One (Parent not promoted): the group goes, Parent's tab
  returns to the ordinary layout, Parent is an ordinary puzzle.
- **B.** X is already the target puzzle of metapuzzle group G and gets minis: they tag
  into G. Deleting the last of them changes nothing else about X or G.
- **D.** Round R has no target puzzle; Parent is in R with three minis. Make Parent the
  target puzzle of R: the three minis are now tagged into R, Parent's hidden group is gone,
  R's roll-up on Parent's tab lists them.
- **E.** X is the target puzzle of G and has minis. Swap G's target to Z, keeping X: X's
  minis leave G for a new hidden group with X as its target, and X is an ordinary puzzle
  with minis.
- **C.** X (promoted) has five minis, three solved, and ordinary puzzle Y tagged `feeds`
  into X's group with its answer placed. The matching table shows one row (Y's). X reads
  Assigned 4. X's roll-up table shows four answers and two pending minis. The badge reads
  4/6. Y keeps its channel, Arrange card and matching row and can be moved; the minis cannot.

### Counts

- **Badge.** Solved members over all members tagged onto the target puzzle, `subpuzzle`
  and `feeds` alike: 4/6 in example C; 3/5 with minis only, as today.
- **Assigned / Need.** Count answers, and a mini's answers count because of its tag.
- **Expect.** Counts answers. For a target puzzle with minis the default is the total of
  its minis' expected answers plus those of every other puzzle tagged `feeds` onto it,
  and follows as they change. It can be set by hand above the mini total and never below
  it. A hand-set value keeps its margin over the mini total as minis are added, removed
  or change their own expected count. Five minis, one expecting two answers: floor 6;
  with Y tagged on, default 7; set to 8, accepted; set to 5, refused; at 8, a sixth mini
  expecting one answer makes it 9.
  Design call: `tag_group.expected_feeding_answers` keeps its meaning (a total) and the
  service adjusts a hand-set value when a mini is added, removed or changes its expected
  count. No new column. An empty value means "not set by hand": for a target puzzle with
  minis that shows the computed default, where today an empty value shows as unknown with
  a blank Need. So a metapuzzle with unknown Expect starts showing a number when it gets
  its first mini and goes back to unknown when the last goes; clearing a hand-set value
  returns it to the default. The default is marked a guess ("?") when any member's own
  count is a guess. Expect, Assigned and Need are not shown for an unpromoted parent (its
  group is hidden); it shows the badge only.
- **A mini's own expected count.** `set_expected_answers` refuses a mini today ("Mini
  puzzles have one answer"). That refusal goes in stage 2: a mini takes several answers
  like any puzzle. `!solve_mini N ANSWER` on a mini that already has an answer does what
  `!solve ANSWER` does in an ordinary puzzle's channel in the same state.
- Accepted as they are (user, 2026-12-11): the badge counts puzzles while Assigned / Need
  count answers.

### The roll-up

- The roll-up on a parent's tab is the main roll-up (`refresh_target` /
  `_render_rollup` / `render_contribution`), keyed by group. Its membership gains
  `subpuzzle` members. The puzzle-keyed path is deleted.
- `contribution_rows` gets a `subpuzzle` branch: a mini has no placements, so every one
  of its answers is shown (the `feeds` branch shows only answers placed on the group).
- Rows for minis and for `feeds` members share the one table. The existing Type column
  tells them apart ("Subpuzzle" / "Feeder"); no new column.
- Both paths already write the same named table (`contribution_table_name(page_id)`), so
  existing tabs are picked up on the next refresh. Today's mini rows are keyed
  `feeds:<puzzle id>`; the main path keys a row with answers `feeds:<puzzle id>:a<answer id>`.
  The first refresh must update existing rows in place and keep any solver-added columns,
  not append duplicates.
- The pending-row rule applies to a mini as to any member: unsolved with no answer here
  shows a blank row, named "(? of n)" when it expects several.

## Commands and screens

| Today | After |
|---|---|
| `!make_minimeta`, "Make minimeta" in the Arrange card menu, `POST …/make-minimeta` | removed |
| `!add_mini`, refused unless the puzzle is a minimeta | works on any puzzle that is not itself a mini |
| "Add Mini" at the foot of the nested list | stays |
| (none) | "Add mini" in the puzzle drawer, on any puzzle that is not a mini, same permission as "Add Mini" |
| `!remove_minimeta`, "Remove minimeta status…" in the Arrange card menu | `!delete_minis`; "Delete all minis…" in the drawer beside "Add mini", shown only when the puzzle has minis, with the type-the-name confirmation "Delete puzzle…" uses |
| `!solve_mini`, `!delete_mini`, `!list_minis`, mini numbers | unchanged |
| Promote refused for a minimeta | allowed, by either promote action |
| Drawer for a mini hides the Type row | Type row shown again once the `'Mini'` puzzle type is gone |

*Built in stage 2b (2026-12-13, branch `subpuzzle-stage-2b`), with these differences: `!remove_minimeta` is kept as an alias of `!delete_minis`, and `!make_minimeta` as a command that only replies it is not needed, both until stage 3; the route is `DELETE /api/puzzles/<id>/minis`; the board badge label and the drawer's Type row still read Minimeta until stage 3. See `docs/PLANS.md`, "Stage 2b: built".*

- "Delete all minis…" leaves the parent exactly as deleting the last mini would.
- The drawer's "Minis" row (suggested: a count such as "2 of 5 solved", then the
  buttons) is settled from a before/after mock-up on the LAN before it is committed.
- The user guide is updated for every command and screen in this table
  (`RENAMED_IDS` for the renamed command).

## Stages

Each stage is one push to staging, tried on the test site, then to live, before the next.

### Stage 1 — convert, and write both records

Migration 078:

- For every puzzle that has minis (`parent_puzzle_id` pointing at it): a `tag_group` row
  of type `Minimeta`, named after it, in its hunt, with it as `target_puzzle_id`; a
  `target` tag for it; a `subpuzzle` tag for each mini. A parent that is already some
  group's target keeps that group and takes the minis' tags there instead.
- Pre-flight, run on test and on live before the push: a mini that has minis, and a mini
  that already has any tag, are each expected to return no rows; a parent that is already
  some group's target is allowed (note the count).
- After it applies, one checking query, kept in the migration's header, must return no
  rows on test and on live: a puzzle whose `parent_puzzle_id` does not match the target
  puzzle of the one `subpuzzle`-tagged group it is in, in either direction.

Code:

- Creating a mini writes the column and the tag (and the group with the first mini).
  Deleting the last mini removes the group. Nothing else reads the tag.
- `Minimeta` groups are invisible to today's code: every place that loads or lists
  groups, and the `is_target` hydration, leaves them out, so a parent is not yet treated
  as a target puzzle. Nothing a user sees changes in this stage.

Known and accepted unless the user says otherwise: between the migration applying and the
restart (seconds), the previous code sees the new groups. If that is not acceptable, the
"invisible" code ships one push ahead of the migration.

### Stage 2 — the tag is what the code reads

- One seam works out a puzzle's parent from its tag when puzzles are loaded. Every read of
  the column moves to it, or is deleted where the tag already gives the behaviour
  (matching, Unassigned, auto-untag, the runaround walk).
- A parent is a target puzzle (`is_target`), with the `Minimeta` visibility rules above.
- The main roll-up serves parents; the puzzle-keyed path is deleted.
- The migration re-points each parent's puzzle-keyed `rollups` row to its group's id
  (moved here from stage 1: stage 1 code still finds those rows by `target_puzzle_id`).
- The commands and screens table; promotion; Expect, Assigned, Need and the badge.
- The column is still written, so this stage can be backed out. The back-out holds only
  until someone uses what stage 1 code cannot represent: a promoted parent, or minis on a
  puzzle that was already a target puzzle. After that, fix forward.

### Stage 3 — remove the old record

Two small pushes, because of the deploy order:

- 3a, code only: `parent_puzzle_id` leaves `PuzzleData` and is no longer written; the
  `'Mini'` / `'Minimeta'` puzzle types are no longer set or read; the drawer's Type row
  returns for a mini.
- 3b, migration only: drop the foreign key and the column; reset `puzzle_type` on rows
  still holding `'Mini'` / `'Minimeta'`.

## Stage 2 rulings (2026-12-12, after stage 1 went live)

Stage 2 goes out as **two pushes** (user, 2026-12-12), each tried on the test site and then
live before the next. This replaces "each stage is one push" for stage 2 only.

- **2a, the switch underneath.** The seam that reads a puzzle's parent from its tag, and
  every read of the column moved to it or deleted; a parent is a target puzzle with the
  `Minimeta` visibility rules; the main roll-up serves parents and the puzzle-keyed path
  is deleted; the migration. Nothing is meant to change on screen except the roll-up
  table's rows (one per answer). The column is still written.
- **2b, commands and screens.** The commands and screens table; a mini's own expected
  count and several answers; Expect, Assigned, Need and the badge; the mini's pinned info
  wording (`!p name`, `!answers N`); the user guide.

Calls made by the agent from the stage 1 notes, put to the user 2026-12-12 and not objected
to. All in 2a unless marked:

- A hidden group's status always follows its target puzzle (solved when the puzzle is
  solved), so a promote carries the right status with nothing extra to set.
- A hidden group's name follows a rename of its target puzzle.
- `!feeds` / `!informs` typed in a mini's thread, and any route that would give a mini a
  second tag, are refused. The pre-flight lists any mini that already holds a tag other
  than its `subpuzzle` tag, for the user to rule on.
- The migration removes any `Minimeta` group with no `subpuzzle` tags or no target puzzle
  (the GROUP CHECK query of 078 lists them), and re-points the roll-up rows.
- A parent keeps its roll-up table through a convert back or a target swap, and the group
  roll-up and the mini roll-up no longer remove each other's rows: both follow from there
  being one roll-up path.
- `!add_mini` already works on any puzzle (`create_mini` makes the group itself); the
  table above is wrong to say it is refused today. What is new is the refusal for a mini
  (a mini cannot have minis), in 2a, and the drawer's "Add mini", in 2b.
- Corrected in passing: the header comment of `078_subpuzzle_tags.sql` (a re-run repairs
  only a mini with no tag and a missing `target` tag) and `puzzle_service.reconcile`'s
  docstring (minis are tagged).

**2a as built** (branch `subpuzzle-stage-2a`, 2026-12-12; the full list of differences and the
test-site script are in `docs/PLANS.md`, "Stage 2a: built"). Two rulings by the user, 2026-12-12,
after the build:

> "Puzzles linked by a subpuzzle tag should only put their answers in their own target's
> rollup; they will never be assigned elsewhere."

> "Evidence assigned from a mini acts as if it's assigned by the main puzzle."

So the dashboard's group answers panel lists the group's minis, the same puzzles as the sheet
table, and a mini never shows on any other group's table. Evidence from a mini keeps the mini
as its source in the Evidence panel, but the parent gets the `informs` tag and the row on the
target's table is the parent's (the mini still takes no second tag). One exception, the
agent's call, told to the user: a mini's clue assigned to its own parent gives no tag (a
puzzle does not inform itself) and shows on the parent's table as a row named after the mini;
the user may prefer to refuse that case. One more difference changes this design's wording:
`is_target` keeps its meaning (target puzzle of a visible group), so a parent with only a
hidden group is not one.

Known and still to be handled by the 2a plan: `_promote_group_to_target` can reuse an
existing member that has minis as a group's new target, leaving it with both its hidden
group and the visible one; the minis' tags should move to the visible group and the hidden
one go, as for `make_group_target`.

**Ruled (user, 2026-12-13), for 2b.** Both of the questions left open above are answered yes:
- The server refuses a mini as a clue's target (the dashboard never offered one).
- A mini's clue assigned to its own parent is refused. This replaces the exception above (no
  tag, a row named after the mini) for new assignments; a clue already assigned that way keeps
  showing as it does (the agent's call, put to the user 2026-12-13).

The 2b plan: `docs/superpowers/plans/2026-12-13-subpuzzle-tag-stage-2b.md`.

## From the live data (2026-12-12), for the stage 2 plan

Read from a copy of the live database, since deleted.

- Minis already hold several answers: in hunt 187 (not archived, two minis unsolved) the
  parent (puzzle 5532) has 26 minis, 17 of them with 2–9 answers and matching expected
  counts. Today's mini roll-up writes one row per mini; the main roll-up writes one per
  answer, so that table goes from 26 rows to about 78 on its first refresh. Check it on
  hunt 187 before stage 2 goes live.
- The "1?" expected oddity noted in PLANS is not in the stored data (the counts are
  right); it is a display fault, probably the cut-down mini shape point 5 replaces.
- "Is a target puzzle" must be read from `tag_group.target_puzzle_id`, never from the
  `target` tag: group 774 (hunt 111) has a target whose own tag is `feeds` with no
  `target` tag, and four old `Metapuzzle` groups (435, 463, 556, 576) have no target.
- Hunts 187 and 191 are open and have minis; every parent on live is solved.

## What this supersedes in `docs/PLANS.md`

- "A group with only `subpuzzle` members gets no board section and no Discord tag of its
  own; it gets both once a puzzle is tagged onto it with any other tag type" → it gets
  both **when it is promoted**. An unpromoted one cannot be tagged onto.
- "A target puzzle with only subpuzzle members is not labelled a meta" → decided by the
  stored `Minimeta` type, not by the absence of `feeds` members; a promoted one is
  labelled as its type says.
- "Migration for existing hunts (groups, tags and placements …)" → groups and tags; no
  placements.
- "The existing Type column tells the rows apart ('subpuzzle' / 'feeds')" → the labels
  are "Subpuzzle" / "Feeder", "Feeder" being what the column already says.

## Resting on untested work

To be re-read once point 5's checklist has been run on the test site:

- the mini's row and drawer as built in point 5 (number, name, answer, Solve, Notes);
- the drawer leaving out the voice control and the extension's two buttons for a mini
  (both stay left out here; the Type row comes back in stage 3a);
- point 1g's handling of a solved puzzle with minis (check 20 of point 1's list).

## Left to the builder

- The seam's shape and name, and which of the ~115 reads move to it against which are deleted.
- `group_code` for a `Minimeta` group: `tag_group.group_code` is `char(6)` with a unique
  index. Either mint one in SQL in the migration and on creation, or leave it empty if
  the index allows and mint on promotion. Either way no command accepts it while the
  type is `Minimeta`.
- What `rollups.target_puzzle_id` holds once every roll-up is keyed by group.
- Whether "eligible for minis" keeps today's other refusals (for example a solved puzzle).
  Default: keep whatever `create_mini` refuses today, minus the minimeta check.
- The route name replacing `…/remove-minimeta`.
- Identifiers whose names become false (for example `is_minimeta` on a promoted parent
  that still shows a nested list, `_not_a_mini`, the `is_mini` / `is_minimeta` error
  codes). List each with its call-site count and **ask the user before renaming**; do
  the approved renames as their own commits.
- Test design and the per-stage split, per the handoff tiers in `AGENTS.md`. About 50
  test files set `parent_puzzle_id` today; each keeps its coverage, re-pointed.
- A numbered hand-test script per stage, in a tracked file, in the form used for points
  1 and 5 in `docs/PLANS.md`.
