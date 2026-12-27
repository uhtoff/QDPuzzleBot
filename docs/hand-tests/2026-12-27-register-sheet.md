# Hand test: registering hand-added tabs

**Status: NOT RUN.** Written from the code; the setup has not been tried. Needs real Google Sheets, which the automated
tests imitate. If time is short, do the setup and then RS7 to RS10 first: they move a tab between spreadsheets.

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
