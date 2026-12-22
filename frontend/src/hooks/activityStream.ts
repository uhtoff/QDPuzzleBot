import { reconnectDelay } from "../lib/reconnect";
import type { ActivityEvent } from "../types";

/**
 * Single shared connection to /api/ws/activity for the whole app. Consumers
 * (the board's live-activity map, the chat viewer's message tail) subscribe to
 * the same socket instead of each opening their own. The socket opens on the
 * first subscriber, reconnects while any remain, and closes when the last leaves.
 *
 * Reconnection backs off and gives up on a fatal close code -- see
 * ../lib/reconnect. A 1008 means the server refused the handshake (no session,
 * no longer a member, cross-site origin); retrying cannot fix any of those.
 */
type Handler = (ev: ActivityEvent) => void;

const handlers = new Set<Handler>();
let ws: WebSocket | null = null;
let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
let failedAttempts = 0;
// This tab's presence claim (puzzle text channel ids) and what the CURRENT connection
// was last told. A new connection starts empty server-side, so lastSent resets on open.
let claim: string[] = [];
let lastSent: string[] = [];

function sendClaim() {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;  // only the latest claim is kept
  if (claim.length === lastSent.length && claim.every((c, i) => c === lastSent[i])) return;
  ws.send(JSON.stringify({ type: "presence", channels: claim }));
  lastSent = claim;
}

/** Claim presence on these puzzles (their text channel ids); [] withdraws it. Sent when it
 *  changes and again after every reconnect; nothing is sent while not connected. */
export function setPresenceClaim(channels: string[]) {
  claim = channels;
  sendClaim();
}

function connect() {
  reconnectTimer = null;
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  // Guard construction: in HTTPS-proxied or sandboxed preview iframes (where
  // location.protocol may be shimmed to http: or WebSockets disallowed),
  // `new WebSocket()` throws synchronously. Try wss:// once if ws:// was
  // refused, otherwise degrade gracefully so the board still renders on its
  // 30s polling interval rather than crashing into ErrorBoundary.
  try {
    ws = new WebSocket(`${proto}://${window.location.host}/api/ws/activity`);
  } catch {
    if (proto === "ws") {
      try {
        ws = new WebSocket(`wss://${window.location.host}/api/ws/activity`);
      } catch {
        ws = null;
        return;
      }
    } else {
      ws = null;
      return;
    }
  }
  ws.onopen = () => { failedAttempts = 0; lastSent = []; sendClaim(); };
  ws.onmessage = (msg) => {
    let ev: ActivityEvent;
    try { ev = JSON.parse(msg.data); } catch { return; }
    for (const h of [...handlers]) h(ev);
  };
  ws.onclose = (event) => {
    ws = null;
    if (handlers.size === 0 || reconnectTimer) return;
    const delay = reconnectDelay(event.code, failedAttempts);
    if (delay === null) return;
    failedAttempts += 1;
    reconnectTimer = setTimeout(connect, delay);
  };
  ws.onerror = () => ws?.close();
}

export function subscribeActivity(handler: Handler): () => void {
  handlers.add(handler);
  if (!ws && !reconnectTimer) connect();
  return () => {
    handlers.delete(handler);
    if (handlers.size === 0) {
      if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
      failedAttempts = 0;
      ws?.close();
      ws = null;
    }
  };
}
