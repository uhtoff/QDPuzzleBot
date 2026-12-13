import { memo } from "react";
import { Badge } from "@mantine/core";
import { IconUser } from "@tabler/icons-react";

/** Person icon + count of Puzzle Chat users on the puzzle; nothing when nobody is. */
export const PresenceBadge = memo(function PresenceBadge({ count }: { count: number }) {
  if (count <= 0) return null;
  const label = `${count} ${count === 1 ? "person" : "people"} on this puzzle (Puzzle Chat users)`;
  return (
    <Badge
      color="teal"
      variant="light"
      leftSection={<IconUser size={12} />}
      style={{ flexShrink: 0 }}
      data-tip={label}
      aria-label={label}
    >
      {count}
    </Badge>
  );
});
