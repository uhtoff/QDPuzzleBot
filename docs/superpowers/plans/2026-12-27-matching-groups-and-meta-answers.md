# Matching groups and meta answers: implementation plan

**Spec:** docs/superpowers/specs/2026-12-27-matching-groups-and-meta-answers-design.md
Executed in one session, test first, one commit per task.

- [x] **1. The rule (Python).** `placements.plain_group_ids(memberships)`; `is_unassigned(..., in_plain_group=False)`;
  board payload uses it (`bot/web/data.py`). Tests: `test_placements.py`, `test_build_board.py` (plain, pooled in a
  targeted group, informs only, part-placed).
- [x] **2. The sheet.** `assigned_to_text` gives group names and `Meta answer`; `MatchingLayout.meta_box`; formulas;
  box and grey rule written by `ensure_matching_tab` and `write_matching_header_rows` (box value kept, the grey rule
  found by its formula wherever its row has moved). A given-answers tab is unchanged.
- [x] **3. The panel.** `MatchRow.groupIds`, `plainGroups`, group ops and their undo, `huntTotals(scope)`; chips on
  the Arrange board follow rule 1.
- [x] **4. Guide, AGENTS.md, guide fixtures; full checks; browser check of the panel.**

## Review focus

- A tapped group that is empty (its code is in no puzzle's rounds).
- A multi-answer puzzle with an unplaced answer in a plain group: its chip must show somewhere on Arrange.
- An unticked box surviving a rebuild; a second rebuild not adding a second grey rule.
- Undo after a group tap must not clear a meta placement.
