# Hand-test: roll-up Image column (evidence jigsaw)

**Status: not yet run.** This script was written from the spec and the code, and the
setup has never been executed. If a step misbehaves, suspect the script first.

Spec: `docs/superpowers/specs/2026-12-19-evidence-jigsaw-design.md`, section 4
("New and existing tables"). Code: `GoogleSheets._upgrade_contribution_image_column`
and `render_contribution` in `bot/cogs/puzzles_gsheet.py`.

## Where

On **test** (puzzbot.com, deployed from `staging`), never live.

## Setup

1. In a test hunt, pick a target puzzle whose roll-up Table was made **before** this
   change: its Table header reads `key | Source | Type | Content` (key hidden), with
   no Image column.
2. Inside the Table, add a solver column `Theory` straight after `Content` (extend
   the Table so the column is part of it). Type some text in `Theory` on two
   different rows.
3. Put some solver work to the right of the Table, e.g. text in the column just
   right of `Theory` on a row level with the Table, and more text well below the
   Table (around row 40) in a column the Table covers and one it does not.
4. Note what the bot's header rows 1-3 hold and where: title, solution, the feeds
   links.
5. Log two pieces of evidence attached to the target: one with an image, one
   text-only.

## Checks, in order

Do checks 1 and 2 first: they rest on Sheets behaviour the automated suite only fakes.

1. Trigger a refresh by editing an evidence note. Then:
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
5. Create a brand-new target puzzle: its roll-up Table is created with the Image
   column from the start.
6. Dashboard: evidence attached to the target appears on its strip and in its
   overlay picker as "Evidence from <source>".
7. Evidence view: solve the target, and its pieces hide; "Show used" shows them
   dimmed; "Mark not used" brings one back while the target is still solved.

If check 1 or 2 fails: stop and report it. The agreed fallback is new-tables-only:
drop the upgrade call from `render_contribution`, so existing roll-ups stay on four
columns.

## Known limit (accepted)

A solver column literally named `Image` right after `Content` on a legacy Table is
read as already upgraded, so that Table is not upgraded and keeps its legacy layout.
