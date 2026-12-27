// The hunt board's view switcher entries, in display order, each with the width
// it needs in the desktop SegmentedControl (the control clips without an
// explicit width, so every entry carries its own allowance).

export const BOARD_VIEWS = ["all", "board", "evidence", "canvas", "matching", "arrange", "manage"] as const;
export type BoardView = (typeof BOARD_VIEWS)[number];

/** The view a hunt opens on the first time (user, 2026-12-27); always offered.
 *  After that it opens on the one last used there (viewStorage). */
export const DEFAULT_VIEW: BoardView = "all";

export interface BoardViewOption {
  label: string;
  value: BoardView;
  width: number;
}

export function boardViews(opts: {
  canManage: boolean;
  canAdminister: boolean;
  /** The hunt's Canvas switch: off hides the view from everyone. */
  canvas: boolean;
  /** An archived hunt is read-only, so there is nothing to match. */
  archived: boolean;
}): BoardViewOption[] {
  const views: BoardViewOption[] = [
    { label: "All puzzles", value: "all", width: 120 },
    { label: "By group", value: "board", width: 120 },
    { label: "Evidence", value: "evidence", width: 120 },
  ];
  if (opts.canvas) views.push({ label: "Canvas", value: "canvas", width: 90 });
  // Organisers match in Arrange; everyone else gets the panel as its own view.
  if (!opts.canManage && !opts.archived) views.push({ label: "Matching", value: "matching", width: 110 });
  if (opts.canManage) views.push({ label: "Arrange", value: "arrange", width: 105 });
  // Admins can always reach Manage (to unarchive) even when the hunt is
  // archived and can_manage is therefore false.
  if (opts.canManage || opts.canAdminister) views.push({ label: "Manage", value: "manage", width: 105 });
  return views;
}
