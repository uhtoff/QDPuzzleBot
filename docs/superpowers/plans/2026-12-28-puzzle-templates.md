# Puzzle templates: implementation plan

**Goal:** add a ready-made puzzle-type sheet to a puzzle, from Discord and the dashboard.
**Spec:** `docs/superpowers/specs/2026-12-28-puzzle-templates-design.md`. Built inline, 2026-12-28,
for staging, so that the templates' author can try it there.

1. **Rules** (`bot/core/sheet_templates.py`, pure): `Template(page_id, title)`; `offered(sheets)`, the
   visible tabs in tab order; `matching(templates, wanted)`, exact names, else names containing it.
2. **Service** (`puzzle_service.py`): `list_templates()` (cached five minutes; `[]` when
   `config.template_spreadsheet` is unset) and `add_template(guild, hunt, puzzle, template_id, added_by=)`.
   Lock in `sheet_ops.add_template`; sentences in `refusals.TEMPLATE_REFUSALS`.
3. **Edges:** `!add_template [name]`; `GET /api/sheet-templates`; `{"template": id}` on
   `POST /api/puzzles/<id>/sheets`.
4. **Drawer:** an "Add a template" menu under the Add row, absent when there are no templates.
5. **Docs:** commands, user guide, AGENTS.md, a hand test.

Tests that matter: hidden tabs are never offered; the copy goes to the puzzle's own spreadsheet, right
after its tab, with a title that `register_tabs.is_registered` accepts; a failure after the copy removes
it; a solved puzzle refuses; bang and web both go through `sheet_ops.add_template`; a picture of the menu
at phone width.
