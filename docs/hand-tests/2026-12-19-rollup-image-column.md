# Hand-test: roll-up Image column (evidence jigsaw)

**Status: run on test and passed, 2026-12-20 (user).** This script was written from the spec and the code, and the
setup has never been executed. If a step misbehaves, suspect the script first.

Spec: `docs/superpowers/specs/2026-12-19-evidence-jigsaw-design.md`, section 4
("When a roll-up gets the column" and "New and existing tables"). Rule: a roll-up is
created at four columns and gains Image on the first refresh that has an image to show;
once added, the column stays. Code: `GoogleSheets._upgrade_contribution_image_column`
and `render_contribution` in `bot/cogs/puzzles_gsheet.py`.

## Where

On **test** (puzzbot.com, deployed from `staging`), never live.

## Setup

1. In a test hunt, pick a **full-header** target puzzle (header labels across rows
   1-3) whose roll-up Table was made **before** this change: its Table header reads `key | Source | Type | Content` (key hidden), with
   no Image column.
2. Inside the Table, add a solver column `Theory` straight after `Content` (extend
   the Table so the column is part of it). Type some text in `Theory` on two
   different rows.
3. Put some solver work to the right of the Table, e.g. text in the column just
   right of `Theory` on a row level with the Table, and more text well below the
   Table (around row 40) in a column the Table covers and one it does not.
4. Note what the bot's header rows 1-3 hold and where: title, solution, the feeds
   links.
5. Log one text-only piece of evidence (no image) attached to the target, and trigger a
   refresh by editing its note. The roll-up stays four columns: no Image column, nothing
   to the right has moved.
6. Now log a second piece of evidence attached to the target, this one with an image.
   That refresh is the one check 1 looks at.

## Checks, in order

Do checks 1 and 2 (and 8 and 9 on a compact target) first: they rest on Sheets
behaviour the automated suite only fakes.

1. After the image evidence from setup step 6 (if it did not refresh, edit an evidence
   note). Then:
   - the Table reads `key | Source | Type | Content | Image | Theory`;
   - each Theory text is still on its own row, next to the same evidence as before;
   - all the solver work from setup step 3 (beside **and** well below the Table) has
     moved one column right, together;
   - the bot header rows 1-3 (title, solution, feeds links) are exactly where they
     were, and still update when the target is solved.
2. The Table's filter and banding cover the Image column (it is inside the Table,
   not just beside it).
3. The image row's Image cell reads `image` and opens the image; the text-only row's
   Image cell is blank; Content holds only the note (no URL).
4. A second refresh changes nothing: no second column is inserted.
   Then remove the image from that evidence (or delete it): the Image column stays,
   that cell goes blank, and nothing to the right moves back.
5. Create a brand-new target puzzle: its roll-up Table is created with four columns
   (no Image). Attach a piece of image evidence to it: the Image column is added on
   that refresh, and the link fills it.
6. Dashboard: evidence attached to the target appears on its strip and in its
   overlay picker as "Evidence from <source>".
7. Evidence view: solve the target, and its pieces hide; "Show used" shows them
   dimmed; "Mark not used" brings one back while the target is still solved.

## Compact target (separate setup)

The default header style is compact (one header column, B1:B3 on a target). There the
insert starts at the top row, not at the Table, because the solvers' grid runs from row
1 to the right of the header.

Setup:

C1. In a hunt whose header style is compact, take a puzzle made **before** this change,
    with its header in A1:A3. Type solver text in its top rows to the right of the
    header (e.g. `top` in B1 and `mid` in D3) and below where the Table will go (e.g.
    `low` in B10).
C2. Make it a target (tag a feeder onto it) so it promotes: header moves to B1:B3, the
    Table appears at A5 with `key | Source | Type | Content`, and the solver text moves
    four columns right (`top` in F1, `mid` in H3, `low` in F10). (Promote happened before
    this change on old tabs; doing it here gives the same state.)
C3. Attach a piece of evidence with an image to it, from a feeder that is tagged onto it,
    and let it refresh.

Checks:

8. After C3: the Table reads `key | Source | Type | Content | Image`; the header is
   still in B1:B3 and still updates on solve; **all** the solver text moved one column
   right together: `top` in G1, `mid` in I3, `low` in G10. Nothing in rows 1-4 stayed
   behind.
9. Remove the tag so the tab demotes. The header is back in A1:A3, the bot's five
   columns are gone, and the solver text is exactly where it was in C1: `top` in B1,
   `mid` in D3, `low` in B10. No solver text is overwritten by the header.
10. Image evidence whose source is **not** tagged onto the target (so it has no row on
    the roll-up) does not add the Image column: set up a second compact target as in
    C1-C2, attach only such evidence, refresh, and nothing moves.

If check 1, 2, 8 or 9 fails: stop and report it. The agreed fallback is new-tables-only:
drop the upgrade call from `render_contribution`, so existing roll-ups stay on four
columns.

## Known limit (accepted)

A solver column literally named `Image` right after `Content` on a legacy Table is
read as already upgraded, so that Table is not upgraded and keeps its legacy layout.
