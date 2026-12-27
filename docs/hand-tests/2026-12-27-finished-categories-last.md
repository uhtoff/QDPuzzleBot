# Hand test: finished categories go last

**Status: NOT RUN.** Written from the code; the setup has not been tried. Real Discord ordering is what the automated
tests imitate. Allow five seconds after each solve. "Order" means the hunt's categories from top to bottom.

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
