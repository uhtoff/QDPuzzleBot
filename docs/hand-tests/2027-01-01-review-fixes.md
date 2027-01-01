# Hand test: fixes from the review of the 2027-01-01 release

**Status: NOT RUN.** Commit 79852a4c, on test since 2027-01-01. The setup has not been tried. Tick-list page:
<https://claude.ai/artifact/HWeG1z2XEGcifSWdmexB5Z>, run `2027-01-01-review-fixes`. On **test** (puzzbot.com) only.

About ten minutes. **RV3, RV4 and RV5 are the ones that matter**: they need the real Google and the real panel. RV6 and
RV7 only check that the everyday case still works. The faults fixed there (a database failure halfway, and a target
swapped at the same moment) can't be made by hand, and are covered by automated tests.

You need: your own account on a test server, a **second account** there to post as, and Puzzle Chat **1.9.0** with
**Dashboard origin** `https://puzzbot.com`.

- [ ] **RV1** {do} Make a hunt that keeps every puzzle in one spreadsheet.
  ```discord In your test server's bot channel
  !hunt HT Review:https://en.wikipedia.org, tabs
  ```
- [ ] **RV2** {do} Two rounds, one command at a time, then two puzzles in Plum. Press **Create 2**.
  ```discord In HT Review's main channel
  !mp Plum
  !mp Cedar
  ```
  ```discord In #plum-general
  !p Fig, Quince
  ```
- [ ] **RV3** Open the hunt's spreadsheet and rename the tab **REFERENCE** to **Reference**. Then run the command, which
  only reports. The reply says nothing about an orphan tab.
  ```discord In HT Review's main channel
  !reconcile sheets
  ```
- [ ] **RV4** In the same spreadsheet drag the tab **Fig** to the far left, and rename it **Figgy**. Then add a sheet. The
  new tab, **Notes (Fig)**, is directly to the right of **Figgy**.
  ```discord In #fig
  !add_sheet Notes
  ```
- [ ] **RV5** Open <https://en.wikipedia.org/wiki/Plum>, press the toolbar button, and press **Make this its page** on the
  Plum with the **GROUP** badge. With the second account post in `#plum-general`. Go to HT Review's board and, in the
  panel's list of new messages, click **Plum (general)**. The header now has a puzzle piece whose tooltip is **Group
  page**, beside Discord and the book. Press it: the Wikipedia page shows.
- [ ] **RV6** On that Wikipedia page press the toolbar button, **Change**, then **Make this its page** on the **group**
  Cedar, and confirm the move. The panel shows **Cedar (general)**.
- [ ] **RV7** The reply says "Plum's priority is now **High**."
  ```discord In #plum-general
  !priority high
  ```
- [ ] **RV8** {do} Delete the hunt. **HT Priority** and **HT Pages**, from this morning's tests, can go too if they are
  still there.
  ```discord In HT Review's main channel
  !delete_hunt
  ```
