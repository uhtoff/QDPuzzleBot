import { describe, it, expect } from "vitest";
import { logUrl } from "../src/lib/debugLog.js";

// The decision log never carries a query or a fragment (they can hold tokens or session ids):
// origin and path only, and `query: true` when the address had a query string.
describe("logUrl", () => {
  it("keeps origin and path, drops the query (flagged) and the fragment", () => {
    expect(logUrl("https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV&token=s3cret#top")).toEqual({ url: "https://puzzleboat.com/index.php", query: true });
    expect(logUrl("https://pandamagazine.com/island10/puzzles/a.pdf#page=2")).toEqual({ url: "https://pandamagazine.com/island10/puzzles/a.pdf" });
    expect(logUrl("https://example.com/p?")).toEqual({ url: "https://example.com/p" });
  });
  it("an empty, missing or unparsable address logs as null", () => {
    expect(logUrl("")).toEqual({ url: null });
    expect(logUrl(null)).toEqual({ url: null });
    expect(logUrl(undefined)).toEqual({ url: null });
    expect(logUrl("not a url ?x=1")).toEqual({ url: null });
  });
});
