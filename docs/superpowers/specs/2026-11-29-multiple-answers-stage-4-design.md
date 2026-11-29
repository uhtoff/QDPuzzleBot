# Multiple answers, stage 4 — Matching panel, Meta Matching tab, expected counts — design

Date: 2026-11-29. Status: **approved by the user 2026-11-29** (decisions 1–12 and the calls listed below).

Parent design: `2026-11-25-multiple-answers-design.md`. This document **supersedes** that
document's sections "The Meta Matching tab", "Expected feeders" (in Placement rules), the
Dashboard bullets about a Meta header count, and "Stage 4 direction". Where the two disagree,
this one wins. Everything else in the parent (data model, solving rules, placement rules,
constraints) still stands.

Clickable prototype of the panel (throwaway code, authoritative for look and flow):
`2026-11-29-matching-panel-prototype.html` beside this file. Open it in a browser; the
Desktop / Phone buttons at the top switch layouts.

## Why

Meta matching is where the bulk of the time goes in a PB-style hunt (no structure; puzzles and
metas are matched up as you go, **often by puzzle title before the puzzle is solved**). Two
things are missing after stage 3:

1. **A fast place to match.** Dragging across a board of more than ~3 meta columns is clumsy and
   nearly impossible on touch. The team needs a list of what is unmatched beside a list of what
   each meta still needs, and a two-tap way to connect them, on desktop and on a phone.
2. **A shared sheet view that stays true.** Solvers sit in the hunt spreadsheet filtering and
   writing notes against both metas and feeders, and watch it change as matches are made on the
   dashboard or in Discord. Today's "Unassigned Feeders" tab is puzzle-level, deletes a row (and
   its notes) the moment a puzzle is assigned, and has nowhere to record "this meta needs 6".

## Goals

- Each metapuzzle carries an **expected count of feeding answers** (a number or a guess, `6` /
  `6?`), set from Discord or the dashboard.
- One **counting rule** — assigned, unsolved-but-matched, still needed — used identically by the
  dashboard, the sheet and Discord.
- A **Matching panel** on the Arrange view: answers on the left, metas on the right, tap an
  answer then a meta (or a meta then several answers). It feels instant.
- A **"Meta Matching" sheet tab** replacing "Unassigned Feeders": a Metas table above a Feeders
  table, rows never removed because something was assigned, notes kept for the life of a row.
- Discord / dashboard parity for every new action.

## Non-goals

- Pencilled (unconfirmed) placements and the round grid — still the later phase (parent stage 5).
- Expected counts for capstones, runarounds or plain groups.
- Forecasting from a puzzle's own expected answer count (a 3-answer puzzle with 1 answer in is
  counted as the 1 answer it has).
- Chip or card drag-and-drop inside the panel. Taps cover it (see "Calls made in this design").
- Any filter the bot sets, re-applies or clears on a sheet (ruled out by test — see Appendix A).
- Apps Script in the hunt spreadsheets (ruled out by test — Appendix A).
- Making the placement web routes themselves faster. The panel is instant because it does not
  wait for them.

## Anti-goals

- The common case (structured hunt, one answer → one meta, auto-placed) gets no slower, noisier
  or more cluttered. The panel is closed by default and the sheet tab needs no attention.
- A solver's notes, or a solver's own filter or sort, being moved, detached or overwritten by
  the bot.
- A sheet that quietly hides an unassigned answer.
- Existing bot-managed tables (contribution tables, Evidence) changing behaviour because the
  reconciler learned a new trick.
- The cheaper executing model deriving a rule for itself. Every rule the tests assert is written
  out here.

## Approaches considered

**How to cut the work (user chose B).**

- A. One stage, one plan. Least ceremony, but the biggest diff of the series, mixing the riskiest
  backend work with the biggest frontend work.
- **B. Three stages: 4a foundation → 4b panel and 4c sheet tab (chosen).** 4a is small, all
  backend, and carries every schema change. 4b (frontend) and 4c (sheet) share no files and can
  run in either order or in parallel. Each is reviewed against this document on its own.
- C. Sheet tab before the panel. Same pieces; nothing to try until the risky one is done.

**Sheet layout (user chose one tab, stacked).**

- **One tab, Metas above Feeders (chosen).** Both visible without switching tabs, and because
  the two tables occupy different sheet rows, filtering one can never hide rows of the other.
  Costs a new opt-in reconciler mode (below).
- Two tabs. No reconciler change, but tabbing back and forth; rejected by the user.
- Side by side on one tab. A filter hides whole sheet rows, so filtering feeders would hide meta
  rows. Rejected.

**"Hide assigned rows" (settled by test — Appendix A).** The bot cannot own a filter: the API
cannot set a native Table's own filter, a filter laid over a Table cannot be cleared by solvers
and wipes theirs, and a script cannot run in a spreadsheet the service account owns. So assigned
rows are **greyed by a formatting rule**, row 1 **warns when a filter is hiding an unassigned
row**, and solvers use the Table's own header filter.

**Panel placement (user chose after trying the prototype).** Docked left as a slide-out
(chosen); a band across the top; a full-width mode. On a phone: one list at a time with the
metas sliding up from the bottom (chosen; "love the phone view").

## Decisions (the user's)

1. Unsolved puzzles appear in the panel, in their own section under the answers; matching by
   title is common. Placing one is a plain `feeds` tag.
2. A matched unsolved puzzle counts towards the meta ("3 +2 / 5"). "Need" means *feeders not yet
   identified*.
3. The expected count is a count of **answers** feeding the meta. Keep it sane for single-answer
   puzzles while supporting multi; simple is better.
4. `!feeders N` / `N?` in Discord; the dashboard says "feeding answers".
5. One sheet tab, Metas above Feeders.
6. Sheet: grey for assigned, a warning for hidden unassigned rows, no bot filter, no script.
7. Panel: docked left, optional, slides out when wanted; when hidden, the board's Unassigned
   Feeders (and Feeds Nothing) columns are back. On a phone it is a two-way "Matching | Board"
   switch, not a "hide" button.
8. Placing onto a meta that already has its **definite** expected count asks "are you sure?".
9. Placement in the panel is as quick as the prototype, with the real work in the background.
10. Build split B; stages 3 and 4 ship to `main` together.
11. **Every solver gets the panel**, not only organisers. (Arrange is organiser-only on a server
    with the organiser gate on; matching is a whole-team job.)
12. The rename in "Rename (approved)" below goes ahead.
13. Hunts already in flight get the new sheet tab **as a new tab alongside the old one**; the old
    tab is kept, never removed.

## The counting rule

One rule, implemented twice (Python for the sheet and Discord, TypeScript for the panel's
instant counts) and checked against the **same worked examples** below.

Terms, for a tag group **G** that has a target puzzle:

- A **feeder puzzle** is a puzzle that is not the target of any group and has no
  `parent_puzzle_id` (minimeta children are out, as today).
- An answer is **effectively placed** on G exactly as `bot/core/placements.py` already defines
  it: G is in the answer's stored placements **and** the puzzle still has a `feeds` edge to G
  **and** G has a target.
- **assigned(G)** = the number of answers, on feeder puzzles, effectively placed on G.
- **pending(G)** = the number of feeder puzzles P such that P has a `feeds` edge to G, P is
  **not solved**, and **no** answer of P is effectively placed on G. (A puzzle counts once,
  whatever its own expected answer count. A solved puzzle whose answers all went elsewhere is not
  pending — it will never deliver one here.)
- **need(G)** = `expected − assigned − pending`, or *unknown* when expected is unknown. Negative
  means over-filled.

Hunt-level:

- **Listed metas** = groups with a target whose board kind is "meta" (amended 2026-11-29: the
  board's `derive_meta_kind` rule, not the stored type alone — Runaround by type; every
  `feeds` member a meta → metameta; any `feeds` member → meta; only `informs` members →
  capstone; none → stored type), in board order. `!feeders` on a capstone, runaround or
  metameta refuses naming the kind ("Capstones don't accept feeder counts."). A metameta is a group with at least one `feeds` member where every `feeds`
  member is itself a target puzzle — the test the board already uses (`_meta_sub_rank` in
  `bot/web/data.py`). Its feeders are targets, which are never feeders, so it would sit at
  "0 of N" for ever and inflate the totals. This keeps the parent design's non-goal.
- **A meta's name is its group's name** everywhere — panel rows, "→ Fire", the sheet's Meta and
  "Assigned to" columns, `!feeders` and the over-fill line — because that is the name the board
  column and today's Discord replies already use. (A Round-made group is "Fire" while its target
  puzzle is "Fire - meta".) Where the name is a link, it goes to the target puzzle's sheet.
- **Still needed** = the sum over listed metas of `max(0, need)` (unknown counts as 0).
- **Unassigned** = the number of *unassigned units*: every answer on a feeder puzzle whose state
  is `unassigned` (`placements.answer_state`), plus every feeder puzzle with **no answers** for
  which `placements.is_unassigned_puzzle` is true. This is exactly the panel's default list and
  the sheet's rows with a blank "Assigned to".

**Over-fill.** Adding something to G is an over-fill when G's expected count is **confirmed**
and `need_after < 0` and `need_after < need_before`. (So: a guess never triggers; an unknown
count never triggers; re-placing something already there never triggers; an unsolved matched
puzzle turning into its first placed answer never triggers.)

### Worked examples (the shared fixture)

Groups (all `Metapuzzle`, all with targets): FIRE expected 5 confirmed; WATER expected 6 guess;
SKY expected unknown; EARTH expected 2 confirmed.

| Puzzle | State | Answers | `feeds` edges | Placements | Notes |
|---|---|---|---|---|---|
| P1 | solved | KIWI | FIRE | KIWI→FIRE | |
| P2 | unsolved | — | FIRE | | |
| P3 | unsolved, expects 2 | FIG | FIRE | FIG→FIRE | partial |
| P4 | solved | LEMON, LIME | FIRE, WATER | LEMON→FIRE; LIME none | |
| P5 | unsolved, expects 2 | PEAR | WATER, SKY | PEAR→WATER | partial |
| P6 | unsolved | — | none | | |
| P7 | solved | PLUM | none | | |
| P8 | solved | DATE | none | | DATE has `no_meta` |
| P9 | unsolved | — | none | | puzzle `no_meta` |
| P10 | completed (`expected_answers` 0) | — | EARTH | | |
| P11 | solved | GRAPE | EARTH | GRAPE→EARTH | |
| P12 | solved | OLIVE | EARTH | OLIVE→EARTH | |
| P13 | solved | MELON | EARTH | MELON→EARTH | |
| P14 | solved | PEACH | none | stored PEACH→FIRE | edge gone, so not effective |
| P15 | unsolved, has `parent_puzzle_id` | — | FIRE | | minimeta child |
| M1 | solved, **target of FIRE** | EMBER | SUN | EMBER→SUN | a target is never a feeder |

SUN is a fifth `Metapuzzle` group with a target, expected 3 confirmed, whose only `feeds` member
is M1 — a metameta.

Expected results:

| Group | assigned | pending | expected | need |
|---|---|---|---|---|
| FIRE | 3 (KIWI, FIG, LEMON) | 1 (P2) | 5 | 1 |
| WATER | 1 (PEAR) | 0 (P4 is solved) | 6? | 5 |
| SKY | 0 | 1 (P5) | unknown | unknown |
| EARTH | 3 | 0 (P10 is solved/complete) | 2 | −1 |

- Still needed = 1 + 5 + 0 + 0 = **6**. Unassigned = **4** (LIME, P6, PLUM, PEACH).
- Not unassigned: DATE (feeds nothing), P9 (feeds nothing), P10 (complete), P15, M1.
- SUN is **not listed** and adds nothing to Still needed; `!feeders` in its channel is refused.

Over-fill checks against that fixture:

| Action | need before → after | Ask? |
|---|---|---|
| PLUM → EARTH | −1 → −2 | yes |
| PLUM → FIRE | 1 → 0 | no |
| PLUM → FIRE, then LIME → FIRE | 0 → −1 | yes (the second) |
| LIME → WATER | guess | no |
| PLUM → SKY | unknown | no |
| GRAPE → EARTH (already there) | −1 → −1 | no |
| P2 gets its first answer, auto-placed on FIRE | 1 → 1 | no |
| P6 (unsolved) → EARTH | −1 → −2 | yes |

## Stage 4a — foundation (backend)

**Schema: migration `071`** (next free; re-check other worktrees before merging). All stage 4
schema goes here so 4b/4c never need a migration.

- `tag_group.expected_feeding_answers` INT NULL (NULL = unknown).
- `tag_group.expected_feeding_answers_confirmed` TINYINT(1) NOT NULL DEFAULT 1.
- `hunts.matching_sheet_page_id`, `hunts.matching_metas_table_id`,
  `hunts.matching_feeders_table_id` — nullable, same SQL types as the existing
  `unassigned_sheet_page_id` / `unassigned_table_id`.
- Plain `ALTER TABLE … ADD COLUMN` only (CI is MySQL 8.0: no `IF NOT EXISTS`). Matching fields
  added to `TagGroupData` / `HuntData` in the same push (migration → deploy → code; `deploy.sh`
  migrates before restarting).

*Why on `tag_group`, not `puzzles` as the parent design said:* placements, the panel rows and the
count are all per group; the count belongs to the group's feeder set and should survive
`!make_target` swapping the target puzzle. *Why this name:* the user defined it as a count of
answers, not feeders, so `expected_feeders` would be a false name from day one.

**Pure rules: new `bot/core/matching.py`** (no I/O, no store singletons, like `placements.py`):

- group counts (assigned, pending, need), hunt totals (still needed, unassigned), the over-fill
  predicate, and display helpers (`"6?"`, `"1 over"`).
- Tests are the worked examples above, verbatim.

**Service seam (`PuzzleService`):** `set_expected_feeding_answers(hunt, group, count | None, *,
confirmed, by=None)`, decorated `@pushes_board`, refreshing the matching tab (4c; until 4c
lands it refreshes nothing extra). Refuses a group whose type is not `Metapuzzle`.

**Discord: `!feeders`** (no existing command or alias has this name), run in a metapuzzle's own
channel, permissions and hybrid/slash shape mirroring `!answers`:

- `!feeders` — report: "Fire meta: 3 answers placed, 1 unsolved puzzle matched, expecting 5 —
  1 still needed." (wording is the builder's; the numbers are the rule's).
- `!feeders 6` — set, confirmed. `!feeders 6?` — set as a guess. Parsing reuses
  `answers.parse_expected` (1–50).
- `!feeders clear` — back to unknown.
- In a channel that is not a Metapuzzle target: refuse with a one-line explanation.
- Docstring in house style and a row in `docs/commands.md`.

**Discord over-fill warning.** After an explicit placement command (`!feeds` and `!feeds_only`,
bare and answer forms) leaves a **confirmed** meta over, the reply gains one line:
"⚠ Fire meta now has 7 of an expected 6." It never blocks and never asks. Automatic placement on
solve says nothing.

**Web:**

- A route to set the expected count for a group (`count: int | null`, `confirmed: bool`),
  following the shape and audit of the existing group action routes in `bot/web/actions.py`
  (but not their organiser gate — see "Permission tier" below).
- Board payload (`bot/web/data.py`, the `ensure` group dict): every real group gains
  `expected_feeding_answers` (int | null) and `expected_feeding_answers_confirmed` (bool). **No
  server-computed counts in the payload** — the browser computes them from the puzzles it already
  has, so that instant updates and server data cannot disagree about a number.
- `frontend/src/types.ts` `BoardGroup` gains the two fields.
- **Feeds Nothing bucket fix.** Today `build_board` puts a puzzle in the Feeds Nothing bucket
  only for the puzzle-level flag, and `_is_unassigned_payload` is false once every answer is
  excluded — so an untagged puzzle whose answers are all marked "feeds nothing" one by one (the
  fixture's P8) is in **no** group and never reaches the browser. The panel's own "answer →
  Feeds nothing" tap produces exactly that state for any single-answer untagged puzzle. Change:
  a feeder puzzle with **any** answer-level excluded answer is also listed in the Feeds Nothing
  bucket (the board then shows that chip there, which is what stage 3 intended: "Feeds Nothing
  shows excluded ones"). With this, every puzzle the panel needs is in the payload: the panel's
  puzzle set is the union of all board groups' puzzles, de-duplicated by id.
- **Permission tier.** The expected-count route is in the same open tier as the per-puzzle
  `/answers/expected` route and the placement routes (so it matches `!feeders`, which mirrors
  `!answers`: anyone on the hunt). Both exhaustive gating maps
  (`tests/test_command_gating.py`, `tests/test_web_route_gating.py`) gain the new entries.

## Stage 4b — the Matching panel (frontend)

The prototype is the reference for layout, wording and flow. Real components follow the
dashboard's Mantine conventions, not the prototype's CSS.

**Where it lives.** One self-contained `MatchingPanel` component, mounted in two places:

- **Organisers** (`can_manage`): inside Arrange, as the slide-out described below.
- **Everyone else, on a hunt that is not archived:** a new view, **"Matching"**, in the view
  switcher (`frontend/src/lib/boardViews.ts` gains the value and its test a case). It shows the
  panel alone, filling the width — answers and metas side by side on a desktop, the phone layout
  when narrow. There is no board beside it and nothing else from Arrange.

Every command and route the panel uses is already open to any hunt member (`!feeds`,
`!feeds_only`, `!remove_from`, `!feeds_nothing`, `!feeds_something` are "anyone" in
`tests/test_command_gating.py`; `/puzzles/<id>/meta`, `/answers/<id>/placement` and
`/feeds_nothing` are in the open tier of `tests/test_web_route_gating.py`), so this changes no
permission. Because it is mounted outside `DragBoard` too, the panel cannot depend on the
picker and confirm modal lifted inside `DragBoard`; how they are shared is the builder's, but
"Also feeds…" and the over-fill prompt must work in both mounts.

In Arrange:

- Desktop: a **Matching** button on Arrange. Closed (the default, remembered per device), the
  button reads "Matching ▸ 11 unassigned · 11 needed" and the board is exactly as today. Open,
  the panel slides in from the left (about 640px), and the board's two synthetic columns
  (`bucket: "unassigned"` and `"feeds_nothing"`) are hidden because the panel shows the same
  things.
- Narrow screens (the existing `isNarrow`, ≤768px, in `HuntBoard.tsx` — it has to be passed
  down, `DragBoard` does not receive it today): a two-way **Matching | Board** switch;
  Matching is shown first. Inside Matching, two tabs "Answers · N" and "Metas · need N".

**Header.** "Still needed N" and "Unassigned N" (the hunt totals from the rule).

**Answers list (left).**

- Columns: Puzzle, Answer, Len (letters, spaces excluded, as the sheet). Click a heading to sort.
- A find box filtering on puzzle name or answer, case-insensitive substring.
- Filter chips: **Unassigned** (default), **All**, **Feeds nothing**, plus a removable chip when
  filtered to one meta (set by clicking that meta's assigned count).
- Answers first; then a collapsible section **"Unsolved puzzles (N)"**. An unsolved row shows the
  puzzle name at full weight and "unsolved" greyed where the answer would be.
- Under **All** or a meta filter, a row shows where it is: "→ Fire meta" (several, comma
  separated).
- Rows are the rule's units: one per answer of a feeder puzzle; one per feeder puzzle with no
  answers. Completed puzzles (`expected_answers == 0`) are not listed.

**Metas list (right).** One row per listed meta, board order: name (solved metas dimmed, with
✓ and their answer), **Assigned** shown `3` or `3 +2` (assigned, +pending), **Expect** shown
`5`, `6?` or `–`, **Need** shown `2`, `2?`, blank when unknown, `1 over` when negative. Then a
"Feeds nothing" row. When the selected row is already placed or excluded, a "Back to unassigned"
row is added.

- Clicking the **Expect** value edits it in place: accepts `6`, `6?`, or empty for unknown.
- Clicking the **Assigned** value (only when nothing is selected) filters the answers list to
  that meta. The click target is the number itself, not the cell — in the first prototype the
  whole cell caught clicks meant for the row.

**Tap flow.**

- *Answer first:* tap a row (it highlights; meta rows become targets), tap a meta → done,
  selection clears. Tapping the selected row again, or Esc, cancels.
- *Meta first:* tap a meta with nothing selected → "Filling Fire meta — tap each answer that
  belongs to it [Done]"; every answer tapped is placed there until Done / Esc / tapping the meta
  again.
- Phone: tapping an answer opens a bottom sheet "Place KIWI · Orchard Raid" with the metas list;
  tapping a meta in the Metas tab starts fill mode and switches to Answers.

**What a tap does** (all through existing routes — no new placement API):

| Row | Target | Operation |
|---|---|---|
| answer, unassigned | a meta | place (`placement`, mode `add`) |
| answer, already placed | another meta | move (`placement`, mode `only`) |
| answer | Feeds nothing | `feeds_nothing` on, that answer |
| answer, placed or excluded | Back to unassigned | `placement` mode `clear` (and `feeds_nothing` off if excluded) |
| unsolved puzzle, untagged | a meta | puzzle retag, mode `add`, edge `feeds` |
| unsolved puzzle, already matched | another meta | puzzle retag, mode `move` (whatever "Move to…" does today, channel move included) |
| unsolved puzzle | Feeds nothing | `feeds_nothing` on, whole puzzle |
| unsolved puzzle, matched or excluded | Back to unassigned | retag mode `remove` for that meta / `feeds_nothing` off |

An answer that should feed a **second** meta as well: a row menu (a "⋯" button; also long-press
and right-click) with "Also feeds…", opening the existing picker in add mode.

**Instant, with the work behind it.** Today a placement waits for the server (sheet refresh,
Discord announcement), then refetches the whole hunt — seconds. In the panel:

- The panel keeps a list of **pending operations**. Rows, meta counts and totals are computed
  from *server data with the pending operations applied on top* by a pure function.
- Operations are sent **one at a time, in order** (a queue), so five quick taps are five
  background requests and the server never sees two of them at once.
- An operation stays applied until the first hunt refetch that **started after** its request
  finished has arrived. That is what stops a refetch landing mid-burst from undoing later taps.
- A row with a pending operation shows a small pending mark.
- On failure: the operation is dropped (the row snaps back), later queued operations still run,
  and a notification says what failed, with the server's message.
- A `sheet_warning` in a successful response is shown as today's routes show it.
- After each placement a toast "KIWI → Fire meta · Undo". Undo queues the inverse operation. It
  is offered only when the row's previous state was unassigned or a single meta.

**Over-fill prompt.** Before queueing an operation that the rule calls an over-fill (computed on
the data *including* pending operations): the existing confirm modal, "Fire meta expects 6
answers and already has 6. Place KIWI there anyway?" — [Place anyway] [Cancel]. "Place anyway"
leaves the expected count alone. The same check runs when a card or chip is dropped on a meta's
column on the board.

**Pure logic in `frontend/src/lib/matching.ts`** with a vitest file: the counting rule and
over-fill predicate (same worked examples as the Python tests), `applyPending`, and the row
builder (filter, find, sort, sections).

**Other users' changes** arrive by the existing board push and refetch; if the selected row is
no longer in the list, the selection clears.

## Stage 4c — the "Meta Matching" sheet tab (backend)

```
      B                      C    D            E   F          G     H
 1    Answers still needed:  6    Unassigned:  4              ⚠ 1 unassigned hidden by a filter - reapply it
 2    To hide assigned rows: filter "Assigned to" by condition → Is empty (not by ticking Blanks).
 3
 4    Meta         Answer    Assigned  Unsolved  Expected  Need  Notes        ← Table "MatchingMetas"
 5    Fire meta              3         1         5         1     theme=...
 6    Water meta             1                   6?        5
 7    Earth meta   GRANITE   3                   2         -1
 8
 9
10    Puzzle       Answer    Length    Assigned to     Notes                  ← Table "MatchingFeeders"
11    Orchard Raid KIWI      4         Fire meta                  (grey)
12    Seven Seas   LIME      4                         water?
13    Cold Open                                        looks icy
```

Column A is the hidden key column in both tables, as on today's tab. Exact blank-row counts
between blocks are the builder's (the Table's name chip needs room above each header); nothing
may depend on fixed row numbers — tables are found by name.

**Metas table** — one row per listed meta. Key `m:<tag_group_id>`.

| Column | Content | Type |
|---|---|---|
| Meta | the group's name, linked to the target puzzle's sheet | text/link |
| Answer | the meta's own answer; blank until solved | text |
| Assigned | assigned(G) | number |
| Unsolved | pending(G); blank when 0 | number |
| Expected | `5`, `6?`, or blank when unknown | text |
| Need | need(G); blank when unknown; negative when over | number |
| Notes | **solver-owned, never written** | — |

Solved metas stay listed. New metas append at the foot.

**Feeders table** — every feeder puzzle in the hunt, always: one row per answer (key
`a:<puzzle_id>:<answer_id>`), or one placeholder row for a puzzle with no answers (key
`p:<puzzle_id>`).

| Column | Content | Type |
|---|---|---|
| Puzzle | name, linked to its sheet | text/link |
| Answer | the answer; blank for a placeholder; `✅` for a completed puzzle | text |
| Length | letters excluding spaces; blank when no answer | number |
| Assigned to | see below | text |
| Notes | **solver-owned, never written** | — |

"Assigned to" is the single column everything keys on (grey rule, counts, warning, the solver's
own filter):

- an answer: the group names it is effectively placed on, comma-separated, plain text;
- a placeholder: the group names of the puzzle's eligible `feeds` targets, same format;
- `Feeds nothing` for an excluded answer, or a placeholder whose puzzle is flagged;
- `No answer` for a completed puzzle;
- **blank = unassigned.** A row is blank here exactly when it is an unassigned unit under the
  rule. (This replaces the parent design's separate "No meta" column.)

Rows are **never removed because something was assigned** — only when the answer or puzzle no
longer exists. The key scheme makes the existing planner (`plan_rows`,
`bot/core/table_reconcile.py`, unchanged) do the right thing, because `member_identity` reads the
puzzle id from both key forms:

- a placeholder's puzzle gets its first answer → `p:7` is re-keyed in place to `a:7:31`, notes
  kept; further answers append;
- a puzzle is unsolved → its first answer row is re-keyed to `p:7`, notes kept; its other answer
  rows are deleted;
- one answer of several is removed → that row is deleted.

**Row 1 and row 2** are written once, when the tab is created, and never rewritten:

- `Answers still needed:` `=SUMIF(MatchingMetas[Need],">0")`
- `Unassigned:` `=COUNTIFS(MatchingFeeders[Puzzle],"<>",MatchingFeeders[Assigned to],"")`
- Warning (shown only when a filter is hiding an unassigned row):
  `=LET(h, <Unassigned cell> - SUM(MAP(MatchingFeeders[Puzzle], MatchingFeeders[Assigned to], LAMBDA(p,a, SUBTOTAL(103,p)*(a="")))), IF(h>0, "⚠ "&h&" unassigned hidden by a filter - reapply it", ""))`
  — this `MAP`/`SUBTOTAL(103, …)` form is the one verified live. An `OFFSET`-array form was tried
  first and silently miscounts in Google Sheets; do not "simplify" to it.
- Row 2: the filter tip, as in the sketch. (A solver's "Blanks" tick-box filter is stored as a
  list of the values to hide, so newly assigned rows slip through it even when reapplied; "Is
  empty" by condition does not have that flaw.)
- The builder must check both count formulas on a tab whose tables have no data rows yet and
  guard them (`IFERROR(…, 0)`) if they error.

**Grey rule.** One conditional-format rule, added at creation: range = from the Feeders table's
first data row to the bottom of the sheet, across the table's columns; custom formula "the
Assigned to cell on this row is not empty"; grey italic text. Open-ended so it covers rows added
later.

**Reconciler: an opt-in whole-row mode.** `GoogleSheets.reconcile_table`
(`bot/cogs/puzzles_gsheet.py`) gains a mode used **only** by these two tables. In that mode:

1. **Bounded extent.** The rows considered are exactly the Table's own range. Today's stretch
   "over any keyed row below the Table" must not happen (it would make the Metas table adopt the
   Feeders rows), and the values read is bounded to the Table's rows.
2. **Deletes are whole sheet rows** (`deleteDimension`), bottom-up — not `deleteRange` with a
   shift, which leaves both tables intact but pushes every note typed beside the tables on a
   lower row one row out (verified).
3. **Appends insert whole sheet rows** (`insertDimension`, `inheritFromBefore: true`) at the
   table's foot, then write them. Everything below, including the other table, moves down
   (verified).
4. The explicit `updateTable` resize stays, as today.
5. A batch containing a row insert or delete is not replayed on an ambiguous failure (as today's
   `retry_ambiguous=False` for deletes).

Without the mode, `reconcile_table` must send **exactly the requests it sends today** for the
same inputs. Existing reconcile tests must pass unchanged; that is the gate on this change.

**Refresh.** A `refresh_matching_tab(hunt)` on `PuzzleService`, under
`rollup_lock(("matching", hunt.id))`:

1. Lazily create the tab ("Meta Matching", pinned far left like today's), both header rows and
   Tables, the hidden key column, rows 1–2, and the grey rule; store the three ids on the hunt.
2. Build both desired row sets with pure functions in `bot/core/matching.py`.
3. Reconcile **Feeders first, then Metas**. Changing the lower table never moves the upper one,
   so one sheet-list snapshot fetched at the start is valid for both.

Cost per refresh: one sheet list, two reads, two batch writes.

A fire-and-forget `refresh_matching_tab_safe` (logging, never raising, like
`refresh_unassigned_safe`) **coalesces**: per hunt, at most one refresh running and one queued;
further requests while one is queued are dropped. A burst of placements from the panel therefore
costs two refreshes, not one each.

**Triggers.** Every site that refreshes the Unassigned tab today, plus: expected count set;
group created, deleted, renamed, or its type changed; a target solved or unsolved. The
organiser rebuild command rebuilds this tab.

**Cut-over for a hunt that already has the old tab** (first refresh with
`matching_sheet_page_id` NULL — for a hunt in flight that is the first change after the deploy
reaches it, so it happens mid-hunt):

- the old tab stays in the spreadsheet with everything on it. Only its title changes, to
  "Unassigned Feeders (old)", so nobody takes a tab that has stopped updating for the live one;
- the new tab is created as a new tab, pinned far left;
- **once, at creation only**, each non-empty Notes cell on the old tab is copied to the Notes
  cell of that puzzle's first row in the new Feeders table (old rows are keyed by puzzle id).

After cut-over nothing writes the old tab or those two hunt columns.
`hunts.unassigned_sheet_page_id` keeps **one** reader: the hunt-level-tab check that keeps the
tab off the orphan-tab list (`puzzle_service.py`, near the reserved tab titles), so an
organiser's clean-up never offers the old tab and its notes for deletion. Dropping the columns
is a later tidy-up. The reserved hunt-tab names and the "is this page a hunt-level tab" checks in
`puzzle_service.py` gain the new tab. Code left with no callers (`refresh_unassigned`,
`ensure_unassigned_table`, `unassigned_row`, …) is removed in this stage.

**Docs:** `docs/commands.md`, `docs/user-guide.md` and `docs/PLANS.md` mention "Unassigned
Feeders"; update them for the new tab and the panel.

## Constraints

- Both entry points (Discord and web) go through `PuzzleService`; every mutation pushes to the
  board (`@pushes_board`).
- CI: MySQL 8.0, `basedpyright bot/`, ruff. Production: MariaDB 10.11.
- Sheets: one service account for all teams (300 requests/min). No extra API calls per solve
  beyond the coalesced tab refresh.
- Solver columns inside either Table are never written; row operations on this tab are whole
  sheet rows.
- Migration number: confirm 071 is still free across worktrees before merging.
- Stage 3's deploy note still applies when this reaches `main` (run the unplaced-answers check
  straight after the deploy).
- User-facing dashboard copy says "tag", never "edge".

## Calls made in this design (mine — check these)

- Expected count stored on `tag_group` and named `expected_feeding_answers` (parent design said
  `puzzles.expected_feeders`).
- "Pending" excludes solved puzzles whose answers all went elsewhere.
- "Assigned to" doubles as the Feeds-nothing / No-answer marker; no separate No-meta column.
- The Feeders table lists **every** feeder in the hunt, not only ones that have ever been
  unassigned.
- Old-tab notes are copied across once at cut-over.
- No drag in the panel; no further board header count (the panel's meta rows do that job).
- Tapping an already-placed answer onto another meta **moves** it; "Also feeds…" is in the row
  menu.
- Discord warns on over-fill only after explicit placement commands; the dashboard asks on panel
  taps and board drops; solving never asks.
- Panel closed by default on desktop; Matching shown first on a phone.
- Undo in the toast, offered only for simple previous states.
- Table names `MatchingMetas` / `MatchingFeeders`; tab name "Meta Matching".
- `!feeders clear` to return to unknown.
- The `show_round` option of the old rebuild command is not carried over.
- Metametas are not listed and take no expected count.
- A meta is named by its group name everywhere.
- The Feeds Nothing bucket fix in 4a (a small change to today's board column).
- The expected-count route is open to anyone on the hunt, like `!feeders`.

## Rename (approved 2026-11-29)

`refresh_unassigned` / `refresh_unassigned_safe` will refresh the Meta Matching tab, so the names
would be false. They become `refresh_matching_tab` / `refresh_matching_tab_safe`, and
`!rebuild_unassigned` becomes `!rebuild_matching` with the old name kept as an alias.

It is **its own commit, the first of 4c, purely mechanical** (no behaviour change in it), so the
diff stays reviewable.

Counted on staging `b89981ac`: `refresh_unassigned_safe` — 34 references in `bot/` outside tests,
59 in tests (30 files); bare `refresh_unassigned` — 7 and 16 (7 files); `rebuild_unassigned` — 7,
1, and 3 in docs. Production files: `bot/web/actions.py`, `bot/cogs/puzzles.py`,
`bot/core/puzzle_service.py`. No schema, route path or stored data carries these names.
Re-count before starting; if 4a or 4b added references, they are renamed in the same commit.

## Reconciled with staging fa89d16e (2026-11-29, after approval)

Three staging commits landed after this design was approved. Effect on it:

- `4925d0fa` (Feeds Nothing column is answer-level) **is** the 4a "Feeds Nothing bucket fix".
  4a does not redo it; 4a only adds a test that the fixture's P8 (untagged, its one answer
  excluded) reaches the payload in the Feeds Nothing bucket.
- `e2d31cc7` (a complete puzzle whose answers are all resolved drops `feeds` tags to metas
  holding none of its answers): the counting rule and every fixture value are unchanged — only
  complete puzzles lose tags, and a tag with no placement on a solved puzzle counts nothing. The
  panel's `applyPending` does **not** model the drop; the refetch brings it.
- `fa89d16e` (that drop moves the channel out of the meta's category): a panel **move** of an
  answer on a complete puzzle can move its Discord channel. Undo puts the answer (and tag) back
  but **not** the channel (the user, 2026-11-29: it is a target for a future reconcile). When
  the moved answer's puzzle is complete (solved, all expected answers in), pressing Undo shows
  "<answer> is back. Its channel stays where it is now." — computed in the browser, no route
  change. (The user, 2026-11-29: the note belongs to Undo, not to the move, which does move
  the channel.)

## Left to the builder

Exact SQL types; route path and audit name for the expected-count route; reply wording; panel
widths and breakpoints beyond `isNarrow`; the pending mark's look; blank-row counts on the tab;
whether unchanged rows are skipped when reconciling the Feeders table; how the coalescing is
implemented; aliases and help text.

## Test design (what must be written from this document, not derived)

- **Counting rule and over-fill**, Python and TypeScript: the fixture and both result tables
  above, value for value.
- **Feeders rows**: from the same fixture — keys, the "Assigned to" text of every row (including
  `Feeds nothing`, `No answer`, the placeholder with targets, and PEACH's blank), and that
  blank-count equals Unassigned (4).
- **Re-keying**: the three bullets under the Feeders table, through `plan_rows` with real keys
  (two answers on one puzzle, so a wrong match is visible).
- **Whole-row mode**: for one scenario with a delete and an append in the upper table, the exact
  request list (kinds, order, indices); and a test that the default mode's request list for an
  existing scenario is unchanged.
- **Bounded extent**: a keyed row directly below the Metas table's range is not adopted.
- **Pending operations (frontend)**: two operations queued, a refetch arriving between them does
  not undo the second; a failure drops only its own operation.
- Anything checked only by eye (the tab's look, the grey rule, the warning cell on a live sheet,
  the panel on a real phone) is reported as such at hand-over, not implied to be covered.

## Appendix A — what was verified against Google Sheets (2026-11-29)

Throwaway scripts against scratch spreadsheets made and deleted by the bot's service account.

| Question | Result |
|---|---|
| `insertDimension` (rows, `inheritFromBefore`) at the foot of a Table with another Table below | Upper Table grows to include the row; lower Table moves down intact. |
| `deleteDimension` of a row inside the upper Table | Both Tables intact; notes beside the tables stay on their rows. |
| `deleteRange` + shift-up across the upper Table's width | Both Tables survive, but cells outside the Table on lower rows are now one row out. |
| `setBasicFilter` with a `range` equal to a Table's range | Accepted and hides rows, **but** it is not the Table's own filter: a solver cannot clear it from the header, `updateTable` on that Table is then refused ("remove the filter that overlaps"), it replaces any filter a solver had set, and a tab can hold only one. |
| `setBasicFilter` with `tableId` and any criteria | HTTP 500 on every variant (only an empty one is accepted). The bot cannot set or reapply a Table's own filter. |
| A filter after a later write to a filtered cell | Not re-evaluated, in the API and in the UI. |
| A solver's own Table-header filter, then the bot's normal append (`updateTable`) | Works; the filter survives. It reads back as `basicFilter` carrying a `tableId`. |
| A solver's "Blanks" tick-box filter | Stored as a list of values to hide, so a value typed later is not hidden even after reapplying. |
| Filter views on a Table, opened from a link cell | Link does nothing. |
| Apps Script bound to a spreadsheet the service account owns | "The script cannot be run because it is owned by a service account." Every hunt spreadsheet is such a copy. |
| Row-1 count and warning formulas with Table references | Work; update live as cells and filters change (the `MAP` form — see 4c). |
| A conditional-format rule greying rows with a non-empty cell | Works. |
| Hiding rows directly (`hiddenByUser`) | The flag belongs to the sheet row, not its content, so it goes wrong when content shifts. Not used. |
