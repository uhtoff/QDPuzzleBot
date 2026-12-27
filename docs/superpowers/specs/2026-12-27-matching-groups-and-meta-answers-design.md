# Matching: plain groups count as assigned, and metas can be left out of the count

Approved by the user, 2026-12-27. Raised from live use. No migration.

## How this works in real life

- A round is usually filed as a plain group (no meta) first. Its puzzles are "dealt with" as far as matching
  goes: they must not swell the unassigned count.
- Towards the end of a hunt the useful number is "ordinary answers still to place". Metas' own answers get in
  the way of it, on the sheet most of all, but only for now: earlier or later they may matter (a metameta).
- Many people have the sheet open at once. A setting on it is shared by all of them, and that is fine.
- The Notes columns belong to solvers. The bot never writes there.

## Rules

1. **A puzzle in a plain group is not unassigned.** Plain group: a group with no target puzzle. Same rule on the
   Matching panel, its button, the board's Unassigned Feeders column and the sheet. This overturns the earlier
   "a plain group's puzzles also show under Unassigned Feeders".
   - Solved Puzzle A in plain group Round 3: in Round 3 only; "Assigned to" reads `Round 3`.
   - Puzzle B with LEMON placed on Fire and LIME unplaced, also in Round 3: LIME reads `Round 3`, LEMON `Fire`.
   - A puzzle marked "feeds nothing" stays that, in a group or not.
   - A puzzle that only informs a capstone, or is only pooled in a group that has a target: still unassigned.
2. **The panel lists plain groups under the metas**: member count, no Expect or Need. A tap puts the whole
   puzzle in (all its answers); a tap while it is in another plain group moves it; a tap on its own group asks,
   then takes it out. Going on a meta later leaves it in its group. "Back to unassigned" is not offered for a
   row that is only in a group.
3. **A meta assigned nowhere reads `Meta answer` under "Assigned to"** (was blank), so the "Is empty" filter
   leaves ordinary puzzles only. One on a metameta reads that name; one in a plain group reads the group.
4. **"Count meta answers", a tick box on row 3 of the Meta Matching tab** (D3 label, E3 box). Ticked by default,
   which gives today's number. Unticked: `Meta answer` rows leave the count and go grey. The hidden-rows warning
   is about ordinary rows only.
5. **The panel's Unassigned number follows its Show control.** The board button counts everything, as now.

## Tabs that already exist

The texts arrive with the next refresh. The box, the new count and the new grey rule arrive with
`!rebuild_matching` or Reconcile, which keeps the box as it was left. Until then the old count formula reads
`Meta answer` as assigned, so metas are out of the count. Row 3 is the bot's from now on.

## Approaches considered

- **`Meta answer` in "Assigned to" (chosen):** one filter, works on every tab.
- Text in Notes: that column is the solvers'.
- "Target of" is empty: works today, but is a second filter and older tabs have no such column.

## Out of scope

The bot setting a Table's filter (not possible); plain groups as rows of the sheet's Metas table; a puzzle's own
given-answers matching tab.
