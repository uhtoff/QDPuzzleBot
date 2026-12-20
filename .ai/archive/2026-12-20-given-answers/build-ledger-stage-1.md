# SDD ledger — plan: docs/superpowers/plans/2026-12-17-given-answers-stage-1.md
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/given-answers-1 (branch given-answers-1, cut from local staging 82eb6ac0)
Spec: docs/superpowers/specs/2026-12-17-given-answers-design.md

## Pre-flight scan
| Tasks | Produces / consumes | Found |
|---|---|---|
| 1 -> 3 | store: add_given_answers, update_given_answer, delete_given_answer, get_given_answers | names and return types agree |
| 1 -> 5, 6 | payload item {id, answer, position, feeds_nothing} | agree |
| 2 -> 3, 4, 5 | parse_given, duplicates, without_duplicates, find_given, GivenOnMini, TooManyGiven | agree |
| 3 -> 4, 5 | add_given_answers(hunt, puzzle, texts, *, by), edit_given_answer, remove_given_answer | agree |
| 1, 7 | both edit AGENTS.md (live-DB list; the store rule) | different sections, no clash |
| 1 | own text | consistent |
| 2 | own text | consistent |
| 3 | remove test reads text; impl says "from the store's current rows" | consistent if the test mocks get_given_answers; say so in the dispatch |
| 4 | own text | consistent |
| 5 | own text | consistent |
| 6 | Step 1 needs the user's answer on a mock-up | a user gate by the plan and the project rule |
| 7 | own text | consistent |

Ruling: run Tasks 1-5 without stopping; stop at Task 6 Step 1 for the user's mock-up answer — the plan and the project's standing rule both require it — costs a wait.

## Tasks
Env note: `pipenv run` fails in this worktree (no venv, no Python 3.12). Use PY=~/.local/share/virtualenvs/subpuzzle-stage-3-_PzkyRwr/bin/python ; `$PY -m pytest`, `$PY -m ruff check`, `basedpyright --pythonpath $PY bot/`.
Task 1: complete (commits 82eb6ac..cae52e6, review clean). Minor, carried to the final review: (1) add_given_answers is per-row atomic, not one transaction — Ruling: accept; the shared connection is autocommit by design (bot/store/__init__.py:172-182) — a failed paste may half-apply and a retry would then be asked about duplicates. (2) mysqldb.py:1301 placements join reads both kinds without naming `given` — add a comment. (3) FOR STAGE 2: the placements reconcile in commit (mysqldb.py:1571-1600) is keyed on answer_id only; scope to given = 0 before given placements exist. (4) AGENTS.md live-DB list columns need reflowing.
Task 2: complete (commits cae52e6..9919a72, review clean). Minor, carried to the final review: find_given test rows are already in position order (sorted() unexercised — use positions 2,3,1); no accent/whitespace duplicate test through duplicates(); isdigit quirk mirrored from find_answer (leave).
Task 3: complete (commits 9919a72..bed835f, review clean). ⚠️ store signatures: checked by grep of mysqldb.py:1327-1384 (match) and Task 1's review (writers scope on puzzle_id and given = 1). Minor, carried to the final review: edit/remove tests do not assert the reload; empty add still pushes the board; delete-returns-False and AnswerTooLong-on-edit untested.
Task 4: complete (commits bed835f..32ad9c6, review clean; full suite 5885 passed, 0 skipped). ⚠️ items accepted on the test evidence. Minor, carried to the final review: relock branches untested (puzzle deleted, became a mini, edit target changed); prompt truncation untested; `_too_long_given_text` in puzzles.py re-implements parse_given's splitting (better: AnswerTooLong carries the item); `!given` is refused while a write holds the lock (plan-mandated decorator). Copy calls by the implementer, accepted: edit cancel / too-long end "Nothing changed."; ambiguous/no-match send error then list as two messages.
Task 5: complete (commits 32ad9c6..32272f0, review clean; full suite 5909 passed, 0 skipped). Ruling: the three routes are ungated like the answer routes (any member who can see the hunt) — matches the Discord commands' "anyone" and the plan's "same permission as the answer routes" — if wrong, one census entry and a tier check. Minor, carried to the final review: `except LookupError` in _given_route is wide (catches KeyError); non-dict JSON body gives a 500; PATCH unknown id + duplicate text gives 409 not 404; PATCH/DELETE tests do not assert no audit on failure.
Ruling (Task 6): the implementer builds the section and its tests but does NOT commit, and renders before/after screenshots from the mocked dashboard; the controller serves them on the LAN and stops for the user's answer (plan Step 1; project rule) — the code may need rework after the answer.
Task 6: BUILT, UNCOMMITTED (working tree), implementer agent a2c7a8dea5a0a8bff. npm test 965 passed / 0 skipped, build clean. STOPPED at Step 1: mock-up served at http://192.168.44.254:8947/ (background task b72duburj; folder mockup/). Waiting for the user's answer. On yes: resume the implementer to commit, then review (BASE 32272f08). Concern to put to the reviewer: no jsdom/testing-library, so the six click-through tests are at the mutation-cache level + static markup. frontend/node_modules is a symlink to the main checkout (gitignored).
Task 6: user approved the layout ("Looks good", 2026-12-17); committed by the controller as e5ba4ed4 (BASE 32272f08). Review: Needs fixes — Important 1: three component tests assert values the test supplies. Fix round 1 dispatched to a2c7a8dea5a0a8bff (pure planners in lib/given.ts + tests; temp-id counter; toast at hook level). FIX_BASE e5ba4ed4.
Task 6: minor (deferred): rollback with overlapping mutations briefly undoes the later one; push-driven refetch can briefly show the old list (same as useSolvePuzzle); 409 reopen overwrites a second paste in progress; inline editor renders below the scroll box; chip aria-label does not say it opens a menu; JS/Python differ on exotic whitespace and ς/ſ (server re-checks).
Task 6: fix round 1/5 (3 addressed, 1 open — hook-level toast also fires on the two re-prompt 409s; commits e5ba4ed..8731f31). Round 2 dispatched to a2c7a8dea5a0a8bff. FIX_BASE 8731f31e.
Task 6: minor (deferred): an edit to the same or blank text now closes the editor silently; `send()` in the section shadows its own parameter name; planEdit sends untrimmed text (server normalises).
Task 6: fix round 2/5 (1 addressed, 0 open; commits 8731f31..a4d5dfb). npm test 976 passed, 0 skipped; build clean.
Task 6: complete (commits 32272f0..a4d5dfb, review clean after 2 fix rounds).
Task 6: minor (deferred): JSDoc at api.ts:68-70 now sits above givenErrorToasts instead of givenOptions; component click wiring has no DOM test (no jsdom in the project).
Task 7: built (commit a4d5dfb..d8ac8d5); gates: pytest 5909 passed 0 skipped, ruff clean, basedpyright 0, npm test 976 passed 0 skipped, build clean, guide build OK. Review: Needs fixes — hand-test check 9 leaves the list undefined so check 10 may not hold. Fix round 1 dispatched to ac473a02a6c4583d0. FIX_BASE d8ac8d58.
Task 7: minor (deferred): check 4's "channel moves to solved, sheet header shows PLUM only" is unverified against code (runtime behaviour; the script is marked as not run).
Task 7: fix round 1/5 (1 addressed, 0 open; commits d8ac8d5..4da1b89). Task 7: complete (commits a4d5dfb..4da1b89, review clean after 1 fix round). Task 7: minor (deferred): check 8's line in PLANS.md is ~150 chars, re-wrap.
FINAL REVIEW (opus, 82eb6ac..4da1b89): Ready after fixes. Important 1: web add route passes ", ".join(items) as audit detail; audit_log.detail is VARCHAR(255) under strict mode, so a 45-item paste's audit INSERT fails (swallowed, traceback logged). Fix wave (ONE fixer), FIX_BASE 4da1b89a: Important 1; JSDoc position in api.ts; a guard test that every SQL statement on puzzle_answers in bot/ names `given`; pure-rule tests that answer_count/derive_solution/answer_progress ignore given_answers; the too-long refusal names the item on the web too (plan Review Focus 3) via an exception carrying the item, replacing puzzles.py's duplicate splitter; PLANS re-wrap.
Ruling: doubled internal spaces in a given answer are NOT collapsed in this wave (parse_given uses normalize_answer, as own answers do) — changing it alters stored text and would differ from own answers; put to the user — costs: "BIRDS  NEST" pasted with two spaces is stored and shown with two.
Ruling: `given_answers: []` on every top-level puzzle (spec said "on a puzzle that has any") stands — one fixed shape is simpler for the dashboard and older extensions ignore the key — costs a few bytes per puzzle in the board payload.
Ruling: the remaining deferred minors are left as the final review triaged them (leave / later stage); T1(3) placements reconcile scope goes to the stage 2 plan.
FINAL FIX WAVE: complete (commits 4da1b89..46ca695; scoped re-review clean, 6/6 addressed, no new breakage). Gates at 46ca695c: pytest 5916 passed 0 skipped; ruff clean; basedpyright 0 errors; npm test 977 passed; build ok.
Ruling: item 4's test uses expected_answers = 3, not 2 — at 2 the solve_shortfall assertion could not fail — none.
ALL TASKS COMPLETE. Branch given-answers-1 = 82eb6ac0 + 11 commits, not merged, not pushed. Waiting for the user: merge to local staging and push (a push is a deploy to the test site).
