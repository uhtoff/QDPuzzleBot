# 1.5.0 test findings (stetson, 2026-12-01) — log only, fix when user says please

1. (minor, cosmetic) Options → Hunt sites is untidy: plain bullet list, each site's hunts crammed into one long parenthetical ("Test 14 — Bot Public Beta Area, Store Review — …"), Remove buttons sit inline at ragged positions, "Allowed via *.example.com" is unstyled text with no button. Wants a tidier layout (e.g. one row per site: site name + status/button aligned right, hunts listed beneath in muted text).
2. (visible bug, Chrome + Firefox) Picker rows overflow the narrow sidebar: "Make this its page" is clipped at the right edge ("Make this its page" cut off), both buttons sit on one line beside the puzzle name. The rows need to wrap/stack at panel width (e.g. buttons below the name, or shorter labels) — the inspection-only "two buttons per row wrap cleanly" check failed.
   2b. Same clipping with ONE button (ungranted site, only "Make this its page"): the button's right edge is still cut off, with plenty of free space to the left of it. So it isn't only two buttons not fitting — the row/list itself is wider than the panel (suspect: .p-row width/padding or a nowrap/min-width on the action button pushing past the container; check the new .p-row/.p-act CSS from Task 8 of the 1.5.0 build). This is a 1.4.1-path regression (picker on an ungranted site).
   (pass) Dashboard-first tab → open sheet within 30 s stays open: checked with User guide and Privacy (there is no 'Help' link — checklist wording should say User guide).
3. (bug, Firefox) Duplicate folding not working in Firefox on 1.5.0 (details pending: which link source; did it fold on 1.4.x in FF). Leading hypothesis: Firefox reports a new link-opened tab's first status event on about:blank / with the URL withheld (no `tabs` permission, no host match), and the strict R2 rule (hidden status event ends candidacy at once, 450962ef) forfeits the tab before the sheet URL arrives — so ALL folds die in FF, not just sheet-cell redirects. Confirm with the onUpdated logger in the FF background console (about:debugging → Inspect).
   3 CONFIRMED by FF onUpdated log (dashboard link and sheet link both fail to fold in FF; both fold in Chrome). Firefox's FIRST event for the new tab is {"status":"loading"} with tab.url undefined (its initial about:blank, hidden without `tabs`), then {"title":…} with the sheet URL readable, then loading/complete with the sheet URL. Strict R2 forfeits on that first hidden "loading", so no Firefox fold can ever happen.
   Fix options to put to the user (not decided): (a) forfeit only on a hidden "complete" (an unreadable page actually finished loading) — FF's initial blank never completes, the reviewer's 2 s-then-complete case still forfeits; gap: navigating off a hidden page before it completes; (b) ignore a hidden event that is the tab's very first event — but Chrome's ungranted-first-page R2 case looks identical, so (b) reopens R2; (c) Firefox-only exemption — brittle. Leaning (a).
   DECISION (user, 2026-12-01): go with (a) — only a hidden "complete" forfeits fold candidacy.
4. (feature gap) On a general page of an allowed hunt site (Puzzle Boat's "Puzzles and Clues" list), the panel sticks on Flight Risks. Likely cause: the tab is remembered against Flight Risks (opened from the dashboard / linked earlier), and the list page has no key match ("none"), so precedence falls back to the remembered puzzle — or an earlier "Show its chat here" override. User wants an explicit way to say "this is a general page" → show the hunt's general chat. Candidate shape (to propose, not decided): a "General (no puzzle)" row/action at the top of the picker that sets a per-page override to the hunt's general channel for this URL (and/or "Forget this tab's puzzle"). Need to confirm which path produced Flight Risks before designing.
5. (BUG, key matching) On Two Face's page (pandamagazine.com/island10/index.php?f=showPuzzle&id=WKGNK) the panel shows Flight Risks with "Not this puzzle?" — so source is key or override; override is per-URL, so it is a KEY match. Hypothesis: Flight Risks has a hand-set URL like index.php?f=showPuzzle&id=XXXXX while the other puzzles only have GUESSED urls (/island10/puzzle/two-face …). Guessed urls count toward the 3-URL threshold, and none contain "index"/"php"/"showpuzzle", so those structural tokens become Flight Risks' unique keys — every real puzzle page on the site then matches Flight Risks. Same weak-key class as the external review's finding 1, but now affecting which chat is shown. Verify: user opens https://puzzbot.com/api/page-keys (logged in) and reads Flight Risks' "keys" for the 1.5 Review hunt.
   Fix directions (not decided): keys only from hand-set URLs (guessed urls neither give keys nor count to threshold); or require a key to come from the URL's "identifying" part (last path segment / query values, not param names or file extensions); or require ≥3 HAND-SET urls.
   5 update: user had used "Show its chat here" (not Make this its page) on Two Face's page; "Make this its page" on it fixed the panel — consistent with the weak-key hypothesis (Two Face now shares index/php/showpuzzle, so they stop being Flight Risks' unique keys).
5b. (possible BUG) "Show its chat here" on Two Face's page did not stick — the panel kept going back to Flight Risks. An override is first in precedence, so it should have won over any key match. Needs repro: was the picker opened on that same URL (not the list page), and did the panel briefly show Two Face before reverting (would point at a later refresh/key-table reload ignoring or dropping the override, or URL normalisation mismatch on ?f=showPuzzle&id=…)?
   5 CONFIRMED by user: weak structural keys from one hand-set URL among guessed ones.
   4b. Same stickiness again: tab "made the page" for Two Face, then navigated to Cherchez la Vache's page (index.php?f=showPuzzle&id=GFVZI) → panel shows Two Face (no "Not this puzzle?" link → source "remembered"). Cherchez has only a guessed URL, so its page can't key-match; the remembered-tab fallback then shows the WRONG puzzle with no correction link. The remembered fallback for "none" on a granted site is actively misleading once the tab has moved to another puzzle's page.
6. (expectation gap / docs) User expected automatic matching after ~4 linked puzzles. Reality: the 3-URL threshold is long met; a page matches only a puzzle whose OWN stored URL contains an identifying token of that page. Puzzle Boat HTML pages are identified only by a random id (id=GFVZI), which a guessed URL never contains — so every PB HTML page needs its puzzle linked once (cross-team sharing then copies it to other teams). PB PDFs (pba_<name>_<id>.pdf) may auto-match via name words from the guessed URL. Needs: clearer expectation-setting (user guide / panel hint), and consider whether the picker should pre-rank by page title (it does) so linking each is one click.
7. (possible BUG) Bad Leads' stored link is its PDF (pba_bad_leads_<id>.pdf). Its HTML solution page (index.php?f=showPuzzle&id=<id>) correctly shows Bad Leads — presumably a key match on the shared <id> token — but NO "Not this puzzle?" link appears under the head. pageOffers shows it for source key/override with a puzzle, so either the source was "remembered" (how was this tab opened?) or the correction bar isn't rendering. Check pageMatch.source for that tab.
   (explained, not a bug) Picker "✓" = puzzle solved (panel.js:577; Flight Risks was solved on test); "set" = link hand-set rather than guessed (panel.js:578). Possible UX note: the bare ✓ next to "set" reads like "link confirmed" — consider "solved" label/tooltip.
8. (BUG for multi-team viewers) Firefox, on Bad Leads' EXACT stored link (pandamagazine.com/island10/puzzles/pba_bad_leads_fzghg.pdf): panel says "This page isn't linked to a puzzle" + "Which puzzle is this page? Choose a puzzle" — i.e. matchPage returned AMBIGUOUS. Most likely cause: pandamagazine.com is a site of two visible hunts (Options listed "Multi team — Multi-team 2" and "1.5 Review — Bot Beta Area"); cross-team URL sharing copied Bad Leads' hand-set link to the other team's copy, so both hunts' Bad Leads carry key "fzghg" → two hits in different hunts → ambiguous. The final review had "declined to judge" exactly this (user in two teams of one hunt). Affects admins/testers and anyone in 2+ teams; ordinary solvers see one team.
   Fix directions (not decided): prefer the hunt the panel/dashboard is following or the tab's remembered hunt; or when every hit is "the same puzzle" across team copies (shared link), pick the user's own team / most recently viewed hunt; or offer a hunt chooser instead of "not linked". Confirm: does the FF login see both teams' hunts?
   DECISION (user): remove the solved ✓ from picker rows (panel.js:577) — the picker is for matching, not solving. Keep 'set'.
   8 CORRECTION: user says Bad Leads is NOT in the multi-team hunt — the cross-team hypothesis is wrong. New hypothesis: the hunt has a puzzle literally named "Puzzles", whose guessed URL (/island10/puzzle/puzzles) gives it the key "puzzles". The PDF lives under /island10/puzzles/…, so the page hits "Puzzles" (key "puzzles") AND Bad Leads (key fzghg/bad/leads) → ambiguous. Once Bad Leads' PDF link is in the table, "puzzles" stops being unique to "Puzzles" — so this persisting means Firefox is on a STALE key table (taken before the PDF was linked; the board-event refresh didn't reach it or didn't refresh the panel). Two separate issues: (i) a puzzle whose name is a common path word ("Puzzles", "Index", "Puzzle") steals site-wide path tokens as keys — same weak-key class as 5; (ii) FF key table not refreshing after a link made elsewhere. Test: reload the FF tab / reopen the panel; if it then shows Bad Leads, (ii) is confirmed.
   8 follow-up: after a reload, FF needed the extension re-installed (temporary add-on), which dropped the pandamagazine.com grant — expected for about:debugging temporary add-ons, not a bug (store installs keep grants across updates). With no grant: direct visit → "not linked" (correct 1.4.1 behaviour); opened from dashboard → remembered tab shows Bad Leads + grant banner, FF prompt "Access your data for sites in pandamagazine.com domains" (grant flow works). Re-test of the ambiguity pending: Allow, then open the PDF directly in a fresh tab.
9. (BUG, Chrome too) Bad Leads' explicitly set page (its PDF link) is not matched consistently in Chrome either — so not FF-specific and not just the reinstall. Unknown cause: candidates are the key table contents (Bad Leads' keys may be empty if "fzghg"/"bad"/"leads" collide), a stale table, or a refresh path that drops the match. Need the cached table: service-worker console line (on the checklist reply) printing each 1.5 Review puzzle's [name, keys, url].
   Design note: a page EXACTLY on a puzzle's stored link should match that puzzle outright, regardless of keys/ambiguity — currently exact-link only matters for Close solved, not for which chat shows.
10. (BUG, Firefox) CORRECTION to the 8 follow-up: the user pressed Allow for pandamagazine.com (in the extension) AFTER the reinstall, yet the panel still showed the grant banner and Firefox prompted again — so the extension did not recognise a grant Firefox had made. Suspects: FF reports the granted origin in a different form from siteOrigin()'s "https://*.<site>/*" (isSiteGranted literal/pattern compare), permissions.onAdded not firing / grantedOrigins not re-read in FF, or Options' request not actually persisting for a temporary add-on. Diagnose with `browser.permissions.getAll().then(p=>console.log(JSON.stringify(p.origins)))` in the FF background console.
   9 data (Chrome cached table, 1.5 Review, sites ["pandamagazine.com"]): Puzzles ["puzzle"] (guessed /island10/puzzle/puzzles); Flight Risk [flight,risks,rmplv]; Missing Twins [missing,nqhgs,twins]; Two Face [face,wkgnk]; Cherchez La Vache [cherchez,gfvzi,vache]; Bad Leads [fzghg,leads] — all PDFs under /island10/puzzles/. Table is CORRECT and current: Bad Leads' PDF tokens (island10 puzzles pba bad leads fzghg pdf) hit only Bad Leads → matchPage must return kind "puzzle". So finding 9's inconsistency is NOT in the keys — it's downstream: grant recognition (cf. 10), refresh timing, or precedence (remembered/override/blank). Need what the panel shows when it fails + chrome.permissions.getAll() origins.
   Weak-key example confirmed: "Puzzles" holds key "puzzle" (its own guessed URL path word) → any page with a /puzzle/ segment would match it.
11. (BUG, Chrome) In a tab, every puzzle PDF shows Bad Leads (e.g. pba_cherchez_la_vache_gfvzi.pdf, whose table keys cherchez/gfvzi/vache hit Cherchez only), with NO "Not this puzzle?" link. That is the 1.4.1 remembered-tab path (tab remembered for Bad Leads), i.e. refreshTab is NOT taking the granted-site branch — so the extension does not consider pandamagazine.com granted (cf. 10 in FF) even though the user allowed it. Strong lead: grant recognition (grantedOrigins contents vs isSiteGranted), not matching. Confirm with chrome.permissions.getAll() origins.
   11 update: chrome.permissions.getAll() origins = ["https://*.pandamagazine.com/*","https://docs.google.com/*","https://puzzbot.com/*"] — the grant IS present in the exact siteOrigin form, so grant recognition is probably NOT the Chrome cause (FF finding 10 still open). New lead: the panel reuses a cached entry when the target's sheet_url parses to the same {spreadsheetId, gid} as the tab's current entry (cacheValid / pageEntryValid). If these test puzzles have no google_page_id (no per-puzzle tab yet) every sheet_url is the bare hunt spreadsheet → identical → the cached Bad Leads entry is "still valid" for every puzzle. Confirm by printing sheet_url per puzzle from the cached table.
   DECISION (user): a page whose address is EXACTLY a puzzle's stored link must match that puzzle outright ("It should match it on having the whole URL!") — before/above key matching and ambiguity.
12. ROOT CAUSE for 4, 4b, 5b, 9, 11 (reproduced in the harness; repro at scratchpad/repro.test.js, scenarios A–G):
   - resolvePage (pageKeys.js:88) uses the tab's REMEMBERED sheet for any page whose match is none/ambiguous — it never checks the tab is still on the page it was linked/opened on (pageTabs already stores that url). Result is source "remembered", which gets no "Not this puzzle?" and no "Which puzzle?" offer (linkPicker.js pageOffers). So a tab linked to Bad Leads shows Bad Leads on every page that doesn't match exactly one puzzle.
   - What makes Cherchez's pages non-unique: most likely a SECOND visible hunt listing pandamagazine.com with the same puzzle URLs (Options showed "Multi team — Multi-team 2" on pandamagazine.com) → every page matches in two hunts → ambiguous → remembered wins. (Alt triggers: unreadable url at refresh; a /puzzle/ path token hitting "Puzzles"' weak key.)
   - Dashboard-opened tabs work perfectly (user confirmed) because they are on their own opened page.
   - 5b explained: showHere sticks for its exact URL; the puzzle's OTHER page (HTML vs PDF) falls back to the remembered sheet → looks like it didn't stick.
   Fix (to propose): in resolvePage use `remembered` only while normalisePageUrl(current) === normalisePageUrl(remembered.url) (keep today's behaviour when remembered.url is null: 1.4.x entries / unreadable); otherwise fall to "none" with offerPicker for ambiguous. Plus the user's exact-stored-link-wins rule, plus deciding how to treat the same URL matching in several visible hunts (prefer the remembered/followed hunt, or the user's own team).
13. (REGRESSION, broad) User: "Lots of folding things aren't working — multiple puzzle tabs remaining, Close solved not consistent. Generally working worse than before." Known contributors: strict R2 forfeits on Firefox's first hidden event (3, fix (a) decided); the remembered-tab fallback (12) muddies which puzzle a tab is; Close solved R1 now closes unopened pages only on the exact stored link, remembered pages only on opened/stored URL (deliberately stricter — some "not closing" is by design but may read as broken). Specific failing scenarios not yet captured (browser, how each tab was opened, what was expected).
   Proposal (not decided): a temporary debug build that logs every fold/close decision (candidate/forfeit/queued/folded/kept + reason) to the service-worker console, so one test pass yields a trace instead of piecemeal screenshots.
14. (BUG) Missing Twins' exact stored link (…/puzzles/pba_missing_twins_nqhgs.pdf) shows "Flight Risks" WITH "Not this puzzle?" (source key or override) and Close solved does not close it. Note the name: 1.5 Review's puzzle is "Flight Risk" (no s) — "Flight Risks" is most likely the OTHER hunt's puzzle (Multi-team 2, also on pandamagazine.com). So either an override from an earlier "Show its chat here" (Flight Risks) on this URL in this tab, or a cross-hunt key match. Either way the exact-stored-link rule (user decision) would have shown Missing Twins; Close solved keeps it because judgeTab names Flight Risks, not Missing Twins. More evidence that multiple visible hunts sharing a site is the main live trigger.

## Round 2 (staging 522b9018, 2026-12-02)
15. Firefox still not folding (user moving on to Chrome). Need the FF [pc] decision-log lines (fold.candidate / fold.forfeit / fold.bail) for one dashboard→open-sheet click.
16. Close solved doesn't close a puzzle page the user reached by navigating from the hunt's web page (puzzle list → puzzle page). Likely BY DESIGN under R1: an unopened page closes only on its puzzle's EXACT stored link; if the stored link is the PDF and the tab is on the HTML page (or vice versa), it is kept. Needs the user's call: keep R1, or allow closing a key-matched page when the matched key is the puzzle's id-like token from its own hand-set link (e.g. "fzghg"), or store both page and PDF links. Confirm with close.item log lines.
17. (BUG) Tab exactly on Flight Risk's stored link (…/puzzles/pba_flight_risks_rmplv.pdf), Flight Risk solved → Close solved keeps it. The toolbar picker on that tab offers "Show its chat here" + General, which are hidden on exact pages — so the extension does NOT see an unambiguous exact match there. Most likely: the other visible hunt on pandamagazine.com (Multi-team 2, whose "Flight Risks" showed up in round 1) holds the SAME stored link (cross-team shared), so the exact match spans two hunts → ambiguous without a hunt preference → judgeTab null → kept (and pressContext → ambiguous → dead actions offered). Confirm with the [pc] match / close.item log lines for that tab.
   Fix direction: for an exact link held in several visible hunts, Close solved should close when the holder in the tab's preferred hunt is solved, or when every holder is solved; the picker/press should use the same preference (it does via preferHuntsFor — check why not here: tab may have no remembered/last hunt).
   17 CORRECTION: the picker screenshot was unrelated (just showing formatting) — withdraw the "picker offers Show here so not exact" evidence. 17 stands as: exact stored link of a solved puzzle not closed; cause unknown until the [pc] match / close.item lines are captured.
18. (cosmetic) Picker row layout looks bad at sidebar width: name left, "Show its chat here" right on the first line, "Make this its page" wrapped alone on a second line at the left — ragged and visually detached from its row. Wants a cleaner layout, e.g. name on its own line and both buttons together on the line below (or a compact two-button group right-aligned), consistent for one- and two-button rows; General row matching.
   17 CONFIRMED by decision log: the hand-navigated tab on Flight Risk's exact link logs `match source none, kind ambiguous, huntUid null` → the exact link is held by puzzles in TWO visible hunts (7 hunts in the table). With no hunt preference (tab not opened from the dashboard, no remembered/last hunt) it stays ambiguous, so no keyed item is created and Close solved keeps it. The dashboard-opened copy resolved `exact, huntUid 6RT82Z, puzzleId 2355` (remembered hunt preference) and closed ("on the URL it was opened with"). Only affects people who see more than one team's copy (admins/testers).
   Fix direction (to put to user): add a window-level "current hunt" preference — the hunt of the last board/puzzle the user viewed in that window (here the 6RT82Z board tab) — used by refreshTab, pressContext and Close solved's judge when the tab itself has none.
   17 VERIFIED by user: removing the duplicate link from the other hunt → the hand-navigated tab closed on Close solved. Cause = same exact link in two visible hunts with no hunt preference.
19. (gap / feature, NOT a regression) Puzzle pages don't fold. Duplicate folding has only ever covered Google Sheets tabs and dashboard board tabs (179de2f7, 1.2.2); a hunt-site puzzle page has never been folded, and openPage (dashboard "Puzzle page" link, background.js openPage ~1313) always creates a new tab with no reuse check. Log confirms: the PDF tab logs `fold.bail … first page was not this sheet`. Proposal (needs user OK): (a) openPage first looks for an open tab in the window on the same normalised URL and switches to it instead of opening another; (b) optionally fold a NEW tab whose first readable page is exactly an already-open puzzle page (granted sites only, same rules as sheet folding).
   DECISION (user): build both (a) openPage reuses an open tab on the same page and (b) fold a new tab that duplicates an open puzzle page.
20. (BUG) General (hunt chat) works but doesn't stick — reverts (when/how not yet captured).
   Note: user could not make a page match two puzzles in the 1.5 Review hunt alone (ambiguity only arose via the duplicate link in another hunt). Chat itself working well.
FIX ROUND 3 authorised ("please"): 17 (window current hunt), 18 (picker layout), 19 (a)+(b), 20 (General sticking); 16 stays exact-only (no decision to change); 15 FF fold awaits a log.
   Round 2 Chrome results (user): checklist sections 0–6 working on Chrome. New puzzle: linking its PDF (Necklaces) made its solution page match automatically.
   DECISION (user) for 16: Close solved should ALSO close a solved puzzle's other pages (solution page etc.), not only the exact stored link. Ruling (controller): close a hand-opened page when it key-matches the solved puzzle unambiguously through an "id key" — a key token that is NOT one of the puzzle name's own words (fzghg/rmplv/gfvzi qualify; "leads"/"twins" don't). Name words are what produced false matches.
   User wants puzzle sheets to fold (Firefox still not folding sheets). FF onUpdated log for two opens of the same sheet: hidden "loading" → title (url readable) → loading+url → loading+gid ×2 → complete. No hidden "complete", so D2 should keep candidacy; need the FF [pc] fold.* lines (browser.storage.local.set({debugDecisions:true})) to see why it still doesn't fold.
   15 update: the FF console the user used was the PANEL page (global moz-extension://…/src/panel.html), not the background, so no [pc] lines appear there; and the picker still shows solved ✓ ticks in FF, which were removed in the test-fix round → Firefox is running an OLD build of the temporary add-on (same version number 1.5.0, so about:debugging can't tell). FF results so far are not valid for current code. Action: re-copy puzzle-chat-firefox-1.5.0.zip, Load Temporary Add-on with the new file, and use about:debugging → Puzzle Chat → Inspect for the background console.
   15 RESOLVED: with the current build loaded (Firefox restarted), Firefox sheet folding works. Earlier FF failures were an old temporary add-on.
Round 3 review (B+fixes): Important — weak id keys (pdf/puzzles/2026) would close unrelated pages; fix: id key must be in idTokens (last path segment sans extension + query values) of both page and stored link. Sent with 2 minors to Task B agent.

## Round 3 results (staging 7ea77dc8, 2026-12-02)
- PASS: two hunts holding the same link ("shared links don't break").
- PASS: dashboard Puzzle page switches to the already-open tab.
- UNCLEAR: "Chat is showing on the extra tabs still but…" — likely the duplicate puzzle page did NOT fold (extra tab stays, showing the chat); awaiting confirmation + [pc] fold lines.
- PASS: duplicate puzzle pages fold.
- PASS: picker layout ("better").
21. (BUG) CORRECTED by user: "extra PAGES" not closing — i.e. the round-3 id-key closing (finding 16: a solved puzzle's HTML/solution pages) is not closing them in Chrome. Need the [pc] match + close.item lines for one such tab, and the puzzle's stored link + the page address.
   21 data: stored link …/puzzles/pba_flight_risks_rmplv.pdf; page …/index.php?f=showPuzzle&id=RMPLV. idTokens(page)={index, showpuzzle, rmplv}, idTokens(stored)={pba, flight, risks, rmplv}; name words {flight, risk} → id key "rmplv" qualifies, so canClose would close it. But the log has NO close.item line for the HTML tab at all — it never became a Close-solved item. Code reading (background.js closeSolved keyed scan ~1565): the scan SKIPS any tab in pageTabs. Leading hypothesis: that HTML tab carries an older remembered entry (from earlier linking/testing, for another puzzle's sheet), so it is neither scanned as keyed nor a page item for Flight Risk (its page lookup is the other, unsolved puzzle). Gap: a remembered tab that has moved OFF its remembered page should be judged by its current page (consistent with R-B). Confirm with the [pc] match line for that tab (source).
   21 ROOT CAUSE (from the tab's [pc] match): source "override", puzzleId 2355 (Flight Risk) — the HTML tab has a "Show its chat here" override naming Flight Risk itself (from earlier testing). judgeTab returns idKey null whenever there is an override, and the keyed scan requires `!g.override && g.idKey`, so an override naming the SAME solved puzzle keeps the page (the earlier "cautious" ruling). Proposed: an override naming the solved puzzle counts as that puzzle's page → close (the user explicitly said this page is that puzzle); an override naming another puzzle, or General, still keeps.
   21 FIXED (local staging d028aef3, not pushed): an override naming the solved puzzle now closes; another puzzle / General still keep.
22. (BUG) Necklaces' HTML page (index.php?…) did not close when Necklaces was solved: its [pc] match is source key, huntUid VS4R9O, puzzleId 2353 — i.e. it matched a puzzle in ANOTHER hunt (VS4R9O), not the solved one. Cross-team sharing copies a hand-set link to the other team's copy, so both hunts key the same id; the window/tab preference chose VS4R9O.
23. (BUG) "Flight Risks sticking again": new puzzle Previous Aliases — its PDF (exact link) shows Previous Aliases, but its HTML page index.php?f=showPuzzle&id=HBGFO shows "Flight Risks" (other hunt's puzzle, with an s) with "Not this puzzle?". Most likely hunt VS4R9O stores Flight Risks as index.php?f=showPuzzle&id=RMPLV while its other hand-set links are PDFs, so R-A still makes index/php/showpuzzle unique → keys → every HTML page on the site matches Flight Risks in VS4R9O. Structural-token problem (5) survives R-A when one hunt mixes link shapes. Fix direction: compute key uniqueness SITE-WIDE across all visible hunts' distinct stored links (identical copies count once), so tokens used by two different puzzles anywhere on the site are structural; and/or only key from id positions.

## 2026-12-02 rethink of 22/23 (user: cross-team matching was over-engineered)
- User's model: a hunt-site URL is the same page for every team; "whose copy" only matters to someone holding several
  teams' roles (the server has no admin widening: /api/page-keys already = holds the team role; old option B is void).
- DECISIONS (user): chat on a page several hunts hold follows the WINDOW'S CURRENT HUNT only; Close solved acts for
  the hunt whose BOARD it was pressed on ("anything that matches for that hunt").
- 22 FIXED (local staging, not pushed): per-tab preference chain deleted (preferHuntsFor, preferred(), huntOfSheet);
  matchPage/pressContext/judgeTab take one `hunt`; closeSolved(pressedHunt) from the sender board URL; an
  address-matched page (exact/key) no longer sets the window's hunt. KEPT matchPage `narrowed`: deleting it re-broke
  finding 20 (General reverting on a link two hunts hold) - its test went red.
  Behaviour changes for a two-team viewer: a tab on a page only one hunt holds no longer carries that hunt to its next
  page (needs a board/sheet/linked page in the window first); Close solved on hunt X's board closes X's solved
  puzzle's pages in every window, and never a page only another hunt's puzzle matches.
  Sheets + remembered pages on Close solved: unchanged (still any hunt) - asked, not answered.
- 23 FIXED (local staging, not pushed), SERVER ONLY: GENERIC_URL_WORDS in bot/core/page_match.py (html, index,
  showpuzzle, puzzle, puzzles, solution, solutions, hunt, page, view, show, print) are never puzzle or group keys,
  unless a word of that puzzle's own name (user's rule). KeySource gained `name`; the route passes it.
  REJECTED: "same path as the stored link, different query = another puzzle" in the extension matcher. Built, then
  dropped: 10 existing tests showed it stops a puzzle's own solution/sub-pages matching where stored links ARE the
  script page (Puzzleboat: index.php?f=showSolution&id=RMPLV, ...&id=RMPLV&part=2). From one stored link you cannot
  tell which word is the code, so a list is the workable answer; add words as the "Not this puzzle?" log shows them.
  Known gap: a furniture word not on the list still keys when only one stored link carries it.
- GPH-style sites (/puzzle/<slug>), user's note: no group keys (no round in the address) - harmless; Close solved only
  closes the exact page there, since the slug is the name and name words are not id keys (finding 16, deliberate).
- Helper-access constraint recorded in docs/superpowers/specs/2026-11-30-helper-access-design-notes.md (8e063441).
- 24 (user, 2026-12-02, after the push): pandamagazine page of a puzzle NOT YET ADDED (…showPuzzle&id=OQPPC) shows
  "Flight Risks". Cause from the user's /api/page-keys dump: hunt VS4R9O (Multi-team 2) puzzle 2353 "Flight Risks"
  holds NECKLACES' PDF link (…/island10/puzzles/pba_necklaces_id4f2.pdf, a test mis-link) and is that hunt's ONLY
  pandamagazine link, so its keys were [id4f2, island10, necklaces]: "island10" matched every page in the folder.
  (The dump also proves f3ca2ac5 deployed: "puzzles" is no longer a key.) Also the true cause of 22's Necklaces match.
  FIXED locally (not pushed): keys only for a puzzle whose SITE has >= 3 hand-set links in the hunt.
  Data to tidy by the user: 2353's wrong link.

## Second external review (2026-12-02, commits 57f5f220..479a3d8b) - all six points settled, local, NOT pushed
- 1 link-move leaked another hunt's link in "move_changed" -> FIXED 4246dc51 (reply carries the id only; no client read the field).
- 2 "Close solved can close an unrelated tab on the hunt's other site" -> REJECTED by user + me: a hunt's sites are its
  own and a code identifies the puzzle on all of them. Reasoning written into AGENTS.md ("Hunt sites, teams and page
  matching: what we deliberately do not guard against", 725c73b8). Read it before any cross-hunt "fix".
- Row 1 (PDF in one hunt, HTML exact in the other) -> FIXED 90c9bdcb: the deciding hunt's hit of any kind beats other hunts'.
- Row 2 (remembered tab moved to another puzzle's page never closes) -> FIXED 2db25db2: a remembered tab off its opened
  page is judged by the page it shows now.
- Row 3a (stored link with a space/accent/emoji can never be moved) -> FIXED fe980a60: page_url_key encodes like the
  browser; shared vectors extension/test/fixtures/page-url-vectors.json. NOT accent-folding: caf%C3%A9 != cafe (user confirmed).
- Row 3b (failed sheet write on the former holder reported as success) -> FIXED fe980a60.
- Row 4 (Puzzle page reuse race) -> FIXED: switch result checked, else a new tab.
- Verified after all of it: python 5167 passed, basedpyright 0, ruff clean, extension 685 passed, web-ext lint 0 errors
  (1 warning: Firefox for Android strict_min_version, pre-existing kind), both 1.5.0 zips rebuilt.
- 25 (user, 2026-12-02) FEATURE for 1.5.0, built, local: "Remove its link" in the picker. Why: a page exactly at a
  puzzle's stored link hides "Show its chat here" (the stored link wins), so a mis-link ("Puzzles" linked to Rules
  Lawyering's HTML page …&id=DUYOQ) could only be fixed by moving the link to another puzzle. Rows "This isn't X's
  page / Remove its link" sit above the puzzle list for each exact holder; inline confirm; server
  POST /puzzles/<id>/link {unlink:true, expected_url} (blank, never shared, 409 url_changed if it moved on); background
  "unlinked" message forgets the tab for that puzzle and reloads the key table. Decisions (user): in 1.5.0, blank
  afterwards (not the guess). panel.js rendering has no test runner: inspection only, needs the user's browser test.
- 25 USER-TESTED OK on Chrome (stetson, 2026-12-02, staging b2db4a01 deployed): "Remove its link" on the DUYOQ page
  showed "Link removed", the panel switched to Rules Lawyering by its key, and "Puzzles" shows "set link" on the dashboard.
- 26 (user, 2026-12-02): with the window following Multi team, pandamagazine pages other than the one link that hunt
  holds showed 1.5 Review's chat. FIXED 1c944d11 (pushed): when the deciding hunt lists the page's site, only its
  matches count (none -> no puzzle, picker available). Extension only; needs the new zip. User checks 4 and 5 passed
  before this; 3 was "hard to check".
- 27 (user): toolbar press on the dashboard hunt list opened "Which hunt is this page for?" -> FIXED (local): every
  dashboard page is "none" for a press.
- 28 (user): "This is the page for…" did not follow the last hunt selected -> FIXED (local): hint = window's current
  hunt (press + corrections); server detect_hunt lets the hint win on a site it lists (it lost to the directory rule
  because the test hunt Multi team's address is example.com/multi). Accepted cost in AGENTS.md: two different hunts
  on one host are separated only by the window's current hunt.
- User: switching hunts back and forth "works very well". With no hunt selected a pandamagazine page shows 1.5 Review:
  expected, it is the only hunt with a match (Multi team holds one exact link, no keys); not a remembered hunt.
- 29 (user): new window should follow the hunt LAST SELECTED anywhere, while still accessible, and not fall back to
  anything else if it is not -> BUILT 6d7ec6a3 (local): lastHunt in chrome.storage.local, used by currentHunt(windowId)
  only while the key table lists it; cleared on dashboard switch.
- 30 (user test): Close solved on Multi's board closed pages of puzzles solved only in 1.5; the Necklaces PDF once
  did not close from 1.5. Cause: sheets and remembered pages (opened from the dashboard or linked with "Make this its
  page") were never hunt-scoped, and a remembered tab still on its page was judged only by its remembered puzzle.
  FIXED 08ca8c8f (local): every Close solved path is scoped to the pressed hunt; every granted-site tab is judged
  by its address. Possible other cause of a kept PDF: a General override on it (kept by design, finding 20).
- DONE (user asked, "peace of mind"): tests/test_extension_team_gate.py, 37 cases, local. Every extension route asked as
  outsider / stranger / member with the real hunt_visible. Forcing hunt_visible to True failed all 26 non-member cases.
  NOT covered: /api/page-feedback (no hunt gate: it only writes an audit row from the caller's own text and returns
  {"ok": true}), /api/extension/ws-ticket and /csrf (no hunt data), and the socket loop itself (its two visibility
  helpers are covered). Fixture gotcha: asking twice in one test must stop the first set of patches first, or
  stop_patches leaves the first set's fakes live for later tests (59 unrelated failures until fixed).
- 31 (user): Close solved "did nothing", then behaved unscoped (both boards closing either hunt's pages). CAUSE (inferred
  from the pattern, not yet confirmed by a log): pressedHunt came from sender.url, which in the dashboard SPA can be the
  address the page was first LOADED on (hunt list -> null -> unscoped; another hunt's board -> wrong hunt/nothing).
  FIXED (local): pressedBoardHunt() reads chrome.tabs.get(sender.tab.id).url first. Also likely for "did nothing":
  a dashboard tab not reloaded after the extension was reloaded (its content script is dead until the tab reloads).
  Extension only: new zip, no deploy.
- 31 USER-CONFIRMED (Chrome, 2026-12-02): with fdd8e3a8 loaded, Close solved is hunt-scoped however the board was reached.
- USER CHECKLIST (Chrome, 2026-12-02, build fdd8e3a8, server 08ca8c8f): 1-9 PASS (matching x3, new window follows last
  hunt, picker follows the window's hunt, no question on the hunt list, Close solved: moved-on tab closes / stays,
  chosen page closes). Left: 10 move a link and back, 11 Puzzle page reuse, 12 folding; then Firefox 2, 4, 7, 12 +
  "Remove its link". Check 5 passing means the server deploy of 08ca8c8f is in place.
- USER CHECKLIST: 11 and 12 PASS; 10 (move a link) showed something odd once that the user could not reproduce.
- 32 (user): tapping a tab remembered for a 1.5 puzzle moved the window's hunt to 1.5 while the dashboard showed Multi.
  DECISION (user): only a BOARD (or drawer) or a PICKER choice (Show its chat here, General, Make this its page)
  selects the window's hunt; sheets and opened pages show their own chat but select nothing. FIXED + PUSHED 05a509b2
  (extension only; panel now sends huntUid with "linked"). Needs the new zip.
- 33 (user, three split windows): after "Make this its page" on a PDF, switching the dashboard to the other hunt left
  that tab on the first hunt's chat while the puzzle's HTML page went blank. DECISION (user): hide BOTH remembered
  pages and "Show its chat here" choices of another hunt on the current hunt's site (kept, shown again when their hunt
  is current). Also: other windows did not redraw when the hunt changed. FIXED + PUSHED (extension only): hiddenByHunt,
  huntOfSheet (back), refreshPanelTabs(exceptWindow) on a lastHunt change, refreshTab {redraw} selects no hunt
  (without it two windows on two boards loop for ever - the suite hung).
- 34 (user, split windows): "Show its chat here" for a 1.5 puzzle kept 1.5's chat while the dashboard window was on
  Multi, and reloading that tab pulled every window to 1.5. Causes: each window had its own hunt (the choice pinned
  the pages window), and a shown override re-selected its hunt on every refresh. FIXED and PUSHED 53589ba4 (first push attempt
  was refused by the permission layer; the user must approve it): ONE current hunt for the whole browser
  (windowHunts removed; `lastHunt` in local storage is it), and a picker choice selects its hunt once, in showHere /
  linkedPage. Extension only; new zip built.
- 34 USER-CONFIRMED (Chrome, split windows, build 53589ba4): all three checks pass. Seen once right after loading the
  build: both pages windows showed a picker until refreshed, and the Cherchez "Show its chat here" was gone (expected:
  chosen chats and remembered pages live in session storage, which reloading the extension clears). Picker-until-
  refresh NOT explained or reproduced; watch for it outside an extension reload.
- LEFT for 1.5.0: check 10 (move a link) once more; Firefox pass (2, 4, 7, 12, Remove its link, split-window hunt switch).
- CHROME COMPLETE (user, 2026-12-02, build 53589ba4): check 10 (Make this its page / move a link) fine on retry;
  every Chrome check has now passed. LEFT for 1.5.0: the Firefox pass only, then ship staging to main and upload.
- 35 (user, Firefox, split windows): page correctly showed no chat while following Multi, but the unread list above it
  was still 1.5 Review's. Not a Firefox quirk: on a tab with no chat the list followed the hunt THAT PANEL last showed
  (portHunt). FIXED (local, not pushed; extension only): portView uses currentHunt() first; wantedHunts includes it.
- 35 USER-CONFIRMED (2026-12-02): the unread list clears on switching hunts. Commit 2c4ac0d1 PUSHED 2026-12-02 (was awaiting the
  user's go-ahead to push. Separate, older, NOT for 1.5.0 (likely, only partly read): a message sent through the
  extension's relay is not recorded as the sender's own, so it shows as unread in a second browser.
- FIREFOX PASS (user, 2026-12-02, build 2c4ac0d1): switching hunts and the unread list follow; folding OK. One Close
  solved miss: a tab earlier identified as a puzzle in the OTHER hunt did not close; reopening the PDF closed it.
  Not investigated (no log); user: not an ongoing major problem. Relayed-messages-unread: user says leave it.
- USER: "we are done here". 1.5.0 testing complete on staging 2c4ac0d1. Next is the user's: push staging to main,
  store uploads, versions.json bump after Chrome publishes.
- FIREFOX: "Remove its link" also confirmed working (user). Firefox pass complete.
