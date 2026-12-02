// The optional decision log (R-F): `log(kind, data)` writes `console.info("[pc]", kind, data)` only
// while chrome.storage.local `debugDecisions` is true. Off by default; the flag is cached in one
// boolean (`log.set`, fed from storage at start and from storage.onChanged), so a log call costs a
// branch when off. Keep `data` small, and never put a secret in it.
export const DEBUG_FLAG = "debugDecisions";

export function createDebugLog(out = console) {
  let on = false;
  const log = (kind, data) => {
    if (on) out.info("[pc]", kind, data);
  };
  log.set = (value) => {
    on = value === true;
  };
  return log;
}

// An address as the log may carry it: origin and path only, never the query or the fragment (they
// can hold tokens or session ids), with `query: true` when there was a query string. Spread it into
// the line's data: `{ ...logUrl(tab.url), ... }`. No address, or none parsable, is `{ url: null }`.
export function logUrl(url) {
  let u;
  try {
    u = new URL(url);
  } catch {
    return { url: null };
  }
  const base = u.origin === "null" ? u.protocol + u.pathname : u.origin + u.pathname;
  return u.search ? { url: base, query: true } : { url: base };
}
