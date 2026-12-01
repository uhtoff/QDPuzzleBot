# Extension 1.5.0: stetson test fixes, built for debugging (2026-12-01)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development.

**Goal:** fix the user's stetson test findings (`.ai/active/test-findings.md` in the main checkout, items 1–14) and ship a build that logs every fold and Close-solved decision. Version stays 1.5.0.

**Root cause** (reproduced; see finding 12). `resolvePage` falls back to the tab's remembered sheet on ANY page whose match is none or ambiguous, and that fallback has no correction offer. Two visible hunts on one site make most pages ambiguous. Weak keys, taken from guessed URLs and from a single hand-set URL, add false hits.

## User decisions (binding)
- **D1.** A page whose address is EXACTLY a puzzle's stored link matches that puzzle outright, before override, keys and the remembered tab. "Exactly" means `normalisePageUrl`-equal.
- **D2.** Firefox folding uses option (a): only a hidden `"complete"` status event (an unreadable page finished loading) forfeits fold candidacy. A hidden `"loading"` alone does not.
- **D3.** Remove the solved ✓ from picker rows. The picker is for matching, not solving. Keep "set".
- **D4.** Add a way to say "this is a general page", which shows the hunt's general chat.

## Controller rulings
- **R-A, keys come only from hand-set URLs.**
  - A puzzle's keys are derived only from its hand-set URL (`url_is_guess` false).
  - The `MIN_KEYED_PUZZLES` threshold counts hand-set usable URLs only.
  - Guessed URLs still count as "other stored URLs" when deciding whether a token is unique, so they can block a key but never be one.
  - Group keys follow the same rule: members with hand-set usable URLs.
  - `/api/page-keys` still lists every puzzle, with `url` (stored, guessed or not) and a new `url_is_guess` boolean.
  - Cost if wrong: a hand-opened PDF won't match on name words until 3 links are hand-set.
- **R-B, the remembered tab is scoped to its page.** `remembered` applies only when `normalisePageUrl(tab url) === normalisePageUrl(remembered.url)`. A `remembered.url` of `null` (1.4.x entries) keeps today's behaviour. Otherwise the result falls through to `"none"`, with `offerPicker` set for an ambiguous match.
- **R-C, several hunts on one site.** When hits (exact, key or group) span more than one hunt:
  1. Prefer the hits in the hunt of the tab's remembered puzzle, then those in the hunt of the tab's current registry entry.
  2. If that leaves exactly one hit, use it.
  3. Otherwise the result is ambiguous.
- **R-D, read grants fresh.** Firefox did not recognise a grant made in Options (finding 10), so `grantedOrigins` is re-read from `permissions.getAll()` whenever `refreshTab` handles a URL on a site listed in the key table. This read is cheap.
- **R-E, the "General" option.** The picker gets a top row, "General (hunt chat)". It sets a per-page override with target `{huntUid, general: true}`, which resolves through the existing hunt-chat lookup (`lookupHunt`). Close solved never treats a general override as a puzzle: `judgeTab` puzzleId is `null` and `override` is true, so the page is kept.
- **R-F, decision logging.**
  - A `debugLog(kind, data)` in the background writes `console.info("[pc]", kind, data)` only while `chrome.storage.local` `debugDecisions` is `true`. It is default off and cached, with the change listened for.
  - Log the fold path: candidate claimed, forfeit (with reason), queued, bailed (with reason), folded.
  - Log Close solved: the table fetch result, and each item considered with kind, tabId, url, verdict and reason.
  - Log `refreshTab`'s resolution: url, source, match kind, huntUid and puzzleId.
  - Keep data small and leave no secrets in it.
  - Document how to switch it on in the extension README: `chrome.storage.local.set({debugDecisions:true})` in the service-worker console.

## Global Constraints
- The worktree is `/home/russ/projects/puzzbot/.claude/worktrees/test-fixes-150` (branch `test-fixes-150`, from staging `f65b2821`). It is bootstrapped already.
- Commands are single foreground statements, wrapped in `timeout`, with output to `/tmp/tf-*.log`.
  - Python: `timeout 180 pipenv run python -m pytest <file> -q`
  - Types and lint: `basedpyright bot/` must show 0 errors, and `ruff` must be clean.
  - Extension: `cd extension && timeout 180 npx vitest run [file]`. The baseline is 559 passed, 0 skipped.
- Use TDD: a failing test first. Mutation-check every new behavioural test.
- If you change an existing test, state the contract that changed and show the assertion is no weaker.
- Do not change the manifest, and add no migrations.
- Keep the review-round guarantees, with their tests green:
  - Close solved closes an unopened page only on its exact stored link.
  - Close solved never closes the dashboard origin.
  - Close solved never closes the source tab of a right-click link.
  - A right-click link press offers "Make this its page" only.
  - The picker's writes stay pinned to their origin.
  - The composer blanks on a puzzle change.
- There is a repro test with the user's table and scenarios A–G at `.repro.test.js` in the worktree root (untracked; do not commit it). Port any scenario you need into the real test files.

---

### Task 1: Server, keys only from hand-set URLs (R-A)
- `bot/core/page_match.py` `derive_keys`:
  - `KeySource` gains `is_guess: bool` (default False).
  - Usable-for-keys means hand-set, non-blank and on a hunt site, and the threshold counts these.
  - `all_toks` still covers every stored URL.
- `bot/web/api.py` `page_keys_route`: pass `is_guess` per puzzle using the same `url_is_guess(...)` arguments as `hand_set_urls`, and add `"url_is_guess"` to each puzzle entry.
- Tests in `tests/test_page_keys.py` and `tests/test_page_keys_route.py`.
  - Existing tests built only from guessed URLs, e.g. `test_page_keys_guessed_urls_count`, change contract. Restate each, with the reason.
  - New: the user's table.
    - Five hand-set PDFs plus a guessed "Puzzles" at `/island10/puzzle/puzzles` → "Puzzles" gets no key, and each PDF puzzle keeps its id key.
    - One hand-set `index.php?f=showPuzzle&id=X` among guessed URLs → no keys at all (below the threshold).
- Commit: `fix(page-match): keys come only from hand-set links; guessed links block but never key`

### Task 2: Extension, which chat a page shows (D1, R-B, R-C, R-D, D4/R-E logic)
- `pageKeys.js`:
  - `matchPage` returns `kind: "exact"` for D1, before keys. Pick the puzzle whose `url` normalises equal; apply R-C if several match.
  - Apply R-C to key hits too. `matchPage(table, url, { preferHunts: [uid…] })` with the preference list is fine.
  - `resolvePage` order:
    1. exact
    2. override
    3. key/group
    4. remembered (R-B scoped)
    5. none

    Exact beats override: the URL IS that puzzle's link. A `general` override still wins over key and remembered.
  - `matchedForLog` and `judgeTab` handle `exact`. Treat `exact` as naming its puzzle.
- `background.js`:
  - `refreshTab` passes the preferred hunts (remembered and current entry) and re-reads grants (R-D).
  - The general override resolves through `lookupHunt`, and its target shape is accepted by `showHere`.
  - `pageOffers` / `snapshot`: "Not this puzzle?" also shows for `exact`.
- Tests (harness and unit):
  - the user's scenario D (two hunts, linked tab) now shows Cherchez, or offers the picker;
  - an exact stored link shows its puzzle even with an override for another puzzle;
  - the remembered tab is shown only on its page;
  - the general override shows hunt chat and Close solved keeps it;
  - a grant made with no `onAdded` (simulate by changing the permit list without firing the event) is recognised on the next refresh.
- Commit: `fix(extension): an exact stored link wins, a tab's remembered puzzle stays on its page, shared sites prefer the tab's hunt, grants read fresh`

### Task 3: Extension, Firefox folding (D2) and decision logging (R-F)
- `tabUpdate.js`: forfeit only on a hidden `status === "complete"`.
  - Tests:
    - Firefox's sequence: hidden `loading`, then title, then sheet `loading`/`complete`, with the sheet already open → folds.
    - The reviewer's case: hidden `loading`, hidden `complete`, then the open sheet after 3 s → not folded.
    - A Sheets-cell redirect that completes → not folded (still the accepted cost).
    - Restate the strict-R2 tests that change, with the reason.
- `debugLog` (R-F), wired into fold, Close solved and `refreshTab`.
  - Tests: nothing is logged when the flag is off; with the flag on, a fold and a Close-solved keep each emit one line with a reason.
- README: a "Debugging decisions" note.
- Commit: `fix(extension): Firefox folds again (only a finished unreadable page forfeits); optional decision log for folding, Close solved and matching`

### Task 4: Panel and copy (D3, D4 UI, findings 1, 2/2b, 6)
- Picker rows must not overflow at sidebar width (about 320px), with one or two actions.
  - Layout: the name on its own line with the buttons wrapping below, or the name truncated with the buttons on the right and wrapping. Use `min-width: 0`, `flex-wrap`, and no fixed widths.
  - Put the general row at the top of the list (R-E). It is shown only when the picker has a hunt.
- Remove the solved ✓ (D3).
- Options Hunt sites: one row per site.
  - The site name sits on the left, and the status or button aligns right ("Allowed via …" as a muted label).
  - The hunt labels go underneath in muted, smaller text, one per line or comma-separated with wrapping.
  - Keep the decisions in `huntSiteRows`.
- `docs/user-guide.md` (and the frontend guide if it renders from it; check): a short note on hunt sites.
  - Pages match automatically once a hunt has 3 or more puzzles with links set by hand.
  - Sites like Puzzle Boat need each puzzle's page or PDF linked once, then other teams get it too.
  - "Not this puzzle?" fixes a match. Use General for list pages.

  Follow the guide-upkeep rules in AGENTS.md / memory if they exist: build-check the guide.
- The DOM is inspection-only. Any decision goes in a pure helper with a test.
- Commit: `fix(extension): picker rows fit the sidebar, general-chat row, no solved tick, tidier Hunt sites; guide note`

## Verification
- The full python suite; basedpyright shows 0 errors; ruff is clean.
- The whole extension suite with 0 skipped.
- `package.sh` and `package.sh firefox`, with lint at 0 errors.
- The frontend build passes if the guide changed.
