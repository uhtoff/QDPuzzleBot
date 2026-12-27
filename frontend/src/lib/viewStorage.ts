// Remembers the board view (All puzzles, By group, ...) last used in each hunt,
// in this browser, like sortStorage. A hunt never opened here, or anything
// unreadable, is the default view.
import { BOARD_VIEWS, DEFAULT_VIEW, type BoardView } from "./boardViews";

const key = (uid: string) => `puzzbot.boardView.${uid}`;

export function parseStoredView(raw: string | null): BoardView {
  return BOARD_VIEWS.find((v) => v === raw) ?? DEFAULT_VIEW;
}

// Storage can be missing or throw (private windows, blocked site data); the
// board must work regardless, so every access is guarded.
export function loadView(uid: string | undefined): BoardView {
  if (!uid) return DEFAULT_VIEW;
  try {
    return parseStoredView(window.localStorage.getItem(key(uid)));
  } catch {
    return DEFAULT_VIEW;
  }
}

export function saveView(uid: string | undefined, view: BoardView): void {
  if (!uid) return;
  try {
    window.localStorage.setItem(key(uid), view);
  } catch {
    /* not kept; nothing else depends on it */
  }
}
