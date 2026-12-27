# Hand test: registering hand-added tabs

**Status: NOT RUN.** Written from the code; the setup has not been tried. On **test** only, never live.
Needs real Google Sheets, which the automated tests imitate. Do RS4 to RS7 first if time is short: they
move a tab between spreadsheets.

**You need:** a hunt with **Spreadsheets** "One spreadsheet per group", called "HT Tabs" here.

- [ ] **RS1** {do} In HT Tabs's main channel, one at a time: `!mp Plum`, then `!p Stew, Broth` (say yes to the list). In Plum's channel: `!p One`. Wait until One's drawer says "In Plum's file".
- [ ] **RS2** {do} In the hunt's own spreadsheet (Stew's sheet) add four tabs by hand: `Grid copy`, `Stew scratch`, `alt text`, `For One`. In Plum's spreadsheet add a tab `anagrams`. Type "hello" in a cell of all five.
- [ ] **RS3** In Stew's channel: `!register_sheet Grid copy`. The tab becomes "Grid copy (Stew)" in the same place, the bot announces it, and it is in Stew's pinned message and drawer. Its link is the one it had.
- [ ] **RS4** In One's channel: `!register_sheet` with no name. Buttons offer the four other tabs, each with its spreadsheet. Press **For One**. It appears in Plum's spreadsheet beside One's tab as "For One (One)" with "hello" in it, it has gone from the hunt's spreadsheet, and the announcement says its link is new.
- [ ] **RS5** Dashboard, **Manage**, Maintenance, **Unregistered tabs**, **Find tabs**. It lists exactly `Stew scratch` (already set to Stew), `alt text` and `anagrams`. No puzzle's tab, "Moved" note or notes tab is listed.
- [ ] **RS6** Choose **The hunt** for `anagrams`, leave `alt text` empty, press **Register 2 tabs**. Both rows go, `alt text` stays. `anagrams` is now in the hunt's own spreadsheet with "hello" in it and is listed under **Hunt working sheets**; "Stew scratch (Stew)" is in Stew's drawer.
- [ ] **RS7** Solve One. Its tab and "For One (One)" both go green. Unsolve it: both lose the green.
- [ ] **RS8** In Stew's drawer press the bin beside "Stew scratch". It leaves the list; the tab is still in the spreadsheet. **Find tabs** lists it again.
- [ ] **RS9** Set that row to **Broth** and register it. The tab is now "Stew scratch (Broth)", with one puzzle's name, not two.
- [ ] **RS10** `!rename_puzzle Consomme` in Broth's channel. The tab becomes "Stew scratch (Consomme)".
- [ ] **RS11** Manage, Reconcile, **Report (dry run)**. The only sheet tab among the orphans is `alt text`.
