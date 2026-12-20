# Final fix report, given answers stage 4

Commits: 25df6d2d (code + tests), a2158973 (docs). Not pushed.

## Code
- C1: frontend/src/lib/givenMatching.ts `confirmedOps` (tap branch): returns the ops only if every op is a `place`, else `[]`. Test renamed "fill mode: re-derived; an answer a teammate already put there gives nothing (a confirmed placement never takes off)", now expects `[]` (givenMatching.test.ts, confirmedOps describe). The other confirmedOps tests unchanged and pass.
- C2a: `GivenPanelState.confirmOpen: boolean` replaced by `pending: GivenPending | null`; new helper `pendingIds`; `reconcileGivenPanel` nulls a pending whose answer or mini no longer exists (tap in either direction, fill mode, add); `givenPanelBusy` counts `pending !== null` after reconciling. Tests: vanished answer (tap and add) -> closed; vanished mini (tap and fill) -> closed; valid -> kept (same object); busy false when vanished.
- C2b: GivenMatchingPanel.tsx confirm handler: ops `[]` -> `notifications.show({ message: "Nothing to place: that answer or mini has changed." })` (no colour = neutral), else dispatch; the panel state passes `pending: confirm?.pending ?? null` and the reconcile effect clears `confirm` when `r.pending === null`.
- C3: tab-change handler also `setEditingExpect(null)` (handler glue; the tab is not part of GivenPanelState, so no pure test).

RED (before the implementation, 4 failed | 75 passed): confirmedOps fill-mode test, "each real case is busy", and the two new reconcile tests.
GREEN: givenMatching.test.ts + GivenMatchingPanel.test.tsx 91 passed. Full `npm test`: 84 files, 1093 passed, 0 skipped. `npm run build` ok.

Mutations (restored by copying the saved file back; diff stat afterwards shows only intended files):
(a) `confirmedOps` returning `ops` unfiltered -> the renamed fill-mode test red (1 failed).
(b) dropping the `!findAnswer(p, ids.answerId)` check -> "closes an over-fill question whose answer has vanished" red (1 failed).

## Docs
- D1 AGENTS.md: Load paragraph now states the real path (`@pushes_board()` on place/unplace/clear/set_given_feeds_nothing -> `WebNotifier.board_changed` -> `events.publish({"type":"board"})`, once per call even if nothing changed, no coalescing, every tab refetches via the HuntBoard activity-feed handler; the handler is `useActivityFeed` in src/hooks, used from HuntBoard.tsx). Function list updated to all 14 exports... (givenRows, givenTotals, givenTap, reconcileGivenSelection, applyGivenOps, givenOverfill, givenOverfillPrompt, checkGivenExpectedInput, givenHint, confirmedOps, reconcileGivenPanel, givenPanelBusy, givenCanUnplace, givenAlsoOnMinis, givenExpectUnchanged) with the "re-derives, only places" clause. Rebuild route: 404 `puzzle_not_found`, 400 `no_given_answers`, no puzzle lock kept.
- D2 docs/PLANS.md: new "The filter" paragraph; check 2 wording; check 3 and every reopen (10c, 11b, 13, 14, 16e) say set All; 9a re-tap after each way of dismissing; new 9e (C2, with MOCK TURTLE SOUP, re-added by `!add_given` so list order is kept) and 9f (C1, two tabs, practical, ends with the answer taken off again); 10c and 14c rewritten (close dialog, add in drawer, reopen, All); check 13 rewritten (All first; test user only); check 16e (C3; says I cannot know if a back gesture maps to Escape); check 19 metric labels `guild, hunt, route, status`, routes `/api/hunts/<uid>` and `/api/puzzles/<int:puzzle_id>/given/<int:answer_id>/placement`, `/root/load` root only (menu entry gated by `user.is_root` in AppShellLayout.tsx; the route itself is not guarded in App.tsx), "could not read the label names" sentence removed.
  README lines relied on (table, README.md:191 and :197): "| System user | `puzzbot` | `puzzbot-test` |" and "| systemd unit | `--user puzzbot` (as `puzzbot`) | `--user puzzbot` (as `puzzbot-test`) |".
  Re-walked state: 9 ends as before (e, f restore MOCK TURTLE SOUP unplaced, same list order); 10 onward unchanged; 14c, 16e leave state unchanged. "Do first" numbers (3,4,5,6,7,9,11,13,14,16) still right; no renumbering.
- D3 user-guide.md: sentence added "On an archived hunt the button is not shown at all." (`editable = !detail.hunt.archived` in PuzzleDrawer; the button sits inside `editable &&` in GivenAnswersSection). `node build-guide.mjs` ran clean.
- D4 commands.md `!feeds` row: tap unplaced answer then mini places; Also on... adds a further mini; tapping a placed answer then another mini moves it (`!feeds_only` equivalent).

## Open
- Nothing blocked. The C2 hand check (9e) and C1 (9f) are unrun scripts. Python untouched, ruff/pytest not run.
