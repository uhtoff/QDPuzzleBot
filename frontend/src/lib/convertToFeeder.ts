import type { ConvertPreview } from "../api";

/** What converting always does; true whatever the preview says, or while it is still loading. */
export const CONVERT_MESSAGE =
  "This ends the metapuzzle's group and makes it an ordinary feeder. The group's general chat, "
  + "if it has one, is deleted. Its Google sheet is restructured back to a plain puzzle.";

/** Shown in red when people have posted in the group's general chat (null when not). */
export function chatGoesWarning(preview: ConvertPreview | undefined): string | null {
  return preview?.chat_used
    ? "People have posted in the group's general chat, and what they said goes too. This can't be undone."
    : null;
}

export const CONVERT_CHECKING = "Checking what else this would change…";

export const CONVERT_UNCHECKED =
  "Couldn't check which feeders would be orphaned, or whether people have posted in the group's general chat.";
