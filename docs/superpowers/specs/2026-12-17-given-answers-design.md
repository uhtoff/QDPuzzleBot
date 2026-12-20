# Given answers: sorting a puzzle's handed-out feeders onto its minis — design

Date: 2026-12-17. Status: design approved by the user 2026-12-17. All four build stages are built
(2026-12-17 and 18, branches `given-answers-1` to `-4`); none is merged, pushed or hand-tested yet. Where a
stage's plan made a call this document left open, or departed from it, the plan's "Decisions made in this
plan" section and `docs/PLANS.md` record it: the matching tab is its own tab titled "Matching (<puzzle>)";
the dashboard panel is two tables worked by tap-then-tap in a dialog, with no drag and no chips (user,
2026-12-18: "really just a modal version of the matching panel which is great").
Stages 1 to 4 were merged to staging and deployed to the test site 2026-12-18 (d869e18f). Stage 5 (a mini's own
table of its given answers) was added the same day, after the user's first try on the test site: see the last section.

Replaces `2026-11-29-minimeta-meta-matching-design.md`, which was written before a mini
became a puzzle with a `subpuzzle` tag (`2026-12-11-subpuzzle-tag-design.md`, live
2026-12-13). Builds on that design and on multiple answers stages 1 to 4
(`2026-11-25-multiple-answers-design.md`, `2026-11-29-multiple-answers-stage-4-design.md`).

Words: users say **mini**, **minimeta** and **given answer**. In the model: a puzzle, its
group, the group's target puzzle, a tag, an answer, a placement. The kind of puzzle this
serves is a *meta menagerie*: in the user's words "a mini meta meta cluster".

## How this works in real life

Confirmed by the user in the design conversation of 2026-12-17 unless marked.

- One puzzle hands the solvers a list of answers and several small metas. No answer on the
  list needs solving. The whole work is deciding which answer belongs to which small meta.
  Worked example, *Pure Meta Soup* (QD Puzzle Potluck 2nd ed.): 45 given answers
  (ADULTERATING, ARIEL, BAKER, ...), five soups (Split Pea, Oxtail, Campbell's, Mock
  Turtle, Primordial), and the soups' answers feed the puzzle's own answer, Bird's Nest
  Soup.
- The small metas are minis of the puzzle, made with `!add_mini` as today. Their answers
  are used only in their parent, and reach it through the `subpuzzle` tag and the roll-up
  table that is already on the parent's tab. Nothing about that changes.
- The given answers feed only the puzzle's own minis. They are never used anywhere else in
  the hunt.
- A puzzle whose feeders must be solved first is not this: that is a regular round, and the
  hunt's Matching already serves it.
- Several solvers sort at once, in Discord, on the sheet and on the dashboard. Sorting is
  trial and error: an answer is put on a soup, moved, taken off. A wrong placement costs a
  second to move. (From the 2026-11-29 design, not re-asked.)
- Losing the list of given answers costs retyping or re-pasting 45 words: annoying, not
  serious. A given answer being counted as the puzzle's own answer would mark the puzzle
  solved, announce it and write its sheet header: that is the mistake to guard against.
- These puzzles are rare: perhaps one in a hunt. (The agent's reading, not confirmed.)

## Intent

Let a meta menagerie be worked with the machinery every other puzzle uses (answers,
placements, counts, the Matching tables and panel) and add as little as possible that is
special to it. The user, 2026-12-17: "feels like we are slipping back again into special
cases".

## Goals

- A puzzle can hold **given answers**, added in bulk from a pasted list.
- A given answer is placed on, moved between and removed from the puzzle's minis with
  ordinary placements.
- Each mini shows Assigned / Expected / Need for the given answers placed on it, by the
  counting rule the hunt's Matching uses.
- A matching view for the one puzzle: its own sheet tab beside the puzzle's, and a
  dashboard panel.
- Discord and dashboard parity for every action. Dashboard actions show at once and work in
  the background.

## Non-goals

- Feeders that must be solved before they can be sorted (a regular round).
- A given answer placed on anything but a mini of the puzzle that holds it.
- Pencilled or tentative placements. A placement is a placement.
- Announcements when a given answer is placed (45 moves would be noise).
- Lifting "a mini cannot have minis" or "a mini cannot be promoted". Neither is needed.
- Any change to tags, to placements of real answers, or to how a mini's own answer reaches
  its parent.
- Folding tags and placements into one record. Looked at on 2026-12-17 and left: a tag says
  a puzzle belongs to a group and must exist before the puzzle has an answer; a placement
  says which answer goes on which group. For real puzzles both are needed.

## Anti-goals

- **A given answer counting as the puzzle's own answer.** The puzzle's solved state, its
  "k of n", `puzzles.solution`, its announcements, sheet header and board chips must be
  exactly what they would be with no given answers.
- A mini's hidden group appearing anywhere a group appears: board column, Arrange, group
  lists, the hunt's Matching tab and panel, their totals, group codes.
- A mini that has given answers placed on it behaving differently when it is solved,
  unsolved, renamed or announced.
- Any change to a puzzle that has no given answers.

## Approaches

Considered on 2026-12-17:

1. **A mark on the answer row, and a hidden group on the mini. Chosen** (user). Given
   answers are rows in `puzzle_answers` belonging to the parent and marked `given`. A mini
   gets the same kind of hidden group its parent already has, and given answers are placed
   on it with ordinary `answer_placements` rows. New: one column, one loading rule, one
   rule about where a given answer may be placed.
2. **Each given answer is a small answer-only puzzle.** Nothing new about answers or
   placements, but a puzzle with no channel and no sheet tab is a new kind of puzzle, and
   far more code assumes a puzzle has both (`channel_id` appears about 466 times in `bot/`,
   `google_page_id` about 140; about 70 places load lists of puzzles). Rejected.
3. **A separate `given_answers` table.** Nothing that reads real answers could ever see
   them. But `answer_placements` points at `puzzle_answers`, so it needs its own placements
   table and a second copy of the code that saves and loads placements. Rejected.
4. **A mini can be promoted like any puzzle**, its group shown inside its parent. Removes a
   restriction rather than adding a rule, but changes the mini code that went live on
   2026-12-13 far more than the chosen approach, for nothing this puzzle needs. Rejected.
5. **The 2026-11-29 design as written**: a second sort of hidden group, recognised by its
   target having a `parent_puzzle_id` (a column dropped by migration 080). Superseded.
6. **Sheet only**: a template tab with a dropdown per feeder and counts by formula; the bot
   stores nothing. Cheapest, but nothing on the dashboard or in Discord. Not chosen.

## The model

### Given answers

- `puzzle_answers` gains **`given`** (bool, default false). A given row's `puzzle_id` is
  the puzzle that hands it out. Otherwise it is an ordinary answer row: text (upper-cased
  as answers are), `position` (its own sequence among the puzzle's given rows),
  `feeds_nothing`, `created_by`, `created_at`.
- **The one loading rule.** The store loads given rows into a separate attribute,
  `PuzzleData.given_answers`, never into `PuzzleData.answers`. So every reader of `answers`
  (solved state, k-of-n, `puzzles.solution`, announcements, sheet header, board chips, the
  hunt's counts) never sees one.
- The raw SQL that touches `puzzle_answers` must each be made to respect the mark. As of
  2026-12-17 that is two files:
  - `bot/store/mysqldb.py`: `_hydrate_answers` (the load and its placements join), and the
    answers reconcile in the puzzle `commit`. **The reconcile deletes every row of the
    puzzle that is not in `puzzle.answers`; unless it is scoped to `given = 0` the first
    edit of the parent's own answers deletes all its given answers.** Given rows get their
    own save path (see "Left to the builder").
  - `bot/web/data.py`: the board payload's answers query and placements query.
- Which puzzles may hold given answers: any puzzle that is not itself a mini. Nobody
  declares it first. With no minis yet, the answers can be added and sit unplaced.
- A given answer may be marked "feeds nothing" like any answer (a red herring on the list).
- Deleting the puzzle deletes its given answers (the existing foreign key cascade).
  Deleting its minis, one or all, leaves the given answers in place, unplaced (the agent's
  call: retyping the list is the dearer mistake).
- **Duplicates ask, never block** (user, 2026-11-29). If any pasted item matches an existing
  given answer of the same puzzle, or another item in the same paste (compared as puzzle
  names are: case and accents ignored), nothing is written yet. The bot names the
  duplicates and asks with the existing `ConfirmView` buttons: **[Add all]**, **[Add
  without duplicates]**, **[Cancel]**; a timeout cancels. The dashboard offers the same
  three before it submits. The same prompt appears when an edit makes one given answer
  match another.

### A mini's hidden group

- A given answer is placed on a group, as every answer is. So a mini that takes given
  answers needs a group whose target puzzle is that mini.
- It is the **same stored type its parent's hidden group has, `Minimeta`**, made the first
  time something needs it (the first placement onto the mini, or an expected count set on
  it). It has no members: no `subpuzzle`, `feeds` or `informs` tag ever points into it. It
  has a `target` tag for the mini, as every group with a target puzzle has.
- This replaces the ruling "a mini cannot be a target puzzle" with: **a mini can be the
  target puzzle of a hidden group that holds only its parent's given answers.** A mini
  still cannot be promoted, cannot have minis, cannot be tagged into anything but its
  parent's group, and no puzzle can be tagged into its group.
- Everything that hides a `Minimeta` group already hides this one: the board, Arrange,
  group lists and codes, the hunt's Matching, `is_target` (which stays false for the mini,
  so its solve path, announcements and sheet layout are untouched) and `is_minimeta` (which
  is derived from `subpuzzle` members, so it stays false too).
- What changes in live code: today every `Minimeta` group has `subpuzzle` members, and
  code and checks lean on that.
  - `TagGroupJsonDb.get_minimeta_group` has 12 call sites in `bot/core/puzzle_service.py`
    that treat the result as "the group holding this puzzle's minis". Each is checked for a
    mini being passed in.
  - `ops/subpuzzle/check-2a.sh` reports a `Minimeta` group with no `subpuzzle` tag as a
    fault. It is changed to allow one whose target puzzle is a mini.
  - The group's status and name follow its target puzzle, as a parent's hidden group does.
- The group goes when its mini is deleted, by whichever route (`!delete_mini`,
  `!delete_minis`, deleting the parent, deleting a group that takes the parent with it, a
  target swap that deletes the old target). `tag_group` has no foreign key on
  `target_puzzle_id`, so each route deletes it explicitly; its placements then go by
  cascade.
- When a parent with minis is promoted, swapped in or out as a group's target, or converted
  back, its minis' own hidden groups are untouched: they hang off the minis, not off the
  parent's group.

### Where a given answer may be placed

- On the hidden groups of the minis of the puzzle that holds it, and nowhere else. This is
  worked out from the `subpuzzle` tags, not from `feeds` tags.
- **Placing a given answer adds no tag to anything.** This is the one place given answers
  differ from real ones, where placing an answer adds its puzzle's `feeds` tag. A given
  answer has only its placement, so there is nothing to keep in step.
- A given answer can be on several minis at once, as a real answer can be on several
  groups ("add" against "move"; the existing add and move rules apply).
- If the parent is itself tagged `feeds` into a group elsewhere in the hunt, its given
  answers are never placed there: "place all answers" forms read `answers`, which does not
  hold them. Tested.

### Counting

- The existing rule in `bot/core/matching.py`, with a second entry point for one puzzle:
  the groups are the hidden groups of its minis, and the answers are its given answers.
  Assigned, Expected, Need, over-fill and `is_overfill` mean what they mean for the hunt.
  Nothing is ever pending here (a given answer always exists), so Pending is 0.
- Expected for a mini is `tag_group.expected_feeding_answers` and its `_confirmed` flag on
  the mini's hidden group, shown `N` or `N?`. Unset reads as unknown, with a blank Need.
- This count is separate from the mini's own answers. Oxtail with nine given answers
  placed on it and no answer of its own is unsolved, Assigned 9; its parent's badge still
  counts it as one unsolved mini.
- The TypeScript mirror (`frontend/src/lib/matching.ts`) gets the same entry point and the
  same worked examples as the Python tests.

### Examples

Pure Meta Soup (P) has minis Split Pea, Oxtail, Campbell's, Mock Turtle and Primordial.

- **A. Add.** In P's channel, `!add_given` with 45 lines. 45 given rows on P. P is still
  unsolved, "0 of 1"; its roll-up table, pin and board chip are unchanged. No hidden group
  exists on any mini yet.
- **B. Place.** `!feeds Oxtail ARIEL`. Oxtail gets its hidden group; ARIEL has one
  placement on it. Oxtail reads Assigned 1, Expected unknown. No tag changed. No
  announcement. Oxtail is not a target puzzle anywhere a user can see.
- **C. Move.** `!feeds_only "Split Pea" ARIEL`. ARIEL is on Split Pea only. Oxtail reads
  Assigned 0 and keeps its (now empty) hidden group.
- **D. Expected.** In Oxtail's thread, `!feeders 9`. Oxtail reads Expected 9, Need 9 less
  what is placed. A tenth placement is over-fill and is handled as the hunt handles it: in Discord a
  warning line after the write, on the dashboard the prompt.
- **E. Solve.** Oxtail is solved as STEW. STEW appears in P's roll-up table through the
  `subpuzzle` tag, exactly as for any mini. The given answers placed on Oxtail stay placed
  and stay listed; Oxtail's row in the minis table shows STEW.
- **F. Parent solved.** P is solved as BIRDS NEST. P reads "1 of 1". The 45 given answers
  are still listed in the matching view and are still not P's answers.
- **G. Duplicate.** `!add_given` with ARIEL again: the bot names ARIEL and asks; [Add
  without duplicates] adds nothing.
- **H. Mini deleted.** Oxtail is deleted. Its hidden group and the placements on it go.
  ARIEL, if it was only on Oxtail, is unplaced again.
- **I. Not offered.** The hunt's Matching panel and Meta Matching tab show none of this:
  no soups among the groups, no given answers among the answers, no change to the totals.

## Commands (Discord)

All go through `PuzzleService` with `@pushes_board`, and each has a dashboard equivalent.

Locks, the same in Discord and on the web (the agent's call, from the standing mini lock
rule):

- Adding, editing or removing a given answer holds the parent's lock.
- A mini's hidden group is only ever made or deleted while that mini's lock is held. So
  `!feeders` in a mini's thread holds the mini's lock, as it does today, and so does every
  route that deletes a mini.
- Placing, moving or taking off a given answer holds the parent's lock and the mini's (each
  mini's, for a move) in one acquisition.
- Two hidden groups for one mini, or one made after its mini was deleted, are the faults
  this prevents; a test covers both.

- **`!add_given <list>`**, in the puzzle's channel: one answer per line, or separated by
  commas. `/` is never a separator (one entry, one answer). Refused in a mini's thread.
  Reply: "Added 45 given answers." With duplicates, the prompt above first.
- **`!edit_given`**, **`!remove_given`**: one item, matched as `!remove_answer` matches
  (text first, then position; ambiguous text asks for the position).
- **`!given`**: list them, paged, with where each is placed.
- **Placing**, in the parent's channel, takes a mini (its name, or its mini number) where
  the hunt forms take a group code, and matches the answer against the given answers:
  `!feeds MINI ANSWER`, `!feeds_only MINI ANSWER`, `!remove_from MINI ANSWER`,
  `!feeds_nothing ANSWER`, `!feeds_something ANSWER`. The forms with no answer are not
  offered for minis.
- **Which answer is meant** (the agent's call). In these forms a given answer is named by
  its text only, never by a number: a number always means one of the puzzle's own answers,
  as today. `!feeds MINI ...` can only mean a given answer. For `!feeds_nothing` and
  `!feeds_something`, text that matches both one of the puzzle's own answers and a given
  answer makes the bot ask which, with buttons; it never picks.
- **A solved mini** still takes, loses and counts given answers, as a solved group does in
  the hunt's Matching. Its thread is archived, so its expected count is then set from the
  dashboard.
- **`!feeders N`**, `N?`, `clear`, in a mini's thread: sets that mini's expected count,
  making its hidden group if need be. Bare `!feeders` there reports it.
- **`!rebuild_matching`** in the parent's channel rebuilds the puzzle's matching tab (in
  any other channel it rebuilds the hunt's tab, as today).

## The puzzle's matching tab

Its own tab, like the hunt's Meta Matching tab, holding only this puzzle's given answers
and minis (user decision, 2026-12-17; replaces the 2026-11-29 "same tab as the roll-up",
which was made before the hunt's tab existed).

- **Same layout and the same code as the hunt's tab** (`ensure_matching_tab`, the Metas
  and Feeders Tables, the row 1 counts, the hidden key column, the tip line), given a
  scope: the minis are the rows of the upper Table and the given answers the rows of the
  lower. Not a copy of the code.
  - Upper Table: Mini (linked to the mini's tab), Answer (the mini's own answer once
    solved), Assigned, Expected, Need, Notes. One row per mini; solved ones stay.
  - Lower Table: Answer, Length, Assigned to (mini names), Notes. One row per given
    answer, keyed by its id.
  - The hunt tab's Unsolved and "Target of" columns mean nothing here. Whether they are
    dropped or left blank is the builder's call; the row 1 formulas name columns by letter
    and must stay right either way.
- **Greyed like the hunt's tab**: a placed answer's row turns grey and italic by the same
  conditional format rule. A row is never removed for being placed, and **the tab stays
  when everything is matched**, all grey.
- **Where it sits**: directly after the puzzle's own tab, in the same file (files hunt) or
  spreadsheet (tabs hunt), before its minis' tabs. Named after the puzzle (suggested:
  "<puzzle name> matching").
- **It belongs to the puzzle**: recorded as one of the puzzle's extra sheets, so it is
  renamed, moved (to the solved-puzzles spreadsheet or anywhere else the puzzle's tabs go)
  and deleted with the puzzle by the code that already does that for extra sheets. After a
  move the Tables are renamed for the new page if their names carry the page id, as the
  roll-up table is, and the tab keeps refreshing where it now is.
- Native Tables; a solver's own columns after Notes are kept; row operations span the
  Table's full width; a note stays with its row for the row's life. No bot-set filter (the
  Sheets API cannot set one on a Table).
- Made on the first `!add_given`. It is deleted only with the puzzle (the agent's call:
  removing the last given answer leaves an empty tab, so no typed notes are lost).
- Linked from the puzzle's pin and its drawer, beside the link to its own tab.
- The puzzle's own tab is unchanged: its roll-up table still lists the minis' answers.
- Refreshed after each write that changes it (given answers, placements, expected counts,
  a mini made, renamed, solved, unsolved or deleted), batched as the hunt tab is: 45
  placements must not be 45 sets of Sheets calls.
- `!rebuild_matching` in the puzzle's channel rebuilds this tab, row 1 included.

## Dashboard

- The puzzle's drawer or view opens a **Matching panel for that puzzle**: the hunt's
  `MatchingPanel` given the puzzle's minis and given answers. Minis with counts and an
  inline Expected edit on one side; given answers as chips, with the "show assigned"
  toggle, on the other. Drag, or tap then tap, a chip onto a mini to place it; onto
  Unassigned to take it off. "Feeds nothing" per chip. The over-fill prompt as for the hunt.
- An "Add given answers" box for a pasted list, with the duplicate choices; edit and remove
  per chip.
- The board payload carries a `given_answers` list beside `answers` on a puzzle that has
  any. An older Puzzle Chat extension ignores the new field.
- Where the panel opens from, and what it looks like, is shown to the user as a before and
  after from the mocked dashboard before it is committed.

## Build order

Each a reviewable stage, pushed to staging and tried on the test site before the next.

1. Migration 081 (`puzzle_answers.given`), the store split (`given_answers`, the scoped
   load, save and SQL), and the service seam to add, edit and remove given answers, with
   `!add_given`, `!edit_given`, `!remove_given`, `!given` and the dashboard box.
2. A mini's hidden group, placing and expected counts through the service, the scoped
   count (Python and TypeScript), the Discord placing forms.
3. The puzzle's matching tab.
4. The dashboard Matching panel for a puzzle.
5. A mini's own table of the given answers placed on it (added 2026-12-18; the last section).

## Constraints

- **A push is a deploy**: `deploy.sh` migrates, then restarts. The `given` column is added
  before the code that reads it, which is safe: the generic `commit()` does not write
  `puzzle_answers`.
- **No going back to older code once given answers exist.** Code from before stage 1
  loads every row of `puzzle_answers` as the puzzle's own answer, and deletes rows it does
  not know on the next edit. After the first real `!add_given` on a site, fix forward.
- Migrations are plain `.sql` and must run on MySQL 8.0 (CI) and MariaDB 10.11 (test,
  live). A defaulted column does not prove itself by applying: check it in every
  environment before pushing. Next free number is 081; check other worktrees first.
- CI gates on basedpyright `bot/` as well as pytest and ruff.
- One Google service account serves every team: the per-answer rows must not multiply
  Sheets calls per write.
- Every bang command has a dashboard equivalent, through the shared service seam.
- The user guide gains the commands and the panel (dashboard first, Discord second).

## Tests that must exist

- A puzzle with given answers has the same solved state, k-of-n, `puzzles.solution`,
  announcement text and board payload `answers` as the same puzzle without. Proved by
  mutation: remove the `given` filter from the load and the test goes red.
- Editing the parent's own answers leaves its given answers in place (the reconcile).
- A mini with a hidden group solves, unsolves, renames and announces exactly as one
  without, and `is_target` is false for it.
- The hunt's Matching counts, lists and totals are identical with and without a puzzle
  that has given answers placed.
- Two given answers and two minis in every placement test, so a swapped argument fails.
- Each route that deletes a mini removes its hidden group.

## Left to the builder

- Whether the placing forms are the existing commands extended or new ones, and how a mini
  name is told from a group code; documented in the command help and the user guide.
- The save path for given rows (their own dirty flag beside `answers_dirty`, or direct
  writes), column and index names, and the API payload and route shapes.
- Whether the scoped count is new functions or the existing ones fed scoped inputs; the
  counting rule itself must not fork.
- Where the matching tab's page id and table ids are stored, and the tab's exact name.
- The exact parsing of a pasted list, and any cap on its length.

## Stage 5: a mini's own table of its given answers (added 2026-12-18)

Not in the design above, which left a mini's tab untouched. The user's first try on the test
site, 2026-12-18: "The minis aren't getting tables with the matched givens", and then "The
givens with a roll up table like thing. The format would be different as there's less to
say, just the answer really."

### How this works in real life

- Solvers work a mini in the mini's own tab, and want the answers sorted onto it in front
  of them there, as a target puzzle has its feeders' answers. (User, 2026-12-18.)
- The given list almost always arrives in alphabetical order. (User.)
- An answer on two minis is allowed but not the norm: "I've never seen that". (User.)
- The table needs room at the left of the tab, and making room moves the solvers' own work
  four columns right. That must not happen in the middle of sorting. (User: "Can we start
  these puzzles expecting givens? Once there are givens make the minis givens ready?")
- A rebuild is a repair for a table a solver broke or a refresh that failed with no later
  write; it is not part of ordinary use.

### Rules

- **A mini is made ready for given answers as soon as its parent has any.** Ready means its
  tab is in the layout a target puzzle's tab has (the columns opened at the left) and holds
  the table, empty until something is placed.
  - The parent's first given answer (`!add_given`, or the dashboard box) makes every mini
    it already has ready, then.
  - A mini made while its parent has given answers is ready from the start: its tab is
    made in that layout, and nothing ever moves.
  - A mini whose parent has no given answers is as today: no table, nothing moved.
- **The table**: a native Table in the place a target puzzle's roll-up table sits, filling
  the columns opened for it: the hidden key column (the given answer's id), **Answer**,
  **Length** and **Notes** (user, 2026-12-18, after the Codex review of that day:
  "answer length and notes please"; it was first built as Answer alone, which left a
  solver's note outside the table). Notes is the solvers'; the bot never writes it.
  One row per given answer placed on this mini, in the given list's order.
- **A new row is inserted at its place in the list**, making room across the table's
  width, and is never written over what is there. Rows already in the table are never
  moved, so a table a solver has sorted their own way keeps their order. The cells under
  the table in its columns are the bot's, greyed as under a target puzzle's table.
- **Kept in step** with the same writes that refresh the parent's matching tab, in the
  same batched, debounced refresh: a placement, a move, a take-off, a given answer edited
  or removed, a mini renamed or deleted. A move leaves no trace on the mini the answer
  left. An answer on two minis has a row in each.
- **It stays.** Taking every answer off a mini leaves its table, empty. Removing the
  parent's last given answer leaves the minis ready (the agent's call, as for the matching
  tab: a solver's added columns are not thrown away, and nothing moves back).
- A note stays with its row for the row's life and goes with it when the answer is taken
  off; row operations span the Table's full width and never the whole sheet row.
- The tab is still the mini's: it is renamed, moved to the solved spreadsheet and deleted
  with the mini by the code that already does that. The mini is still not a target puzzle
  anywhere a user can see, and `is_target` stays false for it.
- `!rebuild_matching` in the parent's channel, and the dashboard's "Rebuild tab", rebuild
  the minis' tables as well as the matching tab.
- The parent's matching tab and its roll-up table of the minis' answers are unchanged.

### Examples

Pure Meta Soup (P), minis Oxtail and Split Pea.

- **J. Givens first.** `!add_given` on P with 45 lines, then `!add_mini Oxtail`. Oxtail's
  tab is made ready: the table is there, empty. Nothing in it ever moves.
- **K. Minis first.** Oxtail and Split Pea exist and solvers have typed in both tabs. Then
  `!add_given` on P. Both tabs get the columns at the left and an empty table, once, now;
  the solvers' work moves four columns right and their formulas follow.
- **L. Place.** ARIEL and BAKER are placed on Oxtail (either order). Oxtail's table reads
  ARIEL, BAKER. Split Pea's is empty.
- **M. Move.** ARIEL is moved to Split Pea. Oxtail's table reads BAKER; Split Pea's reads
  ARIEL.
- **N. Two minis.** BAKER is also placed on Split Pea. It has a row in both tables.
- **O. Emptied.** BAKER is taken off Oxtail. Oxtail's table stays, with no rows.
- **P. No givens.** A puzzle with minis and no given answers: its minis' tabs are exactly
  as they are today.

### Left to the builder

- How "ready" is recorded and detected (the tab's own layout, as a target's is, or a
  stored flag), and the Table's name.
- Whether the tab keeps the four-column band of a target's tab with a narrower Table in
  it, or a narrower band. The promote, demote, move and archive code must not fork.
- What a compact-header tab and a files-hunt mini need.
