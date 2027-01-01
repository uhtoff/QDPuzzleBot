import { describe, it, expect } from "vitest";
import { shouldApplyLookup, shouldCloseTab, planWindowClose, canClose, closeVerdict, keepOneSheetTab, keepsLastTab, keylessTable } from "../src/lib/closeSolved.js";

const url = (id) => "https://docs.google.com/spreadsheets/d/" + id + "/edit#gid=0";

describe("shouldApplyLookup", () => {
  it("does not resurrect a tab closed meanwhile", () => {
    expect(shouldApplyLookup(undefined, "A")).toBe(false);
  });
  it("skips when the tab now holds another spreadsheet", () => {
    expect(shouldApplyLookup({ spreadsheetId: "B" }, "A")).toBe(false);
    expect(shouldApplyLookup({ spreadsheetId: "A" }, "A")).toBe(true);
  });
});

describe("shouldApplyLookup with a gid", () => {
  it("applies only while the tab is still registered on that gid", () => {
    expect(shouldApplyLookup({ spreadsheetId: "A", gid: 7 }, "A", 7)).toBe(true);
    expect(shouldApplyLookup({ spreadsheetId: "A", gid: 8 }, "A", 7)).toBe(false);
    expect(shouldApplyLookup({ spreadsheetId: "A", gid: 8 }, "A")).toBe(true); // files mode: as before
  });
});

describe("shouldCloseTab", () => {
  it("closes only a tab still on the solved spreadsheet", () => {
    expect(shouldCloseTab({ url: url("A") }, "A")).toBe(true);
    expect(shouldCloseTab({ url: url("B") }, "A")).toBe(false);
    expect(shouldCloseTab({ url: "https://example.com/" }, "A")).toBe(false);
    expect(shouldCloseTab(null, "A")).toBe(false);
  });
  it("keeps a tab that is still loading", () => {
    expect(shouldCloseTab({ url: url("A"), status: "loading" }, "A")).toBe(false);
    expect(shouldCloseTab({ url: url("A"), status: "complete" }, "A")).toBe(true);
  });
  it("keeps a tab navigating to a different or non-sheet page, closes if same", () => {
    expect(shouldCloseTab({ url: url("A"), pendingUrl: url("B") }, "A")).toBe(false);
    expect(shouldCloseTab({ url: url("A"), pendingUrl: "https://example.com/" }, "A")).toBe(false);
    expect(shouldCloseTab({ url: url("A"), pendingUrl: url("A") }, "A")).toBe(true);
  });
});

describe("shouldCloseTab in a tabs hunt", () => {
  it("with a gid, keeps a tab now on another sheet of the spreadsheet", () => {
    const g = (ss, gid) => `https://docs.google.com/spreadsheets/d/${ss}/edit#gid=${gid}`;
    expect(shouldCloseTab({ url: g("A", 7) }, "A", 7)).toBe(true);
    expect(shouldCloseTab({ url: g("A", 8) }, "A", 7)).toBe(false);
    expect(shouldCloseTab({ url: g("A", 7), pendingUrl: g("A", 8) }, "A", 7)).toBe(false);
    expect(shouldCloseTab({ url: g("A", 8) }, "A")).toBe(true); // no gid: files mode, as before
  });
});

describe("keepsLastTab", () => {
  it("guards a tabs hunt's live spreadsheet", () => {
    expect(keepsLastTab({ kind: "sheet", tabId: 1, spreadsheetId: "A", gid: 5 })).toBe(true);
    expect(keepsLastTab({ kind: "sheet", tabId: 1, spreadsheetId: "A", gid: 5, onSolvedSheet: false })).toBe(true);
  });
  it("lets the solved spreadsheet's last tab close (user, 2026-12-17)", () => {
    expect(keepsLastTab({ kind: "sheet", tabId: 1, spreadsheetId: "S", gid: 5, onSolvedSheet: true })).toBe(false);
  });
  it("never applies to a files-mode sheet (no gid) or a page", () => {
    expect(keepsLastTab({ kind: "sheet", tabId: 1, spreadsheetId: "F" })).toBe(false);
    expect(keepsLastTab({ kind: "page", tabId: 1, spreadsheetId: "A", gid: 5 })).toBe(false);
  });
});

describe("keepOneSheetTab", () => {
  const t = (id, ss, lastAccessed) => ({ id, url: `https://docs.google.com/spreadsheets/d/${ss}/edit#gid=1`, lastAccessed });
  it("spares the most recently used tab when every tab of a spreadsheet would close", () => {
    const a = t(1, "A", 10), b = t(2, "A", 30);
    expect(keepOneSheetTab([a, b], [a, b])).toEqual([2]);
    expect(keepOneSheetTab([b, a], [b, a])).toEqual([2]);
  });
  it("spares nothing when another tab of that spreadsheet stays open", () => {
    const a = t(1, "A", 10), b = t(2, "A", 30);
    expect(keepOneSheetTab([a], [a, b])).toEqual([]);
  });
  it("counts each spreadsheet on its own", () => {
    const a = t(1, "A", 10), s = t(2, "S", 5), a2 = t(3, "A", 1);
    expect(keepOneSheetTab([a, s], [a, s, a2])).toEqual([2]);
  });
  it("still spares one when the list of open tabs came back empty (a failed query)", () => {
    const a = t(1, "A", 10), b = t(2, "A", 30);
    expect(keepOneSheetTab([a, b], [])).toEqual([2]);
  });
  it("breaks a tie, or a missing lastAccessed, by the lowest tab id", () => {
    const a = t(4, "A", undefined), b = t(3, "A", undefined);
    expect(keepOneSheetTab([a, b], [a, b])).toEqual([3]);
  });
});

describe("planWindowClose", () => {
  const t = (id, windowId) => ({ id, windowId });
  it("needs a blank tab only when every tab in the window closes", () => {
    expect(planWindowClose([t(1, 7), t(2, 7)], [t(1, 7), t(2, 7)], 7)).toEqual({ closing: [1, 2], needBlank: true });
    expect(planWindowClose([t(1, 7), t(2, 7), t(3, 7)], [t(1, 7), t(2, 7)], 7)).toEqual({ closing: [1, 2], needBlank: false });
  });
  it("ignores a candidate dragged to another window", () => {
    expect(planWindowClose([t(1, 7), t(2, 7)], [t(1, 7), t(2, 9)], 7)).toEqual({ closing: [1], needBlank: false });
  });
  it("closes nothing when no candidates remain", () => {
    expect(planWindowClose([t(1, 7)], [], 7)).toEqual({ closing: [], needBlank: false });
  });
});

describe("canClose", () => {
  const page = { kind: "page", tabId: 5, spreadsheetId: "A" };
  const sheet = { kind: "sheet", tabId: 5, spreadsheetId: "A" };
  it("closes a page tab wherever it is, unless it is loading or gone", () => {
    expect(canClose(page, { id: 5, status: "complete" })).toBe(true);
    // A readable URL that is a sheet or a dashboard board page is not closable; any other readable page is (see below).
    expect(canClose(page, { id: 5, status: "complete", url: url("B") })).toBe(false);
    expect(canClose(page, { id: 5, status: "complete", url: "https://quarantinedecrypters.com/hunts/x" }, (u) => u.includes("/hunts/"))).toBe(false);
    expect(canClose(page, { id: 5, status: "complete", pendingUrl: url("B") })).toBe(false);
    expect(canClose(page, { id: 5, status: "loading" })).toBe(false);
    expect(canClose(page, null)).toBe(false);
  });
  it("closes a page tab on a readable hunt URL, but not a sheet or board", () => {
    const isBoardUrl = (u) => u.startsWith("https://dash.example/hunts/");
    const done = { id: 5, status: "complete" };
    expect(canClose(page, { ...done, url: "https://hunt.example/p/1" }, isBoardUrl)).toBe(true);
    expect(canClose(page, { ...done, url: url("B") }, isBoardUrl)).toBe(false);
    expect(canClose(page, { ...done, url: "https://dash.example/hunts/x" }, isBoardUrl)).toBe(false);
    expect(canClose(page, { ...done, url: "https://hunt.example/p/1", status: "loading" }, isBoardUrl)).toBe(false);
    expect(canClose(page, { ...done, url: "https://hunt.example/p/1", pendingUrl: "https://hunt.example/p/2" }, isBoardUrl)).toBe(false);
  });
  it("a remembered page with an opened URL is kept on a readable other site, closed on the same site or when hidden", () => {
    const item = { kind: "page", tabId: 5, puzzleId: 1, openedUrl: "https://hunt.example/p/1" };
    const done = { id: 5, status: "complete" };
    expect(canClose(item, { ...done, url: "https://elsewhere.example/x" })).toBe(false);
    expect(canClose(item, { ...done, url: "https://hunt.example/p/9" })).toBe(true);
    expect(canClose(item, { ...done, url: "https://www.hunt.example/p/9" })).toBe(true);
    expect(canClose(item, { ...done })).toBe(true);
    expect(canClose({ ...item, openedUrl: undefined }, { ...done, url: "https://elsewhere.example/x" })).toBe(true);
  });
  it("checks a sheet tab against its spreadsheet", () => {
    expect(canClose(sheet, { id: 5, url: url("A") })).toBe(true);
    expect(canClose(sheet, { id: 5, url: url("B") })).toBe(false);
    expect(canClose(sheet, { id: 5, status: "complete" })).toBe(false);
  });

  it("a remembered page on a granted site closes on its opened URL or its puzzle's stored link, and stays elsewhere", () => {
    const item = { kind: "page", tabId: 5, spreadsheetId: "A", puzzleId: 1, openedUrl: "https://h.ex/p1/", storedUrl: "https://h.ex/alpha.html" };
    const done = { id: 5, status: "complete" };
    const by = (g) => () => g;
    expect(canClose(item, { ...done, url: "https://h.ex/p1" }, () => false, by({ puzzleId: null }))).toBe(true);
    expect(canClose(item, { ...done, url: "https://h.ex/alpha.html#x" }, () => false, by({ puzzleId: 1 }))).toBe(true);
    // A key match naming its own puzzle is not enough: /rules.html keys puzzle 1 ("html") but is neither URL.
    expect(canClose(item, { ...done, url: "https://h.ex/rules.html" }, () => false, by({ puzzleId: 1 }))).toBe(false);
    expect(canClose(item, { ...done, url: "https://h.ex/other" }, () => false, by({ puzzleId: 1 }))).toBe(false);
    expect(canClose({ ...item, storedUrl: "" }, { ...done, url: "https://h.ex/alpha.html" }, () => false, by({ puzzleId: 1 }))).toBe(false);
    expect(canClose(item, { ...done, url: "https://h.ex/other" }, () => false, by({ puzzleId: 2 }))).toBe(false);
    expect(canClose(item, { ...done, url: "https://h.ex/other" }, () => false, by({ puzzleId: null }))).toBe(false);
    expect(canClose({ ...item, openedUrl: null }, { ...done, url: "https://h.ex/p1" }, () => false, by({ puzzleId: null }))).toBe(false);
  });
  it("a keyed tab closes only while it still matches its solved puzzle", () => {
    const item = { kind: "keyed", tabId: 5, puzzleId: 1, storedUrl: "https://h.ex/p1" };
    const isBoardUrl = (u) => u.startsWith("https://dash.example/hunts/");
    const done = { id: 5, status: "complete", url: "https://h.ex/p1" };
    const by = (g) => () => g;
    expect(canClose(item, done, isBoardUrl, by({ puzzleId: 1 }))).toBe(true);
    expect(canClose(item, done, isBoardUrl, by({ puzzleId: 2 }))).toBe(false);
    expect(canClose(item, done, isBoardUrl, by(null))).toBe(false);
    expect(canClose(item, { ...done, status: "loading" }, isBoardUrl, by({ puzzleId: 1 }))).toBe(false);
    expect(canClose(item, { ...done, pendingUrl: "https://h.ex/p2" }, isBoardUrl, by({ puzzleId: 1 }))).toBe(false);
    expect(canClose(item, { ...done, url: url("A") }, isBoardUrl, by({ puzzleId: 1 }))).toBe(false);
    expect(canClose(item, { ...done, url: "https://dash.example/hunts/x" }, isBoardUrl, by({ puzzleId: 1 }))).toBe(false);
    expect(canClose(item, null, isBoardUrl, by({ puzzleId: 1 }))).toBe(false);
  });

  it("a keyed tab closes only on its solved puzzle's exact stored link", () => {
    // Stored links alpha.html, bravo, charlie; puzzle 1 (alpha.html) solved. "html" keys puzzle 1,
    // so /rules.html key-matches it, but it is not puzzle 1's page.
    const item = { kind: "keyed", tabId: 5, puzzleId: 1, storedUrl: "https://h.ex/alpha.html" };
    const done = { id: 5, status: "complete" };
    const is1 = () => ({ puzzleId: 1, override: false });
    expect(canClose(item, { ...done, url: "https://h.ex/rules.html" }, () => false, is1)).toBe(false);
    expect(canClose(item, { ...done, url: "https://h.ex/alpha.html" }, () => false, is1)).toBe(true);
    expect(canClose(item, { ...done, url: "https://h.ex/alpha.html/" }, () => false, is1)).toBe(true);
    expect(canClose(item, { ...done, url: "https://h.ex/alpha.html#frag" }, () => false, is1)).toBe(true);
    expect(canClose({ ...item, storedUrl: "" }, { ...done, url: "https://h.ex/alpha.html" }, () => false, is1)).toBe(false);
    expect(canClose({ ...item, storedUrl: undefined }, { ...done, url: "https://h.ex/" }, () => false, is1)).toBe(false);
  });

  it("a remembered page on its opened URL stays when Show its chat here names another puzzle there", () => {
    const item = { kind: "page", tabId: 5, spreadsheetId: "A", puzzleId: 1, openedUrl: "https://h.ex/p1" };
    const done = { id: 5, status: "complete", url: "https://h.ex/p1" };
    const by = (g) => () => g;
    expect(canClose(item, done, () => false, by({ puzzleId: 2, override: true }))).toBe(false);
    expect(canClose(item, done, () => false, by({ puzzleId: 1, override: true }))).toBe(true);
    // An override naming its own puzzle on neither URL: the solver chose this page for it, so it closes
    // (the user reversed R1's cautious keep, 1.5.0). Another puzzle's override there still keeps it.
    expect(closeVerdict(item, { ...done, url: "https://h.ex/other" }, () => false, by({ puzzleId: 1, override: true }))).toEqual({ close: true, reason: "you chose this page for its puzzle" });
    expect(closeVerdict(item, { ...done, url: "https://h.ex/other" }, () => false, by({ puzzleId: 2, override: true }))).toEqual({ close: false, reason: "its override names another puzzle" });
    expect(canClose(item, done, () => false, by({ puzzleId: 2, override: false }))).toBe(true);
  });

  // "Show its chat here" naming the solved puzzle makes a page that puzzle's page (1.5.0, user ruling).
  it("a keyed tab closes off its stored link when Show its chat here names its solved puzzle", () => {
    const item = { kind: "keyed", tabId: 5, puzzleId: 1, storedUrl: "https://h.ex/alpha.html" };
    const tab = { id: 5, status: "complete", url: "https://h.ex/index.php?f=showPuzzle&id=RMPLV" };
    const by = (g) => () => g;
    expect(closeVerdict(item, tab, () => false, by({ puzzleId: 1, override: true, key: null, idKey: null }))).toEqual({ close: true, reason: "you chose this page for its puzzle" });
    expect(closeVerdict({ ...item, storedUrl: "" }, tab, () => false, by({ puzzleId: 1, override: true, key: null, idKey: null }))).toEqual({ close: true, reason: "you chose this page for its puzzle" });
    // Another puzzle's override, or General (names no puzzle), keeps it.
    expect(canClose(item, tab, () => false, by({ puzzleId: 2, override: true, key: null, idKey: null }))).toBe(false);
    expect(canClose(item, tab, () => false, by({ puzzleId: null, override: true, key: null, idKey: null }))).toBe(false);
    // Still kept while loading or navigating, or as a sheet or dashboard page.
    const own = by({ puzzleId: 1, override: true, key: null, idKey: null });
    expect(canClose(item, { ...tab, status: "loading" }, () => false, own)).toBe(false);
    expect(canClose(item, { ...tab, pendingUrl: "https://h.ex/x" }, () => false, own)).toBe(false);
    expect(canClose(item, { ...tab, url: url("A") }, () => false, own)).toBe(false);
    expect(canClose(item, { ...tab, url: "https://dash.example/x" }, (u) => u.startsWith("https://dash.example/"), own)).toBe(false);
  });

  it("a remembered page off its URLs closes when Show its chat here names its own puzzle, and General keeps it", () => {
    const item = { kind: "page", tabId: 5, spreadsheetId: "A", puzzleId: 1, openedUrl: "https://h.ex/p1", storedUrl: "https://h.ex/alpha.html" };
    const tab = { id: 5, status: "complete", url: "https://h.ex/elsewhere" };
    const by = (g) => () => g;
    expect(canClose(item, tab, () => false, by({ puzzleId: 1, override: true, key: null, idKey: null }))).toBe(true);
    expect(canClose(item, tab, () => false, by({ puzzleId: 2, override: true, key: null, idKey: null }))).toBe(false);
    expect(closeVerdict(item, tab, () => false, by({ puzzleId: null, override: true, key: null, idKey: null })).close).toBe(false);
  });

  // Finding 16: Bad Leads (keys fzghg, leads) is stored as its PDF; its HTML and solution pages carry only the code.
  describe("an id key", () => {
    const stored = "https://puzzleboat.com/puzzles/pba_bad_leads_fzghg.pdf";
    const html = "https://puzzleboat.com/index.php?f=showPuzzle&id=FZGHG";
    const done = { id: 5, status: "complete", url: html };
    const by = (g) => () => g;
    const id7 = { puzzleId: 7, override: false, key: "fzghg", idKey: "fzghg" };
    for (const item of [
      { kind: "keyed", tabId: 5, puzzleId: 7, storedUrl: stored },
      { kind: "page", tabId: 5, spreadsheetId: "A", puzzleId: 7, openedUrl: stored, storedUrl: stored },
    ]) {
      it(`closes a ${item.kind} tab on its solved puzzle's other page`, () => {
        expect(closeVerdict(item, done, () => false, by(id7))).toEqual({ close: true, reason: "matches its puzzle's id key fzghg" });
        expect(canClose({ ...item, storedUrl: "" }, done, () => false, by(id7))).toBe(true);
      });
      it(`keeps a ${item.kind} tab matched only by a name word, ambiguous, a group, or for another puzzle`, () => {
        expect(canClose(item, { ...done, url: "https://puzzleboat.com/leads/rules.html" }, () => false, by({ ...id7, key: "leads", idKey: null }))).toBe(false);
        expect(canClose(item, done, () => false, by({ puzzleId: null, override: false, key: null, idKey: null }))).toBe(false);
        expect(canClose(item, done, () => false, by({ ...id7, puzzleId: 8 }))).toBe(false);
        expect(canClose(item, done, () => false, by({ puzzleId: 8, override: true, key: null, idKey: null }))).toBe(false);
        // (A page item judged null is off a granted site, where 1.4.1's rule applies.)
        if (item.kind === "keyed") expect(canClose(item, done, () => false, by(null))).toBe(false);
      });
      it(`keeps a ${item.kind} tab still loading or navigating, or now a sheet or dashboard page`, () => {
        // As judgeTab does: a sheet or the dashboard's origin is no hunt site, so it names nothing.
        const onSite = (tab) => (tab.url.startsWith("https://puzzleboat.com/") ? id7 : null);
        expect(canClose(item, { ...done, status: "loading" }, () => false, onSite)).toBe(false);
        expect(canClose(item, { ...done, pendingUrl: stored }, () => false, onSite)).toBe(false);
        expect(canClose(item, { ...done, url: url("A") }, () => false, onSite)).toBe(false);
        expect(canClose(item, { ...done, url: "https://dash.example/hunts/x" }, (u) => u.startsWith("https://dash.example/"), onSite)).toBe(false);
      });
    }
  });
});

describe("a group's own page", () => {
  const PAGE = "https://x.example/r";
  const item = { kind: "page", tabId: 1, puzzleId: 1, openedUrl: PAGE, storedUrl: PAGE };
  const tab = { id: 1, url: PAGE, status: "complete" };
  it("is kept, even where the solved puzzle's page was opened", () => {
    expect(closeVerdict(item, tab, () => false, () => ({ puzzleId: null, override: false, key: null, idKey: null, group: true })).close).toBe(false);
    expect(closeVerdict(item, tab, () => false, () => ({ puzzleId: 1, override: false, key: null, idKey: null })).close).toBe(true);
  });
  it("is still known after the table could not be refetched", () => {
    const out = keylessTable({ hunts: [{ uid: "h1", groups: [{ id: 10, url: PAGE, keys: ["r"] }], puzzles: [{ id: 1, url: PAGE, keys: ["r"] }] }] });
    expect(out.hunts[0].groups).toEqual([{ id: 10, url: PAGE, keys: [] }]);
    expect(out.hunts[0].puzzles).toEqual([{ id: 1, url: "", keys: [] }]);
  });
});
