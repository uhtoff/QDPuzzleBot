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
