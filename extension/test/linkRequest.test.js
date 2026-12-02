import { describe, it, expect } from "vitest";
import { isWebUrl, rememberedPageSheet, buildRequest, classifyPress, createLinkRequests, linkRequestFits, dropsLinkOnUpdate } from "../src/lib/linkRequest.js";

const sheet = { spreadsheetId: "S", gid: "0" };

describe("classifyPress", () => {
  const base = { isSheet: false, isBoard: false, pageTab: null, linkUrl: null, url: "https://p/1" };
  it("sheetAndBoardDoNothing", () => {
    expect(classifyPress({ ...base, isSheet: true })).toBe("none");
    expect(classifyPress({ ...base, isBoard: true })).toBe("none");
    expect(classifyPress({ ...base, isSheet: true, pageTab: sheet })).toBe("none");
  });
  it("a dashboard page that is not a board (the hunt list, settings) does nothing either", () => {
    expect(classifyPress({ ...base, isDashboard: true })).toBe("none");
    expect(classifyPress({ ...base, isDashboard: true, pageTab: sheet })).toBe("none");
    expect(classifyPress({ ...base, isDashboard: false })).toBe("picker");
    // A right-clicked link to a dashboard page is no puzzle's page; one to a hunt page still is.
    expect(classifyPress({ ...base, isDashboard: true, linkUrl: "https://dash/hunts", linkIsDashboard: true })).toBe("none");
    expect(classifyPress({ ...base, isDashboard: true, linkUrl: "https://p/file.pdf", linkIsDashboard: false })).toBe("picker");
  });
  it("rememberedPageWithoutLinkOffersRelink", () => {
    expect(classifyPress({ ...base, pageTab: sheet })).toBe("relink");
  });
  it("rememberedPageWithLinkUrlOpensPicker", () => {
    expect(classifyPress({ ...base, pageTab: sheet, linkUrl: "https://p/file.pdf" })).toBe("picker");
  });
  it("unknownGivesPicker", () => {
    expect(classifyPress(base)).toBe("picker");
    expect(classifyPress({ ...base, linkUrl: "https://p/file.pdf" })).toBe("picker");
  });
  it("linkUrlThatIsASheetBoardOrNotWebDoesNothing", () => {
    expect(classifyPress({ ...base, linkUrl: "https://docs.google.com/spreadsheets/d/S/edit", linkIsSheet: true })).toBe("none");
    expect(classifyPress({ ...base, linkUrl: "https://x/hunts/h", linkIsBoard: true })).toBe("none");
    expect(classifyPress({ ...base, linkUrl: "mailto:a@b.c" })).toBe("none");
    expect(classifyPress({ ...base, linkUrl: "javascript:void(0)", pageTab: sheet })).toBe("none");
  });
  it("blankOrNonWebTabWithoutLinkDoesNothing", () => {
    for (const url of [undefined, "", "chrome://newtab/", "about:blank"]) {
      expect(classifyPress({ ...base, url })).toBe("none");
    }
  });
});

describe("createLinkRequests", () => {
  it("latestPendingWins", () => {
    const q = createLinkRequests();
    q.put(1, { tabId: 10 });
    q.put(1, { tabId: 11 });
    expect(q.take(1)).toEqual({ tabId: 11 });
  });
  it("deliversPendingOnConnect", () => {
    const q = createLinkRequests();
    q.put(1, { tabId: 10 });
    expect(q.take(1)).toEqual({ tabId: 10 });
    expect(q.take(1)).toBeNull();
  });
  it("perWindowIsolation", () => {
    const q = createLinkRequests();
    q.put(1, { tabId: 10 });
    q.put(2, { tabId: 20 });
    expect(q.take(2)).toEqual({ tabId: 20 });
    expect(q.take(1)).toEqual({ tabId: 10 });
  });
});

describe("buildRequest", () => {
  const tab = { id: 5, windowId: 3, url: "https://p/1", title: "Page" };
  it("page press uses the tab", () => {
    expect(buildRequest({ kind: "picker", tab, hintUid: "h1" })).toEqual({
      kind: "picker", tabId: 5, windowId: 3, url: "https://p/1", title: "Page", linkUrl: null, hintUid: "h1",
    });
  });
  it("link press carries linkUrl and selection title", () => {
    const r = buildRequest({ kind: "picker", tab, info: { linkUrl: "https://l/2", selectionText: "Sel" }, hintUid: null });
    expect(r.linkUrl).toBe("https://l/2");
    expect(r.title).toBe("Sel");
    expect(r.hintUid).toBeNull();
    expect(buildRequest({ kind: "picker", tab, info: { linkUrl: "https://l/2" } }).title).toBe("Page");
  });
  it("unreadable tab gives empty url and title", () => {
    const r = buildRequest({ kind: "picker", tab: { id: 1, windowId: 2 } });
    expect(r.url).toBe("");
    expect(r.title).toBe("");
  });
});

describe("rememberedPageSheet", () => {
  const r = { spreadsheetId: "S", gid: null };
  it("remembered + unreadable url -> page", () => expect(rememberedPageSheet({ remembered: r, isSheet: false, isBoard: false })).toBe(r));
  it("remembered + readable hunt url -> page", () => expect(rememberedPageSheet({ remembered: r, isSheet: false, isBoard: false })).toBe(r));
  it("remembered + sheet url -> sheet", () => expect(rememberedPageSheet({ remembered: r, isSheet: true, isBoard: false })).toBeNull());
  it("remembered + board url -> board", () => expect(rememberedPageSheet({ remembered: r, isSheet: false, isBoard: true })).toBeNull());
  it("not remembered -> not puzzle", () => expect(rememberedPageSheet({ remembered: null, isSheet: false, isBoard: false })).toBeNull());
});

describe("isWebUrl", () => {
  it("http(s) only", () => {
    expect(isWebUrl("https://a/b")).toBe(true);
    expect(isWebUrl("http://a")).toBe(true);
    expect(isWebUrl("javascript:alert(1)")).toBe(false);
    expect(isWebUrl("file:///x")).toBe(false);
    expect(isWebUrl("nope")).toBe(false);
    expect(isWebUrl(null)).toBe(false);
  });
});

describe("pending expiry", () => {
  it("stale request is ignored", () => {
    let t = 1000;
    const q = createLinkRequests(() => t);
    q.put(1, { tabId: 10 });
    t += 59000;
    expect(q.take(1)).toEqual({ tabId: 10 });
    q.put(1, { tabId: 10 });
    t += 61000;
    expect(q.take(1)).toBeNull();
  });
  it("dropTab removes only that tab's request", () => {
    const q = createLinkRequests();
    q.put(1, { tabId: 10 });
    q.put(2, { tabId: 20 });
    q.dropTab(10);
    expect(q.take(1)).toBeNull();
    expect(q.take(2)).toEqual({ tabId: 20 });
  });
});

describe("linkRequestFits", () => {
  const req = { tabId: 4, url: "https://p/1" };
  it("fits only the same tab at the same readable URL", () => {
    expect(linkRequestFits(req, { id: 4, url: "https://p/1" })).toBe(true);
    expect(linkRequestFits(req, { id: 5, url: "https://p/1" })).toBe(false);
    expect(linkRequestFits(req, { id: 4, url: "https://p/2" })).toBe(false);
    expect(linkRequestFits(req, { id: 4 })).toBe(false);
    expect(linkRequestFits(req, null)).toBe(false);
  });
});

describe("dropsLinkOnUpdate", () => {
  const req = { tabId: 4, url: "https://p/1" };
  it("drops on its own tab loading or changing URL", () => {
    expect(dropsLinkOnUpdate(req, 4, { status: "loading" })).toBe(true);
    expect(dropsLinkOnUpdate(req, 4, { url: "https://p/2" })).toBe(true);
    expect(dropsLinkOnUpdate(req, 4, { status: "complete" })).toBe(false);
    expect(dropsLinkOnUpdate(req, 5, { status: "loading" })).toBe(false);
    expect(dropsLinkOnUpdate(null, 4, { status: "loading" })).toBe(false);
  });
});
