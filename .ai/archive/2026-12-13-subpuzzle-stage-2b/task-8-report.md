# Task 8 report
Commits: 75d30b8c docs(guide) ; docs: commands/README/dashboard ; docs(plans) (HEAD, see git log).
Gates: pytest 5646 passed 0 skipped (2 pre-existing re.sub warnings); ruff clean; basedpyright 0 errors; vitest 892/0 skipped; npm run build ok; guide-lib vitest 8 passed; node build-guide.mjs ok; check-2a.sh post on local puzzlebot_test (MYSQL_ARGS override): all empty. New Expect-vs-minis query parsed and run locally: no rows.
Notes:
- Guide page renamed "Puzzles with minis"; RENAMED_IDS/RENAMED_PAGES forward "minimetas". Pictures 05 and 10 committed; 11 other regenerated pictures differed (pixel diffs, drift outside this branch) and were restored, not committed. Shoot log: no unmocked API calls, one 401 console error (pre-existing style).
- Code vs plan: Evidence picker (boardPuzzles.evidenceTargetOptions) never offers a mini or the parent, so both refusals are unreachable by clicking; hand-test check 11 says so.
- Guide describes the add-mini box without quoting its placeholder, which still reads "New mini-puzzle name…" (deferred minor).
- Production docstrings of solve_mini/list_minis still say "minimeta" (not changed; listed in PLANS).
- Closed "seen and left" items struck through: delete_puzzle in mini thread, remove_minimeta on promoted parent, last-mini badge, Convert to meta/convert_to_type refusal, duplicated refusal sentences.
- Hand-test script is unrun (stated at its top).
