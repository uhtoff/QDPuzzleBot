import { describe, it, expect, beforeEach, vi } from "vitest";
import { CSRF_PATH } from "../src/lib/csrf.js";

// A stored dashboard origin the test can switch mid-flight, and a fetch that
// records every URL it is asked for.
let stored;
let calls;
let onFetch;

beforeEach(() => {
  vi.resetModules();
  stored = "https://a.example";
  calls = [];
  onFetch = null;
  globalThis.chrome = {
    storage: { sync: { get: async () => ({ dashboardOrigin: stored }) } },
  };
  globalThis.fetch = async (url, opts = {}) => {
    calls.push({ url, method: opts.method ?? "GET" });
    if (onFetch) onFetch(url);
    if (url.endsWith(CSRF_PATH)) return { ok: true, status: 200, json: async () => ({ csrf: "tok" }) };
    const csrfRefused = calls.filter((c) => !c.url.endsWith(CSRF_PATH)).length === 1;
    if (csrfRefused) return { ok: false, status: 403, json: async () => ({ error: "csrf" }) };
    return { ok: true, status: 200, json: async () => ({ ok: true }) };
  };
});

describe("apiSend with an explicit origin", () => {
  it("sends the write, the token fetch and the CSRF retry to that origin even if the stored origin changes mid-flight", async () => {
    const { apiSend } = await import("../src/api.js");
    // The first time anything is fetched, the user switches dashboards.
    onFetch = () => {
      stored = "https://b.example";
    };
    const res = await apiSend("/api/x", "POST", { a: 1 }, "https://a.example");
    expect(res).toEqual({ ok: true });
    expect(calls.map((c) => c.url)).toEqual([
      "https://a.example" + CSRF_PATH,
      "https://a.example/api/x",
      "https://a.example" + CSRF_PATH,
      "https://a.example/api/x",
    ]);
  });

  it("without an explicit origin, the CSRF retry stays on the first attempt's origin when the stored one changes mid-flight", async () => {
    const { apiSend } = await import("../src/api.js");
    onFetch = () => {
      stored = "https://b.example";
    };
    const res = await apiSend("/api/x", "POST", { a: 1 });
    expect(res).toEqual({ ok: true });
    expect(calls.map((c) => c.url)).toEqual([
      "https://a.example" + CSRF_PATH,
      "https://a.example/api/x",
      "https://a.example" + CSRF_PATH,
      "https://a.example/api/x",
    ]);
  });

  it("apiGet with an explicit origin never reads the stored one", async () => {
    const { apiGet } = await import("../src/api.js");
    stored = "https://b.example";
    onFetch = null;
    await apiGet("/api/y", "https://a.example");
    expect(calls.map((c) => c.url)).toEqual(["https://a.example/api/y"]);
  });

  it("without an explicit origin, still uses the stored one", async () => {
    const { apiGet } = await import("../src/api.js");
    await apiGet("/api/y");
    expect(calls.map((c) => c.url)).toEqual(["https://a.example/api/y"]);
  });
});
