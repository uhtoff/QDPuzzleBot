// Fold a duplicate tab into the existing one it duplicates: focus the existing tab, and
// only if it is still the target (`stillTarget`: open, and still registered as this
// sheet) close the duplicate, then take the kept tab to `switchTo` (another sheet tab of
// the same spreadsheet), if any. The switch comes last because navigating the kept tab
// drops its registry entry until its re-lookup lands, which would fail the re-check.
// Returns whether the duplicate was closed.
export async function foldDuplicate({ newTabId, targetId, switchTo, api }) {
  await Promise.resolve().then(() => api.focus(targetId)).catch(() => {});
  if (!(await Promise.resolve().then(() => api.stillTarget(targetId)).catch(() => false))) return false;
  await Promise.resolve().then(() => api.remove(newTabId)).catch(() => {});
  if (switchTo) await Promise.resolve().then(() => api.update(targetId, { url: switchTo })).catch(() => {});
  return true;
}
