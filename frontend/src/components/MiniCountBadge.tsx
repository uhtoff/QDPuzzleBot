import { memo } from "react";
import { Badge } from "@mantine/core";

/** Violet solved count for a puzzle with minis: its solved members over all of them, the
 *  minis plus any feeders of the group it is the target of (`feeders` of the `total`).
 *  Numbers only, so a memoised row re-renders only when they change (lib/matching.ts
 *  miniBadges). Nothing for a puzzle with no members. Visual only — the row band handles
 *  expanding the mini list. */
export const MiniCountBadge = memo(function MiniCountBadge({ solved, total, feeders }: {
  solved: number;
  total: number;
  feeders: number;
}) {
  if (total === 0) return null;
  return (
    <Badge
      color="violet"
      variant="light"
      style={{ flexShrink: 0 }}
      data-tip={feeders > 0 ? `${solved}/${total} solved (minis and feeders)` : `${solved}/${total} minis solved`}
      aria-label="Minis solved"
    >
      {solved}/{total}
    </Badge>
  );
});
