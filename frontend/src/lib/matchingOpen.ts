// Whether the Arrange view's Matching slide-out is open, remembered per browser.
// Storage can be missing or throw (private windows, blocked site data); the
// board must work regardless, so every access is guarded.

const KEY = "puzzbot.matchingOpen";

export function loadMatchingOpen(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function saveMatchingOpen(open: boolean): void {
  try {
    window.localStorage.setItem(KEY, open ? "1" : "0");
  } catch {
    /* not kept; nothing else depends on it */
  }
}
