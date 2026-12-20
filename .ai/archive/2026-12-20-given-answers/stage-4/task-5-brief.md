### Task 5: Docs, hand-test script, gates

**Files:**
- Modify: `docs/user-guide.md`, `docs/commands.md`, `AGENTS.md`, `docs/PLANS.md`

- [ ] **Step 1: `docs/user-guide.md`**: "Given answers" leads with the dashboard way (the panel), the *From Discord:* lines after; remove the "arrives in a later release" sentences. Build-check the guide. If the guide's generated screenshots should gain the panel, add the shot to `ops/guide-screenshots` and say so; otherwise note it as owed.
- [ ] **Step 2: `docs/commands.md`**: beside `!rebuild_matching`, that the dashboard's "Rebuild tab" does the same for a puzzle.
- [ ] **Step 3: `AGENTS.md`**: the panel's decisions live in `frontend/src/lib/givenMatching.ts`; the rebuild route awaits the refresh with no puzzle lock.
- [ ] **Step 4: `docs/PLANS.md`**: "Given answers, stage 4: to check on test", written from the code and marked as not run: the button's presence rules; each tap rule; the row menu; over-fill; the expected edit; a failed request (stop the bot mid-action); two tabs open (one follows the other); a second person deleting the selected answer; a phone; an organiser's "Rebuild tab" and a non-organiser not seeing it; the sheet and Discord agreeing with the panel after each; ten quick placements and what the server load page shows (each placement is one board push, and every open tab refetches the board).
- [ ] **Step 5: Final gates**; report each result line and the skipped counts.
- [ ] **Step 6: Commit** (`docs(answers): given answers stage 4: the dashboard panel, hand-test script`)
- [ ] **Step 7: Stop.** Report what was built, the gate results and the commit ids.
