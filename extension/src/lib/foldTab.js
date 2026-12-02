// Fold a duplicate tab into the existing one it duplicates: focus the existing tab, then,
// immediately before closing anything, re-check both tabs (as handOverBoardLink does):
// `key` is what the fold is bound to: a spreadsheet id (a sheet fold) or a page's normalised URL
// (a puzzle-page fold). The target must still be the tab this key folds into (`stillTarget`: open,
// still on `key`, and still what the new tab would reuse), and the new tab
// must still be on `key` (`currentSheet` re-reads its URL; one the user has
// navigated elsewhere, or closed, is left alone). Only then close the duplicate and take
// the kept tab to `switchTo` (another sheet tab of the same spreadsheet), if any. The
// switch comes last because navigating the kept tab drops its registry entry until its
// re-lookup lands, which would fail the re-check.
// Returns whether the duplicate was closed.
export async function foldDuplicate({ newTabId, targetId, key, switchTo, api }) {
  await Promise.resolve().then(() => api.focus(targetId)).catch(() => {});
  const still = await Promise.resolve()
    .then(async () => (await api.stillTarget(targetId, key)) === true && (await api.currentSheet(newTabId)) === key)
    .catch(() => false);
  if (!still || !key) return false;
  await Promise.resolve().then(() => api.remove(newTabId)).catch(() => {});
  if (switchTo) await Promise.resolve().then(() => api.update(targetId, { url: switchTo })).catch(() => {});
  return true;
}
