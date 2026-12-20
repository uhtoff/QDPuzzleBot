### Task 7: Docs, the hand-test script, final gates

**Files:**
- Modify: `docs/commands.md`, `docs/user-guide.md`, `AGENTS.md`, `docs/PLANS.md`

- [ ] **Step 1: `docs/commands.md`**: the four commands with usage and one example each.

- [ ] **Step 2: `docs/user-guide.md`**: a short "Given answers" item, dashboard way first, a *From Discord:* line after. Say what they are for in one sentence (a puzzle that hands you a list to sort onto its minis) and that sorting them arrives in a later release. Build-check the guide: symlink the main checkout's `frontend/node_modules` into the worktree, `node build-guide.mjs` from `frontend/`, remove the symlink.

- [ ] **Step 3: `AGENTS.md`**, under "Database & migrations":

> A puzzle's given answers (`puzzle_answers.given = 1`) load into `PuzzleData.given_answers`, never `answers`. Any SQL on `puzzle_answers` must say which it wants. Code from before migration 081 reads them as the puzzle's own answers: once a site holds given answers, fix forward, never roll back.

- [ ] **Step 4: `docs/PLANS.md`**: a "Given answers, stage 1: to check on test" block. State at its top that the setup was written from the code and has not been run. Setup: a scratch hunt, `!p Soup Test`, `!add_mini Oxtail`. Checks, numbered, each with what to do and what should be seen; do 3, 4 and 5 first (they rest on behaviour the suite only reaches through a mocked Discord or a local database):

1. Pre-flight and post-check queries from the migration header, on test, with their expected results.
2. `!add_given` with six lines: reply "Added 6 given answers."; `!given` lists six in order.
3. The puzzle's pin, board card and sheet header still read unsolved, 0 of 1.
4. `!solve PLUM`, then `!unsolve`: after each, `!given` still lists six.
5. `!add_answer` / `!remove_answer` on the puzzle: `!given` still lists six, and `!answers` never shows a given one.
6. `!add_given` repeating two of them: the question names both; "Add without duplicates" adds only the new ones.
7. `!add_given` in Oxtail's thread: refused with the mini message.
8. Dashboard drawer: the six show; paste three more and they appear at once; edit one; remove one; reload and the list is as left.
9. A second dashboard tab shows each change without a reload.
10. `!remove_given 2`, `!edit_given ARIEL = ARIEL B`: replies as in the table.
11. The hunt's Matching panel and Meta Matching tab show no given answer anywhere.
12. Delete the puzzle: no error; the post-check count for it is 0.

- [ ] **Step 5: Final gates**

```bash
timeout 600 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1
```
```bash
pipenv run ruff check
```
```bash
pipenv run basedpyright bot/
```
Expected: all tests pass with the skipped count unchanged from `staging`; no ruff findings; 0 basedpyright errors. `npm test` and `npm run build` were run in Task 6; re-run if anything in `frontend/` changed since.

- [ ] **Step 6: Commit** (`docs(answers): given answers stage 1: commands, guide, the store rule, hand-test script`)

- [ ] **Step 7: Stop.** Report what was built, the gate results and the commit ids. Merging to `staging` and pushing are the user's calls.
