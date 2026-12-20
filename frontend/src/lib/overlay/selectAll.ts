/** The picker's "Select all" over its layers. The background is never a layer, so it is
 *  left out; with no background (the piece picker), every key is a layer. */

/** Every key that can be a layer: all keys except the background. */
export function allLayerIds(keys: string[], bgId: string | null): Set<string> {
  return new Set(keys.filter((k) => k !== bgId));
}

/** "all" when every layer is ticked, "some" when part are, "none" otherwise (and when there
 *  are no layers at all, so a list of only the background is "none", not "all"). */
export function selectAllState(
  keys: string[], bgId: string | null, layerIds: Set<string>,
): "all" | "some" | "none" {
  const all = allLayerIds(keys, bgId);
  let ticked = 0;
  for (const k of all) if (layerIds.has(k)) ticked++;
  if (ticked === 0) return "none";
  return ticked === all.size ? "all" : "some";
}
