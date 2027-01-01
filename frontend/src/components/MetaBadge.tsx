import { memo } from "react";
import { Badge } from "@mantine/core";
import { groupTarget } from "../lib/groupTarget";
import type { BoardGroup, Puzzle } from "../types";

// Single label per target puzzle, by precedence Runaround > Metameta > Meta >
// Capstone. meta_kind is derived server-side (bot/web/data.py derive_meta_kind).
// minimeta is a separate derived flag (derive_is_minimeta) — minimetas are not
// is_meta, so they never carry a meta_kind.
// `accent`, when set, is the card/row accent bar's colour where it differs
// from the badge's: a minimeta's bar is a much lighter grape than a meta's
// (grape.6), which it was too close to tell apart (user, 2026-11-29); its
// badge keeps grape.4 so the white label stays readable.
export type Kind = { label: string; color: string; accent?: string };

export const KINDS: Record<string, Kind> = {
  runaround: { label: "RUNAROUND", color: "red" },
  metameta: { label: "METAMETA", color: "violet" },
  capstone: { label: "CAPSTONE", color: "orange" },
  meta: { label: "META", color: "grape" },
  minimeta: { label: "MINIMETA", color: "grape.4", accent: "grape.2" },
};

// The kind a puzzle carries (for the badge / Arrange kind-line), or null for
// a plain feeder that isn't a target or minimeta.
export function getKind(puzzle: Puzzle): Kind | null {
  if (!puzzle.is_meta) {
    return puzzle.is_minimeta ? KINDS.minimeta : null;
  }
  return KINDS[puzzle.meta_kind ?? "meta"] ?? KINDS.meta;
}

export const PLAIN_GROUP: Kind = { label: "GROUP", color: "green" };

// The kind whose colour a group's line has: its target puzzle's, or green for a
// plain group (user, 2027-01-01). Null for the Unassigned and Feeds Nothing
// buckets, and for a target that a filter has hidden.
export function groupKind(group: BoardGroup): Kind | null {
  if (group.bucket) return null;
  if (!group.target_puzzle_id) return PLAIN_GROUP;
  const target = groupTarget(group);
  return target ? getKind(target) : null;
}

// A KINDS color ("grape" or "grape.4") as a Mantine CSS variable, for use in
// inline styles (e.g. a border) where the color style prop isn't available.
export function kindColorVar(color: string): string {
  const [name, shade] = color.split(".");
  return `var(--mantine-color-${name}-${shade ?? 6})`;
}

// The accent bar colour for a kind (its `accent`, else its badge colour), as
// a Mantine CSS variable. The palette variables are the same in light and dark.
export function kindAccentVar(kind: Kind): string {
  return kindColorVar(kind.accent ?? kind.color);
}

export const MetaBadge = memo(function MetaBadge({ puzzle }: { puzzle: Puzzle }) {
  const kind = getKind(puzzle);
  if (!kind) return null;
  return (
    // miw: the label is never cut short to fit; the name beside it wraps instead.
    <Badge size="xs" color={kind.color} miw="max-content">
      {kind.label}
    </Badge>
  );
});
