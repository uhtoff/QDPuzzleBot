import { describe, it, expect } from "vitest";
import { isWebUrl, rememberedPageSheet, buildRequest, classifyPress, createLinkRequests } from "../src/lib/linkRequest.js";

const sheet = { spreadsheetId: "S", gid: "0" };

describe("classifyPress", () => {
  it("sheetAndBoardDoNothing", () => {
    expect(classifyPress({ url: "https://docs.google.com/spreadsheets/d/S/edit", isSheet: true, isBoard: false, pageTab: null })).toBe("none");
    expect(classifyPress({ url: "https://x/hunts/h", isSheet: false, isBoard: true, pageTab: null })).toBe("none");
    expect(classifyPress({ url: "u", isSheet: true, isBoard: false, pageTab: sheet })).toBe("none");
  });
  it("rememberedPageOffersRelink", () => {
    expect(classifyPress({ url: "https://p/1", isSheet: false, isBoard: false, pageTab: sheet })).toBe("relink");
  });
  it("unknownGivesPicker", () => {
    expect(classifyPress({ url: "https://p/1", isSheet: false, isBoard: false, pageTab: null })).toBe("picker");
    expect(classifyPress({ url: undefined, isSheet: false, isBoard: false, pageTab: null })).toBe("picker");
    expect(classifyPress({ url: "", isSheet: false, isBoard: false, pageTab: null })).toBe("picker");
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
