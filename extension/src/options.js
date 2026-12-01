import { DEFAULT_ORIGIN, SHEETS_ORIGINS, parseOrigin } from "./lib/origin.js";
import { notifyPrefs } from "./lib/notify.js";
import { apiGet } from "./api.js";
import { PAGE_KEYS_PATH, huntSiteRows, siteOrigin } from "./lib/pageKeys.js";

// Live: https://quarantinedecrypters.com (default). Test instance: https://puzzbot.com
const input = document.getElementById("origin");
const status = document.getElementById("status");

chrome.storage.sync.get({ dashboardOrigin: DEFAULT_ORIGIN }).then(({ dashboardOrigin }) => {
  input.value = dashboardOrigin;
});

// The saved origin syncs across installs but its host permission does not, so a fresh
// install can show the right origin with no access to it. Say so; Save grants it.
const access = document.getElementById("access");
const checkAccess = async () => {
  const { dashboardOrigin } = await chrome.storage.sync.get({ dashboardOrigin: DEFAULT_ORIGIN });
  const origin = parseOrigin(dashboardOrigin);
  const ok = origin ? await chrome.permissions.contains({ origins: [origin + "/*"] }).catch(() => true) : true;
  access.textContent = ok ? "" : "Puzzle Chat does not have access to " + origin + " yet. Click Save to allow it.";
  access.hidden = ok;
};
checkAccess();
chrome.permissions.onAdded.addListener(checkAccess);
chrome.permissions.onRemoved.addListener(checkAccess);

document.getElementById("save").addEventListener("click", async () => {
  const origin = parseOrigin(input.value);
  if (!origin) {
    status.textContent = "Enter an https origin with no path, e.g. " + DEFAULT_ORIGIN;
    return;
  }
  // Must be the first await so the click gesture is still valid.
  const granted = await chrome.permissions.request({ origins: [origin + "/*"] });
  if (!granted) {
    status.textContent = "Permission denied; origin not saved.";
    return;
  }
  const { dashboardOrigin: previous } = await chrome.storage.sync.get({ dashboardOrigin: DEFAULT_ORIGIN });
  await chrome.storage.sync.set({ dashboardOrigin: origin });
  // Drop the old dashboard's host permission now the new one is granted and saved.
  const old = parseOrigin(previous);
  if (old && old !== origin) await chrome.permissions.remove({ origins: [old + "/*"] }).catch(() => {});
  input.value = origin;
  status.textContent = "Saved.";
  checkAccess();
});

// Two switches, one optional permission: requested when either goes on, dropped when
// both are off.
const switches = { notifySolves: document.getElementById("notify-solves"), notifyMessages: document.getElementById("notify-messages") };
chrome.storage.sync.get(["notify", "notifyMessages", "notifySolves"]).then(async (stored) => {
  const prefs = notifyPrefs(stored);
  // A stored "on" without the permission (revoked in the browser) must not look enabled.
  const ok = await chrome.permissions.contains({ permissions: ["notifications"] }).catch(() => false);
  switches.notifySolves.checked = ok && prefs.solves;
  switches.notifyMessages.checked = ok && prefs.messages;
});
for (const box of Object.values(switches)) {
  box.addEventListener("change", async () => {
    status.textContent = "";
    if (box.checked) {
      // Optional permission: must be requested first, inside the user gesture.
      const granted = await chrome.permissions.request({ permissions: ["notifications"] }).catch(() => false);
      if (!granted) {
        box.checked = false;
        status.textContent = "Notification permission denied.";
        return;
      }
    }
    // Both written, so the old single switch no longer decides either.
    await chrome.storage.sync.set({ notifySolves: switches.notifySolves.checked, notifyMessages: switches.notifyMessages.checked });
    if (!switches.notifySolves.checked && !switches.notifyMessages.checked) {
      await chrome.permissions.remove({ permissions: ["notifications"] }).catch(() => {});
    }
  });
}

// Firefox lets the user revoke the Sheets permission; without it every tab is "not a puzzle".
const sheets = document.getElementById("sheets");
const checkSheets = () =>
  chrome.permissions
    .contains({ origins: SHEETS_ORIGINS })
    .then((ok) => {
      sheets.hidden = ok;
    })
    .catch(() => {});
checkSheets();
chrome.permissions.onAdded.addListener(checkSheets);
chrome.permissions.onRemoved.addListener(checkSheets);
document.getElementById("sheets-grant").addEventListener("click", async () => {
  // First await, so the click still counts as the user action Firefox requires.
  const granted = await chrome.permissions.request({ origins: SHEETS_ORIGINS }).catch(() => false);
  status.textContent = granted ? "Google Sheets access allowed." : "Google Sheets access was not allowed.";
  checkSheets();
});

// "Hunt sites": the active hunts' sites from the dashboard's key table, each with Allow or Remove.
// Which rows and which button come from huntSiteRows (pageKeys.js); this only renders them.
const sitesNote = document.getElementById("sites-note");
const sitesList = document.getElementById("sites-list");
let sitesSeq = 0;
async function renderSites() {
  const seq = ++sitesSeq;
  const res = await apiGet(PAGE_KEYS_PATH);
  const origins = (await chrome.permissions.getAll().catch(() => null))?.origins ?? [];
  if (seq !== sitesSeq) return; // a newer render is on its way
  sitesList.replaceChildren();
  let note = "";
  if (res?.authRequired) note = "Log in to the dashboard to see its hunt sites.";
  else if (res?.status === 404 || res?.status === 405) note = "This dashboard doesn't list hunt sites yet.";
  else if (!Array.isArray(res?.hunts)) note = "Could not load the hunt sites.";
  const rows = note ? [] : huntSiteRows(res, origins);
  if (!note && !rows.length) note = "No active hunt lists a site yet.";
  sitesNote.textContent = note;
  sitesNote.hidden = !note;
  for (const row of rows) {
    const li = document.createElement("li");
    const main = document.createElement("div");
    main.className = "s-main";
    const name = document.createElement("b");
    name.textContent = row.site;
    main.append(name);
    const hunts = document.createElement("div");
    hunts.className = "s-hunts";
    hunts.textContent = row.hunts.join(", ");
    li.append(main, hunts);
    if (row.viaWildcard) {
      // Allowed by another grant (every site, or a parent domain): removing this site's own
      // pattern would change nothing.
      const via = document.createElement("span");
      via.className = "s-via";
      via.textContent = row.allowedVia;
      main.append(via);
      sitesList.append(li);
      continue;
    }
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = row.granted ? "Remove" : "Allow";
    btn.addEventListener("click", async () => {
      // First await, inside the click: the browser only asks from a user action.
      const ok = row.granted
        ? await chrome.permissions.remove({ origins: [siteOrigin(row.site)] }).catch(() => false)
        : await chrome.permissions.request({ origins: [siteOrigin(row.site)] }).catch(() => false);
      if (!ok) status.textContent = row.granted ? "Could not remove " + row.site + "." : row.site + " was not allowed.";
      renderSites();
    });
    main.append(btn);
    sitesList.append(li);
  }
}
renderSites();
chrome.permissions.onAdded.addListener(() => renderSites());
chrome.permissions.onRemoved.addListener(() => renderSites());
