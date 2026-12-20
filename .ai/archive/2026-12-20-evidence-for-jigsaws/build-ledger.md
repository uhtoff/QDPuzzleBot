# SDD ledger — plan: docs/superpowers/plans/2026-12-19-evidence-jigsaw.md
Spec: docs/superpowers/specs/2026-12-19-evidence-jigsaw-design.md
Base: 10a5e1aa (branch worktree-bridge-cse_01AJEeohqn2GJuSZpC6RWfHn, on staging 3f3a6944)

## Pre-flight scan
| Rows | Produces / consumes | Finding |
|---|---|---|
| T1 self | stripItems filter + pickerImages(…, puzzleId) + evidenceSourceLabel moved | consistent |
| T2 self | fitView(…, layers=[]) default keeps callers | consistent |
| T3 self | migration 084 + set_used + PATCH used | consistent |
| T3→T4 | payload `used`, PATCH {used} | names match |
| T1/T4 share EvidencePanel.tsx | T1 moves sourceLabel out; T4 edits filters/rows | sequential, no conflict |
| T4 self | isEvidenceUsed + useSetEvidenceUsed optimistic | consistent |
| T5 self | contribution_rows(image_column), CONTRIBUTION_HEADER 5, LEGACY header, contribution_has_image | consistent |
| T5→T6 | LEGACY_CONTRIBUTION_HEADER, contribution_has_image consumed | names match |
| T6 self | upgrade only when header starts with legacy & no Image | consistent with Review Focus 4/5 |
Ruling: none needed.

## Tasks
Task 1: complete (commits 10a5e1a..07d4118, review clean; 3 Minor noted: long lines, ++taken side effect, no EvidenceThumb render test)
Task 2: complete (commits 07d4118..2a29641, review clean; Minor: left/top widening untested, effect reads state.scene.layers)
Task 3: complete (commits 2a29641..9e426eb, review clean; Minor: redundant not used_only on pins, comment placement in import_dict)
Ruling (T4): accept the extra empty-state copy "Every clue is marked used. Switch on Show used to see them." — without it a fully-used list reads as "No clues logged yet", which is false — cost if wrong: one string.
Ruling (T4): UI click paths (Show used toggle, Mark used hides row) untested in vitest (no DOM lib); add a Playwright e2e in the final fix wave with fakeApi evidence — cost if wrong: an untested click path.
Task 4: complete (commits 9e426eb..a286c87, review clean; Minor: showUsed=true path + dimming untested -> final-wave e2e; double-toggle rollback flicker; test string nit)
Ruling (T5): stale test name test_a_puzzle_that_is_not_a_mini_keeps_the_four_column_table — leave, raise with user at the end (naming rule: rename needs clearance) — cost: a misleading test name until then.
Task 5: review Needs fixes (Critical): CONTRIBUTION_WIDTH=4 band (promote opens 4 cols, demote deletes 4) vs 5-name header -> new Table covers solver's first grid column on promoted tabs. Also found by controller: spec's Task 6 upgrade (insertRange over Table rows only) would TEAR the solver grid at E+ (rows in the table shift, rows above/below don't). PAUSED for user decision on upgrade method + band width (CLAUDE.md: behaviour change -> ask).
User decision 2026-12-19: whole-column insert for upgrade; band follows Table width. Spec+plan amended 4ce211e4. Task 5 fix round 1 dispatched (resumed a68a86d), FIX_BASE 04fd2ef2.
Task 5: fix round 1/5 (2 addressed, 0 open; commits 04fd2ef..449ce83)
Task 5: complete (commits a286c87..449ce83, review clean after 1 round). Minor deferred: promote docstring says cols E+ (now F+); long docstring lines; CONTRIBUTION_WIDTH name loose (=4 legacy/safe; rename needs user); stale test name (rename needs user); solver column literally named "Image" after Content would read as upgraded (hand-test note).
Ruling (T6): upgrade insert = insertRange one column, rows Table-header..rowCount, shift COLUMNS — a whole sheet column would shift the bot's fixed-position frozen header (J1 solution, J3 feeds, band to Q) — cost if wrong: solver content right of Q in header rows doesn't move (rare). Plan/spec amended 4ba21c96. Tell user at end.
Task 6: review Needs fixes (Important: retry_ambiguous on insert; extra read per render -> memo). Fix round 1 dispatched (resumed a22ba49), FIX_BASE 28b739b3. Minor deferred: header 'Image' value-only styling -> live check 2; updateTable/partial insertRange through Table -> live check 1.
Task 6: fix round 1/5 (5 addressed, 0 open; commits 28b739b..bd2d828)
Task 6: complete (commits 4ba21c9..bd2d828, review clean after 1 round). Minor deferred: transient header-read failure memoised until restart; tableId None key.
PENDING user question (2026-12-19): Image column only once evidence with an image is attached to that puzzle? If yes: new roll-ups created at 4 cols again; upgrade only when target has image evidence; memo must NOT record "legacy + no image evidence yet" as decided. Final review waits on this answer.
User answer 2026-12-19: YES — Image column only once a roll-up has an image. Spec/plan amended caf72a8f; Task 7 added.
Task 7 dispatched (resumed a22ba49), BASE caf72a8f.
Task 7: review dispatched (opus, background).
Task 7: complete (commits caf72a8..408a030, review clean). Minor (to final wave, plain bug vs spec): has_image from input evidence not rendered rows -> image of non-informs source upgrades a roll-up showing no image; fix: compute from rows. Minor: Table created in same render -> column one refresh late (self-corrects).
Deferred to final wave: Playwright e2e for Show used / Mark used (T4 ruling).
Final review: Ready after fixes. Critical: compact target tabs (default layout) — insert from header_row tears solver grid (rows 0-3 have solver cells at E/F+); demote then pastes header over solver cells. Important: has_image from input evidence. Minors to fix: empty-state copy, _band_width_of comment, import_dict comment placement, promote docstring E+, Playwright e2e.
Ruling (final): compact tabs insert from row 0 (whole column), full tabs from header_row — compact header occupies only col B (no bot cell at >= key_col+4 above the Table), so a whole-column insert moves no bot cell and keeps demote's cut (B -> col w) landing on the inserted blank column — cost if wrong: a compact bot cell shifted one column (live check).
Ruling (final): empty-state copy -> "Every clue is used. Switch on Show used to see them." shown whenever items exist but none are shown (filters too) — the old text was false in two cases — cost: one string.
Ruling (final): "N items (M used hidden)" count — not built (optional, not asked for).
Fix wave dispatched (opus), FIX_BASE 408a0302.
Pre-flight 084 on TEST DB (staging): 0 rows (user, 2026-12-19). Live pre-flight still owed before main.
Ruling (final wave): filter-with-no-matches keeps its pre-branch copy 'No clues logged yet' (my two item-3 instructions conflicted; pre-existing behaviour, out of scope) — cost if wrong: a pre-existing misleading message stays. Fix wave commits 408a030..e14f20e; re-review dispatched.
Final re-review: Approved (fix wave 408a030..e14f20e). Minor deferred: fakeApi PATCH without used -> 400 (server accepts).
