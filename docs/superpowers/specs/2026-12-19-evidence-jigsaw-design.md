# Evidence for jigsaws: attached evidence in the overlay, "used" evidence, an Image column

Date: 2026-12-19. Status: design, awaiting approval.

## How this works in real life

- A team has pieces of evidence (screenshots, mostly) that have to be fitted together like a
  jigsaw. Pieces are logged from several puzzles and **attached to** (targeted at) the puzzle
  where they're used.
- The team works one hunt together; anything stored on a piece of evidence is the team's,
  not one person's.
- As the hunt goes on the Evidence view fills with pieces already used. They are clutter,
  but they must stay findable: hiding a piece someone still needs costs a search, hiding
  is never deletion.
- Solvers add their own note columns inside a target puzzle's roll-up table. Moving or
  overwriting those is the costly mistake on the sheet side.

## Goals

1. The overlay can use evidence **attached to** a puzzle, not only evidence taken from it.
2. The overlay's working area can hold a jigsaw wider than one piece.
3. Evidence can be marked **used** and then hides from the Evidence view.
4. On a target puzzle's roll-up, a piece's note and its image link are in separate columns.

Non-goals: a blank-background mode for the overlay; any Discord command for "used"; any
change to the hunt-level Evidence tab in Sheets.

Anti-goal: a solver's note column ending up beside the wrong row or wrong heading.

## 1. Attached evidence in the image strip and overlay picker

Today `stripItems` (`frontend/src/lib/stripItems.ts`) keeps only evidence whose
**source** is this puzzle. It will also keep evidence whose **target** is this puzzle (and
has an image). One that is both appears once. Order unchanged: own images, then evidence by
`created_at`.

Labels say where a piece came from, in the strip tooltip and the overlay picker: an
attached piece reads "Evidence from <source label>" (the same source label as the Evidence
view's Source column), a piece taken from this puzzle keeps today's label.

Opening an attached piece in the mark-up editor posts as that evidence item, as it already
does for evidence in the strip.

Examples:
- Feeder Two logs a screenshot attached to Plum Meta → it appears on Plum Meta's strip and
  in Plum Meta's overlay picker, labelled "Evidence from Feeder Two". It still appears on
  Feeder Two's strip, as today.
- A canvas region's evidence attached to Plum Meta → on Plum Meta's strip, "Evidence from
  <region name>".

**Used evidence still shows here** (user, 2026-12-19: hide "just on the board").

## 2. Overlay Fit takes in every piece

`fitView` (`frontend/src/lib/overlay/geometry.ts`) fits the background plus its 25% frame.
It will fit the union of that and the bounds of every **visible** layer. With every layer
inside the frame, nothing changes. Output bounds already grow to fit, so nothing else
changes; the 16384 px / 100 Mpx export limits stay as they are.

## 3. "Used" evidence

### Rule

A piece is **used** when someone marked it used, or, if nobody has marked it, when the
puzzle it's attached to is solved. Marking by hand overrides the default either way
(user, 2026-12-19: "good to be able to mark independently").

Stored as one nullable column, `evidence_items.used` (`TINYINT(1) NULL`): NULL = follow the
default, 1 = marked used, 0 = marked not used. Migration **084**. The default is worked out
where it's shown, from the board's puzzle solved state, so a solve or unsolve writes
nothing to evidence.

Examples:
- Piece attached to Plum Meta, nobody marked it. Plum Meta solved → hidden. Unsolved
  again → shown.
- Same piece, someone marks it "not used" while Plum Meta is solved → shown; stays shown.
- A piece attached to nothing → used only if someone marks it.
- Someone clears their marking → back to following the default.

### Where it shows

- **Evidence view only** (`EvidencePanel`). Used rows are hidden by default; a "Show used"
  switch shows them, dimmed, with their state visible.
- Each row has a used toggle. Clicking it sets the opposite of what the row shows now
  (stored 1 or 0). A way back to "follow the default" is offered for a row with a stored
  value. Exact control is the builder's call, within the existing row layout.
- The change is instant on screen (optimistic), like other dashboard edits, and reaches the
  other tabs via the existing evidence refresh.
- The image strip, overlay picker and roll-ups are not filtered.

### Server

- `EvidenceData.used: Optional[bool] = None`; serialized as `used` in the evidence payload
  (`bot/web/data.py`).
- The existing evidence update route accepts `used: true | false | null`.
- Migration → deploy → code (AGENTS.md): 084 ships and runs before code reads the column.
  Pre-flight it on test and live (a defaulted column does not prove itself).

## 4. Image column on the roll-up table

### Rule

A target puzzle's roll-up table gets a fifth column, **Image**, after Content. For an
evidence row, Content holds only the note and Image holds a clickable link reading
"image" to the dashboard media URL. Every other row, and evidence with no image, leaves
Image blank.

The hunt-level Evidence tab is unchanged (it keeps `evidence_cell_content`).

### When a roll-up gets the column (user, 2026-12-19 — supersedes "every roll-up")

A roll-up gets the Image column **the first time it would show an image link** — i.e. a
render of that roll-up includes an evidence row with an image — and never before. Roll-ups
are created at four columns, as before this feature. Once added, the column stays.

Examples:
- Plum Meta has no evidence → its roll-up stays four columns.
- Someone attaches a screenshot to Plum Meta → on that refresh the column is inserted and
  the link fills it.
- Evidence with a note but no image → stays four columns.
- The screenshot is later removed → the column stays (taking it out would move the
  solvers' work back).

### New and existing tables

- New tables are created with the four legacy columns; the five-column header
  `["key", "Source", "Type", "Content", "Image"]` appears only by upgrade (above).
- A four-column table that now has an image to show is **upgraded in place on that
  refresh** (user, 2026-12-19, option B): one column is inserted right after Content
  down to the bottom of the sheet, the header cell is set to "Image", and the Table's range
  grows by one column. Where the insert starts depends on the tab's header layout:
  - **full header**: at the Table's header row. The rows above are the bot's header band
    (B..R), whose cells the bot writes at fixed positions, so they must not move.
  - **compact header** (the default since migration 060): at the **top row**. The header
    is one column (B1:B3 on a target), and the solvers' grid runs from the top row to the
    right of it, above the Table too. Starting at the Table's header row would tear that
    grid (rows from the Table down shift, rows above it do not), and demote's header cut
    would later land on solver cells. No bot cell sits at or beyond the inserted column in
    those top rows, so nothing of the bot's moves. *(Final review, 2026-12-19.)* Everything to the right of Content, from the Table down, moves one column right as a
  block, so the solvers' grid (which sits to the right of the roll-up on every row,
  including the roll-up's own rows) is never split. *(Superseded 2026-12-19: the first
  version inserted cells in the Table's rows only, which would have torn the solver grid —
  rows beside the Table shifted, rows above and below not. User chose the whole column.)*
- **The bot's column band follows the Table.** A target tab's bot band (the columns opened
  at the left on promote, removed on demote) is as wide as the bot's own columns: 5 for a
  roll-up with Image, 4 for a legacy roll-up or a mini's given-answers table. Promote opens
  the width of the header it is about to lay down; demote removes the width the Table on
  the tab actually has, so a tab promoted under the old 4-wide band never loses a column
  of solver work.
- Until upgraded, or if an upgrade fails, the table is written in its old 4-column layout
  (combined Content cell) via `reconcile_table`'s `rows_for_header`, so a failed upgrade
  never writes five columns into four.

Example: Plum Meta's roll-up is key | Source | Type | Content | Theory (a solver column
inside the Table), with the solvers' grid from column F on every row. After the refresh:
key | Source | Type | Content | Image | Theory, each row's Theory text still on that row,
and the whole grid one column further right, beside and below the Table alike; the bot's
header rows above the Table do not move. On a compact Plum Meta, a solver note at F1 (right
of the B1:B3 header, above the Table) moves to G1 with the rest; demoting the tab later
puts it back where it was before promote.

### Must be checked live before it ships

The test suite fakes the Sheets API, so how Sheets treats a whole-column insert in the
middle of a native Table is unproven. Before this reaches live: on the test server, a target with a
solver column inside its roll-up, refresh, and check the result matches the example above.
If Sheets mishandles it, fall back to option A (new tables only) and say so.

## Approaches considered

- **Used:** a tri-state column (chosen). Rejected: filtering on solved state alone (no way
  to mark by hand); a plain boolean set on solve (can't tell "marked not used" from "never
  touched", and every solve/unsolve must write evidence).
- **Image column:** B, new tables plus upgrade in place by a whole-column insert (chosen, so
  the current hunt gets it). Rejected: inserting cells in the Table's rows only (tears the
  solver grid). Rejected: A, new tables only (safe, but the hunt in progress never gets it); keeping
  one cell with a rich link (not what was asked).

## Left to the builder

- The used control's exact form on an Evidence row, and the "Show used" switch's place.
- Whether the strip label for attached pieces is a tooltip or caption, matching the strip.
- The Sheets request shape for the in-place upgrade, subject to the live check.
- Mark-up "Post to Discord" destination for an attached piece follows the existing
  evidence path; no change expected.

## Tests

- `stripItems`/`pickerImages`: a piece attached here and one taken from here both appear;
  one that is both appears once; another puzzle's evidence does not.
- `fitView`: a layer outside the frame widens the fit; layers inside leave it unchanged.
- Used rule: the four examples above, as a pure function.
- `contribution_rows`: evidence with an image splits note/link; feeder rows have blank
  Image; 4-column layout still produces the combined cell.
- Reconcile upgrade: a 4-column table with a solver column gets the insert at the right
  index and keeps the solver column (fake Sheets), plus the live check above.
- Migration 084 applied to `puzzlebot_test`; store round-trip of `used`.
