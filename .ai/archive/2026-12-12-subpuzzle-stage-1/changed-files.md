# Changed Files

## Git status

Clean. Branch `staging`, one commit ahead of origin/staging (docs only).

## Files changed (this session, all committed)

- `docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md` (new)
- `docs/superpowers/plans/2026-12-11-subpuzzle-tag-stage-1.md` (new)
- `docs/PLANS.md` (rulings superseded, test results for points 1 and 5, approval)
- `bot/core/placements.py`, `bot/core/puzzle_service.py`, `bot/cogs/puzzles.py`,
  `bot/cogs/puzzles_gsheet.py`, `bot/web/actions.py` (the five fixes)
- tests: `test_placements.py`, `test_service_placements.py`, `test_feeder_announcements.py`,
  `test_welcome_embeds.py`, `test_note_service.py`, `test_notes_archived_guard.py`,
  `test_delete_puzzle_extra_sheets.py` (new), `test_rename_extra_sheet_tabs.py` (new)

## Tests run

Full suite 5,441 passed; ruff clean; basedpyright 0 errors (before the last push).

## Tests not run

Nothing in the stage 1 plan exists yet.
