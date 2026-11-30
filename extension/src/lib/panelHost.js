// Where the chat panel lives: Chrome's side panel or Firefox's sidebar. The browser
// APIs are passed in so both paths can be tested.
//
// Firefox only lets an extension open its sidebar inside a user action (toolbar click,
// menu, shortcut), not from a dashboard button or a notification click, so open() does
// nothing there. The toolbar button opens the panel (it no longer toggles; the browser's
// own X closes it) and reports the press through onAction.

const swallow = (fn) => {
  try {
    const r = fn();
    if (r && typeof r.catch === "function") r.catch(() => {});
  } catch {
    /* the panel is best-effort */
  }
};

export function createPanelHost({ sidePanel, sidebarAction, action, path, onAction = () => {} }) {
  if (sidePanel) {
    let registered = false;
    return {
      setup() {
        swallow(() => sidePanel.setPanelBehavior({ openPanelOnActionClick: false }));
        swallow(() => sidePanel.setOptions({ path, enabled: true }));
        // Idempotent: setup() runs at startup and again on install/update.
        if (registered || !action) return;
        registered = true;
        // No await before open(): it must run inside the click's user action.
        action.onClicked.addListener((tab) => {
          swallow(() => sidePanel.open({ windowId: tab?.windowId }));
          swallow(() => onAction(tab));
        });
      },
      open(windowId) {
        swallow(() => sidePanel.open({ windowId }));
      },
      openFromGesture(windowId) {
        swallow(() => sidePanel.open({ windowId }));
      },
    };
  }
  if (sidebarAction && action) {
    let registered = false;
    return {
      // Idempotent: two listeners would open and report twice per click.
      setup() {
        if (registered) return;
        registered = true;
        // No await before open(): it must run inside the click's user action.
        action.onClicked.addListener((tab) => {
          swallow(() => sidebarAction.open());
          swallow(() => onAction(tab));
        });
      },
      open() {},
      openFromGesture() {
        swallow(() => sidebarAction.open());
      },
    };
  }
  return { setup() {}, open() {}, openFromGesture() {} };
}
