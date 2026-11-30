import type { KeyboardEvent } from "react";

/** Props that make a clickable non-button element (a table row) keyboard
 *  reachable: focusable, announced as a button, and Enter/Space do what a
 *  click does. Keys pressed in a control inside the row (the "⋯" menu, an
 *  input) are left to that control. */
export function rowActivate(activate: () => void) {
  return {
    tabIndex: 0,
    role: "button" as const,
    onKeyDown: (e: KeyboardEvent) => {
      if (e.target !== e.currentTarget) return;
      if (e.key !== "Enter" && e.key !== " ") return;
      e.preventDefault();
      activate();
    },
  };
}
