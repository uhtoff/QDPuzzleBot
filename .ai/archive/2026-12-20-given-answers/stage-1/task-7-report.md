# Task 7 report

Commit d8ac8d58 on given-answers-1 (not pushed). Docs and AGENTS.md only.

Written:
- docs/commands.md: four rows after `!remove_answer` (usage + example each), and the four names added to the Solve row of the summary table.
- docs/user-guide.md: "### Given answers" at the end of the "Puzzles with minis" page (dashboard first, *From Discord:* line after); cross-reference added to the Discord page's "rest of the commands" paragraph. No headings renamed.
- AGENTS.md: the given-answers paragraph under "Database & migrations"; Live-DB test file list reflowed into two aligned columns, same order. File count before 42 (42 unique), after 42.
- docs/PLANS.md: "Given answers, stage 1: to check on test" block, placed before the Stage 2b block; 12 checks, "do 3, 4 and 5 first", states it was written from the code and not run, records branch/not merged/not pushed, stages 2-4 to come, fix-forward warning.

Gates:
- pytest: 5909 passed, 2 warnings in 56.52s (0 skipped)
- ruff check: All checks passed!
- basedpyright: 0 errors, 0 warnings, 0 notes
- npm test: 976 passed (81 files)
- npm run build: built in 4.11s
- node build-guide.mjs: finished, rc 0

Concerns: check 6 uses a third line (GOLF) so the list becomes seven; checks 8 to 10 counts follow from that (written in the script). Check 1's post-check must run before any given answer exists.

## Fix round 1

Check 9 now names its steps (add KILO, edit CAROL to CAROL TWO, remove DELTA); check 1 says the live post-check runs after the later live ship; check 8 says the chip opens a menu with Edit and Remove; checks 10 and 11 updated to match.

Given answers after each check:
- check 2: ARIEL, BAKER, CAROL, DELTA, EMBER, FLINT (6)
- check 6: the above plus GOLF (7)
- check 8: ARIEL, BAKER, CAROL, DELTA, EMBER TWO, GOLF, HOTEL, INDIA, JULIET (9) (added HOTEL, INDIA, JULIET; EMBER edited; FLINT removed)
- check 9: ARIEL, BAKER, CAROL TWO, EMBER TWO, GOLF, HOTEL, INDIA, JULIET, KILO (9)
- check 10: ARIEL B, CAROL TWO, EMBER TWO, GOLF, HOTEL, INDIA, JULIET, KILO (8) (position 2 = BAKER removed; ARIEL edited)
