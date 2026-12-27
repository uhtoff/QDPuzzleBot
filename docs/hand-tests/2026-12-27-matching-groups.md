# Hand test: plain groups and "Count meta answers" (on test, after a push to staging)

> **Run `2026-12-27-combined-run.md` instead:** it holds every check still open here.

The setup has not been run. The automated tests fake Google Sheets, so checks 1 to 6 (the formulas, the tick box,
the grey rule) come first.

**Setup.** Use a hunt whose Meta Matching tab was made **before** this change. It needs: a meta `Fire` with a feeder; a
solved puzzle `Loose` in no group; a solved meta assigned nowhere (not marked "feeds nothing"); and no other unassigned puzzles. Add a plain group `Round 3` (`!new_group Round 3`)
and put a solved puzzle `Puzzle A` in it.

1. Wait for the tab to refresh. The solved meta reads **Meta answer** under "Assigned to", Puzzle A reads
   **Round 3**, Loose is blank. There is no tick box yet.
2. Press **Reconcile** (or `!rebuild_matching`). Row 3 shows **Count meta answers:** in D and a ticked box in E.
   "Unassigned" is 2: Loose and the meta. The Meta answer row is not grey; Puzzle A's row is.
3. Untick the box. "Unassigned" drops to 1 and the Meta answer row goes grey.
4. Filter "Assigned to" by condition **Is empty**. Only Loose is left, and no warning shows in G1. Tick the box: still
   no warning.
5. With that filter on, take Puzzle A out of Round 3. G1 warns that 1 unassigned row is hidden. Clear the filter.
6. Untick the box and run `!rebuild_matching` again. The box is still unticked, and greying works as before.
7. On the dashboard, open **Matching**. Round 3 is under "Groups with no meta". Tap Loose, then Round 3: Loose leaves
   the list and Unassigned drops by one. Undo brings it back.
8. Choose **Other puzzles** by Show: the Unassigned number leaves the meta out.
9. In the board's **By group** view, Puzzle A is under Round 3 and not under Unassigned Feeders.
