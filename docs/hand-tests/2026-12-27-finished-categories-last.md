# Hand test: finished categories go last

**Status: FC1 to FC11 passed on test, 2026-12-27 (user).** Found while running FC11: HT Tabs was made between HT Order's
groups and its voice category. Fixed the same day; **FC12 to FC17 re-check it and are NOT RUN.** They need the fix on
test. "Order" means the categories from top to bottom. Allow five seconds after each step.

- [ ] **FC1** {do} Make the hunt.
  ```discord In your test server's bot channel
  !hunt HT Order:https://example.com
  ```
- [ ] **FC2** {do} Make three groups, one at a time. Under the main category they then read Kiwi, Fig, Plum.
  ```discord In HT Order's main channel
  !mp Plum
  !mp Fig
  !mp Kiwi
  ```
- [ ] **FC3** {do} Add an unsolved puzzle to Kiwi, then a voice channel, so there is an "HT Order Voice" category.
  ```discord In Kiwi's channel
  !p Seed
  !voice
  ```
- [ ] **FC4** Solve Kiwi with Seed still unsolved. Order: main, Fig, Plum, Kiwi, voice.
  ```discord In Kiwi's channel
  !solve KIWI
  ```
- [ ] **FC5** Solve Fig from the dashboard, with the answer FIG. Order: main, Plum, Kiwi, Fig, voice (newest lowest).
- [ ] **FC6** Unsolve Fig. Order: main, Plum, Fig, Kiwi, voice.
  ```discord In Fig's channel
  !unsolve
  ```
- [ ] **FC7** Make another group. It appears just below the main category.
  ```discord In HT Order's main channel
  !mp Lime
  ```
- [ ] **FC8** Drag Kiwi's category to the top by hand, then run the report. It has `category_order: 1` and nothing moves.
  ```discord In HT Order's main channel
  !reconcile
  ```
- [ ] **FC9** Apply it. Kiwi is back just above voice.
  ```discord In HT Order's main channel
  !reconcile apply
  ```
- [ ] **FC10** {do} Make a second hunt on the same server. Part RS uses it too.
  ```discord In the bot channel
  !hunt HT Tabs:https://example.com, groups
  ```
- [ ] **FC11** Solve Plum. It stays above everything belonging to HT Tabs.
  ```discord In Plum's channel
  !solve PLUM
  ```
- [ ] **FC12** Run the report. It has `voice_category_order: 1` and nothing moves.
  ```discord In HT Order's main channel
  !reconcile
  ```
- [ ] **FC13** Apply it. "HT Order Voice" moves to just below Plum, above HT Tabs.
  ```discord In HT Order's main channel
  !reconcile apply
  ```
- [ ] **FC14** Make a third hunt. It is below HT Tabs and everything else belonging to a hunt. Any category you made by hand under the hunts is still at the bottom.
  ```discord In the bot channel
  !hunt HT Third:https://example.com
  ```
- [ ] **FC15** {do} Make a puzzle in HT Tabs.
  ```discord In HT Tabs's main channel
  !p Voice Check
  ```
- [ ] **FC16** Give it a voice channel. "HT Tabs Voice" appears at the end of HT Tabs's categories, above HT Third.
  ```discord In Voice Check's channel
  !voice
  ```
- [ ] **FC17** Run the report once more. There is no `voice_category_order` in it.
  ```discord In HT Tabs's main channel
  !reconcile
  ```
