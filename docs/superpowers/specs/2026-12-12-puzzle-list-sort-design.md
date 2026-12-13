# Sortable puzzle lists (All puzzles + By group) — design

Date: 2026-12-12. Size: small change. Approved in conversation.

## Intent

Solvers want to reorder the dashboard's puzzle lists by any column — name, solution,
length, status, priority, type — instead of only the fixed default order, while the
existing filters keep working.

## How it works today

- Both views filter first, then order with `sortPuzzles` (`frontend/src/util.ts`):
  unsolved first, then priority, then meta kind, then id. By group also pins the group's
  target puzzle to the top.
- All puzzles (`PuzzleTable.tsx`) has a header row. By group (`BoardGroup.tsx`) has none:
  each group is a bare `Table.Tbody` under its accordion bar.
- The filter bar (`PuzzleFilterBar.tsx`) has a "Reset filters" subtle button.

## Behaviour

- **Sorting respects filters:** the sort orders only the rows the filter leaves.
- **All puzzles:** clicking a heading (Puzzle, Solution, Len, Status, Priority, Type)
  sorts by it ascending; again → descending; a third time → back to default. An arrow
  marks the active column.
- **By group:** a "Sort by [column] ↑↓" control beside the filter bar sorts within every
  group at once. **Each group's target puzzle stays pinned at the top** (user-confirmed);
  only the rows under it are sorted.
- **Solved puzzles are not forced to the bottom** once a column is chosen — the list
  follows the chosen column (user-confirmed: "can always filter by solved").
- **Reset sort:** a "Reset sort" subtle button next to "Reset filters", same style,
  disabled while the default order is in use (user-requested).
- Comparison per column: Puzzle and Solution A–Z, case/accent-insensitive; Len numeric;
  Status, Priority and Type in their natural rank (e.g. priority high → low), not by
  spelling. Blank values (no solution, no type) sort last in either direction. Ties fall
  back to the default order.
- Minis stay nested under their minimeta (unchanged).
- Each view remembers its own sort per browser (localStorage, try/catch guarded).

## Non-goals

- No server-side sort, no shared/team-wide sort.
- No sorting in Arrange, Evidence, Canvas or Matching.
- No multi-column sort.

## Approaches

1. **(Chosen)** A `PuzzleSort` value (`{column, dir} | null`) passed alongside the filter;
   `sortPuzzles` takes it and keeps the target-pin and default order as tie-breaks. One
   comparator serves both views.
2. Per-group header rows in By group — rejected: repeats headings in every group and
   clashes with the narrow/stacked row layouts.
3. Sort as part of `PuzzleFilter` — rejected: "Reset filters" would then also clear the
   sort, and the user asked for a separate reset.

## Left to the builder

- Status order (planner's call): workflow order, case-insensitive — unstarted,
  unsolved, in progress, partially solved, stuck, needs extraction, needs submission,
  solved, backsolved; any other value after those, A–Z; blank last.
- Type order (planner's call): the Type column shows `puzzle_type` free text, so it
  sorts A–Z on that text; blank last.
- Narrow screens: the By group control wraps with the filter bar.
- Before committing the UI, show the user a before/after mock-up from the mocked
  dashboard on the LAN.
- User guide: one line on sorting and Reset sort.
