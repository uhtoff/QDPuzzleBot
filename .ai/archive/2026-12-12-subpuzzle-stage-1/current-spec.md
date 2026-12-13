# Current Spec

Authoritative documents (tracked):

- Design: `docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md`
- Plan to execute now: `docs/superpowers/plans/2026-12-11-subpuzzle-tag-stage-1.md`
- Rulings and test results: `docs/PLANS.md`, "Puzzle kinds"

## Goal

Stage 1 only: migration 078 gives every mini a `subpuzzle` tag and every parent a group; the
store and web payload hide those rows from today's code; new minis are written both ways.

## Out of scope

Anything a user can see. Stages 2, 3a, 3b. The extension. Spreadsheets. The `rollups` table.

## Constraints

Those under "Global Constraints" in the plan. Do not push without the user's say.

## Acceptance criteria

The plan's five tasks done, full suite + ruff + basedpyright clean, the check query in the
migration header returns no rows on the test and live databases after it applies.
