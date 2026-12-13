# Task 1 report: two evidence refusals

Commit 03036c0a.

Implemented: bot/core/refusals.py (MINI_REFUSALS with 4 codes, evidence_target_refusal); both old dicts removed.
Checks before any write: update_evidence (409; only if target differs from stored target, so clear/note-only/resend stay fine),
log_clues (RuntimeError; cog !clue/!clues send the sentence, POST /api/evidence 409 via _mini_refusal),
canvas create_region/update_region (RuntimeError; both routes catch -> 409). create_puzzle_from_region untouched (new puzzle is never a mini).
Frontend: api.ts sentences; evidenceTargetOptions in lib/boardPuzzles.ts used per row (EvidenceRow now takes `board`); vitest 3 cases.

Deviation: evidence_target_refusal refuses a mini target even when source is None (spec said None for either None); needed for canvas and sourceless clues. Source None with ordinary target -> None.
Note: auto-routed log_clues refusal is effectively defensive (minis have no tags so no informs target).

Tests: 289 passed (evidence/canvas/add_evidence files); ruff clean; basedpyright 0 errors; vitest 855 passed; npm run build ok.
Mutation: disabled mini_clue_on_parent rule -> 2 tests red (unit + web); restored.
Pre-existing test change: tests/test_canvas_web.py fixture additionally patches bot.core.canvas.PuzzleJsonDb and imports bot.core.canvas up front (lazy first import under bot.store patch leaked a mock; order-dependent failures). No assertion changed.
Full Python suite not run (per instruction).
