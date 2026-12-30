import { useEffect, useRef, useState } from "react";

/** The rows already on the meta (or mini) being filled, to list first, and the ref of the
 *  scroll pane that shows them. The set is taken once, when the target is selected: a row put
 *  on or taken off while filling changes colour but stays where it is, so nothing moves under
 *  the pointer. Selecting a target that has any scrolls the pane to the top to show them. */
export function usePinnedRows<K>(targetId: number | null, onTarget: (targetId: number) => K[]) {
  const take = () => ({ targetId, keys: new Set(targetId === null ? [] : onTarget(targetId)) as ReadonlySet<K> });
  const [pinned, setPinned] = useState(take);
  if (pinned.targetId !== targetId) setPinned(take()); // re-renders before anything is painted
  const viewport = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (pinned.keys.size > 0) viewport.current?.scrollTo({ top: 0 });
  }, [pinned]);
  return { keys: pinned.keys, viewport };
}
