# SDD ledger — plan: docs/superpowers/plans/2026-12-12-subpuzzle-tag-stage-2a.md

Worktree: /home/russ/projects/puzzbot/.claude/worktrees/subpuzzle-stage-2a (branch subpuzzle-stage-2a, off staging 66a08f41)
Spec: docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md (read; "Stage 2" + "Stage 2 rulings"). Do not push; user reads first.
User 2026-12-12: plan agreed, subagent-driven. Models: implementers sonnet (Task 4 opus); task reviewers opus; final review fable.
Tools in the worktree: /home/russ/projects/puzzbot/.venv/bin/python -m pytest|ruff|basedpyright (basedpyright --pythonpath that python).
Constraints file handed to every agent: <workspace>/constraints.md

## Pre-flight scan

| Tasks | Produces / consumes | Found |
|---|---|---|
| 1 self | 6 live tests vs hydrators, 2 SQL fns, get_children, get_subpuzzle_members | agree |
| 2 self | 4 tests vs SQL rule | test 2 names "the chat lookup" loosely; implementer locates it (data.py _CHAT_LOOKUP_COLS) |
| 3 self | 3 tests vs read sweep | agree (names corrected to solve/unsolve before commit) |
| 4 self | tests vs contribution branch, members, refresh_parent_rollup | Files lists _feeders_of but no interface changes it -> R2 |
| 5 self | 6 tests vs 4 statements + checks | agree |
| 6 self | tests vs guards/upkeep | "awaited/called" on sync TagGroupJsonDb.commit -> "called" |
| 7 self | docs + gates | agree |
| 1 -> 3 | T1 re-bases get_children/is_minimeta on tags; existing live-DB tests that make column-only minis are only swept in T3 | GAP -> R1 |
| 1 -> 2,3,4 | mini_of, mini_group_id, is_mini_sql, mini_parent_sql, get_subpuzzle_members | agree |
| 3 -> 4 | T3 leaves refresh_minimeta calls; T4 replaces them | agree |
| 4 -> 5 | code keys rollups by tag_group_id; migration moves rows | agree; 079 is applied to the shared puzzlebot_test (as 078 was) |
| 3,4 -> 6 | mini_of guard in tag_with_edge/create_mini; refresh_parent_rollup exists | agree |
| spec vs plan | spec: parent is_target; plan: is_target stays visible-only | user-approved with the plan (call 1) |

Ruling R1: Task 1 runs the FULL suite before committing and repairs any pre-existing test that fails only because it builds a mini by column alone and reads it back through the store (add the group + subpuzzle tag rows to that test's setup; no assertion changed; listed in the commit message) — the suite must be green at every task boundary — costs a little of Task 3's sweep done early.
Ruling R2: _feeders_of needs no code change (it reads get_children, tag-based after Task 1); Task 4 only corrects its comment if false — no interface in the plan changes it — none.

## Tasks
Task 1: dispatched (sonnet), base 66a08f41.
Task 1: implemented b7a5b5cc (base 66a08f41), DONE_WITH_CONCERNS; full suite 5481 passed/0 skipped; in review (opus).
Ruling R3: the batch-hydration query-count assertion 5 -> 6 is accepted — the plan adds one per-batch hydrator, so the pinned count is the contract that changed; the property (fixed, not per row) is kept — if wrong, fold mini_of into the tags query.
Ruling R4: mini_of / mini_group_id added to _UNSTORED_SETTING_KEYS (bot/cogs/puzzles.py) is accepted — an existing test requires every SPECIAL_ATTR there — none.
Task 1 review (head b7a5b5cc): Needs fixes. I1: test_file_owner_and_top_level_lookup… get_file_owner assertion cannot fail (P inserted before C, so ORDER BY id LIMIT 1 returns P under any filter) -> fix round 1. Commit message lists the per-test changes (checked: ⚠️ closed). RED-after-implementation noted, not actionable.
Task 1: minor (deferred): construct_puzzles docstring still says "fixed 5 queries"/"five hydrators" -> folded into fix round 1 (false comment).
Task 1: minor (deferred): test 4 adds an unneeded 'target' tag row for X.
Task 1: minor (deferred): subpuzzle_sql helpers hard-code inner aliases st/sg; a caller alias 'st' would mis-bind — docstring note.
Task 1: fix round 1/5 (2 addressed, 0 open — file-owner test now falsifiable; docstring count; commits b7a5b5c..7f3f0e1)
Task 1: complete (commits 66a08f4..7f3f0e1, review clean)
Task 2: dispatched (sonnet), base 7f3f0e19.
Task 2: implemented cbd93aa2 (base 7f3f0e19), DONE_WITH_CONCERNS (4 existing test files re-pointed; no mutation run); 5485 passed/0 skipped; in review (opus).
Task 2 review (head cbd93aa2): Needs fixes. SQL conversion complete and correct (no site left on the column). I1: before/after whole-payload equalities in test_subpuzzle_hidden_web_live_db.py (board, page keys) replaced by partial literal checks; new test 4 not whole-structure -> weakened coverage. I2: get_puzzle_urls_for_hunts check asserts nothing (fixture has no urls). -> fix round 1.
Task 2: minor (deferred): api.py:575 filter tested via a copy of its comprehension (api code unchanged; guard is upstream).
Task 2: minor (deferred): no tag-only behavioural test for the mini-image query (data.py ~215), activity-slots filter (~238), find_puzzle_by_sheet ORDER BY (~126/136) — asked for in fix round 1 where cheap.
Task 2: minor (deferred): `from bot.store import` placed mid bot.core imports in data.py.
Task 2: fix round 1/5 (2 addressed, 0 open — whole-payload equalities restored against a literal from 7f3f0e19 and column-cleared twin; urls + mini-image covered tag-only; commits cbd93aa..d0ba8f9). Activity-slots filter left without a behavioural test (no observable payload effect, implementer's reason).
Task 2: minor (deferred): _norm maps any value equal to a fixture id (latent collision with small ints); _cleanup deletes media rows by fixed path 'wm-fixture.png'.
Task 2: complete (commits 7f3f0e1..d0ba8f9, review clean)
Task 3: dispatched (sonnet), base d0ba8f9b.
Task 3: implemented e2b8590f + d0b7927b (base d0ba8f9b), DONE_WITH_CONCERNS; 5490 passed/0 skipped; in review (opus). Suite is red between the two commits (fixture inputs) — accepted, they merge together.
Ruling R5: create_mini sets mini_of at construction as well as after the tag write — the sheet code reads mini_of before the tag exists (plan Review Focus 1 is the same hazard) — if wrong, a new mini's tab is built as an ordinary puzzle's.
Task 3 review (head d0b7927b): Needs fixes. Production sweep complete and correct; test sweep kept every mini a mini. I1: tests/test_minimeta_service.py test_parent_puzzle_id_defaults_none had its assertion swapped to mini_of (column-default assertion gone, name false, commit message says "no assertion changed"). Spec gap: comments at puzzle_service.py ~2693 and ~3349 still name the column, ~3349 now false. -> fix round 1 (comments folded in).
Task 3: minor (deferred): test_a_tag_only_mini_is_treated_as_a_mini_by_solve passes via feeds_targets too; does not pin _enter_solved's own parent lookup — Task 4 replaces that lookup's call (refresh_parent_rollup), whose test pins it.
Task 3: minor (deferred): stale comments in tests/test_minimeta_parent_deletion.py:3-6, tests/test_make_target_teardown_e2e.py:258, bot/web/data.py ~976 — folded into fix round 1.
Task 3: fix round 1/5 (3 addressed, 0 open — column-default assertion restored + record corrected; false comments reworded; commits d0b7927..e5b7efd)
Task 3: complete (commits d0ba8f9..e5b7efd, review clean)
Note: commit trailers use the session's attribution line (Claude Fable 5.2) as instructed by the controller; a re-reviewer flagged that its own reminder names another model — no action.
Task 4: dispatched (opus), base e5b7efdd.
Task 4: implemented 7f78d26c (base e5b7efdd), DONE_WITH_CONCERNS; 5508 passed/0 skipped; rollups FK cascade confirmed on this DB; in review (opus).
Ruling R6: delete_mini on the LAST mini of an unpromoted parent demotes the parent's tab instead of refreshing (the hidden group and its rollups row are already gone) — spec "The Minimeta group": when the last mini is deleted the tab goes back to the ordinary layout; hand-test check 10 — if wrong, a stale mini row stays on the tab.
Ruling R7: in convert_to_puzzle / _demote_group_target the parent refresh runs after _demote_tab_if_promoted, not straight after _rehome_minis — plan call 7 needs the table back after the demote — none.
Note: brief said eight refresh_minimeta call sites; there were seven (plan miscount).
Open for review: a parent with no google_page_id now raises in the refresh (stale badge) where refresh_minimeta returned silently.
Task 4 review (head 7f78d26c): Needs fixes — one plan-mandated Important. No deadlock, no row loss, re-pointed tests keep coverage, 7 call sites confirmed.
 I1 (plan-mandated): select_rollup_members is also the read path of GET /api/rollups/<id>/answers (dashboard group answers panel, BoardGroup.tsx), so minis now appear in that panel for a visible group whose target has minis — conflicts with "nothing on screen changes but the roll-up table's rows".
Ruling R8: the endpoint keeps today's membership (no minis) in 2a; only the sheet render gains minis — the 2a constraint the user agreed is "no screen change"; whether the panel should list minis is a 2b question for the user — costs one call-site change to flip later. -> fix round 1.
Task 4: minor (deferred, TELL USER): a parent with no google_page_id (tab mode, its own tab creation failed) now shows a stale badge and a reconcile failure line where the old path silently marked ok.
Task 4: minor (deferred, TELL USER): a promoted parent (visible group's target) no longer carries its own per-puzzle rollup_stale/rollup_error in the board payload; the group badge carries it (one table, one row).
Task 4: minor (deferred): mixed state (minis still in the hidden group while a visible group targets the parent) drops those minis' rows — Task 6 closes the known source (_promote_group_to_target reuse), Task 5 statement 1 merges existing rows; final review to confirm no other source.
Task 4: minor (deferred): evidence routed to an unpromoted parent now renders on its table; cascade proved in two halves not end to end; redundant `mini_group_id is not None` guard; 'Minimeta' literal in SQL.
Task 4: minor: "2 warnings" in the full-suite line unidentified -> asked in fix round 1.
Task 4: fix round 1/5 (1 addressed, 0 open — answers endpoint calls select_group_members (no minis), sheet render keeps select_rollup_members; real-route test; commits 7f78d26..e01a069). The 2 warnings are discord.py escape_markdown DeprecationWarnings from tests/test_change_add_solution_impl.py, present at base.
Task 4: minor (deferred): TestAnswersPanel patches bot.store.*JsonDb.get_by_attr at the source module (works because api.py reads them as bot.store attributes).
Task 4: complete (commits e5b7efd..e01a069, review clean)
FOR 2b / USER: should the dashboard's group answers panel list a promoted puzzle's minis, as the sheet table now does? (one call-site change)
Task 5: dispatched (sonnet), base e01a0690.
Task 5: implemented 72798817 (base e01a0690), DONE_WITH_CONCERNS; 5515 passed/0 skipped; applied to local DB (078 + 079), post-check empty; in review (opus). Concerns: statement 2 relies on FK cascade for tags; statement 1 plain UPDATE; brief's mutation replaced by two others.
Task 5 review (head 72798817): Needs fixes. SQL correct, re-run safe, MySQL-8-shaped. I1: statement 2 omits the brief's explicit tags delete and relies on an FK cascade that is inferred, not guaranteed, on test/live. -> fix round 1, with minors folded in: solved decided by p.solve_time not p.solved (statement 4 + CHECK); CHECK misses NULL status (use <=>); overclaiming test comment (~:313); AGENTS.md list placement.
Task 5: minor (deferred): the ORDER BY (…='Minimeta') term in statement 3 is dead within one run (kept as a guard; plan's mutation step was unachievable — plan defect, noted).
Task 5: minor (deferred): test name test_rerun_moves_a_late_puzzle_keyed_row describes a drop (name from the plan).
Task 5: note: statement 1 fails loudly on a mini with two subpuzzle tags — pre-flight (b) (078's CHECK) catches that state first; accepted.
Task 5: fix round 1/5 (5 addressed, 0 open — explicit tags delete (2a) before the group delete, load-bearing test; status from p.solved; NULL-safe CHECK; comment; AGENTS list; commits 7279881..87d3fc2). migrate.py records no checksum; 079 re-run by hand locally, post-check empty.
Task 5: minor (deferred, TELL USER): the two derived-table DELETEs (2a, 3a) have only run on local MariaDB; MySQL 8.0 (CI) is unverified until CI runs after a push. Test and live are MariaDB, so the deploy itself is not at risk; a red CI on 079 would need a syntax follow-up.
Task 5: minor (deferred): AGENTS.md live-DB list has older ordering slips (test_parent_rollup_live_db.py alone on its line; test_mini_of_hydration after test_multi_team) -> Task 7 tidies.
Task 5: complete (commits e01a069..87d3fc2, review clean)
Task 6: dispatched (sonnet), base 87d3fc2d.
Task 6: implemented e91e6e0b (base 87d3fc2d), DONE_WITH_CONCERNS; 5539 passed/0 skipped; in review (opus). Beyond brief: tag_edge_only refuses a mini; link_informs_for_evidence skips a mini source; !sync skips minis and reports the count; 3 existing tests changed (test_service_placements: a mini's tag now raises).
Task 6 review (head e91e6e0b): Needs fixes. Service changes correct; every tag_with_edge caller covered on the bot side.
 I1: dashboard shows raw slugs mini_no_tags / mini_of_a_mini — frontend/src/api.ts friendlyError not extended (api.ts missing from the plan's file list: plan defect).
 I2 (beyond brief): link_informs_for_evidence skips a mini source silently -> evidence routed from a mini is stored but shows on no table, no feedback.
 Spec gap: !sync skip-and-report has no test.
Ruling R9: add the two slugs to friendlyError with the brief's sentences (two case lines + vitest); this is the one frontend edit in 2a — a refusal must be readable; plan call 8 ("frontend not touched") gives way — none.
Ruling R10: evidence routed from a mini keeps showing on the target's table, WITHOUT giving the mini an informs tag: _render_rollup presents evidence whose source puzzle is a mini as a hunt-level ("free") row labelled with the mini's name (key informs:free:<eid>). Why: 2a must not lose something a solver sees today; the design forbids an informs tag on a mini. Costs if wrong: the row's key/label form; one branch to change. TELL USER (behaviour call: could instead refuse, or allow the tag).
Task 6: minor -> fix round 1: rename's hidden-group update unguarded after the puzzle commit; test_an_ordinary_puzzle_is_tagged_as_before swallows every exception; dead `and not puzzle.mini_of` condition in tag_with_edge.
Task 6: minor (deferred): _MINI_REFUSALS dict in both cogs/puzzles.py and web/actions.py (web copy redundant once friendlyError has the slugs; keep `message` in the 409 body). A hidden group made for a solved parent with solve_time None is 'solved' with no time.
Task 6: fix round 1/5 (6 addressed, 0 open — friendlyError cases + vitest; mini evidence rendered as a free row named after the mini; !sync skip test; rename best-effort; no swallowed exception; dead condition gone; commits e91e6e0..1f08d11). 5543 passed/0 skipped; vitest api.test 15 passed; tsc clean.
Task 6: minor (deferred): evidence from a NON-mini source with no informs edge (untagged later, or deleted source) is stored but shown on no table — pre-existing, same class of drop; for the user to know.
Task 6: complete (commits 87d3fc2..1f08d11, review clean)
Task 7: dispatched (sonnet), base 1f08d11f.
Task 7: implemented 07df9958 (base 1f08d11f), DONE_WITH_CONCERNS (some hand-test steps marked unconfirmed from code); gates: 5543 passed/0 skipped, ruff, basedpyright 0, vitest 852, tsc clean; in review (sonnet).
Task 7 review (head 07df9958): Needs fixes (11 Important, all text edits; findings in task-7-review.md). Record complete; script not runnable in its stated order (checks 11-15 rest on state checks 7/10 destroy; check 14's reply cannot appear because !sync never sees a thread mini; two queries and the 079 re-run command missing); one bot/ comment edit (web/data.py ~979) misleading. -> fix round 1.
Ruling R11: the !sync mini skip stays as a guard although a thread mini never reaches it (category.channels holds no threads); documented as such — removing it is churn — none.
Task 7: fix round 1 implemented 0a1086d7 (base 07df9958); 5543 passed; scoped re-review running alongside the final whole-branch review (residuals fold into the single final fix wave).
Task 7: fix round 1/5 (11 addressed + minors, 0 open — script reordered with State-now lines, queries in full, 079 re-run command, !sync check corrected, Open-for-you block; commits 07df995..0a1086d)
Task 7: minor (deferred -> final fix wave): check 11's failure route says "solve a mini" on Parent whose minis are all solved (use Plain Mini; then check 15 "(one mini, now solved)"); setup's id query should also fetch Mini One / Mini Two ids. Text in task-7-rereview.md.
Task 7: complete (commits 1f08d11..0a1086d, review clean)
FINAL REVIEW: dispatched (fable) over 66a08f41..0a1086d7; report to final-review.md.
FINAL REVIEW (head 0a1086d7): With fixes. Findings in final-review.md. Deploy order safe; back-out holds; no reader missed; tags has KEY PuzzleID(puzzle_id) so the board subqueries are index probes; no lock nesting; both entry points reach the service; 079 safe on the live-data facts. Deferred minors: none must be fixed before merge. Rulings: none overturned.
 F1 (CRITICAL): _rehome_minis finds minis with get_children (tag-based since Task 1) AFTER its callers have broken the tag->target link: convert_to_puzzle (group deleted first) orphans the minis; _demote_group_target (target set to 0 first) leaves them in the group, so after a swap they become the NEW target's minis; swap with old_target="delete" deletes the old target alone. Hidden by tests/test_subpuzzle_promotion.py mocking get_children unconditionally.
 F2 (Important): 079 CHECK compares hidden group solve_time with the puzzle's exactly, but _enter_solved stamps the group with its own now() and a later answer restamps only the puzzle -> CHECK goes noisy after any parent solve.
 F3 (Important): !rebuild lists groups via get_all (no hidden groups), so it never re-renders an unpromoted parent's table; hand-test check 7 (hunt 187) says it does.
 F4 (Minor): 079 statement 1 would match a hidden group with target_puzzle_id 0. F6 (Minor): PLANS built entry says 13 commits and that the table stays after convert back (false until F1 fixed). F5: back-out costs (extra answer rows of a mini and mini-evidence rows are dropped by the old code) — record only.
Ruling R12: F2 fixed in code — the hidden group's solve_time is the puzzle's solve_time (set in _enter_solved and wherever the puzzle's solve_time is restamped); the CHECK stays exact — the CHECK is what this deploy and stage 3 rest on — none.
Ruling R13: F3 fixed in code — hunt-wide !rebuild also refreshes every puzzle with minis that is not a visible group's target (refresh_parent_rollup), failures reported like a group's — gives the owner the hunt 187 check and an organiser a remedy for a stale parent table; costs one more refresh per unpromoted parent per !rebuild.
Single final fix wave dispatched (opus), base 0a1086d7: F1, F2, F3, F4, F5 (record), F6, Task 7 rereview minors.
Final fix wave: commits 0a1086d..dca8d9a (b697a5dd F1, afe2b113 F2, 82d83701 F3, 5b192210 F4+CHECK, dca8d9a7 docs); 5555 passed/0 skipped, ruff clean, basedpyright 0; DONE_WITH_CONCERNS (trailer names differ across commits; 079 statement 2 still deletes a target-0 hidden group with its minis' tags — reported by the new CHECK part / 078 CHECK; test_subpuzzle_hidden_live_db.py missing from the AGENTS.md list). Scoped re-review dispatched (opus).
Final fix wave re-review (head dca8d9a7): all F1-F6 + script fixes ADDRESSED, no new Critical/Important. Four F1 paths traced by hand; live tests re-run by the reviewer: 4 passed.
Controller docs commit 3fb42895: 079 header + hand-test check 2 say a 'subpuzzle tag without target' CHECK row is not repaired by a re-run (re-reviewer's out-of-scope note). Comment/doc only; migration tests 9 passed.
Residual for the user (not fixed): a target swap whose mini-move hits a DB error half-way carries on and the unmoved minis become the new target's (pre-existing error handling; 078 CHECK reports it); tests/test_subpuzzle_hidden_live_db.py missing from the AGENTS.md live-DB list; PLANS built entry says 20 commits, branch has 21; commit trailers name different models across commits.
STATE: branch subpuzzle-stage-2a @ 3fb42895, 21 commits over staging 66a08f41. NOT merged, NOT pushed. Workspace kept until merge.
USER RULINGS 2026-12-12 (after reading the result):
 U2: "Puzzles linked by a subpuzzle tag should only put their answers in their own target's rollup; they will never be assigned elsewhere." -> the dashboard answers panel for the parent's group IS that roll-up: it lists the minis (REVERSES R8). And a mini never renders in any other group's roll-up (contribution_rows hard rule; the pinned "subtree Feeder" case for a foreign mini becomes "no row").
 U3: "Evidence assigned from a mini acts as if it's assigned by the main puzzle; if that's silly just refuse it." -> build it (REPLACES R10): effective source = the mini's parent for link, unlink and render; stored source stays the mini.
Ruling R14: a mini's evidence assigned to its OWN parent stays a free row named after the mini on the parent's table (a puzzle does not inform itself; an unpromoted parent's group is hidden and takes no visible tag) — told to the user, who may prefer to refuse that case — one branch.
Follow-up wave dispatched (opus), base 3fb42895.
USER 2026-12-12: confirmed U2's reading — the "View aggregated answers" box in a group's header lists the minis' answers with the other members', same as the sheet table ("Makes sense yes").
USER 2026-12-12: minis should not be offered in the puzzle list for assigning evidence TO them. Checked by reading: the Evidence "Assign target…" picker uses puzzleOptions(detail.board) = top-level board puzzles only, so minis are not offered. The server does not refuse a mini as an evidence target if sent directly — offered to the user, not answered; not built.
Follow-up wave: implemented 60d5e6d5 (A), ba8de606 (B), 78a53c58 (records), base 3fb42895; 5565 passed/0 skipped, ruff, basedpyright 0; DONE_WITH_CONCERNS (a mini with a LEGACY informs tag loses its own row and its clues show only if the parent has an informs tag there; !clue in a mini's thread is not auto-assigned via the parent's tag). In review (opus).
Follow-up review (head 78a53c58): Needs fixes; A1, A2, B1-B5, records all ✅. I1: a mini that already holds a legacy `informs` tag (live likely has some: main gives the mini the tag) loses its clues from the target's table — render remaps to the parent, parent has no informs tag there, mini's own row skipped by A2.
Ruling R15: the render rule for a mini's clue is one sentence — "it shows under its parent when the parent is an informs member of that group; otherwise as a row named after the mini; it is never hidden" (the reviewer's render-only fallback; no migration). Cost: a note typed beside the row is lost if the row's key changes when the parent gains the tag.
Also in fix round 1: minis filtered out of the non-mini half of select_rollup_members (box and table agree for legacy-tagged minis); a test pinning the parent's lock on link.
Follow-up: minor (deferred): no test for the one-lookup-per-source bound; one extra read per link/unlink.
Follow-up: fix round 1 (3 addressed, 0 open — a mini's clue is never hidden (parent if an informs member, else free row named after the mini); foreign minis out of the answers box; parent-lock test; commits 78a53c5..fb51c0c). Re-review clean (six cases walked).
Controller docs commit 0f588165: 079 header pre-flight (a) comment and hand-test check 1 agree (rows to note, not a stop). Comment/doc only.
Follow-up: minor (deferred): no single test combining a mini's member rows with its own-parent clue; unassigning a legacy-tagged mini's clue does not remove the mini's own old informs tag (shows nowhere).
STATE: branch subpuzzle-stage-2a @ 0f588165, 27 commits over staging 66a08f41. Controller's own run on head: pytest 5568 passed, 0 skipped. NOT merged, NOT pushed.
