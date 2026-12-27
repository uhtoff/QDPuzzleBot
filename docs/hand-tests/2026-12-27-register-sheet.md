# Hand test: registering hand-added tabs

**Status: RS1 to RS21 passed on test, 2026-12-27; RS22 to RS25 NOT RUN** (RS1 to RS15 on `a7ebe8eb`, RS16 to RS21 on `af13d668`). RS16 to RS21 check
the separate unlink and bin buttons that came out of RS12; when RS12 was run the bin still only took a tab off the list,
which is now the unlink button.

- [ ] **RS1** {do} Make the hunt, unless FC10 already did.
  ```discord In your test server's bot channel
  !hunt HT Tabs:https://example.com, groups
  ```
- [ ] **RS2** {do} Make a group and two puzzles outside it, one at a time. Say yes to the list.
  ```discord In HT Tabs's main channel
  !mp Plum
  !p Stew, Broth
  ```
- [ ] **RS3** {do} Add a puzzle to the group, and wait until One's drawer says "In Plum's file".
  ```discord In HT Tabs's Plum channel
  !p One
  ```
- [ ] **RS4** {do} Open Stew's sheet, which is in the hunt's own spreadsheet. Add four tabs by hand with these names, and type "hello" in a cell of each.
  ```lines Tab names, in the hunt's own spreadsheet
  Grid copy
  Stew scratch
  alt text
  For One
  ```
- [ ] **RS5** {do} Open One's sheet, which is in Plum's spreadsheet. Add one tab with this name, and type "hello" in a cell of it.
  ```lines Tab name, in Plum's spreadsheet
  anagrams
  ```
- [ ] **RS6** Register a tab by name. It becomes "Grid copy (Stew)" in the same place, the bot announces it, and it is in Stew's pinned message and drawer. Its link is the one it had.
  ```discord In Stew's channel
  !register_sheet Grid copy
  ```
- [ ] **RS7** Register with no name. Buttons offer the four other tabs, each with its spreadsheet. Press **For One**. It appears in Plum's spreadsheet beside One's tab as "For One (One)" with "hello" in it, it has gone from the hunt's spreadsheet, and the announcement says its link is new.
  ```discord In One's channel
  !register_sheet
  ```
- [ ] **RS8** Dashboard, **Manage**, Maintenance, **Unregistered tabs**, **Find tabs**. It lists exactly "Stew scratch" (already set to Stew), "alt text" and "anagrams". No puzzle's tab, "Moved" note or notes tab is listed.
- [ ] **RS9** Choose **The hunt** for "anagrams", leave "alt text" empty, press **Register 2 tabs**. Both rows go and "alt text" stays. "anagrams" is now in the hunt's own spreadsheet with "hello" in it and is listed under **Hunt working sheets**; "Stew scratch (Stew)" is in Stew's drawer.
- [ ] **RS10** Solve One. Its tab and "For One (One)" both go green.
  ```discord In One's channel
  !solve ONE
  ```
- [ ] **RS11** Unsolve it. Both lose the green.
  ```discord In One's channel
  !unsolve
  ```
- [ ] **RS12** In Stew's drawer press the bin beside "Stew scratch". It leaves the list; the tab is still in the spreadsheet. **Find tabs** lists it again.
- [ ] **RS13** Set that row to **Broth** and register it. The tab is now "Stew scratch (Broth)", with one puzzle's name, not two.
- [ ] **RS14** Rename Broth. The tab becomes "Stew scratch (Consomme)".
  ```discord In Broth's channel
  !rename_puzzle Consomme
  ```
- [ ] **RS15** Manage, Reconcile, **Report (dry run)**. The only sheet tab among the orphans is "alt text".
- [ ] **RS16** {do} Have the bot make a sheet for One.
  ```discord In One's channel
  !add_sheet rough work
  ```
- [ ] **RS17** In One's drawer press **unlink** (the broken chain) beside "rough work". It leaves the list at once, and "rough work (One)" is still in Plum's spreadsheet. **Find tabs** lists it, already set to One. Register it: it is back in One's drawer, with One's name on the tab once, not twice.
- [ ] **RS18** Press the **bin** beside "rough work". It asks first. Press **Delete**: it leaves the list and the tab is gone from Plum's spreadsheet.
- [ ] **RS19** In Consomme's drawer press the **bin** beside "Stew scratch", then **Delete**. That tab is gone too, although you made it by hand.
- [ ] **RS20** Open **Hunt working sheets** and unlink "anagrams": the tab stays. Find it, register it to **The hunt** again, then use the bin beside it: it asks, and the tab goes.
- [ ] **RS21** Unlink from Discord. The reply says the tab is still in the spreadsheet, "Grid copy" leaves Stew's pinned message, and "Grid copy (Stew)" is still a tab.
  ```discord In Stew's channel
  !list_sheets
  !unlink_sheet 1
  ```
- [ ] **RS22** {do} Pick any unsolved puzzle on test whose drawer says "In a file of its own" (One in HT Tabs becomes one with **Give it its own file again…**). Open that file and add two tabs by hand.
  ```lines Tab names, in the puzzle's own file
  doodle
  spare
  ```
- [ ] **RS23** Within about five minutes both are listed in the drawer, with unlink and a bin beside each and no "manually added".
- [ ] **RS24** Unlink "doodle". It goes from the list and stays in the file. Type something in the file and wait five minutes: "doodle" does not come back. **Find tabs** lists it.
- [ ] **RS25** Press the bin beside "spare", then **Delete**. The tab goes from the file and does not come back to the list.
