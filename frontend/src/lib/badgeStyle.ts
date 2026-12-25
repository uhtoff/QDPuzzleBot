// How a puzzle's status and priority are drawn as badges: Mantine colour names and
// Badge props, with no Mantine import, so the rules are unit-testable (util.ts re-exports).
import { priorityColor } from "./priority";
import { statusTone, type StatusTone } from "./statusTone";

const STATUS_TONE_COLOR: Record<StatusTone, string> = {
  solved: "green",
  stuck: "red",
  working: "yellow",
  unstarted: "gray",
  unknown: "blue",
};

export function statusColor(status: string | null): string {
  return STATUS_TONE_COLOR[statusTone(status)];
}

// A badge's words come from a fixed list, so one is never cut short to fit: it keeps
// its own width (`miw`), and the name beside it wraps or the column takes the room.
const WHOLE = { miw: "max-content" } as const;

/** How a status reads on a badge: its tone's colour on a light pill, in the
 *  status's own capitals. "Unstarted" is where every puzzle begins, so it is
 *  plain grey text and the pills are left for states someone has to notice. */
export function statusBadgeProps(status: string | null) {
  const quiet = statusTone(status) === "unstarted";
  return {
    color: statusColor(status),
    variant: quiet ? "transparent" : "light",
    tt: "none",
    fw: 600,
    ...WHOLE,
    ...(quiet ? { c: "dimmed" } : {}),
  } as const;
}

/** The same for a priority. "Medium" is the default, so it is plain grey text
 *  and the dot is left for a priority someone chose. */
export function priorityBadgeProps(priority: string | null) {
  const quiet = (priority ?? "").toLowerCase() === "medium";
  return {
    color: priorityColor(priority),
    variant: quiet ? "transparent" : "dot",
    tt: "none",
    fw: 600,
    ...WHOLE,
    ...(quiet ? { c: "dimmed" } : {}),
  } as const;
}
