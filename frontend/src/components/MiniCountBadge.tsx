import { memo } from "react";
import { Badge } from "@mantine/core";
import type { BoardGroup, Puzzle } from "../types";
import { memberBadge } from "../lib/matching";

/** Violet solved count for a puzzle with minis: its solved members over all of them, the
 *  minis plus (when it is a visible group's target) that group's feeders. `group` is that
 *  group, null when the puzzle is not promoted; `puzzles` are the board's puzzles, to find
 *  the feeders. Visual only — the row band handles expanding the mini list. */
export const MiniCountBadge = memo(function MiniCountBadge({ puzzle: p, group, puzzles }: {
  puzzle: Puzzle;
  group: BoardGroup | null;
  puzzles: Puzzle[];
}) {
  if (p.mini_puzzles.length === 0) return null;
  const { solved, total } = memberBadge(p, group, puzzles);
  return (
    <Badge
      color="violet"
      variant="light"
      style={{ flexShrink: 0 }}
      data-tip={group ? `${solved}/${total} solved (minis and feeders)` : `${solved}/${total} minis solved`}
      aria-label="Minis solved"
    >
      {solved}/{total}
    </Badge>
  );
});
