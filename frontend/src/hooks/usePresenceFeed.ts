import { useEffect, useState } from "react";
import { subscribeActivity } from "./activityStream";
import { applyPresenceEvent, emptyPresence, type LivePresence } from "../lib/presence";

/** Live per-puzzle presence counts off the shared activity stream. */
export function usePresenceFeed(): LivePresence {
  const [live, setLive] = useState<LivePresence>(emptyPresence);
  useEffect(() => subscribeActivity((event) => setLive((prev) => applyPresenceEvent(prev, event))), []);
  return live;
}
